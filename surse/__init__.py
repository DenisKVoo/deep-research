"""Registrul surselor. O sursa noua = un fisier + o linie aici.

Fiecare modul expune `cauta(interogare, limita) -> [Document]` si `NUME`.
Esecul unei surse nu opreste cercetarea — se pierde acea sursa, atat.
"""

from . import arhiva, coduri, forumuri, lucrari

MODULE = [lucrari, coduri, forumuri, arhiva]

# Ce ruleaza implicit. `arhiva` (Wayback) e mai lenta si utila mai ales la
# subiecte vechi, deci se cere explicit.
IMPLICITE = ["lucrari", "coduri", "forumuri"]


def disponibile() -> dict:
    return {m.NUME: m for m in MODULE}


def cauta(interogare: str, surse: list = None, limita: int = 8,
          jurnal=None) -> list:
    """Cauta in toate sursele cerute si intoarce documentele unite.

    `jurnal` e o functie de afisare (print sau echivalent), ca sa se vada
    progresul fara ca modulul sa depinda de interfata.
    """
    spune = jurnal or (lambda *_: None)
    alese = surse or IMPLICITE
    registru = disponibile()

    gasite = []
    for nume in alese:
        modul = registru.get(nume)
        if modul is None:
            continue
        try:
            rezultate = modul.cauta(interogare, limita)
            spune(f"      {nume}: {len(rezultate)}")
            gasite += rezultate
        except Exception as exc:  # noqa: BLE001 — o sursa picata nu opreste restul
            spune(f"      {nume}: indisponibil ({type(exc).__name__})")
    return gasite
