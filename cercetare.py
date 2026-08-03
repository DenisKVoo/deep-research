"""Orchestratorul: subiect -> subintrebari -> cautare -> triaj -> extragere -> sinteza.

Fluxul, si de ce fiecare pas exista:

1. DESCOMPUNERE — un subiect vag ("cum slabesc") nu se poate cauta. Modelul il
   sparge in 6 intrebari specifice, fiecare cautabila. Asta e ce face
   diferenta intre un rezultat inutil si unul folositor.

2. CAUTARE — fiecare subintrebare merge la toate sursele (lucrari, cod,
   forumuri, arhiva).

3. TRIAJ — modelul MIC decide care documente merita descarcate. Costa ~200
   tokeni pe document in loc de ~5000. Fara pasul asta, cota zilnica ajunge
   pentru o singura cercetare.

4. EXTRAGERE — modelul MARE citeste doar ce a trecut de triaj si scoate
   afirmatii cu dovada si sursa.

5. COROBORARE — aceeasi afirmatie din surse independente primeste incredere
   mai mare. Calculat, nu declarat.

6. RUNDA 2 — din ce s-a gasit ies intrebari noi, si se reia. Aici apar
   lucrurile pe care nu stiai sa le intrebi.
"""

import re

import config
import db
import modele
import rigoare
import surse
from surse.baza import descarca

# Nota minima de triaj (0-10) sub care un document nu se citeste deloc.
# Modelul de triaj da note mici documentelor off-topic; pragul le opreste
# inainte sa consume o cerere de extragere pe fiecare.
PRAG_TRIAJ = float(config.os.environ.get("DR_PRAG_TRIAJ", "4"))

PROMPT_DESCOMPUNERE = """Esti un cercetator care pregateste un plan de documentare.

Primesti un subiect, posibil vag. Sarcina ta: formuleaza {cate} intrebari
specifice, la care se poate raspunde cu dovezi din surse.

REGULI:
1. Intrebarile trebuie sa fie CAUTABILE — formulate cu termenii pe care i-ar
   folosi o sursa buna, nu cu cei ai unui incepator. Scrie-le in ENGLEZA,
   pentru ca acolo sunt sursele.
1b. FIECARE intrebare trebuie sa se sustina SINGURA, fara subiectul de pornire.
   Include mereu obiectul cercetarii in intrebare.
   GRESIT: "What role does diet play?"  (despre ce? s-a pierdut subiectul)
   CORECT: "How does diet affect sleep quality?"
   GRESIT: "Do supplements work?"
   CORECT: "Do melatonin supplements improve sleep onset?"
2. Acopera unghiuri DIFERITE: mecanismul, dovezile care sustin, dovezile care
   contrazic, aplicarea practica, greselile frecvente, limitele.
3. Fiecare intrebare sa fie scurta si concreta (sub 12 cuvinte).
4. Daca subiectul e vag, intrebarile trebuie sa-l faca precis, nu sa repete vagul.

Raspunde EXCLUSIV cu JSON, fara alt text:
{"intrebari": ["...", "..."], "domeniu": "un cuvant: sanatate|tehnologie|finante|stiinta|altul"}
"""

PROMPT_TRIAJ = """Decizi care surse merita citite in intregime, pentru o intrebare data.

Primesti o lista de surse (titlu + fragment). Pentru fiecare, da o nota de la 0
la 10: cat de probabil e sa contina un raspuns concret, cu dovezi, la intrebare.

Noteaza SUS: surse care par sa contina date, cifre, rezultate de studii,
experiente concrete, comparatii.
Noteaza JOS: pagini de prezentare, liste de linkuri, continut promotional,
surse care doar mentioneaza subiectul in treacat, sau care sunt despre altceva.

Raspunde EXCLUSIV cu JSON, un obiect per sursa, in aceeasi ordine:
[{"i": 1, "nota": 7, "de_ce": "trei cuvinte"}]
"""

PROMPT_EXTRAGERE = """Esti un cercetator riguros. Extragi afirmatii verificabile dintr-o sursa.

Ti se da UN SINGUR document si o intrebare. Extrage afirmatiile din document
care raspund la intrebare.

REGULI ABSOLUTE:
1. Nu inventa nimic. Extrage doar ce SCRIE in document.
2. Fiecare afirmatie trebuie sa fie concreta si verificabila. "Postul e
   sanatos" nu e o afirmatie utila. "Postul de 16 ore a scazut insulina cu
   31% la 12 subiecti in 8 saptamani" este.
3. `dovada` = cifra, esantionul, perioada, conditiile — ce face afirmatia
   verificabila. Daca documentul nu da dovezi, lasa gol.
4. Daca documentul nu raspunde la intrebare, raspunde cu lista goala [].
5. `incredere`:
   - "confirmata" = studiu cu date, masuratori, sau rezultat reproductibil
   - "probabila"  = experienta concreta relatata, sau consens intre specialisti
   - "nesigura"   = opinie, afirmatie fara suport, sau anecdota izolata
6. Maxim {max_afirmatii} afirmatii, cele mai bine sustinute.
7. Scrie `afirmatie` si `dovada` in ROMANA, chiar daca sursa e in engleza.
   Termenii tehnici si numele proprii raman in original (RCT, Sharpe ratio,
   numele substantelor). Fara asta iese o lista jumatate romana, jumatate
   engleza, greu de citit si de filtrat.

Raspunde EXCLUSIV cu JSON, fara alt text:
[{"afirmatie": "...", "dovada": "...", "incredere": "confirmata|probabila|nesigura"}]
"""

PROMPT_SINTEZA = """Scrii concluzia unei cercetari, pe baza afirmatiilor adunate.

Primesti afirmatii extrase din surse, cu nivelul lor de incredere.

Structura raspunsului, in ROMANA:
1. Raspunsul scurt (2-4 propozitii) la intrebarea principala.
2. Ce e bine sustinut de dovezi.
3. Ce e incert sau unde sursele nu sunt de acord.
4. Ce NU s-a gasit — goluri in documentare.

Nu inventa nimic peste ce e in afirmatii. Daca dovezile sunt slabe, spune asta
clar. Fara introduceri de tipul "in concluzie". Scrie direct.
"""


def _spune(jurnal, mesaj: str):
    (jurnal or print)(mesaj)


# Cuvinte prea generale ca sa identifice un domeniu — nu merita ancorate.
_PREA_GENERAL = {
    "the", "and", "for", "with", "how", "what", "why", "does", "are", "is",
    "of", "in", "on", "to", "a", "an", "strategy", "strategies", "best",
    "good", "using", "based", "cum", "care", "sunt", "pentru", "chiar",
    "ajuta", "la", "si", "de", "un", "o", "ce", "mai",
}


def _ancoreaza(intrebare: str, subiect: str) -> str:
    """Adauga in interogare termenii care definesc subiectul, daca lipsesc.

    Modelul formuleaza uneori sub-intrebari corecte dar orfane ("How do fees
    impact profitability?"). Cautate asa, aduc surse despre orice domeniu.
    Ancora pastreaza domeniul fara sa rescrie intrebarea.
    """
    cuvinte_intrebare = set(re.findall(r"[a-zA-Z0-9]+", intrebare.lower()))
    lipsa = [c for c in re.findall(r"[a-zA-Z0-9]+", subiect.lower())
             if len(c) > 3 and c not in _PREA_GENERAL
             and c not in cuvinte_intrebare]
    if not lipsa:
        return intrebare
    return f"{intrebare} {' '.join(lipsa[:3])}"


def descompune(subiect: str, cate: int = None) -> dict:
    """Subiect (posibil vag) -> intrebari specifice, cautabile."""
    cate = cate or config.SUBINTREBARI
    raspuns = modele.cere_json(
        "descompunere", config.MODEL_EXTRAGERE,
        PROMPT_DESCOMPUNERE.replace("{cate}", str(cate)),
        f"Subiect: {subiect}", tokeni_iesire=900, temperatura=0.4)

    intrebari, domeniu = [], ""
    if isinstance(raspuns, dict):
        intrebari = raspuns.get("intrebari") or []
        domeniu = raspuns.get("domeniu") or ""
    elif isinstance(raspuns, list):
        intrebari = [x.get("intrebare") if isinstance(x, dict) else x for x in raspuns]

    intrebari = [str(i).strip() for i in intrebari if str(i).strip()][:cate]
    # Subiectul brut ramane prima interogare: uneori e deja bine formulat.
    return {"intrebari": intrebari or [subiect], "domeniu": domeniu}


def triaza(intrebare: str, documente: list, pastreaza: int, subiect: str = "") -> list:
    """Modelul mic alege ce merita descarcat. Aici se economiseste cota.

    Triem MEREU, chiar si cand sunt putine documente. O lista scurta de surse
    proaste ramane o lista de surse proaste — scurtatura "sunt putine, le iau
    pe toate" ocolea exact filtrul pentru care exista functia.
    """
    if not documente:
        return []

    lista = "\n".join(
        f"{i}. [{d.tip_sursa}] {d.titlu[:110]}\n   {d.rezumat[:220]}"
        for i, d in enumerate(documente, 1))

    try:
        note = modele.cere_json(
            "triaj", config.MODEL_TRIAJ, PROMPT_TRIAJ,
            # Subiectul general merge mereu cu intrebarea: altfel o sub-intrebare
            # notata singura ("ce rol are dieta?") atrage surse care raspund
            # corect, dar despre alt domeniu.
            (f"Subiectul cercetarii: {subiect}\n" if subiect else "") +
            f"Intrebare: {intrebare}\n\nSurse:\n{lista}",
            tokeni_iesire=min(len(documente) * 40 + 200, 1500), temperatura=0.0)
    except modele.FaraCota:
        raise
    except Exception:  # noqa: BLE001 — triajul e o optimizare, nu o conditie
        note = []

    if isinstance(note, list):
        for item in note:
            if not isinstance(item, dict):
                continue
            try:
                idx = int(item.get("i", 0)) - 1
            except (TypeError, ValueError):
                continue
            if 0 <= idx < len(documente):
                documente[idx].scor_triaj = float(item.get("nota", 0) or 0)
                documente[idx].motiv_triaj = str(item.get("de_ce", ""))[:60]

    # Bonus mic pentru semnale obiective de calitate: voturi, stele, citari.
    for d in documente:
        semnal = (d.meta.get("voturi", 0) or d.meta.get("stele", 0)
                  or d.meta.get("puncte", 0) or d.meta.get("citari", 0))
        try:
            d.scor_triaj += min(float(semnal), 500) ** 0.4 / 3.0
        except (TypeError, ValueError):
            pass

    # Prag dur. Fara el, cand o cautare nu gaseste nimic pe subiect, se citesc
    # oricum primele N — si modelul primeste documente despre altceva. Asa au
    # ajuns "Launch HN: Airhart Aeronautics" si "Living Carbon - Trees" intr-o
    # cercetare despre postul intermitent: 40.000 de caractere citite degeaba
    # din fiecare. Mai bine zero surse decat surse gresite.
    ordonate = sorted(documente, key=lambda d: d.scor_triaj, reverse=True)
    return [d for d in ordonate if d.scor_triaj >= PRAG_TRIAJ][:pastreaza]


def extrage(intrebare: str, d: db.Document, max_afirmatii: int = 5,
            riguros: bool = False) -> list:
    """Afirmatii dintr-un document, cu dovada si sursa.

    `riguros` schimba promptul pe cel de trading: cere parametri numerici,
    respinge afirmatiile vagi, si ignora complet promisiunile de castig
    garantat. Se activeaza pe subiectele unde o afirmatie netestata te costa
    bani.
    """
    text = d.continut or d.rezumat
    if len(text.strip()) < 200:
        return []

    sablon = rigoare.PROMPT_TRADING if riguros else PROMPT_EXTRAGERE
    system = sablon.replace("{max_afirmatii}", str(max_afirmatii))
    continut = (f"Intrebare: {intrebare}\n\n"
                f"SURSA: {d.titlu}\nURL: {d.url}\nTIP: {d.tip_sursa}\n\n"
                f"DOCUMENT:\n{text}")
    try:
        brut = modele.cere_json("extragere", config.MODEL_EXTRAGERE, system, continut,
                                tokeni_iesire=max_afirmatii * 170 + 250)
    except modele.FaraCota:
        raise
    except Exception:  # noqa: BLE001
        return []

    if not isinstance(brut, list):
        return []

    rezultate = []
    for item in brut:
        if not isinstance(item, dict):
            continue
        r = db.Rezultat(
            afirmatie=str(item.get("afirmatie", "")).strip(),
            dovada=str(item.get("dovada", "") or "").strip(),
            url=d.url, titlu_sursa=d.titlu, tip_sursa=d.tip_sursa,
            incredere=str(item.get("incredere", "nesigura")).strip().lower(),
            subintrebare=intrebare,
        )
        if r.incredere not in ("confirmata", "probabila", "nesigura"):
            r.incredere = "nesigura"
        if r.valid():
            rezultate.append(r)
    return rezultate


def _cuvinte_cheie(text: str) -> set:
    return {c for c in re.findall(r"[a-z0-9]+", text.lower()) if len(c) > 4}


def coroboreaza(rezultate: list) -> list:
    """Afirmatii asemanatoare din surse DIFERITE isi cresc reciproc increderea.

    Trei surse independente care spun acelasi lucru valoreaza mai mult decat
    una singura, si asta se poate calcula — nu trebuie cerut modelului.
    """
    for i, a in enumerate(rezultate):
        cuvinte_a = _cuvinte_cheie(a.afirmatie)
        if not cuvinte_a:
            continue
        for b in rezultate[i + 1:]:
            if a.url == b.url:
                continue  # aceeasi sursa nu se coroboreaza pe sine
            cuvinte_b = _cuvinte_cheie(b.afirmatie)
            if not cuvinte_b:
                continue
            comun = len(cuvinte_a & cuvinte_b) / max(len(cuvinte_a | cuvinte_b), 1)
            if comun > 0.45:
                a.coroborari += 1
                b.coroborari += 1

    for r in rezultate:
        if r.coroborari >= 3 and r.incredere == "probabila":
            r.incredere = "confirmata"
        elif r.coroborari >= 2 and r.incredere == "nesigura":
            r.incredere = "probabila"

    return _elimina_duplicate(rezultate)


def _elimina_duplicate(rezultate: list, prag: float = 0.62) -> list:
    """Scoate reformularile aceleiasi afirmatii DIN ACEEASI sursa.

    Modelul scoate uneori aceeasi regula in cinci variante ("intra long cand
    mispricing < -2SD", "vinde cand mispricing > 2SD", "intra long cand
    mispricing e negativ"...). Toate cu aceeasi dovada, toate din acelasi
    document. Ocupa locurile si fac lista de necitit.

    Din surse diferite NU se elimina: acolo repetarea e coroborare, nu zgomot.
    """
    pastrate = []
    for r in rezultate:
        cuvinte = _cuvinte_cheie(r.afirmatie)
        duplicat = False
        for p in pastrate:
            if p.url != r.url:
                continue
            alte = _cuvinte_cheie(p.afirmatie)
            if not cuvinte or not alte:
                continue
            if len(cuvinte & alte) / max(len(cuvinte | alte), 1) > prag:
                duplicat = True
                break
        if not duplicat:
            pastrate.append(r)
    return pastrate


def sintetizeaza(subiect: str, rezultate: list) -> str:
    if not rezultate:
        return "Nu s-au gasit suficiente dovezi pentru o concluzie."
    linii = [f"- [{r.incredere}, {r.coroborari} surse] {r.afirmatie}"
             f"{(' | dovada: ' + r.dovada) if r.dovada else ''}"
             for r in rezultate[:60]]
    try:
        return modele.cere_text(
            "sinteza", config.MODEL_EXTRAGERE, PROMPT_SINTEZA,
            f"Subiect: {subiect}\n\nAfirmatii adunate:\n" + "\n".join(linii),
            tokeni_iesire=1200, temperatura=0.3)
    except Exception:  # noqa: BLE001 — sinteza e un plus, rezultatele raman
        return "(sinteza nu a putut fi generata; rezultatele de mai jos sunt complete)"


def ruleaza(subiect: str, surse_alese: list = None, runde: int = None,
            jurnal=None, doar_cautare: bool = False) -> dict:
    """Cercetarea completa. Returneaza {cercetare_id, intrebari, rezultate, rezumat}."""
    runde = runde or config.RUNDE
    con = db.conectare()

    # Pe subiecte unde o afirmatie netestata te costa bani (trading, in primul
    # rand), cerem dovezi masurabile si aruncam sursele care nu le au.
    riguros = rigoare.se_aplica(subiect)

    _spune(jurnal, f"Subiect: {subiect}")
    if riguros:
        _spune(jurnal, "Mod riguros: cer parametri numerici si dovada de test. "
                       "Sursele fara cifre sunt respinse.")
    _spune(jurnal, "\n[1/5] Descompun subiectul in intrebari specifice...")
    plan = descompune(subiect)
    intrebari = plan["intrebari"]
    for i, q in enumerate(intrebari, 1):
        _spune(jurnal, f"   {i}. {q}")

    cercetare_id = db.cercetare_noua(con, subiect, intrebari)
    toate_rezultatele = []
    vazute = set()

    for runda in range(1, runde + 1):
        if runda > 1:
            _spune(jurnal, f"\n[runda {runda}] Intrebari noi din ce s-a gasit...")
            intrebari = _intrebari_noi(subiect, toate_rezultatele)
            for q in intrebari:
                _spune(jurnal, f"   - {q}")
            if not intrebari:
                break

        for i, intrebare in enumerate(intrebari, 1):
            _spune(jurnal, f"\n[2/5] Caut ({i}/{len(intrebari)}): {intrebare}")
            # Ancoram subiectul in interogare, indiferent cum a formulat
            # modelul sub-intrebarea. Fara asta, una generica ("Can market
            # inefficiencies be exploited?") aduce lucrari despre arbitraj la
            # pariuri sportive si loterie, corecte pentru intrebarea pusa dar
            # complet pe langa subiect.
            gasite = surse.cauta(_ancoreaza(intrebare, subiect), surse_alese,
                                 config.SURSE_PE_INTREBARE, jurnal)
            gasite = [d for d in gasite if d.url and d.url not in vazute]
            for d in gasite:
                vazute.add(d.url)
            if not gasite:
                continue

            if riguros:
                # Filtru ieftin, inaintea modelului: o sursa care nu pomeneste
                # nicio cifra, nicio perioada de test si niciun indicator nu
                # are ce sa dea. Prinde si reclamele la grupuri de semnale.
                inainte = len(gasite)
                pastrate = []
                for d in gasite:
                    text = f"{d.titlu} {d.rezumat}"
                    s, motive = (rigoare.scor_depozit(d.meta, text)
                                 if d.tip_sursa == "cod" else rigoare.scor(text))
                    d.motiv_triaj = ", ".join(motive)
                    if s >= rigoare.PRAG or d.tip_sursa == "lucrare":
                        pastrate.append(d)
                gasite = pastrate
                if inainte > len(gasite):
                    _spune(jurnal, f"      filtru rigoare: {inainte} -> {len(gasite)} "
                                   "(restul, fara cifre sau netestate)")
                if not gasite:
                    continue

            _spune(jurnal, f"[3/5] Triez {len(gasite)} surse (model rapid)...")
            alese = triaza(intrebare, gasite,
                           max(config.DOCUMENTE_DE_CITIT // 2, 3), subiect)
            if not alese:
                _spune(jurnal, "      nicio sursa pe subiect — sar peste "
                               "(cautarea a intors altceva)")
                continue
            _spune(jurnal, f"      pastrez {len(alese)}: " +
                   ", ".join(f"{d.scor_triaj:.0f}" for d in alese))

            if doar_cautare:
                for d in alese:
                    db.salveaza_document(con, d)
                continue

            _spune(jurnal, "[4/5] Citesc si extrag...")
            for d in alese:
                cache = db.document_din_cache(con, d.url)
                if cache and cache.continut:
                    d.continut = cache.continut
                else:
                    descarca(d)
                    db.salveaza_document(con, d)
                rezultate = extrage(intrebare, d, riguros=riguros)
                if rezultate:
                    _spune(jurnal, f"      {len(rezultate)} afirmatii "
                                   f"<- {d.titlu[:52]}")
                toate_rezultatele += rezultate

    if doar_cautare:
        con.close()
        return {"cercetare_id": cercetare_id, "intrebari": plan["intrebari"],
                "rezultate": [], "rezumat": "", "doar_cautare": True}

    _spune(jurnal, f"\n[5/5] Coroborez {len(toate_rezultatele)} afirmatii...")
    toate_rezultatele = coroboreaza(toate_rezultatele)
    salvate = db.salveaza_rezultate(con, cercetare_id, toate_rezultatele)

    rezumat = sintetizeaza(subiect, toate_rezultatele)
    db.salveaza_rezumat(con, cercetare_id, rezumat)
    con.close()

    _spune(jurnal, f"\nGata. {salvate} afirmatii salvate (cercetare #{cercetare_id}).")
    return {"cercetare_id": cercetare_id, "intrebari": plan["intrebari"],
            "rezultate": [r.__dict__ for r in toate_rezultatele], "rezumat": rezumat}


def _intrebari_noi(subiect: str, rezultate: list, cate: int = 3) -> list:
    """Intrebari care rezulta din ce s-a aflat — aici apar lucrurile pe care
    nu stiai sa le intrebi."""
    if not rezultate:
        return []
    context = "\n".join(f"- {r.afirmatie}" for r in rezultate[:35])
    try:
        raspuns = modele.cere_json(
            "descompunere", config.MODEL_EXTRAGERE,
            PROMPT_DESCOMPUNERE.replace("{cate}", str(cate)),
            f"Subiect: {subiect}\n\nDeja am aflat:\n{context}\n\n"
            "Formuleaza intrebari care ACOPERA GOLURILE sau verifica ce e "
            "incert mai sus. Nu repeta ce se stie deja.",
            tokeni_iesire=500, temperatura=0.5)
    except Exception:  # noqa: BLE001
        return []
    intrebari = raspuns.get("intrebari", []) if isinstance(raspuns, dict) else []
    return [str(i).strip() for i in intrebari if str(i).strip()][:cate]
