"""Where Daftar keeps its settings, history and learned examples."""

import json
import os
import sys

DEFAULTS = {
    "date_position": "start",     # "start": 2026-03-14 Airtel Bill.pdf, "end": Airtel Bill 2026-03-14.pdf
    "currency_style": "symbol",   # "symbol": ₹599, "rs": Rs 599
    "rename": "all",              # "all", "unclear" (only names like IMG_2031), or "none"
    "builtin_ai": True,           # use Daftar's own AI once its model is downloaded
    "ai_model": "qwen2.5-1.5b",   # which built-in model (see brain.MODELS)
    "ai_mode": "smart",           # "smart": AI only where it adds something; "every": every document
    "local_ai": True,             # else use a local AI if one is running on this PC
    "local_ai_url": None,         # e.g. "http://127.0.0.1:5273" for Foundry Local
    "local_ai_model": None,
    "auto_sort": False,
    "ai_banner_hidden": False,
    "watch_folders": [],          # empty = the Downloads folder
}


def app_dir() -> str:
    if os.environ.get("DAFTAR_HOME"):
        d = os.environ["DAFTAR_HOME"]
    elif sys.platform == "win32":
        d = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Daftar")
    else:
        d = os.path.join(os.path.expanduser("~"), ".config", "daftar")
    os.makedirs(d, exist_ok=True)
    return d


def load() -> dict:
    s = dict(DEFAULTS)
    try:
        with open(os.path.join(app_dir(), "settings.json"), encoding="utf-8") as f:
            s.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return s


def save(s: dict):
    path = os.path.join(app_dir(), "settings.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=2, ensure_ascii=False)


def downloads_folder() -> str:
    """The real Downloads folder, even if the person moved it to another drive."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            import uuid

            class GUID(ctypes.Structure):
                _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                            ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

            u = uuid.UUID("{374DE290-123F-4565-9164-39C4925E467B}")   # FOLDERID_Downloads
            guid = GUID(u.fields[0], u.fields[1], u.fields[2],
                        (ctypes.c_ubyte * 8)(*u.bytes[8:]))
            out = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(
                    ctypes.byref(guid), 0, None, ctypes.byref(out)) == 0:
                path = out.value
                ctypes.windll.ole32.CoTaskMemFree(out)
                if path and os.path.isdir(path):
                    return path
        except Exception:
            pass
    return os.path.join(os.path.expanduser("~"), "Downloads")
