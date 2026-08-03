"""GitHub: depozite, README-uri si discutii din issues.

Codul e o forma de dovada pe care celelalte surse n-o au: cineva chiar a
implementat lucrul si se vede exact cum. Un README de proiect cu 2000 de stele
valoreaza mai mult decat zece articole care descriu aceeasi idee.

Fara token: 60 cereri/ora. Cu token gratuit de GitHub: 5000/ora.
"""

from db import Document
from .baza import get, curata
import config

NUME = "coduri"


def _antete() -> dict:
    antete = {"Accept": "application/vnd.github+json"}
    if config.GITHUB_TOKEN:
        antete["Authorization"] = f"Bearer {config.GITHUB_TOKEN}"
    return antete


def _depozite(interogare: str, limita: int) -> list:
    r = get("https://api.github.com/search/repositories",
            params={"q": interogare, "sort": "stars", "per_page": limita},
            headers=_antete())
    r.raise_for_status()
    documente = []
    for x in r.json().get("items", []):
        documente.append(Document(
            url=x.get("html_url", ""), titlu=x.get("full_name", ""),
            tip_sursa="cod", autor=(x.get("owner") or {}).get("login", ""),
            data=(x.get("pushed_at") or "")[:10],
            rezumat=curata(x.get("description"), 500),
            meta={"stele": x.get("stargazers_count") or 0,
                  "limbaj": x.get("language") or "",
                  "readme": x.get("full_name", "")},
        ))
    return documente


def _discutii(interogare: str, limita: int) -> list:
    """Issues inchise sunt adesea mai utile decat documentatia: contin
    problema reala si solutia care a functionat."""
    r = get("https://api.github.com/search/issues",
            params={"q": f"{interogare} in:title,body", "sort": "reactions",
                    "per_page": limita},
            headers=_antete())
    r.raise_for_status()
    documente = []
    for x in r.json().get("items", []):
        documente.append(Document(
            url=x.get("html_url", ""), titlu=curata(x.get("title"), 250),
            tip_sursa="discutie", autor=(x.get("user") or {}).get("login", ""),
            data=(x.get("created_at") or "")[:10],
            rezumat=curata(x.get("body"), 900),
            meta={"comentarii": x.get("comments") or 0,
                  "stare": x.get("state") or ""},
        ))
    return documente


def readme(nume_complet: str) -> str:
    """Textul README-ului unui depozit — acolo sta de obicei explicatia."""
    try:
        r = get(f"https://api.github.com/repos/{nume_complet}/readme",
                headers={**_antete(), "Accept": "application/vnd.github.raw"})
        if r.status_code == 200:
            return r.text
    except Exception:  # noqa: BLE001
        pass
    return ""


def cauta(interogare: str, limita: int = 8) -> list:
    gasite = []
    for functie in (_depozite, _discutii):
        try:
            gasite += functie(interogare, max(limita // 2, 3))
        except Exception:  # noqa: BLE001
            continue

    # README-ul, nu descrierea. Un depozit se prezinta cu o linie ("Trading bot
    # for crypto"), dar rezultatele backtestului, parametrii si perioada de
    # test sunt in README. Fara el, filtrul de rigoare respinge exact
    # depozitele bune — n-are unde vedea cifrele.
    for d in gasite:
        depozit = d.meta.get("readme")
        if not depozit or d.rezumat and len(d.rezumat) > 1500:
            continue
        text = readme(depozit)
        if text:
            d.continut = text[:40000]
            d.rezumat = curata(f"{d.rezumat} {text}", 1500)
    return gasite
