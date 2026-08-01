"""Un singur fisier SQLite tine tot: cache de pagini, documente, rezultate.

De ce conteaza ca e un singur fisier: devine artefact partajabil. Faci o
cercetare, trimiti `cercetari.db` unui prieten, si el poate interoga tot ce ai
adunat fara sa mai caute nimic — instant, fara cota, fara internet.

Cache-ul are si un rol practic: o pagina descarcata o data nu se mai descarca.
Reluarea unei cercetari dupa o eroare nu costa nimic.
"""

import json
import sqlite3
import time
from dataclasses import dataclass, field, asdict

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS cercetari (
    id            INTEGER PRIMARY KEY,
    subiect       TEXT NOT NULL,
    creata_la     REAL NOT NULL,
    subintrebari  TEXT,
    rezumat       TEXT
);

CREATE TABLE IF NOT EXISTS documente (
    url           TEXT PRIMARY KEY,
    titlu         TEXT,
    tip_sursa     TEXT,      -- github | stackexchange | crossref | arxiv | wayback | hackernews | web
    autor         TEXT,
    data          TEXT,
    rezumat       TEXT,      -- fragmentul returnat de cautare
    continut      TEXT,      -- textul complet, cand a fost descarcat
    adus_la       REAL,
    meta          TEXT       -- json: scor sursa, voturi, stele etc.
);

CREATE TABLE IF NOT EXISTS rezultate (
    id            INTEGER PRIMARY KEY,
    cercetare_id  INTEGER NOT NULL,
    subintrebare  TEXT,
    afirmatie     TEXT NOT NULL,
    dovada        TEXT,
    url           TEXT,
    titlu_sursa   TEXT,
    tip_sursa     TEXT,
    incredere     TEXT,      -- confirmata | probabila | nesigura
    coroborari    INTEGER DEFAULT 1,
    contrazis_de  TEXT,      -- id-uri de rezultate care il contrazic
    FOREIGN KEY (cercetare_id) REFERENCES cercetari(id)
);

CREATE INDEX IF NOT EXISTS idx_rez_cercetare ON rezultate(cercetare_id);
CREATE INDEX IF NOT EXISTS idx_doc_tip ON documente(tip_sursa);
"""


@dataclass
class Document:
    """O sursa gasita. `continut` se completeaza doar daca decidem s-o citim."""
    url: str
    titlu: str = ""
    tip_sursa: str = ""
    autor: str = ""
    data: str = ""
    rezumat: str = ""
    continut: str = ""
    meta: dict = field(default_factory=dict)

    # completate in timpul rularii, nu se salveaza
    scor_triaj: float = 0.0
    motiv_triaj: str = ""
    subintrebare: str = ""

    @property
    def text_pentru_triaj(self) -> str:
        return f"{self.titlu}\n{self.rezumat}"[:1200]


@dataclass
class Rezultat:
    """O afirmatie extrasa dintr-o sursa, cu dovada si trasabilitate."""
    afirmatie: str
    dovada: str = ""
    url: str = ""
    titlu_sursa: str = ""
    tip_sursa: str = ""
    incredere: str = "nesigura"
    subintrebare: str = ""
    coroborari: int = 1
    contrazis_de: str = ""

    def valid(self) -> bool:
        """Fara sursa reala, un rezultat nu se salveaza. Aceeasi regula ca la
        research_bot: trasabilitatea nu e optionala."""
        return bool(self.afirmatie.strip()) and bool(self.url.strip())


def conectare(cale: str = None) -> sqlite3.Connection:
    con = sqlite3.connect(cale or config.BAZA_DATE)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


# --------------------------------------------------------------- cercetari


def cercetare_noua(con, subiect: str, subintrebari: list) -> int:
    cur = con.execute(
        "INSERT INTO cercetari (subiect, creata_la, subintrebari) VALUES (?,?,?)",
        (subiect, time.time(), json.dumps(subintrebari, ensure_ascii=False)),
    )
    con.commit()
    return cur.lastrowid


def salveaza_rezumat(con, cercetare_id: int, rezumat: str):
    con.execute("UPDATE cercetari SET rezumat=? WHERE id=?", (rezumat, cercetare_id))
    con.commit()


def cercetari(con) -> list:
    return [dict(r) for r in con.execute(
        "SELECT id, subiect, creata_la, rezumat FROM cercetari ORDER BY id DESC")]


# --------------------------------------------------------------- documente


def document_din_cache(con, url: str) -> Document:
    r = con.execute("SELECT * FROM documente WHERE url=?", (url,)).fetchone()
    if not r:
        return None
    return Document(
        url=r["url"], titlu=r["titlu"] or "", tip_sursa=r["tip_sursa"] or "",
        autor=r["autor"] or "", data=r["data"] or "", rezumat=r["rezumat"] or "",
        continut=r["continut"] or "",
        meta=json.loads(r["meta"] or "{}"),
    )


def salveaza_document(con, d: Document):
    con.execute(
        """INSERT INTO documente (url,titlu,tip_sursa,autor,data,rezumat,continut,adus_la,meta)
           VALUES (?,?,?,?,?,?,?,?,?)
           ON CONFLICT(url) DO UPDATE SET
             titlu=excluded.titlu, tip_sursa=excluded.tip_sursa,
             autor=excluded.autor, data=excluded.data,
             rezumat=excluded.rezumat,
             -- nu stergem un continut deja adus cu unul gol
             continut=CASE WHEN excluded.continut != '' THEN excluded.continut
                           ELSE documente.continut END,
             adus_la=excluded.adus_la, meta=excluded.meta""",
        (d.url, d.titlu, d.tip_sursa, d.autor, d.data, d.rezumat, d.continut,
         time.time(), json.dumps(d.meta, ensure_ascii=False)),
    )
    con.commit()


# --------------------------------------------------------------- rezultate


def salveaza_rezultate(con, cercetare_id: int, rezultate: list) -> int:
    randuri = [
        (cercetare_id, r.subintrebare, r.afirmatie, r.dovada, r.url,
         r.titlu_sursa, r.tip_sursa, r.incredere, r.coroborari, r.contrazis_de)
        for r in rezultate if r.valid()
    ]
    con.executemany(
        """INSERT INTO rezultate
           (cercetare_id, subintrebare, afirmatie, dovada, url, titlu_sursa,
            tip_sursa, incredere, coroborari, contrazis_de)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        randuri,
    )
    con.commit()
    return len(randuri)


def rezultate(con, cercetare_id: int) -> list:
    return [dict(r) for r in con.execute(
        "SELECT * FROM rezultate WHERE cercetare_id=? ORDER BY subintrebare, id",
        (cercetare_id,))]


def documente_cercetarii(con, cercetare_id: int) -> list:
    """Documentele care au produs rezultate — baza pentru intrebari ulterioare."""
    return [dict(r) for r in con.execute(
        """SELECT DISTINCT d.* FROM documente d
           JOIN rezultate r ON r.url = d.url
           WHERE r.cercetare_id=? AND d.continut != ''""",
        (cercetare_id,))]
