"""Trimite strategiile gasite in Google Sheets, langa regulile din research_bot.

De ce separat de restul: `deep_research` e general si nu trebuie sa depinda de
Google Sheets ca sa functioneze — un prieten care il ia de pe GitHub nu are
service account. Puntea e optionala si ruleaza doar cand o ceri.

    python in_sheets.py                    # arata ce ar trimite
    python in_sheets.py --aplica           # scrie in Sheet
    python in_sheets.py --cercetare 3 --strategie "Funding Arbitrage" --aplica

Trimite implicit doar afirmatiile "confirmata" si "probabila". O regula
"nesigura" (fara test raportat) n-are ce cauta intr-o baza de reguli pe care
o vei folosi ca sa scrii un bot.
"""

import os
import re
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402
import db  # noqa: E402

_RESEARCH_BOT = os.path.join(os.path.dirname(config.AICI), "research_bot")

# Nivelurile de incredere difera intre proiecte: aici e cat de testata e
# afirmatia, acolo cat de oficiala e sursa. Le potrivim pe cel mai apropiat sens.
_INCREDERE = {
    "confirmata": "confirmata",   # testat out-of-sample sau cu costuri
    "probabila": "observata",     # backtest raportat, dar in-sample
    "nesigura": "comunitate",     # descris, netestat
}

# Categoria din schema research_bot, dedusa din textul regulii. Nu cerem inca
# un apel de model pentru asta — tiparele acopera majoritatea cazurilor.
_CATEGORII = [
    ("entry", r"\bintra\b|\bintrare\b|\bcumpara\b|\blong\b|\bdeschide\b|\bopen[_ ]?(?:long|short)\b"),
    ("exit", r"\biesi\b|\biesire\b|\binchide\b|\bvinde\b|\bexit\b|\btake[- ]?profit\b|\bclose\b"),
    ("risk", r"\bstop[- ]?loss\b|\brisc\b|\bmarime(?:a)? pozitiei\b|\bposition siz|\blevier\b|\bdrawdown\b"),
    ("filter", r"\bfiltr|\bdoar cand\b|\bnumai cand\b|\bevita\b|\bregim\b"),
    ("indicator", r"\bRSI\b|\bMACD\b|\bEMA\b|\bSMA\b|\bATR\b|\bVWAP\b|\bbollinger\b|\bfunding rate\b"),
    ("timeframe", r"\btimeframe\b|\binterval\b|\bminute\b|\borar\b|\bzilnic\b|\b\d+[mhd]\b"),
    ("setup", r"\bsetup\b|\bconfigur|\bparametri\b|\bcalibr"),
]


def _categorie(text: str) -> str:
    jos = text.lower()
    for nume, tipar in _CATEGORII:
        if re.search(tipar, jos, re.IGNORECASE):
            return nume
    return "setup"


def _tip_sursa(url: str, tip: str) -> str:
    """Tipul din schema research_bot: carte|pdf|video|articol|forum|documentatie."""
    jos = (url or "").lower()
    if "github.com" in jos:
        return "documentatie"
    if jos.endswith(".pdf") or "arxiv.org/pdf" in jos:
        return "pdf"
    if tip == "discutie" or "reddit" in jos or "stackexchange" in jos:
        return "forum"
    return "articol"


def _argumente(argv: list) -> dict:
    o = {"cercetare": None, "strategie": "", "aplica": False, "tot": False}
    i = 0
    while i < len(argv):
        if argv[i] == "--cercetare" and i + 1 < len(argv):
            o["cercetare"] = int(argv[i + 1]); i += 2
        elif argv[i] == "--strategie" and i + 1 < len(argv):
            o["strategie"] = argv[i + 1]; i += 2
        elif argv[i] == "--aplica":
            o["aplica"] = True; i += 1
        elif argv[i] == "--tot":
            o["tot"] = True; i += 1
        else:
            i += 1
    return o


def main() -> int:
    o = _argumente(sys.argv[1:])
    con = db.conectare()

    toate = db.cercetari(con)
    if not toate:
        print("Nicio cercetare in baza de date.")
        return 1

    cercetare_id = o["cercetare"] or toate[0]["id"]
    info = next((c for c in toate if c["id"] == cercetare_id), None)
    if info is None:
        print(f"Nu exista cercetarea #{cercetare_id}.")
        return 1

    strategie = o["strategie"] or info["subiect"][:60]
    rezultate = db.rezultate(con, cercetare_id)

    # Fara test raportat, o regula n-are ce cauta intr-o baza pe care o
    # folosesti ca sa scrii un bot. `--tot` trece peste asta constient.
    if not o["tot"]:
        rezultate = [r for r in rezultate if r["incredere"] in ("confirmata", "probabila")]

    if not rezultate:
        print(f"Cercetarea #{cercetare_id} n-are afirmatii testate.")
        print("Foloseste --tot ca sa trimiti si pe cele nesigure.")
        return 0

    print(f"Cercetarea #{cercetare_id}: {info['subiect'][:60]}")
    print(f"Strategie in Sheet:  {strategie}")
    print(f"Reguli de trimis:    {len(rezultate)}\n")

    sys.path.insert(0, _RESEARCH_BOT)
    try:
        from schema import ExtractedRule, Source
    except ImportError:
        print(f"Nu gasesc research_bot in {_RESEARCH_BOT}")
        return 1

    reguli = []
    for r in rezultate:
        reguli.append(ExtractedRule(
            strategy_name=strategie,
            category=_categorie(r["afirmatie"]),
            rule_text=r["afirmatie"],
            rule_logic="",
            confidence=_INCREDERE.get(r["incredere"], "comunitate"),
            source=Source(
                type=_tip_sursa(r["url"], r["tip_sursa"]),
                title=(r["titlu_sursa"] or "")[:200],
                url=r["url"],
                quote_ref=r["dovada"] or "",
            ),
        ))

    for x in reguli[:10]:
        print(f"  [{x.category}/{x.confidence}] {x.rule_text[:80]}")
        if x.source.quote_ref:
            print(f"      dovada: {x.source.quote_ref[:74]}")
    if len(reguli) > 10:
        print(f"  ... si inca {len(reguli) - 10}")

    if not o["aplica"]:
        print("\nRulare de proba. Adauga --aplica ca sa scrie in Sheet.")
        return 0

    # Importat abia acum: research_bot cere chei si retea la import.
    import extrage_raport  # noqa: F401 — seteaza cheile si ID-ul de Sheet
    import pipeline

    raport = pipeline.proceseaza_reguli(strategie, reguli)
    print(f"\nExtrase:   {raport['extracted']}")
    print(f"Respinse:  {raport['rejected']}")
    print(f"Duplicate: {raport['duplicates']}  (existau deja)")
    print(f"ADAUGATE:  {raport['added']}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 — mesaj lizibil, nu traceback
        print(f"\nEROARE: {exc}")
        sys.exit(1)
