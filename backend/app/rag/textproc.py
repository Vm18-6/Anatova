"""Text extraction, cleaning, chunking and tokenization."""

from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from collections import Counter
from html.parser import HTMLParser

from app.core.config import settings

ALLOWED_EXTENSIONS = {".txt", ".md", ".markdown", ".html", ".htm", ".pdf", ".docx"}


class FileValidationError(ValueError):
    pass


def validate_upload(filename: str, data: bytes) -> str:
    """Validate extension, size and magic bytes; returns the normalized extension."""
    name = (filename or "").lower()
    ext = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise FileValidationError(f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}")
    if len(data) == 0:
        raise FileValidationError("File is empty.")
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise FileValidationError(f"File exceeds {settings.MAX_UPLOAD_MB} MB limit.")
    if ext == ".pdf" and not data.lstrip()[:5] == b"%PDF-":
        raise FileValidationError("File content is not a valid PDF.")
    if ext == ".docx" and not data[:2] == b"PK":
        raise FileValidationError("File content is not a valid DOCX.")
    if ext in {".txt", ".md", ".markdown", ".html", ".htm"} and b"\x00" in data[:4096]:
        raise FileValidationError("Binary content detected in a text file.")
    return ext


class _HTMLText(HTMLParser):
    SKIP = {"script", "style", "noscript", "nav", "footer", "header", "form", "svg", "iframe", "aside"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table", "ul", "ol"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):  # noqa: ANN001
        if tag in self.SKIP:
            self._skip += 1
        if tag == "title":
            self._in_title = True
        if tag in self.BLOCK:
            self.parts.append("\n")
        if tag in {"h1", "h2", "h3"}:
            self.parts.append("\n## ")

    def handle_endtag(self, tag):  # noqa: ANN001
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        if tag == "title":
            self._in_title = False
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):  # noqa: ANN001
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> tuple[str, str]:
    p = _HTMLText()
    try:
        p.feed(html)
    except Exception:  # noqa: BLE001 - malformed HTML is common
        pass
    return "".join(p.parts), p.title.strip()


def extract_text(filename: str, data: bytes) -> str:
    ext = validate_upload(filename, data)
    if ext == ".pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise FileValidationError("Encrypted PDFs are not supported.")
            pages = [(p.extract_text() or "") for p in reader.pages[:400]]
        except FileValidationError:
            raise
        except Exception as e:  # noqa: BLE001
            raise FileValidationError(f"Could not read PDF: {e}") from e
        return "\n\n".join(pages)
    if ext == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if sum(i.file_size for i in z.infolist()) > 100 * 1024 * 1024:
                    raise FileValidationError("DOCX expands to an unreasonable size.")
                xml = z.read("word/document.xml").decode("utf8", "ignore")
        except (zipfile.BadZipFile, KeyError) as e:
            raise FileValidationError("Could not read DOCX.") from e
        xml = re.sub(r"</w:p>", "\n\n", xml)
        return re.sub(r"<[^>]+>", "", xml)
    text = data.decode("utf-8", errors="replace")
    if ext in {".html", ".htm"}:
        return html_to_text(text)[0]
    return text


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # de-hyphenate line wraps
    # drop running headers/footers: short lines repeated many times
    lines = text.split("\n")
    counts = Counter(l.strip() for l in lines if 3 <= len(l.strip()) <= 80)
    noisy = {l for l, c in counts.items() if c >= 5 and not l.startswith("#")}
    lines = [l for l in lines if l.strip() not in noisy]
    text = "\n".join(lines)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


_HEADING = re.compile(r"^(#{1,4}\s+.+|[A-Z][A-Z0-9 /&\-,]{4,60}:?)$")
_SENT_SPLIT = re.compile(r"(?<=[.!?؟。])\s+(?=[A-Z0-9Ѐ-ӿ؀-ۿ\"'(\[])")


def chunk_text(text: str, size: int | None = None, overlap: int | None = None) -> list[dict]:
    """Structure-aware chunking: keeps headings as `section`, packs paragraphs, overlaps by trailing sentences."""
    size = size or settings.CHUNK_SIZE_CHARS
    overlap = overlap if overlap is not None else settings.CHUNK_OVERLAP_CHARS
    chunks: list[dict] = []
    section = ""
    buf: list[str] = []
    buf_len = 0

    def flush() -> None:
        nonlocal buf, buf_len
        if not buf:
            return
        body = "\n".join(buf).strip()
        if len(body) >= 40 or not chunks:
            chunks.append({"text": body, "section": section})
        tail = ""
        if overlap and len(body) > size * 0.6:
            sents = _SENT_SPLIT.split(body)
            acc: list[str] = []
            n = 0
            for s in reversed(sents):
                if n + len(s) > overlap:
                    break
                acc.insert(0, s)
                n += len(s) + 1
            tail = " ".join(acc)
        buf, buf_len = ([tail], len(tail)) if tail else ([], 0)

    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        first = para.split("\n", 1)[0].strip()
        if _HEADING.match(first) and len(first) < 100:
            flush()
            buf, buf_len = [], 0
            section = first.lstrip("#").strip().rstrip(":")
            para = para[len(first) :].strip()
            if not para:
                continue
        pieces = [para] if len(para) <= size else _split_long(para, size)
        for piece in pieces:
            if buf_len + len(piece) > size and buf:
                flush()
            buf.append(piece)
            buf_len += len(piece) + 1
    flush()
    return chunks


def _split_long(para: str, size: int) -> list[str]:
    out, cur = [], ""
    for s in _SENT_SPLIT.split(para):
        if len(cur) + len(s) + 1 > size and cur:
            out.append(cur.strip())
            cur = ""
        while len(s) > size:  # pathological single sentence
            out.append(s[:size])
            s = s[size:]
        cur += " " + s
    if cur.strip():
        out.append(cur.strip())
    return out


# ------------------------------------------------------------------ tokenization for lexical search

from app.rag import multilingual as _ml  # noqa: E402  (kept at the bottom: it has no dependency on this module)

_STOP = _ml.STOPWORDS
_stem = _ml.stem_english


def tokenize(text: str, lang: str | None = None) -> list[str]:
    """Lexical terms for BM25 / overlap scoring. `lang` (en|de|ru|ar) selects language-specific stemming; None auto-detects by script."""
    return _ml.tokenize(text, lang)
