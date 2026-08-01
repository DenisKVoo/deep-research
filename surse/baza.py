"""Contractul comun al surselor + unelte de descarcare si curatare text.

O sursa noua inseamna o functie `cauta(interogare, limita) -> [Document]` si o
linie in registru. Atat. Costul mic de adaugare e intentionat: valoarea
platformei sta in numarul de locuri unde se uita.
"""

import io
import re
from html.parser import HTMLParser

import requests

import config
from db import Document


def get(url: str, **kw):
    antete = kw.pop("headers", {}) or {}
    antete.setdefault("User-Agent", config.USER_AGENT)
    return requests.get(url, headers=antete, timeout=kw.pop("timeout", config.TIMEOUT), **kw)


class _Text(HTMLParser):
    """HTML -> text citibil, fara dependinte externe.

    Aruncam script/style/nav/footer: altfel meniurile si codul ajung in text si
    sunt tratate ca si cum ar fi continut.
    """

    IGNORATE = {"script", "style", "nav", "footer", "header", "aside",
                "noscript", "form", "svg", "iframe"}
    BLOC = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
            "blockquote", "pre"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.bucati, self._sar = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.IGNORATE:
            self._sar += 1
        elif tag in self.BLOC:
            self.bucati.append("\n")

    def handle_endtag(self, tag):
        if tag in self.IGNORATE and self._sar:
            self._sar -= 1

    def handle_data(self, data):
        if not self._sar and data.strip():
            self.bucati.append(data.strip())

    def rezultat(self) -> str:
        brut = " ".join(self.bucati)
        brut = re.sub(r"[ \t]+", " ", brut)
        return re.sub(r"\n\s*\n\s*", "\n\n", brut).strip()


def html_in_text(html: str) -> str:
    p = _Text()
    try:
        p.feed(html)
    except Exception:  # noqa: BLE001 — HTML stricat nu opreste rularea
        pass
    return p.rezultat()


# Domenii fara continut util: agregatoare, magazine, retele sociale inchise.
DOMENII_SARITE = (
    "scribd.com", "slideshare.net", "pinterest.", "facebook.com",
    "instagram.com", "amazon.", "ebay.", "linkedin.com", "tiktok.com",
)


def descarca(d: Document, max_caractere: int = 40000) -> Document:
    """Aduce continutul unui document (HTML sau PDF) in `d.continut`.

    Esecul nu e fatal: ramanem cu rezumatul din cautare. Multe site-uri dau 403
    la un script, si nu merita oprita cercetarea pentru unul.
    """
    if d.continut or any(x in d.url.lower() for x in DOMENII_SARITE):
        return d
    try:
        r = get(d.url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/122.0 Safari/537.36",
            "Accept": "text/html,application/pdf,*/*",
        }, allow_redirects=True)
        if r.status_code != 200:
            return d

        tip = r.headers.get("Content-Type", "").lower()
        if "pdf" in tip or r.content[:5].startswith(b"%PDF"):
            d.continut = _text_pdf(r.content, max_caractere)
        else:
            html = r.content.decode(r.encoding or "utf-8", errors="replace")
            text = html_in_text(html)
            # O pagina aproape goala inseamna continut incarcat cu javascript;
            # ce am extrage ar fi doar meniuri.
            d.continut = text[:max_caractere] if len(text) > 400 else ""
    except Exception:  # noqa: BLE001 — o pagina picata nu opreste lotul
        pass
    return d


def _text_pdf(continut: bytes, max_caractere: int) -> str:
    try:
        import pypdf
    except ImportError:
        return ""
    try:
        cititor = pypdf.PdfReader(io.BytesIO(continut))
    except Exception:  # noqa: BLE001
        return ""
    bucati, total = [], 0
    for pagina in cititor.pages:
        try:
            t = pagina.extract_text() or ""
        except Exception:  # noqa: BLE001 — o pagina stricata nu opreste restul
            continue
        bucati.append(t)
        total += len(t)
        if total >= max_caractere:
            break
    return re.sub(r"\n{3,}", "\n\n", "\n".join(bucati))[:max_caractere]


def curata(text: str, limita: int = 600) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()[:limita]
