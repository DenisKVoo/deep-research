"""Lucrari academice: arXiv, OpenAlex, Crossref, PubMed.

Toate gratuite, fara cheie. Acopera de la preprints la medical. Crossref e cel
mai larg (aproape tot ce s-a publicat vreodata), OpenAlex are cel mai bine
marcat accesul deschis, arXiv are PDF-uri care chiar se descarca.
"""

import re
import xml.etree.ElementTree as ET

from db import Document
from .baza import get, curata

NUME = "lucrari"


def _arxiv(interogare: str, limita: int) -> list:
    termeni = [t for t in re.findall(r"[a-zA-Z0-9-]+", interogare) if len(t) > 2][:6]
    if not termeni:
        return []
    r = get("http://export.arxiv.org/api/query", params={
        "search_query": " AND ".join(f"all:{t}" for t in termeni),
        "max_results": limita, "sortBy": "relevance",
    })
    r.raise_for_status()
    ns = {"a": "http://www.w3.org/2005/Atom"}
    radacina = ET.fromstring(r.text)

    # AND pe multi termeni intoarce des zero; largim la OR abia atunci.
    if not radacina.findall("a:entry", ns) and len(termeni) > 1:
        r = get("http://export.arxiv.org/api/query", params={
            "search_query": " OR ".join(f"all:{t}" for t in termeni),
            "max_results": limita, "sortBy": "relevance",
        })
        radacina = ET.fromstring(r.text)

    documente = []
    for e in radacina.findall("a:entry", ns):
        def camp(tag):
            el = e.find(f"a:{tag}", ns)
            return (el.text or "").strip() if el is not None else ""
        pdf = ""
        for link in e.findall("a:link", ns):
            if link.get("title") == "pdf":
                pdf = link.get("href", "")
        autori = [(a.find("a:name", ns).text or "")
                  for a in e.findall("a:author", ns)
                  if a.find("a:name", ns) is not None]
        documente.append(Document(
            url=pdf or camp("id"), titlu=curata(camp("title"), 300),
            tip_sursa="lucrare", autor=", ".join(autori[:3]),
            data=camp("published")[:10], rezumat=curata(camp("summary"), 1200),
            meta={"arhiva": "arXiv"},
        ))
    return documente


def _rezumat_openalex(invers: dict) -> str:
    """OpenAlex da abstractul ca index inversat {cuvant: [pozitii]}."""
    if not invers:
        return ""
    pozitii = {}
    for cuvant, locuri in invers.items():
        for loc in locuri:
            pozitii[loc] = cuvant
    return " ".join(pozitii[i] for i in sorted(pozitii))


def _openalex(interogare: str, limita: int) -> list:
    r = get("https://api.openalex.org/works", params={
        "search": interogare, "per-page": limita, "filter": "is_oa:true",
    })
    r.raise_for_status()
    documente = []
    for w in r.json().get("results", []):
        oa = w.get("best_oa_location") or {}
        principal = w.get("primary_location") or {}
        url = (oa.get("pdf_url") or oa.get("landing_page_url")
               or principal.get("landing_page_url") or w.get("doi") or "")
        if not url:
            continue
        autori = [((a.get("author") or {}).get("display_name") or "")
                  for a in (w.get("authorships") or [])]
        documente.append(Document(
            url=url, titlu=curata(w.get("display_name"), 300),
            tip_sursa="lucrare", autor=", ".join(a for a in autori[:3] if a),
            data=str(w.get("publication_year") or ""),
            rezumat=curata(_rezumat_openalex(w.get("abstract_inverted_index")), 1200),
            meta={"citari": w.get("cited_by_count") or 0,
                  "revista": ((principal.get("source") or {}).get("display_name") or "")},
        ))
    return documente


def _crossref(interogare: str, limita: int) -> list:
    r = get("https://api.crossref.org/works",
            params={"query": interogare, "rows": limita, "select":
                    "DOI,title,abstract,author,issued,is-referenced-by-count,container-title"})
    r.raise_for_status()
    documente = []
    for w in r.json().get("message", {}).get("items", []):
        titlu = (w.get("title") or [""])[0]
        if not titlu or not w.get("DOI"):
            continue
        autori = [f"{a.get('given','')} {a.get('family','')}".strip()
                  for a in (w.get("author") or [])]
        an = ""
        parti = (w.get("issued") or {}).get("date-parts") or [[]]
        if parti and parti[0]:
            an = str(parti[0][0])
        documente.append(Document(
            url=f"https://doi.org/{w['DOI']}", titlu=curata(titlu, 300),
            tip_sursa="lucrare", autor=", ".join(a for a in autori[:3] if a),
            data=an,
            rezumat=curata(re.sub(r"<[^>]+>", " ", w.get("abstract") or ""), 1200),
            meta={"citari": w.get("is-referenced-by-count") or 0,
                  "revista": (w.get("container-title") or [""])[0]},
        ))
    return documente


def _pubmed(interogare: str, limita: int) -> list:
    """PubMed, cu abstracte reale.

    `esummary` da doar metadate — titlu, autori, revista — fara abstract. Un
    document asa ajunge la model ca titlu gol si nu produce nimic. Abstractele
    vin din `efetch`, in XML.
    """
    r = get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi", params={
        "db": "pubmed", "term": interogare, "retmode": "json", "retmax": limita,
        "sort": "relevance"})
    r.raise_for_status()
    identificatori = r.json().get("esearchresult", {}).get("idlist", [])
    if not identificatori:
        return []

    try:
        r2 = get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi", params={
            "db": "pubmed", "id": ",".join(identificatori),
            "retmode": "xml", "rettype": "abstract"})
        r2.raise_for_status()
        radacina = ET.fromstring(r2.text)
    except Exception:  # noqa: BLE001
        return []

    documente = []
    for art in radacina.findall(".//PubmedArticle"):
        pmid_el = art.find(".//PMID")
        titlu_el = art.find(".//ArticleTitle")
        if pmid_el is None or titlu_el is None:
            continue
        pmid = pmid_el.text or ""

        # Abstractul vine des impartit pe sectiuni (Background/Methods/Results).
        parti = [("".join(a.itertext()) or "").strip()
                 for a in art.findall(".//Abstract/AbstractText")]
        rezumat = " ".join(p for p in parti if p)

        autori = []
        for a in art.findall(".//Author")[:3]:
            nume = a.find("LastName")
            initiale = a.find("Initials")
            if nume is not None:
                autori.append(f"{nume.text or ''} {(initiale.text if initiale is not None else '') or ''}".strip())

        an_el = art.find(".//PubDate/Year")
        revista_el = art.find(".//Journal/Title")

        documente.append(Document(
            url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            titlu=curata("".join(titlu_el.itertext()), 300), tip_sursa="lucrare",
            autor=", ".join(autori), data=(an_el.text if an_el is not None else ""),
            rezumat=curata(rezumat, 1500),
            meta={"revista": (revista_el.text if revista_el is not None else ""),
                  "pmid": pmid},
        ))
    return documente


def _imbogateste(documente: list) -> list:
    """Completeaza rezumatul si linkul deschis pentru lucrarile care au doar titlu.

    Crossref si PubMed intorc des doar metadate: fara abstract, iar `doi.org`
    redirectioneaza la editor, care blocheaza descarcarea. Un asemenea document
    ajunge la model ca titlu gol de continut — si produce, corect, zero
    afirmatii. (Exact asa a esuat prima cercetare din .exe.)

    OpenAlex accepta pana la 50 de DOI-uri intr-o singura cerere, deci
    imbogatirea costa un apel, nu unul per lucrare.
    """
    sarace = [d for d in documente
              if len(d.rezumat) < 200 and "doi.org/" in d.url]
    if not sarace:
        return documente

    dupa_doi = {}
    for d in sarace:
        doi = d.url.split("doi.org/", 1)[1].strip().lower()
        if doi:
            dupa_doi.setdefault(doi, []).append(d)

    for i in range(0, len(dupa_doi), 40):
        lot = list(dupa_doi)[i:i + 40]
        try:
            r = get("https://api.openalex.org/works", params={
                "filter": "doi:" + "|".join(lot), "per-page": len(lot)})
            if r.status_code != 200:
                continue
            for w in r.json().get("results", []):
                doi = (w.get("doi") or "").replace("https://doi.org/", "").lower()
                for d in dupa_doi.get(doi, []):
                    rezumat = _rezumat_openalex(w.get("abstract_inverted_index"))
                    if rezumat:
                        d.rezumat = curata(rezumat, 1200)
                    oa = w.get("best_oa_location") or {}
                    if oa.get("pdf_url"):
                        d.url = oa["pdf_url"]      # link care chiar se descarca
                    d.meta["citari"] = w.get("cited_by_count") or 0
        except Exception:  # noqa: BLE001 — imbogatirea e optionala
            continue
    return documente


# Fiecare arhiva acopera alt domeniu. Interogate toate la fel, arhiva
# nepotrivita nu tace — intoarce lucrari care potrivesc cuvintele, dar din alt
# domeniu. "creatine cognitive performance" scotea din arXiv lucrari despre
# computatie cognitiva si clasificare radar. Triajul le respingea corect, dar
# ocupasera deja locurile celor bune.
_DOMENII = {
    "medical": (
        ("creatine", "supplement", "vitamin", "diet", "fasting", "nutrition",
         "metabolic", "cognitive", "brain", "sleep", "muscle", "protein",
         "disease", "patient", "clinical", "therapy", "dose", "symptom",
         "health", "cancer", "diabet", "inflamm", "hormone", "exercise"),
        {"pubmed": 3, "openalex": 2, "crossref": 1, "arxiv": 0},
    ),
    "tehnic": (
        ("algorithm", "software", "neural", "machine learning", "python",
         "database", "compiler", "quantum", "cryptograph", "network",
         "programming", "model architecture", "gpu", "latency"),
        {"arxiv": 3, "openalex": 2, "crossref": 1, "pubmed": 0},
    ),
    "financiar": (
        ("trading", "market", "portfolio", "volatility", "stock", "futures",
         "arbitrage", "momentum", "hedge", "asset", "return", "investor"),
        {"arxiv": 2, "openalex": 2, "crossref": 2, "pubmed": 0},
    ),
}
# Cand nu recunoastem domeniul, intrebam peste tot in mod egal.
_ECHILIBRAT = {"openalex": 2, "crossref": 2, "arxiv": 1, "pubmed": 1}


def _repartitie(interogare: str) -> dict:
    jos = interogare.lower()
    scoruri = {nume: sum(1 for c in cuvinte if c in jos)
               for nume, (cuvinte, _) in _DOMENII.items()}
    cel_mai_bun = max(scoruri, key=scoruri.get)
    if scoruri[cel_mai_bun] == 0:
        return _ECHILIBRAT
    return _DOMENII[cel_mai_bun][1]


def cauta(interogare: str, limita: int = 8) -> list:
    """Arhivele potrivite domeniului, unite si deduplicate dupa titlu."""
    functii = {"arxiv": _arxiv, "openalex": _openalex,
               "crossref": _crossref, "pubmed": _pubmed}
    repartitie = _repartitie(interogare)
    unitate = max(limita // 4, 2)

    gasite = []
    for nume, greutate in repartitie.items():
        if greutate <= 0:
            continue
        try:
            gasite += functii[nume](interogare, unitate * greutate)
        except Exception:  # noqa: BLE001 — o arhiva picata nu opreste restul
            continue

    # La titluri identice pastram varianta cu rezumatul mai bogat: aceeasi
    # lucrare vine din arXiv cu abstract si din Crossref fara.
    unice = {}
    for d in gasite:
        cheie = re.sub(r"[^a-z0-9]", "", d.titlu.lower())[:70]
        if not cheie:
            continue
        vechi = unice.get(cheie)
        if vechi is None or len(d.rezumat) > len(vechi.rezumat):
            unice[cheie] = d

    documente = _imbogateste(list(unice.values()))

    # Fara rezumat si fara sansa de continut, un document e doar un titlu —
    # ar consuma triaj si extragere degeaba.
    return [d for d in documente
            if len(d.rezumat) >= 80 or d.url.lower().endswith(".pdf")
            or "arxiv.org" in d.url or "pubmed" in d.url]
