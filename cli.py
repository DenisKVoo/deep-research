"""Linia de comanda.

    python cli.py "subiectul tau"
    python cli.py "subiect" --runde 2 --surse lucrari,forumuri
    python cli.py --lista                  # cercetarile facute
    python cli.py --arata 3                # rezultatele cercetarii 3
"""

import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

import cercetare  # noqa: E402
import db  # noqa: E402


def _lista():
    con = db.conectare()
    for c in db.cercetari(con):
        n = len(db.rezultate(con, c["id"]))
        print(f"  #{c['id']:3d}  {n:3d} afirmatii  {c['subiect'][:60]}")
    con.close()


def _arata(cercetare_id: int):
    con = db.conectare()
    for r in db.rezultate(con, cercetare_id):
        print(f"\n[{r['incredere']}, {r['coroborari']} surse] {r['afirmatie']}")
        if r["dovada"]:
            print(f"   dovada: {r['dovada']}")
        print(f"   sursa:  {r['url']}")
    con.close()


def main() -> int:
    argv = sys.argv[1:]
    if not argv:
        print(__doc__)
        return 1

    if argv[0] == "--lista":
        _lista()
        return 0
    if argv[0] == "--arata" and len(argv) > 1:
        _arata(int(argv[1]))
        return 0

    subiect, runde, surse_alese = [], None, None
    i = 0
    while i < len(argv):
        if argv[i] == "--runde" and i + 1 < len(argv):
            runde = int(argv[i + 1]); i += 2
        elif argv[i] == "--surse" and i + 1 < len(argv):
            surse_alese = [s.strip() for s in argv[i + 1].split(",") if s.strip()]
            i += 2
        else:
            subiect.append(argv[i]); i += 1

    cercetare.ruleaza(" ".join(subiect), surse_alese=surse_alese, runde=runde)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nOprit.")
        sys.exit(1)
    except Exception as exc:  # noqa: BLE001 — mesaj lizibil, nu traceback
        print(f"\nEROARE: {exc}")
        sys.exit(1)
