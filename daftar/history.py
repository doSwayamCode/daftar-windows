"""Apply a plan, record every move, and undo it later.

Daftar never deletes anything. Every rename or move is written to a history
file before the next one happens, so even a crash halfway can be undone.
"""

import json
import os
import shutil
import time
from datetime import datetime

from .naming import unique_path
from .settings import app_dir


def _dir():
    d = os.path.join(app_dir(), "history")
    os.makedirs(d, exist_ok=True)
    return d


def apply(items, label="Sort"):
    """Move every item that should move. Returns (batch_id, done, failed)."""
    batch_id = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = os.path.join(_dir(), f"{batch_id}.json")
    record = {"id": batch_id, "label": label, "time": time.time(),
              "moves": [], "made_dirs": [], "undone": False}
    done, failed = [], []
    taken = set()
    for item in items:
        if not item.moves:
            continue
        src, dst = item.src, item.dst
        try:
            if not os.path.exists(src):
                raise FileNotFoundError("file is no longer there")
            folder = os.path.dirname(dst)
            _make_dirs(folder, record)
            if os.path.exists(dst):            # something appeared since the preview
                dst = unique_path(dst, taken)
            taken.add(dst.lower())
            shutil.move(src, dst)
            record["moves"].append({"from": src, "to": dst})
            _write(path, record)
            item.dst = dst
            done.append(item)
        except Exception as e:                 # e.g. the file is open in another app
            failed.append((item, _friendly(e)))
    if record["moves"]:
        _write(path, record)
    return (batch_id if record["moves"] else None), done, failed


def batches():
    """Every past batch, newest first."""
    out = []
    for name in sorted(os.listdir(_dir()), reverse=True):
        if name.endswith(".json"):
            try:
                with open(os.path.join(_dir(), name), encoding="utf-8") as f:
                    out.append(json.load(f))
            except (OSError, ValueError):
                continue
    return out


def last_undoable():
    return next((b for b in batches() if not b.get("undone") and b["moves"]), None)


def undo(batch_id=None):
    """Put every file in a batch back where it was. Returns (restored, problems)."""
    b = next((x for x in batches() if x["id"] == batch_id), None) if batch_id else last_undoable()
    if not b:
        return 0, ["Nothing to undo."]
    restored, problems = 0, []
    for mv in reversed(b["moves"]):
        src, dst = mv["from"], mv["to"]
        if not os.path.exists(dst):
            problems.append(f"{os.path.basename(dst)} was moved or renamed since, left as is")
            continue
        back = src
        if os.path.exists(back):
            back = unique_path(src, set())
            problems.append(f"{os.path.basename(src)} exists again; restored as {os.path.basename(back)}")
        try:
            os.makedirs(os.path.dirname(back), exist_ok=True)
            shutil.move(dst, back)
            restored += 1
        except Exception as e:
            problems.append(f"{os.path.basename(dst)}: {_friendly(e)}")
    # Remove only the folders Daftar itself made, and only if now empty.
    for d in sorted(b.get("made_dirs", []), key=len, reverse=True):
        try:
            os.rmdir(d)
        except OSError:
            pass
    b["undone"] = True
    _write(os.path.join(_dir(), f"{b['id']}.json"), b)
    return restored, problems


def file_map(limit=500):
    """Old name -> new place, for every move still in effect."""
    rows = []
    for b in batches():
        if b.get("undone"):
            continue
        for mv in b["moves"]:
            rows.append((b["time"], mv["from"], mv["to"]))
            if len(rows) >= limit:
                return rows
    return rows


def _make_dirs(folder, record):
    missing = []
    d = folder
    while d and not os.path.exists(d):
        missing.append(d)
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    os.makedirs(folder, exist_ok=True)
    record["made_dirs"].extend(reversed(missing))


def _write(path, record):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def _friendly(e):
    if isinstance(e, PermissionError):
        return "the file is open in another app or is protected"
    if isinstance(e, FileNotFoundError):
        return "the file is no longer there"
    return str(e) or type(e).__name__
