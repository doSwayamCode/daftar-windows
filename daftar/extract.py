"""Get readable text out of any file Daftar looks at."""

import os
import re
import zipfile
from dataclasses import dataclass
from xml.etree import ElementTree

from . import ocr

MAX_READ_BYTES = 150 * 1024 * 1024   # bigger files are sorted by type only
MAX_PDF_PAGES = 3                     # the first pages carry sender/amount/date


@dataclass
class Extracted:
    text: str
    method: str          # "pdf text", "ocr", "docx", ...
    image_like: bool = False   # a photo or screenshot rather than a document


def extract(path: str) -> Extracted:
    ext = os.path.splitext(path)[1].lower()
    try:
        if os.path.getsize(path) > MAX_READ_BYTES:
            return Extracted("", "too large to read")
    except OSError:
        return Extracted("", "unreadable")
    try:
        if ext == ".pdf":
            return _pdf(path)
        if ext in (".docx", ".pptx", ".xlsx", ".odt"):
            return Extracted(_office(path, ext), ext[1:])
        if ext in (".txt", ".md", ".csv", ".rtf"):
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read(200_000)
            if ext == ".rtf":
                text = re.sub(r"\\[a-z]+-?\d* ?|[{}]", " ", text)
            return Extracted(text, "text")
        if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".heic"):
            return Extracted(ocr.image_to_text(path), "ocr", image_like=True)
    except Exception as e:   # a damaged file must never stop a whole sort
        return Extracted("", f"could not read ({type(e).__name__})")
    return Extracted("", "not a document")


def _pdf(path: str) -> Extracted:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(path)
    try:
        pages = min(len(pdf), MAX_PDF_PAGES)
        texts = []
        for i in range(pages):
            page = pdf[i]
            tp = page.get_textpage()
            texts.append(tp.get_text_range())
            tp.close()
            page.close()
        text = "\n".join(texts)
        if len(text.strip()) >= 40:
            return Extracted(text, "pdf text")
        # No text layer: a scan. Render pages and OCR them.
        ocr_texts = []
        for i in range(min(pages, 2)):
            page = pdf[i]
            image = page.render(scale=2.0).to_pil()
            page.close()
            ocr_texts.append(ocr.pil_to_text(image))
        return Extracted("\n".join(ocr_texts), "scanned pdf (ocr)")
    finally:
        pdf.close()


_OFFICE_PARTS = {
    ".docx": [r"word/document\.xml"],
    ".odt": [r"content\.xml"],
    ".pptx": [r"ppt/slides/slide\d+\.xml"],
    ".xlsx": [r"xl/sharedStrings\.xml"],
}


def _office(path: str, ext: str) -> str:
    """Office files are zip folders of XML; read the text nodes directly."""
    out = []
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist()
                 if any(re.fullmatch(p, n) for p in _OFFICE_PARTS[ext])]
        for name in sorted(names, key=_natural)[:30]:
            root = ElementTree.fromstring(z.read(name))
            para = []
            for el in root.iter():
                tag = el.tag.rsplit("}", 1)[-1]
                if tag in ("t", "span", "p", "h") and el.text:
                    para.append(el.text)
                if tag in ("p", "si", "h", "br"):
                    out.append("".join(para))
                    para = []
            if para:
                out.append("".join(para))
    return "\n".join(line for line in out if line.strip())


def _natural(s):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]
