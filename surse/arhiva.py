"""Internet Archive: continut care nu mai exista pe web-ul viu.

Asta e sursa pe care uneltele comerciale de research n-o au. Forumurile vechi
— unde sta cunoasterea practica adunata in ani — sunt in majoritate offline.
Dar Wayback Machine le-a salvat, si are un API de index (CDX) care cauta dupa
tipar de URL.

Cum functioneaza: nu putem cauta dupa CONTINUT in arhiva (nu exista asa ceva).
Deci: pornim de la domenii de forum cunoscute pe tema, luam paginile arhivate
care au cuvintele cheie in URL, si le descarcam din arhiva.

Sursa e mai lenta decat celelalte, deci nu ruleaza implicit — o ceri explicit
cand subiectul e vechi sau de nisa.
"""

import re
import urllib.parse

from db import Document
from .baza import get, curata

NUME = "arhiva"

# Forumuri cu arhiva bogata, pe domenii mari. Lista e un punct de plecare —
# `domenii` din `cauta()` o poate inlocui pentru orice subiect.
FORUMURI_CUNOSCUTE = [
    "elitetrader.com", "forexfactory.com", "trade2win.com",      # trading
    "forums.somethingawful.com", "physicsforums.com",            # general/stiinta
    "groups.google.com",                                          # arhiva Usenet
]


def _cuvinte(interogare: str) -> list:
    stop = {"the", "and", "for", "with", "how", "what", "why", "does", "are"}
    return [t for t in re.findall(r"[a-zA-Z0-9]+", interogare.lower())
            if len(t) > 3 and t not in stop][:4]


def pagini_arhivate(domeniu: str, cuvinte: list, limita: int = 10) -> list:
    """Paginile arhivate de pe `domeniu` care contin cuvintele in URL.

    CDX intoarce cate un rand per captura; luam cea mai recenta per URL
    (`collapse=urlkey`) ca sa nu primim aceeasi pagina de 40 de ori.
    """
    try:
        r = get("http://web.archive.org/cdx/search/cdx", params={
            "url": f"{domeniu}/*", "output": "json", "limit": limita * 6,
            "collapse": "urlkey", "filter": "statuscode:200",
            "fl": "timestamp,original", "from": "2005", "to": "2024",
        }, timeout=45)
        if r.status_code != 200:
            return []
        randuri = r.json()
    except Exception:  # noqa: BLE001
        return []

    if not randuri or len(randuri) < 2:
        return []

    documente = []
    for timestamp, original in randuri[1:]:
        jos = original.lower()
        # Fara filtrul asta am aduna pagini de index si profiluri, nu discutii.
        if not any(c in jos for c in cuvinte):
            continue
        if not any(s in jos for s in ("thread", "topic", "showthread", "/t/", "post", "msg")):
            continue
        documente.append(Document(
            url=f"http://web.archive.org/web/{timestamp}/{original}",
            titlu=curata(urllib.parse.unquote(original.rsplit("/", 1)[-1]
                                              .replace("-", " ").replace("_", " ")), 200)
                  or original,
            tip_sursa="arhiva", data=f"{timestamp[:4]}-{timestamp[4:6]}-{timestamp[6:8]}",
            rezumat="", meta={"domeniu": domeniu, "url_original": original},
        ))
        if len(documente) >= limita:
            break
    return documente


def cauta(interogare: str, limita: int = 8, domenii: list = None) -> list:
    cuvinte = _cuvinte(interogare)
    if not cuvinte:
        return []
    gasite = []
    per_domeniu = max(limita // 3, 2)
    for domeniu in (domenii or FORUMURI_CUNOSCUTE):
        gasite += pagini_arhivate(domeniu, cuvinte, per_domeniu)
        if len(gasite) >= limita:
            break
    return gasite[:limita]
