"""Discutii: Stack Exchange, Hacker News, Reddit.

Aici sta cunoasterea practica pe care lucrarile n-o au — ce s-a incercat si n-a
mers, detalii de implementare, esecuri raportate de oameni care chiar au facut
lucrul. Voturile sunt un semnal de calitate deja filtrat de comunitate.

Reddit si-a inchis JSON-ul public in 2023: are nevoie de o aplicatie gratuita
(reddit.com/prefs/apps). Fara chei, sursa se sare, restul merge.
"""

import time

from db import Document
from .baza import get, curata
import config

NUME = "forumuri"

_token_reddit = {"valoare": "", "expira": 0.0}

# Retelele astea cauta cu SI intre termeni, in titluri. O intrebare de 6
# cuvinte nu se potriveste cu nimic. Pastram cei mai distinctivi 3 termeni.
_STOP = {
    "the", "and", "for", "with", "how", "what", "why", "does", "are", "is",
    "of", "in", "on", "to", "a", "an", "best", "good", "using", "based",
    "effects", "effect", "impact", "study", "research", "analysis", "review",
    # Cuvinte procedurale: lungi, deci par importante, dar nu ingusteaza
    # nimic. "sourdough starter troubleshooting" nu potrivea nicio intrebare
    # de pe cooking, desi "sourdough starter" potriveste zeci.
    "troubleshooting", "troubleshoot", "guide", "tips", "tricks", "problem",
    "problems", "issue", "issues", "help", "advice", "tutorial", "beginner",
    "explained", "understanding", "introduction", "overview", "comparison",
    "difference", "between", "improve", "improving", "optimize", "optimizing",
    "recommendations", "recommended", "common", "typical", "practical",
    "approach", "approaches", "working", "properly", "correctly",
}


def _termeni_cheie(interogare: str, cati: int = 3) -> str:
    """Cele mai distinctive cuvinte, in ordinea din interogare.

    Nu sortam dupa lungime: asa se pierd exact cuvintele care dau domeniul
    ("rust", "keto", "ORB" sunt scurte, dar sunt subiectul). Pastram ordinea
    din intrebare — primele cuvinte sunt de obicei cele importante — si taiem
    doar cuvintele de umplutura.
    """
    import re as _re
    cuvinte = [c for c in _re.findall(r"[a-zA-Z0-9]+", interogare.lower())
               if len(c) > 2 and c not in _STOP]
    return " ".join(cuvinte[:cati]) or interogare


# Stack Exchange are 184 de site-uri. Nu le putem interoga pe toate (o cerere
# fiecare, si o limita zilnica), deci alegem 3-4 dupa subiect. Cheia nu e sa
# intrebi in mai multe locuri, ci in locurile potrivite: o intrebare de
# nutritie pusa pe stackoverflow intoarce zero.
#
# Identificatorii sunt cei reali din /2.3/sites — verificati. Atentie:
# `health` NU exista (site inchis), corect e `medicalsciences`.
_SITE_DUPA_DOMENIU = {
    ("nutrition", "diet", "fasting", "calorie", "protein", "supplement",
     "vitamin", "creatine", "carb", "keto"): ["fitness", "medicalsciences", "skeptics", "biology"],
    ("exercise", "workout", "muscle", "training", "strength", "cardio",
     "running", "weight"): ["fitness", "medicalsciences", "sports", "skeptics"],
    ("medic", "disease", "symptom", "drug", "dose", "therapy", "clinical",
     "patient", "cancer", "diabet", "hormone", "sleep"): ["medicalsciences", "biology", "skeptics", "chemistry"],
    # "memory" singur ar prinde si "memory limits" din kubernetes — cuvintele
    # ambigue trebuie legate de context, nu lasate sa potriveasca orice.
    ("brain", "cognitive", "cognition", "psycholog", "anxiety", "depress",
     "behaviour", "behavioral", "working memory", "memory recall",
     "attention span", "mental health"): ["psychology", "medicalsciences", "skeptics", "biology"],
    ("trading", "stock", "option", "portfolio", "invest", "market",
     "volatility", "hedge", "arbitrage"): ["quant", "money", "economics"],
    ("tax", "salary", "mortgage", "loan", "budget", "insurance",
     "retirement", "saving"): ["money", "economics", "law"],
    ("bitcoin", "ethereum", "blockchain", "defi", "wallet", "token"): ["bitcoin", "ethereum", "crypto", "money"],
    ("python", "javascript", "java", "rust", "golang", "code", "bug",
     "programming", "compiler", "api", "framework"): ["stackoverflow", "softwareengineering", "codereview"],
    ("docker", "kubernetes", "container", "server", "deploy", "linux",
     "nginx", "devops", "ci/cd", "cloud", "pod ", "cluster",
     "memory limit"): ["devops", "serverfault", "unix", "superuser"],
    ("database", "sql", "postgres", "mysql", "query", "index"): ["dba", "stackoverflow", "softwareengineering"],
    ("security", "encryption", "vulnerab", "auth", "password", "attack"): ["security", "crypto", "networkengineering"],
    ("neural", "machine learning", "model", "training data", "llm",
     "transformer", "embedding"): ["ai", "datascience", "stats"],
    ("statistic", "regression", "probability", "bayesian", "sample",
     "significance", "correlation"): ["stats", "datascience", "math"],
    ("physics", "quantum", "relativity", "particle", "thermodynam"): ["physics", "astronomy", "engineering"],
    ("chemistry", "molecule", "reaction", "compound", "acid"): ["chemistry", "biology", "engineering"],
    ("math", "equation", "theorem", "algebra", "calculus", "geometry"): ["math", "stats", "cstheory"],
    ("gene", "protein", "cell", "dna", "evolution", "bacteria", "species"): ["biology", "bioinformatics", "chemistry"],
    ("law", "legal", "contract", "copyright", "liability", "court"): ["law", "politics", "workplace"],
    ("cook", "recipe", "bake", "baking", "bread", "dough", "sourdough",
     "ferment", "yeast", "kitchen", "flavor", "roast", "sauce",
     "coffee", "brew"): ["cooking", "coffee", "vegetarianism"],
    ("garden", "plant", "soil", "seed", "compost", "prune", "tomato",
     "blight", "fertiliz", "pest", "harvest", "weed"): ["gardening", "biology", "outdoors"],
    ("car", "engine", "vehicle", "brake", "tire"): ["mechanics", "engineering", "electronics"],
    ("house", "repair", "plumb", "electrical wiring", "renovation",
     "insulation"): ["diy", "engineering", "mechanics"],
    ("travel", "visa", "flight", "passport", "border"): ["travel", "outdoors", "law"],
    ("child", "parent", "baby", "toddler", "school"): ["parenting", "medicalsciences", "psychology"],
    ("job", "career", "manager", "interview", "colleague", "workplace"): ["workplace", "academia", "pm"],
    ("research paper", "phd", "thesis", "peer review", "citation",
     "academic"): ["academia", "skeptics", "stats"],
    ("language", "grammar", "word", "etymolog", "translat"): ["english", "linguistics", "literature"],
    ("history", "ancient", "war", "century", "empire"): ["history", "politics", "literature"],
    ("arduino", "raspberry", "circuit", "sensor", "microcontroller",
     "soldering"): ["arduino", "raspberrypi", "electronics", "engineering"],
    ("climate", "weather", "earthquake", "geolog", "ocean"): ["earthscience", "space", "physics"],
    ("music", "guitar", "chord", "audio", "recording", "mixing"): ["music", "sound", "video"],
    ("game", "unity", "godot", "shader", "level design"): ["gamedev", "gaming", "stackoverflow"],
}

# Cand nu recunoastem domeniul: skeptics verifica afirmatii de orice fel,
# stackoverflow si stats acopera cele mai multe intrebari tehnice.
_SITE_GENERALE = ["skeptics", "stackoverflow", "stats"]


def _site_potrivite(interogare: str, maxim: int = 4) -> list:
    """Site-urile cele mai probabile pentru subiect.

    Domeniile se pot suprapune (o intrebare despre creatina atinge si
    nutritie, si medicina), deci numaram cate cuvinte cheie potriveste fiecare
    domeniu si luam site-urile in ordinea aia.
    """
    jos = interogare.lower()
    scor = {}
    for cuvinte, site_uri in _SITE_DUPA_DOMENIU.items():
        potriviri = sum(1 for c in cuvinte if c in jos)
        if not potriviri:
            continue
        for pozitie, site in enumerate(site_uri):
            # Primul site din grup e cel mai relevant pentru acel domeniu.
            scor[site] = scor.get(site, 0) + potriviri * (len(site_uri) - pozitie)

    if not scor:
        return _SITE_GENERALE[:maxim]
    return sorted(scor, key=scor.get, reverse=True)[:maxim]


def _stackexchange(interogare: str, limita: int) -> list:
    """Site-urile se aleg dupa subiect: o intrebare de nutritie n-are ce cauta
    pe stackoverflow, si invers."""
    interogare = _termeni_cheie(interogare)
    documente = []
    for site in _site_potrivite(interogare):
        try:
            r = get("https://api.stackexchange.com/2.3/search/advanced", params={
                "q": interogare, "site": site, "pagesize": max(limita // 2, 3),
                "sort": "votes", "order": "desc", "filter": "withbody",
            })
            if r.status_code != 200:
                continue
            for x in r.json().get("items", []):
                documente.append(Document(
                    url=x.get("link", ""), titlu=curata(x.get("title"), 250),
                    tip_sursa="discutie", data=time.strftime(
                        "%Y-%m-%d", time.gmtime(x.get("creation_date", 0))),
                    rezumat=curata(x.get("body"), 900),
                    meta={"voturi": x.get("score") or 0, "site": site,
                          "raspuns_acceptat": bool(x.get("accepted_answer_id"))},
                ))
        except Exception:  # noqa: BLE001
            continue
    return documente


def _hackernews(interogare: str, limita: int) -> list:
    """Algolia indexeaza tot HN, gratuit si fara cheie. 15+ ani de discutii.

    Cauta cu SI intre termeni, deci o intrebare lunga nu potriveste nimic:
    scurtam la cuvintele cheie. Daca tot nu iese nimic, largim si la comentarii
    (fara `tags=story`) — multe raspunsuri bune sunt in comentarii, nu in titluri.
    """
    scurt = _termeni_cheie(interogare)
    r = get("https://hn.algolia.com/api/v1/search", params={
        "query": scurt, "tags": "story", "hitsPerPage": limita})
    r.raise_for_status()
    rezultate = r.json().get("hits", [])

    if not rezultate:
        r = get("https://hn.algolia.com/api/v1/search", params={
            "query": _termeni_cheie(interogare, 2), "hitsPerPage": limita})
        if r.status_code == 200:
            rezultate = r.json().get("hits", [])

    documente = []
    for x in rezultate:
        url = x.get("url") or f"https://news.ycombinator.com/item?id={x.get('objectID')}"
        documente.append(Document(
            url=url, titlu=curata(x.get("title"), 250), tip_sursa="discutie",
            autor=x.get("author", ""), data=(x.get("created_at") or "")[:10],
            rezumat=curata(x.get("story_text"), 700),
            meta={"puncte": x.get("points") or 0,
                  "comentarii": x.get("num_comments") or 0,
                  "discutie": f"https://news.ycombinator.com/item?id={x.get('objectID')}"},
        ))
    return documente


def _autentificare_reddit() -> str:
    if not (config.REDDIT_ID and config.REDDIT_SECRET):
        return ""
    if _token_reddit["valoare"] and time.time() < _token_reddit["expira"]:
        return _token_reddit["valoare"]
    try:
        import requests
        r = requests.post(
            "https://www.reddit.com/api/v1/access_token",
            auth=(config.REDDIT_ID, config.REDDIT_SECRET),
            data={"grant_type": "client_credentials"},
            headers={"User-Agent": config.USER_AGENT}, timeout=config.TIMEOUT)
        if r.status_code != 200:
            return ""
        date = r.json()
        _token_reddit["valoare"] = date.get("access_token", "")
        _token_reddit["expira"] = time.time() + date.get("expires_in", 3600) - 60
        return _token_reddit["valoare"]
    except Exception:  # noqa: BLE001
        return ""


def _reddit(interogare: str, limita: int) -> list:
    token = _autentificare_reddit()
    if not token:
        return []
    r = get("https://oauth.reddit.com/search", params={
        "q": interogare, "limit": limita, "sort": "top", "t": "all"},
        headers={"Authorization": f"Bearer {token}"})
    if r.status_code != 200:
        return []
    documente = []
    for copil in r.json().get("data", {}).get("children", []):
        x = copil.get("data", {})
        documente.append(Document(
            url="https://www.reddit.com" + x.get("permalink", ""),
            titlu=curata(x.get("title"), 250), tip_sursa="discutie",
            autor=x.get("author", ""),
            data=time.strftime("%Y-%m-%d", time.gmtime(x.get("created_utc", 0))),
            rezumat=curata(x.get("selftext"), 900),
            meta={"voturi": x.get("score") or 0,
                  "comentarii": x.get("num_comments") or 0,
                  "sub": x.get("subreddit") or ""},
        ))
    return documente


def cauta(interogare: str, limita: int = 8) -> list:
    gasite = []
    for functie in (_stackexchange, _hackernews, _reddit):
        try:
            gasite += functie(interogare, max(limita // 2, 3))
        except Exception:  # noqa: BLE001
            continue
    return gasite
