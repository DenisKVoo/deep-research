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


# Site-urile Stack Exchange, grupate pe domeniu. Nu le putem interoga pe toate
# (o cerere fiecare), deci alegem dupa cuvintele din intrebare si cadem pe cele
# generale cand nu se potriveste nimic.
_SITE_DUPA_DOMENIU = {
    ("health", "medic", "diet", "fasting", "nutrition", "food", "sleep",
     "exercise", "fitness", "muscle", "weight"): ["fitness", "health", "biology", "skeptics"],
    ("trading", "stock", "option", "portfolio", "finance", "invest",
     "market", "risk"): ["quant", "money", "economics"],
    ("code", "python", "javascript", "api", "bug", "programming", "software",
     "docker", "database", "server"): ["stackoverflow", "superuser", "serverfault"],
    ("data", "model", "statistic", "regression", "neural", "learning",
     "probability"): ["stats", "datascience", "ai"],
    ("physics", "quantum", "chemistry", "math", "equation"): ["physics", "chemistry", "math"],
}
_SITE_GENERALE = ["skeptics", "stackoverflow", "stats"]


def _site_potrivite(interogare: str) -> list:
    jos = interogare.lower()
    alese = []
    for cuvinte, site in _SITE_DUPA_DOMENIU.items():
        if any(c in jos for c in cuvinte):
            alese += site
    return (alese or _SITE_GENERALE)[:4]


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
