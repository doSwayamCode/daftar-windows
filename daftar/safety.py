"""Files Daftar must never touch."""

import os
import sys
import time

SKIP_EXTS = {".crdownload", ".part", ".partial", ".tmp", ".download",
             ".opdownload", ".!ut", ".lnk", ".url", ".ini", ".db", ".sys", ".dll"}
SKIP_NAMES = {"desktop.ini", "thumbs.db", ".ds_store"}
SETTLE_SECONDS = 20   # a file changed this recently may still be downloading

# Windows file attributes
_HIDDEN, _SYSTEM, _OFFLINE = 0x2, 0x4, 0x1000
_RECALL_ON_OPEN, _RECALL_ON_DATA = 0x40000, 0x400000   # OneDrive "online-only"


def _attributes(path):
    if sys.platform != "win32":
        return 0
    import ctypes
    fn = ctypes.windll.kernel32.GetFileAttributesW
    fn.restype = ctypes.c_uint32          # otherwise "not found" reads as -1
    attrs = fn(str(path))
    return 0 if attrs == 0xFFFFFFFF else attrs


def skip_reason(path: str, now=None):
    """Why this file must be left alone, or None if it is safe to sort."""
    name = os.path.basename(path)
    low = name.lower()
    ext = os.path.splitext(low)[1]
    if low in SKIP_NAMES or name.startswith(".") or name.startswith("~$"):
        return "system or temporary file"
    if ext in SKIP_EXTS:
        return "unfinished download or shortcut" if ext not in (".ini", ".db", ".sys", ".dll") \
            else "system file"
    attrs = _attributes(path)
    if attrs & (_HIDDEN | _SYSTEM):
        return "hidden or system file"
    if attrs & (_OFFLINE | _RECALL_ON_OPEN | _RECALL_ON_DATA):
        return "online-only OneDrive file (would trigger a download)"
    try:
        age = (now or time.time()) - os.path.getmtime(path)
    except OSError:
        return "cannot be read"
    if age < SETTLE_SECONDS:
        return "still being saved"
    return None


# A folder holding any of these is a code project or app: never sort inside it.
PROJECT_MARKERS = {".git", "package.json", "pyproject.toml", "requirements.txt",
                   "pom.xml", "build.gradle", "Cargo.toml", "go.mod", ".sln",
                   "node_modules", ".venv", "venv"}


def is_project_folder(folder: str) -> bool:
    try:
        names = set(os.listdir(folder))
    except OSError:
        return True
    if names & PROJECT_MARKERS:
        return True
    return any(n.endswith((".sln", ".csproj", ".xcodeproj")) for n in names)
