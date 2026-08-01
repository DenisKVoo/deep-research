# Deep Research

Unealtă locală de cercetare. Îi dai un subiect — specific sau vag — și caută în
lucrări academice, GitHub, forumuri tehnice și arhive web, apoi îți dă
afirmații concrete cu dovadă și sursă pentru fiecare.

Rulează pe calculatorul tău. Gratuit, fără abonamente.

---

## Ce o deosebește

**Nu inventează.** Fiecare afirmație are un URL real. Dacă o sursă nu susține
nimic verificabil, e respinsă, nu completată cu presupuneri.

**Descompune subiectele vagi.** „Chiar ajută creatina la memorie?" devine 6
întrebări specifice, fiecare căutată separat.

**Caută unde alții nu caută.** Arhiva Internet Archive scoate discuții din
forumuri care nu mai există de zece ani.

**Zero rezultate e un răspuns valid.** Când nu găsește nimic pe subiect, spune
asta — nu-ți umple raportul cu surse nepotrivite.

---

## Instalare

Ai nevoie de Python 3.11+.

```bash
pip install -r requirements.txt
```

Apoi o cheie Groq — gratuită, fără card, de la [console.groq.com](https://console.groq.com):

```bash
mkdir chei
echo "gsk_cheia_ta" > chei/groq.txt
```

Pornire:

```bash
python interfata.py
```

Se deschide o pagină în browser.

---

## Surse

| Sursă | Ce acoperă | Cheie |
|---|---|---|
| arXiv, OpenAlex, Crossref, PubMed | lucrări academice | nu |
| GitHub | proiecte, README, discuții din issues | opțional |
| Stack Exchange, Hacker News | discuții tehnice | nu |
| Internet Archive | forumuri dispărute | nu |
| Reddit | discuții | da, opțional |

Sursele se aleg după domeniu: o întrebare medicală merge la PubMed, una de
informatică la arXiv. Fără asta, arhiva nepotrivită nu tace — întoarce lucrări
care potrivesc cuvintele, dar din alt domeniu.

Chei opționale, în `chei/`:

- `github_token.txt` — ridică limita de la 60 la 5000 cereri/oră
- `reddit_id.txt` + `reddit_secret.txt` — de la [reddit.com/prefs/apps](https://www.reddit.com/prefs/apps), tip `script`

Fără ele, sursele respective se sar și restul merge neschimbat.

---

## Cum funcționează

```
subiect
   │
   ├─ descompunere în sub-întrebări (model rapid)
   │
   ├─ căutare paralelă în sursele potrivite domeniului
   │
   ├─ triaj: care surse merită citite (model rapid, ~200 tokeni/sursă)
   │
   ├─ extragere: afirmație + dovadă + încredere (model mare, doar pe ce a trecut)
   │
   ├─ coroborare: afirmațiile din surse independente urcă în încredere
   │
   └─ SQLite  →  tabel filtrabil + întrebări suplimentare peste surse
```

**Cascada de modele** e ce face lucrul ieftin: triajul costă ~200 tokeni pe
sursă în loc de ~5000, deci cota gratuită ajunge de câteva ori mai departe.

---

## Baza de date e partajabilă

Tot ce descarcă ajunge în `cercetari.db`. Dai fișierul altcuiva și el poate
interoga cercetarea fără să caute nimic — instant, fără cotă, fără internet.

---

## Construirea unui .exe

```bash
pip install pyinstaller
python -m PyInstaller --onefile --console --name DeepResearch --collect-submodules surse interfata.py
```

Rezultă `dist/DeepResearch.exe`, un singur fișier. Windows Defender îl poate
semnala — normal pentru executabile nesemnate.

---

## Licență

MIT. Fă ce vrei cu el.
