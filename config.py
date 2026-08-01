"""Configurare centrala. Totul se poate suprascrie din mediu sau din chei.txt.

Principiu: proiectul trebuie sa porneasca la un prieten care are doar Python si
o cheie Groq gratuita. Orice altceva e optional si adauga surse sau cote in plus.
"""

import os
import sys

# Impachetat ca .exe, `__file__` arata spre un dosar temporar care se sterge la
# iesire. Cheile si baza de date trebuie sa stea LANGA executabil, ca sa nu se
# piarda intre rulari; codul, in schimb, se citeste din pachet.
IMPACHETAT = getattr(sys, "frozen", False)
AICI = (os.path.dirname(sys.executable) if IMPACHETAT
        else os.path.dirname(os.path.abspath(__file__)))


def _din_fisier(nume: str) -> str:
    """Citeste o cheie din `chei/<nume>.txt`, daca exista.

    Doua locuri: `chei/` langa program (portabil, merge oriunde) si `../chei/`,
    pentru cazul in care tii cheile intr-un folder comun mai multor proiecte.
    """
    for dosar in (os.path.join(AICI, "chei"),
                  os.path.join(os.path.dirname(AICI), "chei")):
        cale = os.path.join(dosar, f"{nume}.txt")
        if os.path.isfile(cale):
            try:
                with open(cale, encoding="utf-8") as f:
                    return f.read().strip()
            except OSError:
                pass
    return ""


def cheie(nume_mediu: str, nume_fisier: str = None) -> str:
    """Cheia din mediu, altfel din fisier. Gol daca lipseste — nu crapa."""
    return (os.environ.get(nume_mediu) or _din_fisier(nume_fisier or nume_mediu.lower())).strip()


# ----------------------------------------------------------------- modele

# Cascada: modelul mic tria za (decide ce merita citit), cel mare extrage.
# Triajul costa ~200 tokeni pe sursa in loc de ~5000, deci inmulteste cota
# efectiva de cateva ori fara sa scada calitatea rezultatului final.
MODEL_TRIAJ = os.environ.get("DR_MODEL_TRIAJ", "llama-3.1-8b-instant")
MODEL_EXTRAGERE = os.environ.get("DR_MODEL_EXTRAGERE", "llama-3.3-70b-versatile")

# Rezerve, in ordine, cand un model isi termina cota zilnica. Fiecare model are
# buget separat la Groq, deci comutarea prelungeste ziua de lucru considerabil.
MODELE_REZERVA = [
    m.strip() for m in os.environ.get(
        "DR_MODELE_REZERVA",
        "openai/gpt-oss-120b,qwen/qwen3.6-27b,openai/gpt-oss-20b,llama-3.1-8b-instant",
    ).split(",") if m.strip()
]

GROQ_API_KEY = cheie("GROQ_API_KEY", "groq")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

# Optionale — adauga cote, nu sunt necesare pentru a porni.
GITHUB_TOKEN = cheie("GITHUB_TOKEN", "github_token")   # 60/ora -> 5000/ora
REDDIT_ID = cheie("REDDIT_CLIENT_ID", "reddit_id")
REDDIT_SECRET = cheie("REDDIT_CLIENT_SECRET", "reddit_secret")

# Limite pe minut per model (Groq). Ce nu e aici primeste valoarea prudenta.
TPM = {
    "llama-3.3-70b-versatile": 12000,
    "llama-3.1-8b-instant": 6000,
    "openai/gpt-oss-120b": 8000,
    "openai/gpt-oss-20b": 8000,
    "qwen/qwen3.6-27b": 8000,
}
TPM_IMPLICIT = 6000

# Modele care "gandesc" pe bugetul de iesire inainte sa scrie raspunsul.
MODELE_RATIONAMENT = {"openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.6-27b"}

# ------------------------------------------------------------- cercetare

SUBINTREBARI = int(os.environ.get("DR_SUBINTREBARI", "6"))
SURSE_PE_INTREBARE = int(os.environ.get("DR_SURSE_PE_INTREBARE", "8"))
DOCUMENTE_DE_CITIT = int(os.environ.get("DR_DOCUMENTE", "12"))
RUNDE = int(os.environ.get("DR_RUNDE", "2"))

BAZA_DATE = os.environ.get("DR_BAZA_DATE", os.path.join(AICI, "cercetari.db"))
USER_AGENT = "deep-research/0.1 (unealta personala de cercetare)"
TIMEOUT = 30
