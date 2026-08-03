"""Filtrul "chiar a fost testat?" — pentru cand cauti ceva de implementat.

Motivul existentei: la o cautare despre strategii de trading, internetul e plin
de afirmatii care suna bine si n-au fost verificate niciodata. "Cumpara cand
RSI e sub 30" nu e o strategie, e o parere. O strategie e "RSI(2) sub 10 pe
inchidere, iesire peste MA(5), testat 1993-2018 pe S&P 500, Sharpe 0.82 net de
costuri".

Diferenta dintre cele doua e ce masoara modulul asta.

Nu se aplica la orice subiect. La "cum invat spaniola" nu ai nevoie de Sharpe
ratio. Se activeaza doar pe domeniile unde exista un adevar masurabil si unde
o afirmatie netestata te costa bani — adica trading, in primul rand.
"""

import re

# Semne ca cineva chiar a masurat, nu doar a afirmat. Greutatea reflecta cat
# de greu e sa falsifici semnul: un Sharpe raportat e mai usor de inventat
# decat un test out-of-sample descris cu perioade concrete.
_DOVEZI = [
    (3.0, "testare pe date nevazute", [
        r"out[- ]of[- ]sample", r"walk[- ]forward", r"hold[- ]?out",
        r"cross[- ]validat", r"paper trad", r"forward test", r"live track",
    ]),
    (3.0, "costuri incluse", [
        r"transaction cost", r"after cost", r"net of fee", r"slippage",
        r"bid[- ]ask", r"market impact", r"trading fee", r"funding rate",
        r"commission",
    ]),
    (2.0, "statistici raportate", [
        r"sharpe", r"sortino", r"calmar", r"information ratio",
        r"max(?:imum)?\.? drawdown", r"win rate", r"profit factor",
        r"annuali[sz]ed return", r"t[- ]statistic", r"p[- ]value",
        r"cagr", r"expectancy",
    ]),
    (2.0, "parametri numerici", [
        r"\b\d+[- ](?:day|period|minute|hour|bar|week|month)s?\b",
        r"\b(?:period|window|lookback|threshold|multiple) (?:of )?\d+",
        r"\b\d+(?:\.\d+)?\s?%", r"\b\d+(?:\.\d+)?x\b", r"atr\s*\(?\d",
    ]),
    (2.0, "perioada de test", [
        r"\b(?:19|20)\d{2}\s*[-–to]+\s*(?:19|20)\d{2}",
        r"backtest(?:ed)? (?:from|over|on)", r"sample period",
        r"\b\d+ years? of data",
    ]),
    (1.5, "regula operationala", [
        r"\bif\b[^.]{0,80}\bthen\b", r"entry (?:rule|signal|condition)",
        r"exit (?:rule|signal|condition)", r"stop[- ]?loss", r"take[- ]?profit",
        r"position siz", r"rebalanc",
    ]),
]

# Semne ca NU e verificat. Scad scorul, nu doar lipsesc din el.
_STEAGURI_ROSII = [
    (r"\bguarantee(?:d)?\b|\brisk[- ]free\b|\bnever los", "promisiune imposibila"),
    (r"\b\d{3,}%\s*(?:per|a|/)\s*(?:month|week|day)", "randament nerealist"),
    (r"\bsignal group\b|\bvip\b|\btelegram channel\b|\bdm me\b", "vanzare de semnale"),
    (r"\bsecret\b.{0,30}\b(?:strategy|method|formula)", "strategie 'secreta'"),
    (r"\bno backtest\b|\buntested\b", "declarat netestat"),
]

# Subiecte unde filtrul are sens. In alte domenii, cerinta de Sharpe ratio
# ar arunca surse perfect bune.
_DOMENII_RIGUROASE = (
    "trading", "strategy", "backtest", "crypto", "bitcoin", "futures",
    "portfolio", "arbitrage", "momentum", "market", "stock", "forex",
    "indicator", "signal", "hedge", "volatility", "profit", "invest",
    "bot", "algorithmic", "quant",
)


def se_aplica(subiect: str) -> bool:
    jos = subiect.lower()
    return sum(1 for c in _DOMENII_RIGUROASE if c in jos) >= 1


def scor(text: str) -> tuple:
    """(scor, motive) — cat de sustinut e textul de dovezi masurabile.

    Peste ~6 inseamna ca sursa chiar raporteaza teste. Sub 2, e o afirmatie
    fara acoperire, oricat de convingator ar suna.
    """
    jos = (text or "").lower()
    total, motive = 0.0, []

    for greutate, eticheta, tipare in _DOVEZI:
        loviri = sum(1 for t in tipare if re.search(t, jos))
        if loviri:
            total += greutate * min(loviri, 3) / 3.0 + greutate * 0.5
            motive.append(eticheta)

    for tipar, eticheta in _STEAGURI_ROSII:
        if re.search(tipar, jos):
            total -= 4.0
            motive.append(f"!{eticheta}")

    return round(total, 2), motive


def scor_depozit(meta: dict, text: str) -> tuple:
    """Ca `scor`, dar tine cont si de validarea comunitatii pe GitHub.

    Un repo cu mii de stele a fost citit si rulat de multi oameni; unul cu zero
    n-a fost verificat de nimeni. Nu e dovada de profitabilitate — dar e dovada
    ca nu e abandonat sau fictiv.
    """
    total, motive = scor(text)
    stele = int(meta.get("stele") or 0)
    if stele >= 500:
        total += 3.0
        motive.append(f"{stele} stele")
    elif stele >= 50:
        total += 1.5
        motive.append(f"{stele} stele")
    elif stele >= 5:
        total += 0.5
    elif not motive:
        # Zero stele SI nicio dovada in text — nimeni nu l-a verificat si nici
        # autorul nu arata ca ar fi testat ceva.
        total -= 1.0
        motive.append("neverificat de nimeni")
    # Zero stele DAR cu dovezi in README: nu penalizam. Stelele masoara
    # popularitatea, nu corectitudinea. Un depozit nou cu backtest documentat
    # e mai util decat unul vechi si popular fara niciun numar — si exact
    # depozitele proaspete contin strategiile care nu s-au tocit inca.
    return round(total, 2), motive


# Sub atat, sursa nu merita citita cand cauti ceva testabil.
# Calibrat pe rulari reale: la 3.0 filtrul arunca 50-60% si raman prea putine
# strategii pe rulare. La 2.0 trec si sursele cu un singur semn de rigoare
# (doar parametri, sau doar o perioada de test) — mai mult volum, iar
# `incredere` ramane sa spuna cat de testata e fiecare. Steagurile rosii scad
# 4.0 fiecare, deci reclamele la semnale raman departe de prag oricum.
PRAG = 2.0


PROMPT_TRADING = """Esti un cercetator de strategii de trading, extrem de riguros.
Cauti strategii care pot fi IMPLEMENTATE intr-un bot si care au fost TESTATE.

Ti se da o sursa si o intrebare. Extrage doar reguli operationale cu parametri.

REGULI ABSOLUTE:
1. Nu inventa nimic. Doar ce scrie in sursa.
2. RESPINGE afirmatiile vagi. "Cumpara cand trendul e favorabil" NU se extrage.
   "Intra long cand RSI(2) < 10 la inchidere" se extrage.
   Daca sursa nu da NUMERE, nu extrage nimic din ea.
3. `afirmatie` = regula in cuvinte proprii, cu parametrii inclusi.
4. `dovada` = perioada testului, piata, si cifra raportata. Exemplu:
   "2015-2023, BTC/USDT Binance, Sharpe 1.4, max drawdown 18%, net de comisioane".
   Daca sursa nu spune pe ce date a fost testat, `dovada` ramane GOL — si
   `incredere` devine "nesigura".
5. `incredere`:
   - "confirmata" = testat out-of-sample SAU cu costuri de tranzactionare incluse
   - "probabila"  = backtest raportat, dar in-sample sau fara costuri
   - "nesigura"   = regula descrisa, dar fara niciun test raportat
6. Ignora complet: promisiuni de castig garantat, randamente de sute de
   procente pe luna, reclame la grupuri de semnale, strategii "secrete".
   Astea nu se extrag nici macar ca "nesigura".
7. Scrie in ROMANA, dar pastreaza in original termenii tehnici si numele
   indicatorilor (RSI, ATR, Sharpe, EMA, funding rate).
8. O regula, o singura data. Nu o reformula in mai multe variante — daca
   sursa spune "intra long sub -2SD, iesi peste +2SD", asta e UNA sau DOUA
   afirmatii (intrare si iesire), nu cinci variatii ale aceleiasi conditii.
9. Maxim {max_afirmatii} afirmatii. Daca sursa nu contine nicio regula
   cuantificata, raspunde cu lista goala [].

Raspunde EXCLUSIV cu JSON, fara alt text:
[{"afirmatie": "...", "dovada": "...", "incredere": "confirmata|probabila|nesigura"}]
"""
