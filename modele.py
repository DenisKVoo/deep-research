"""Apelul catre modele, cu cascada si comutare automata pe cota epuizata.

Lectiile din research_bot sunt incorporate aici de la inceput, ca sa nu se mai
descopere o data prin esec:

1. Groq numara `max_tokens` CERUT in bugetul pe minut, nu cati se folosesc.
   Deci intrare + max_tokens trebuie sa incapa sub limita, altfel cererea nu
   poate reusi NICIODATA si serverul raspunde cu `retry-after` de ore.
   Corect e sa dimensionezi TEXTUL dupa cat trebuie sa incapa raspunsul.

2. Limita care te opreste e cea pe ZI (100.000 tokeni/model), nu cele 1000 de
   cereri. Nu apare in antete, doar in corpul erorii 429. Fiecare model are
   buget separat, deci comutam in loc sa asteptam.

3. Modelele de rationament (gpt-oss, qwen) consuma tokeni pe "gandit" din
   acelasi buget de iesire. Fara `reasoning_effort: low` si buget in plus,
   raspunsul iese gol.
"""

import json
import re
import time

import requests

import config

CARACTERE_PE_TOKEN = 3.5      # estimare prudenta pentru text tehnic in engleza
ASTEPTARE_MAXIMA = 150        # peste atat, comutam modelul in loc sa dormim
BUGET_RATIONAMENT = 800

_model_care_merge = {}        # rol -> model, ca sa nu reincercam cele epuizate


class FaraCota(RuntimeError):
    """Toate modelele si-au epuizat cota."""


def _tpm(model: str) -> int:
    return config.TPM.get(model, config.TPM_IMPLICIT)


def _lant(rol: str, preferat: str) -> list:
    """Modelele de incercat, in ordine. Ce a mers deja pentru rolul asta trece
    primul — altfel am irosi o cerere pe fiecare model epuizat, de fiecare data.
    """
    lant = [_model_care_merge.get(rol), preferat] + config.MODELE_REZERVA
    vazute, unic = set(), []
    for m in lant:
        if m and m not in vazute:
            vazute.add(m)
            unic.append(m)
    return unic


def _tokeni_iesire(model: str, tokeni_ceruti: int) -> int:
    necesar = tokeni_ceruti
    if model in config.MODELE_RATIONAMENT:
        necesar += BUGET_RATIONAMENT
    return necesar


def limita_caractere(model: str, tokeni_iesire: int) -> int:
    """Cate caractere de intrare incap, ca sa RAMANA loc de raspuns intreg."""
    rezerva = _tokeni_iesire(model, tokeni_iesire) + 500
    return int(max(_tpm(model) - rezerva, 500) * CARACTERE_PE_TOKEN)


def limita_recomandata(tokeni_iesire: int) -> int:
    """Limita care incape la ORICE model din lant.

    Daca am dimensiona pentru primul si acela s-ar dovedi epuizat, textul ar fi
    taiat brut la comutare — pierzand tocmai partile selectate cu grija.
    """
    lant = _lant("extragere", config.MODEL_EXTRAGERE)
    return min(limita_caractere(m, tokeni_iesire) for m in lant)


def _cere(rol: str, preferat: str, system: str, user: str,
          tokeni_iesire: int = 1500, temperatura: float = 0.2) -> str:
    """Trimite o cerere, comutand pe alt model cand cota e atinsa.

    Textul `user` se scurteaza pentru fiecare model in parte, pentru ca
    limitele difera de la model la model.
    """
    if not config.GROQ_API_KEY:
        raise FaraCota(
            "Lipseste cheia Groq. Ia una gratuita de la console.groq.com si "
            "pune-o in chei/groq.txt sau in variabila GROQ_API_KEY."
        )

    antete = {"Authorization": f"Bearer {config.GROQ_API_KEY}",
              "Content-Type": "application/json"}
    ultima = ""

    for i, model in enumerate(_lant(rol, preferat)):
        incap = max(limita_caractere(model, tokeni_iesire) - len(system), 1000)
        payload = {
            "model": model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user[:incap]}],
            "max_tokens": _tokeni_iesire(model, tokeni_iesire),
            "temperature": temperatura,
        }
        if model in config.MODELE_RATIONAMENT:
            payload["reasoning_effort"] = "low"

        for incercare in range(3):
            try:
                r = requests.post(config.GROQ_URL, headers=antete, json=payload,
                                  timeout=config.TIMEOUT * 3)
            except requests.RequestException as exc:
                ultima = f"retea: {exc}"
                break

            if r.status_code == 200:
                _model_care_merge[rol] = model
                alegeri = r.json().get("choices") or []
                return (alegeri[0].get("message") or {}).get("content", "") if alegeri else ""

            # 413 = cererea depaseste limita de marime a modelului. Nu e o
            # problema de cota: acelasi model reuseste cu text mai scurt.
            # Injumatatim si reincercam, in loc sa renuntam la model.
            if r.status_code == 413:
                ultima = f"HTTP 413 (text prea mare) pe {model}"
                taiat = len(payload["messages"][1]["content"]) // 2
                if taiat < 800:
                    break
                payload["messages"][1]["content"] = \
                    payload["messages"][1]["content"][:taiat]
                continue

            if r.status_code != 429:
                ultima = f"HTTP {r.status_code}: {r.text[:120]}"
                break

            try:
                asteapta = float(r.headers.get("retry-after", ""))
            except ValueError:
                asteapta = 0.0
            try:
                ultima = r.json().get("error", {}).get("message", "")[:150]
            except ValueError:
                ultima = r.text[:150]

            if asteapta > ASTEPTARE_MAXIMA or incercare == 2:
                break
            time.sleep(max(asteapta, 5.0 * (incercare + 1)))

    raise FaraCota(f"Toate modelele au cota atinsa. Ultimul mesaj: {ultima}")


# ------------------------------------------------------------------ json


def extrage_json(text: str):
    """JSON din raspunsul modelului, tolerant la fences si text in jur."""
    text = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for deschis, inchis in (("[", "]"), ("{", "}")):
        i, j = text.find(deschis), text.rfind(inchis)
        if i != -1 and j > i:
            try:
                return json.loads(text[i:j + 1])
            except json.JSONDecodeError:
                continue
    return obiecte_complete(text)


def obiecte_complete(text: str) -> list:
    """Recupereaza obiectele `{...}` inchise corect dintr-un JSON trunchiat.

    Ultimul obiect, taiat la mijloc, se ignora — nu se completeaza cu presupuneri.
    """
    obiecte, adancime, start = [], 0, None
    in_string = escape = False
    for i, ch in enumerate(text):
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            if adancime == 0:
                start = i
            adancime += 1
        elif ch == "}":
            adancime -= 1
            if adancime == 0 and start is not None:
                try:
                    obiecte.append(json.loads(text[start:i + 1]))
                except json.JSONDecodeError:
                    pass
                start = None
    return obiecte


def cere_json(rol: str, model: str, system: str, user: str,
              tokeni_iesire: int = 1500, temperatura: float = 0.2):
    return extrage_json(_cere(rol, model, system, user, tokeni_iesire, temperatura))


def cere_text(rol: str, model: str, system: str, user: str,
              tokeni_iesire: int = 1500, temperatura: float = 0.3) -> str:
    return _cere(rol, model, system, user, tokeni_iesire, temperatura)
