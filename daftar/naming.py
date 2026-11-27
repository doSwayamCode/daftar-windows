"""Building safe, readable Windows file names."""

import os
import re

# Characters Windows does not allow in file names.
_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
             *(f"lpt{i}" for i in range(1, 10))}
MAX_STEM = 120


def safe_name(stem: str, ext: str) -> str:
    stem = _ILLEGAL.sub(" ", stem)
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    if not stem or stem.lower() in _RESERVED:
        stem = f"File {stem}".strip()
    return stem[:MAX_STEM].rstrip(" .") + ext.lower()


# Names that tell you nothing about the file.
_UNCLEAR = [
    r"(img|image|dsc|dscn|pxl|photo|pic|scan|scanned|doc|document|file|download|"
    r"untitled|new|attachment|print|cam|camscanner|whatsapp image|whatsapp document)"
    r"[\s_\-()]*[\d\s_\-()at.]*",
    r"[\d\s_\-.()]+",                        # only digits
    r"[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}",   # uuid
    r"[a-z0-9]{20,}",                         # long random id
    r"screenshot[\s_\-()\d.at]*",
    r"(invoice|bill|receipt|statement)[\s_\-()\d]*",
]
_UNCLEAR_RX = [re.compile(p, re.I) for p in _UNCLEAR]


def is_unclear(stem: str) -> bool:
    s = stem.strip()
    return any(rx.fullmatch(s) for rx in _UNCLEAR_RX)


def unique_path(path: str, taken: set) -> str:
    """Add ' (2)', ' (3)'... until the path is free on disk and in this plan."""
    if path.lower() not in taken and not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    stem = re.sub(r" \(\d+\)$", "", stem)
    n = 2
    while True:
        cand = f"{stem} ({n}){ext}"
        if cand.lower() not in taken and not os.path.exists(cand):
            return cand
        n += 1
