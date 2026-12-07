"""
Lecture des fichiers envoyés à l'Atelier IA : PDF, captures (images), texte.

* PDF : `pypdf` s'il est installé (meilleure extraction) ; sinon un lecteur
  intégré, suffisant pour les PDF générés numériquement (Word, LaTeX, slides).
  Un PDF scanné (images seulement) n'a pas de texte : on le dit.
* Image : redimensionnée et convertie en JPEG (Pillow) pour le modèle multimodal.
"""

from __future__ import annotations

import base64
import io
import re
import zlib
from pathlib import Path

from django.core.exceptions import ValidationError

MAX_UPLOAD_MB = 10
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
PDF_EXT = {".pdf"}
TEXT_EXT = {".txt", ".md"}
ACCEPT = ",".join(sorted(IMAGE_EXT | PDF_EXT | TEXT_EXT))


def classify_upload(upload) -> str:
    """Renvoie 'image', 'pdf' ou 'text' ; lève ValidationError sinon."""
    if upload.size > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValidationError(f"Fichier trop lourd (max {MAX_UPLOAD_MB} Mo).")
    ext = Path(upload.name or "").suffix.lower()
    if ext in PDF_EXT:
        head = upload.read(5)
        upload.seek(0)
        if head != b"%PDF-":
            raise ValidationError("Ce fichier n’est pas un PDF valide.")
        return "pdf"
    if ext in IMAGE_EXT:
        from PIL import Image

        try:
            Image.open(upload).verify()
        except Exception as exc:  # image illisible ou corrompue
            raise ValidationError("Image illisible.") from exc
        finally:
            upload.seek(0)
        return "image"
    if ext in TEXT_EXT:
        return "text"
    raise ValidationError("Formats acceptés : PDF, image (PNG, JPG, WEBP, GIF) ou texte (.txt, .md).")


def read_text_file(upload, limit: int = 60000) -> str:
    raw = upload.read(limit * 4)
    upload.seek(0)
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)[:limit]
        except UnicodeDecodeError:
            continue
    return ""


def image_data_url(upload, max_side: int = 1600) -> str:
    """Image → data URL JPEG compacte (les API limitent la taille des images)."""
    from PIL import Image

    upload.seek(0)
    img = Image.open(upload)
    img.load()
    upload.seek(0)
    if img.mode not in ("RGB", "L"):
        bg = Image.new("RGB", img.size, "white")
        bg.paste(img.convert("RGBA"), mask=img.convert("RGBA").split()[-1])
        img = bg
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=85, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


# ─── PDF ────────────────────────────────────────────────────────────────


def extract_pdf_text(fileobj, max_pages: int = 60) -> tuple[str, int]:
    """Renvoie (texte, nombre de pages lues). Texte vide si le PDF n'en contient pas."""
    fileobj.seek(0)
    data = fileobj.read()
    fileobj.seek(0)
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError:
        PdfReader = None
    if PdfReader is not None:
        try:
            reader = PdfReader(io.BytesIO(data))
            pages = reader.pages[:max_pages]
            text = "\n\n".join((p.extract_text() or "") for p in pages)
            return _clean(text), len(pages)
        except Exception:
            pass  # on tente le lecteur intégré
    return _builtin_pdf_text(data, max_pages)


def _clean(text: str) -> str:
    text = text.replace("\x00", "")
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


_TOKEN = re.compile(
    rb"\((?:\\.|[^\\)])*\)|\[(?:\\.|[^\]])*\]\s*TJ|<[0-9A-Fa-f\s]*>|T\*|Td|TD|Tm|ET|'|\"",
)
_LIT = re.compile(rb"\((?:\\.|[^\\)])*\)")
_ESC = {b"n": b"\n", b"r": b"", b"t": b" ", b"b": b"", b"f": b"", b"(": b"(", b")": b")", b"\\": b"\\"}


def _unescape(lit: bytes) -> bytes:
    body = lit[1:-1]
    out = bytearray()
    i = 0
    while i < len(body):
        c = body[i:i + 1]
        if c == b"\\" and i + 1 < len(body):
            nxt = body[i + 1:i + 2]
            if nxt in _ESC:
                out += _ESC[nxt]
                i += 2
                continue
            m = re.match(rb"[0-7]{1,3}", body[i + 1:i + 4])
            if m:
                out.append(int(m.group(0), 8) & 0xFF)
                i += 1 + len(m.group(0))
                continue
            i += 1
            continue
        out += c
        i += 1
    return bytes(out)


def _decode_stream(head: bytes, stream: bytes):
    """Applique les filtres ASCII85 / Flate dans l'ordre déclaré. None si illisible."""
    filters = re.findall(rb"/(ASCII85Decode|A85|FlateDecode|Fl|ASCIIHexDecode|AHx|DCTDecode|LZWDecode|RunLengthDecode)", head)
    for f in filters:
        try:
            if f in (b"ASCII85Decode", b"A85"):
                body = re.sub(rb"\s", b"", stream)
                if body.startswith(b"<~"):
                    body = body[2:]
                if body.endswith(b"~>"):
                    body = body[:-2]
                stream = base64.a85decode(body)
            elif f in (b"FlateDecode", b"Fl"):
                stream = zlib.decompressobj().decompress(stream)
            elif f in (b"ASCIIHexDecode", b"AHx"):
                stream = bytes.fromhex(re.sub(rb"[^0-9A-Fa-f]", b"", stream).decode())
            else:
                return None
        except (ValueError, zlib.error):
            return None
    return stream


def _builtin_pdf_text(data: bytes, max_pages: int) -> tuple[str, int]:
    """Lecteur minimal : flux ASCII85 / Flate + opérateurs de texte Tj / TJ / ' / \"."""
    pages = len(re.findall(rb"/Type\s*/Page[^s]", data)) or 1
    chunks = []
    for m in re.finditer(rb"(?<!end)stream\r?\n", data):
        start = m.end()
        end = data.find(b"endstream", start)
        if end < 0:
            continue
        obj = data.rfind(b"obj", 0, m.start())
        head = data[obj if obj >= 0 else max(0, m.start() - 400):m.start()]
        stream = data[start:end].rstrip(b"\r\n")
        if b"/Image" in head or b"/FontFile" in head or b"/XRef" in head or b"/Length1" in head:
            continue
        stream = _decode_stream(head, stream)
        if stream is None:
            continue
        if b"BT" not in stream:
            continue
        line = []
        for tok in _TOKEN.finditer(stream):
            t = tok.group(0)
            if t.startswith(b"("):
                line.append(_unescape(t))
            elif t.endswith(b"TJ"):
                parts = _LIT.findall(t)
                line.append(b"".join(_unescape(p) for p in parts))
            elif t in (b"T*", b"Td", b"TD", b"Tm", b"ET", b"'", b'"'):
                if line:
                    chunks.append(b"".join(line))
                    line = []
        if line:
            chunks.append(b"".join(line))
    text = "\n".join(c.decode("cp1252", errors="ignore") for c in chunks)
    text = _clean(text)
    # Polices CID (texte encodé) : le résultat n'est pas lisible → on préfère le dire.
    letters = sum(ch.isalpha() for ch in text)
    if text and letters / max(len(text), 1) < 0.45:
        return "", min(pages, max_pages)
    return text, min(pages, max_pages)


def fit_text(text: str, limit: int) -> tuple[str, bool]:
    """
    Réduit un long texte à `limit` caractères en gardant le début de chaque
    partie du document (plutôt que seulement les premières pages).
    Renvoie (texte, tronqué ?).
    """
    if len(text) <= limit:
        return text, False
    parts = 6
    size = len(text) // parts
    keep = limit // parts
    pieces = [text[i * size:i * size + keep].strip() for i in range(parts)]
    return "\n[…]\n".join(pieces), True
