"""Interfata locala in browser.

    python interfata.py

Fara dependinte noi. Cercetarea ruleaza intr-un subproces, deci o eroare acolo
nu darama interfata si butonul Opreste chiar opreste.
"""

import json
import os
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import config
import db

AICI = config.AICI
PORT = int(os.environ.get("DR_PORT", "8770"))


def _comanda(argumente: list) -> list:
    """Comanda care porneste o cercetare intr-un proces separat.

    Impachetat, nu exista `cli.py` pe disc si `sys.executable` e chiar
    executabilul nostru — deci se apeleaza pe sine cu un argument special,
    tratat in `main()`. Asa pastram izolarea procesului (si butonul Opreste)
    si in .exe, si la rulare din sursa.
    """
    if config.IMPACHETAT:
        return [sys.executable, "--cerceteaza"] + argumente
    return [sys.executable, "-u", os.path.join(AICI, "cli.py")] + argumente


class Rulare:
    def __init__(self):
        self.proces = None
        self.linii = []
        self.gata = True
        self.lacat = threading.Lock()

    def porneste(self, argumente: list) -> bool:
        with self.lacat:
            if not self.gata:
                return False
            self.linii, self.gata = [], False
        self.proces = subprocess.Popen(
            _comanda(argumente),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=AICI,
            text=True, encoding="utf-8", errors="replace", bufsize=1)
        threading.Thread(target=self._citeste, daemon=True).start()
        return True

    def _citeste(self):
        for linie in self.proces.stdout:
            with self.lacat:
                self.linii.append(linie.rstrip("\n"))
        self.proces.wait()
        with self.lacat:
            if self.proces.returncode not in (0, None):
                self.linii.append(f"\n[oprit, cod {self.proces.returncode}]")
            self.gata = True

    def opreste(self):
        if self.proces and self.proces.poll() is None:
            self.proces.terminate()
            with self.lacat:
                self.linii.append("\n[oprit de utilizator]")

    def stare(self, de_la: int) -> dict:
        with self.lacat:
            return {"linii": self.linii[de_la:], "total": len(self.linii),
                    "gata": self.gata}


_rulare = Rulare()


PAGINA = """<!doctype html>
<html lang="ro">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Deep Research</title>
<style>
  :root {
    --fundal:#fff; --text:#1a1a1a; --slab:#666; --linie:#e2e2e2;
    --camp:#fafafa; --accent:#2563eb; --consola:#f6f8fa; --cons-text:#24292f;
    --verde:#0a7c42; --galben:#8a6100; --rosu:#a11;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --fundal:#16181d; --text:#e6e6e6; --slab:#9aa0a6; --linie:#2d3138;
      --camp:#1e2127; --accent:#4d8bf5; --consola:#0f1115; --cons-text:#d5dae1;
      --verde:#4ade80; --galben:#fbbf24; --rosu:#f87171;
    }
  }
  *{box-sizing:border-box}
  body{margin:0;padding:24px;background:var(--fundal);color:var(--text);
       font:15px/1.55 -apple-system,"Segoe UI",Roboto,sans-serif}
  .cadru{max-width:940px;margin:0 auto}
  h1{font-size:20px;margin:0 0 3px}
  .sub{color:var(--slab);font-size:13px;margin-bottom:18px}
  label{display:block;font-size:13px;color:var(--slab);margin-bottom:4px}
  input[type=text],input[type=number]{width:100%;padding:9px 11px;
       border:1px solid var(--linie);border-radius:7px;background:var(--camp);
       color:var(--text);font-size:14px}
  input:focus{outline:2px solid var(--accent);outline-offset:-1px}
  .rand{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:12px}
  .camp{flex:1;min-width:220px}
  .optiuni{display:flex;gap:16px;flex-wrap:wrap;margin:14px 0 16px;font-size:14px}
  .optiuni label{display:flex;align-items:center;gap:6px;color:var(--text);margin:0;cursor:pointer}
  button{padding:10px 20px;border:0;border-radius:7px;background:var(--accent);
         color:#fff;font-size:14px;font-weight:500;cursor:pointer}
  button:disabled{opacity:.45;cursor:default}
  button.sters{background:transparent;color:var(--slab);border:1px solid var(--linie)}
  pre{background:var(--consola);color:var(--cons-text);padding:15px;border-radius:8px;
      border:1px solid var(--linie);font-size:12.5px;line-height:1.5;
      white-space:pre-wrap;word-break:break-word;max-height:52vh;overflow-y:auto;
      margin-top:16px;min-height:80px}
  .exemple{font-size:13px;color:var(--slab);margin-top:6px}
  .exemple button{background:transparent;color:var(--accent);border:0;padding:0 4px;
                  font-size:13px;text-decoration:underline;cursor:pointer}
  .tab{display:flex;gap:4px;margin:22px 0 0;border-bottom:1px solid var(--linie)}
  .tab button{background:transparent;color:var(--slab);border:0;border-bottom:2px solid transparent;
              border-radius:0;padding:9px 14px;font-weight:500}
  .tab button.activ{color:var(--accent);border-bottom-color:var(--accent)}
  .rez{border:1px solid var(--linie);border-radius:8px;padding:13px;margin:10px 0;
       background:var(--camp)}
  .rez .afirm{font-weight:500;margin-bottom:5px}
  .rez .dov{font-size:13px;color:var(--slab);margin-bottom:5px}
  .rez a{font-size:12px;color:var(--accent);text-decoration:none;word-break:break-all}
  .eticheta{display:inline-block;font-size:11px;padding:2px 7px;border-radius:99px;
            border:1px solid currentColor;margin-right:6px;vertical-align:1px}
  .confirmata{color:var(--verde)} .probabila{color:var(--galben)} .nesigura{color:var(--rosu)}
  .rezumat{background:var(--camp);border:1px solid var(--linie);border-radius:8px;
           padding:16px;margin:14px 0;white-space:pre-wrap}
</style>
</head>
<body>
<div class="cadru">
  <h1>Deep Research</h1>
  <div class="sub">Caută în lucrări academice, cod, forumuri și arhive. Surse gratuite, fără chei plătite.</div>

  <div class="rand">
    <div class="camp">
      <label for="subiect">Subiect — poate fi vag, îl descompune singur</label>
      <input type="text" id="subiect" placeholder="chiar funcționează postul intermitent?">
      <div class="exemple">Exemple:
        <button onclick="pune('does intermittent fasting work for fat loss')">post intermitent</button>
        <button onclick="pune('rust vs go for high concurrency backends')">rust vs go</button>
        <button onclick="pune('what actually improves sleep quality')">somn</button>
      </div>
    </div>
    <div class="camp" style="max-width:120px">
      <label for="runde">Runde</label>
      <input type="number" id="runde" value="1" min="1" max="3">
    </div>
  </div>

  <div class="optiuni">
    <label><input type="checkbox" id="s_lucrari" checked> Lucrări academice</label>
    <label><input type="checkbox" id="s_coduri" checked> GitHub</label>
    <label><input type="checkbox" id="s_forumuri" checked> Forumuri</label>
    <label><input type="checkbox" id="s_arhiva"> Arhive (forumuri moarte, lent)</label>
  </div>

  <div class="rand">
    <button id="start" onclick="porneste()">Cercetează</button>
    <button id="stop" class="sters" onclick="opreste()" disabled>Oprește</button>
  </div>

  <div class="tab">
    <button id="t_jurnal" class="activ" onclick="fila('jurnal')">Progres</button>
    <button id="t_rezultate" onclick="fila('rezultate')">Rezultate</button>
  </div>

  <div id="p_jurnal"><pre id="consola">Scrie un subiect și apasă Cercetează.</pre></div>
  <div id="p_rezultate" style="display:none"><div id="rezultate"></div></div>
</div>

<script>
let pozitie = 0, sondaj = null, idCercetare = null;

function pune(t){ document.getElementById('subiect').value = t; }

function fila(care){
  document.getElementById('p_jurnal').style.display = care==='jurnal'?'block':'none';
  document.getElementById('p_rezultate').style.display = care==='rezultate'?'block':'none';
  document.getElementById('t_jurnal').className = care==='jurnal'?'activ':'';
  document.getElementById('t_rezultate').className = care==='rezultate'?'activ':'';
  if(care==='rezultate') incarcaRezultate();
}

function porneste(){
  const s = document.getElementById('subiect').value.trim();
  if(!s){ alert('Scrie un subiect.'); return; }
  const surse = [];
  if(document.getElementById('s_lucrari').checked) surse.push('lucrari');
  if(document.getElementById('s_coduri').checked) surse.push('coduri');
  if(document.getElementById('s_forumuri').checked) surse.push('forumuri');
  if(document.getElementById('s_arhiva').checked) surse.push('arhiva');
  document.getElementById('consola').textContent = 'Pornesc...\\n';
  pozitie = 0; fila('jurnal');
  fetch('/porneste',{method:'POST',body:JSON.stringify({
    subiect:s, runde:document.getElementById('runde').value, surse:surse})})
    .then(r=>r.json()).then(r=>{
      if(!r.ok){ alert('O cercetare e deja in curs.'); return; }
      comuta(true); sondaj = setInterval(citeste, 800);
    });
}

function opreste(){ fetch('/opreste',{method:'POST'}); }

function comuta(ruleaza){
  document.getElementById('start').disabled = ruleaza;
  document.getElementById('stop').disabled = !ruleaza;
}

function citeste(){
  fetch('/stare?de_la='+pozitie).then(r=>r.json()).then(s=>{
    if(s.linii.length){
      const c = document.getElementById('consola');
      const jos = c.scrollTop + c.clientHeight >= c.scrollHeight - 30;
      c.textContent += s.linii.join('\\n') + '\\n';
      if(jos) c.scrollTop = c.scrollHeight;
      pozitie = s.total;
    }
    if(s.gata){ clearInterval(sondaj); comuta(false); incarcaRezultate(); }
  });
}

function incarcaRezultate(){
  fetch('/rezultate').then(r=>r.json()).then(d=>{
    const gazda = document.getElementById('rezultate');
    if(!d.rezultate || !d.rezultate.length){
      gazda.innerHTML = '<p style="color:var(--slab)">Nicio cercetare terminată încă.</p>';
      return;
    }
    let html = '<h2 style="font-size:16px">' + escapa(d.subiect) + '</h2>';
    if(d.rezumat) html += '<div class="rezumat">' + escapa(d.rezumat) + '</div>';
    html += '<p style="color:var(--slab);font-size:13px">' + d.rezultate.length + ' afirmații</p>';
    for(const r of d.rezultate){
      html += '<div class="rez">'
        + '<span class="eticheta ' + r.incredere + '">' + r.incredere + '</span>'
        + (r.coroborari > 1 ? '<span class="eticheta">' + r.coroborari + ' surse</span>' : '')
        + '<div class="afirm">' + escapa(r.afirmatie) + '</div>'
        + (r.dovada ? '<div class="dov">' + escapa(r.dovada) + '</div>' : '')
        + '<a href="' + escapa(r.url) + '" target="_blank">' + escapa(r.titlu_sursa || r.url) + '</a>'
        + '</div>';
    }
    gazda.innerHTML = html;
  });
}

function escapa(t){
  const d = document.createElement('div');
  d.textContent = t == null ? '' : String(t);
  return d.innerHTML;
}
</script>
</body>
</html>
"""


def _verifica_pagina():
    """Prinde string-uri JavaScript rupte de un newline real.

    PAGINA e un string Python obisnuit, deci un `\\n` scris in JavaScript devine
    newline ADEVARAT in pagina servita. In JavaScript, un literal de string nu
    poate contine newline: tot blocul <script> pica la parsare si butoanele
    raman moarte, fara niciun mesaj de eroare. (Trebuie scris `\\\\n`.)
    """
    i = PAGINA.find("<script>")
    if i == -1:
        return
    corp = PAGINA[i:PAGINA.find("</script>", i)]
    for nr, linie in enumerate(corp.split("\n"), 1):
        fara_comentariu = linie.split("//")[0]
        if fara_comentariu.count("'") % 2 or fara_comentariu.count('"') % 2:
            raise RuntimeError(
                f"String JavaScript rupt (linia {nr} din <script>):\n  "
                f"{linie.strip()[:70]}\nProbabil ai scris \\n in loc de \\\\n."
            )


class Server(BaseHTTPRequestHandler):
    def _raspunde(self, cod, continut, tip):
        self.send_response(cod)
        self.send_header("Content-Type", tip)
        self.send_header("Content-Length", str(len(continut)))
        self.end_headers()
        self.wfile.write(continut)

    def _json(self, date):
        self._raspunde(200, json.dumps(date, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

    def do_GET(self):
        cale = urlparse(self.path)
        if cale.path == "/":
            self._raspunde(200, PAGINA.encode("utf-8"), "text/html; charset=utf-8")
        elif cale.path == "/stare":
            de_la = int((parse_qs(cale.query).get("de_la") or ["0"])[0] or 0)
            self._json(_rulare.stare(de_la))
        elif cale.path == "/rezultate":
            self._json(_ultima_cercetare())
        else:
            self._raspunde(404, b"nu exista", "text/plain")

    def do_POST(self):
        cale = urlparse(self.path).path
        if cale == "/porneste":
            n = int(self.headers.get("Content-Length", 0))
            date = json.loads(self.rfile.read(n) or b"{}")
            argumente = [date.get("subiect", "")]
            if date.get("runde"):
                argumente += ["--runde", str(date["runde"])]
            if date.get("surse"):
                argumente += ["--surse", ",".join(date["surse"])]
            self._json({"ok": _rulare.porneste(argumente)})
        elif cale == "/opreste":
            _rulare.opreste()
            self._json({"ok": True})
        else:
            self._raspunde(404, b"nu exista", "text/plain")

    def log_message(self, *a):
        pass


def _ultima_cercetare() -> dict:
    try:
        con = db.conectare()
        lista = db.cercetari(con)
        if not lista:
            con.close()
            return {"rezultate": []}
        ultima = lista[0]
        rezultate = db.rezultate(con, ultima["id"])
        con.close()
        return {"subiect": ultima["subiect"], "rezumat": ultima["rezumat"] or "",
                "rezultate": rezultate}
    except Exception:  # noqa: BLE001 — interfata nu trebuie sa cada pe o eroare de citire
        return {"rezultate": []}


def _prima_pornire():
    """Ghideaza utilizatorul care nu are inca o cheie.

    Fara asta, un prieten care deschide .exe-ul vede o interfata care esueaza
    la prima cercetare, fara sa inteleaga de ce.
    """
    dosar = os.path.join(config.AICI, "chei")
    os.makedirs(dosar, exist_ok=True)
    cale = os.path.join(dosar, "groq.txt")

    print("=" * 62)
    print("  Prima pornire — ai nevoie de o cheie Groq (gratuita, fara card)")
    print("=" * 62)
    print()
    print("  1. Intra pe https://console.groq.com si fa-ti cont")
    print("  2. API Keys -> Create API Key, copiaza cheia (incepe cu gsk_)")
    print("  3. Lipeste-o mai jos si apasa Enter")
    print()
    try:
        cheie = input("  Cheia: ").strip()
    except (EOFError, KeyboardInterrupt):
        cheie = ""

    if cheie.startswith("gsk_"):
        with open(cale, "w", encoding="utf-8") as f:
            f.write(cheie)
        config.GROQ_API_KEY = cheie
        print(f"\n  Salvata in {cale}. Nu se mai cere data viitoare.\n")
    else:
        print(f"\n  Nicio cheie valida. Pune-o manual in:\n  {cale}\n")


def main():
    _verifica_pagina()

    # Acelasi executabil face si interfata, si cercetarea propriu-zisa.
    if "--cerceteaza" in sys.argv:
        sys.argv = [sys.argv[0]] + [a for a in sys.argv[1:] if a != "--cerceteaza"]
        import cli
        sys.exit(cli.main())

    if not config.GROQ_API_KEY:
        _prima_pornire()
    adresa = f"http://127.0.0.1:{PORT}"
    print(f"Deep Research pornit: {adresa}")
    print("Inchide fereastra asta ca sa opresti serverul.")
    webbrowser.open(adresa)
    try:
        ThreadingHTTPServer(("127.0.0.1", PORT), Server).serve_forever()
    except KeyboardInterrupt:
        print("\nOprit.")


if __name__ == "__main__":
    main()
