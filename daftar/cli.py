"""Command-line Daftar, for testing and power users.

  daftar-cli preview  <folder>        show what would happen (moves nothing)
  daftar-cli sort     <folder> [-y]   sort it (asks first unless -y)
  daftar-cli undo                     undo the last sort
  daftar-cli why      <file>          explain how a file would be named
  daftar-cli doctor                   check OCR and local AI on this PC
"""

import argparse
import json
import os
import sys

from . import __version__, history, ocr
from . import settings as S
from .planner import Planner

ICON = {"sure": "OK  ", "not_sure": "??  ", "duplicate": "DUP ", "skip": "--  ", "keep": "    "}


def _out(s=""):
    try:
        print(s)
    except UnicodeEncodeError:   # old Windows consoles cannot show ₹
        print(s.encode("ascii", "replace").decode())


def _print_plan(items, root):
    for it in items:
        if it.status == "skip":
            _out(f"{ICON['skip']}{it.name}  (left alone: {it.reason})")
            continue
        rel = os.path.relpath(it.dst, root) if it.dst else it.name
        _out(f"{ICON[it.status]}{it.name}\n      -> {rel}   [{it.reason}]")
    counts = {k: sum(1 for i in items if i.status == k) for k in ICON}
    _out(f"\n{counts['sure']} sorted, {counts['not_sure']} not sure, "
         f"{counts['duplicate']} duplicates, {counts['skip']} left alone")


def main(argv=None):
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    p = argparse.ArgumentParser(prog="daftar-cli", description="Sort and rename files by what is inside them.")
    p.add_argument("--version", action="version", version=f"Daftar {__version__}")
    p.add_argument("--no-ai", action="store_true", help="do not use a local AI even if one is running")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("preview", "sort"):
        sp = sub.add_parser(name)
        sp.add_argument("folder", nargs="?", default=None, help="default: your Downloads folder")
        sp.add_argument("-y", "--yes", action="store_true")
        sp.add_argument("--json", action="store_true", help="machine-readable output")
    sub.add_parser("undo")
    w = sub.add_parser("why")
    w.add_argument("file")
    sub.add_parser("doctor")
    ai = sub.add_parser("ai", help="the built-in AI: status or download")
    ai.add_argument("action", choices=["status", "download"])
    ai.add_argument("model", nargs="?", default=None)
    a = p.parse_args(argv)

    cfg = S.load()
    if a.cmd == "doctor":
        pl = Planner(cfg, use_ai=not a.no_ai)
        _out(f"Daftar {__version__}")
        _out(f"OCR engine: {ocr.backend_name()}")
        _out(f"Local AI: {pl.ai_status}")
        _out(f"Settings and history: {S.app_dir()}")
        _out(f"Downloads folder: {S.downloads_folder()}")
        return 0
    if a.cmd == "ai":
        from . import brain
        key = a.model or cfg.get("ai_model") or brain.DEFAULT_MODEL
        if a.action == "download":
            last = [0]

            def show(done, total):
                pct = int(done * 100 / total) if total else 0
                if pct >= last[0] + 5:
                    last[0] = pct
                    _out(f"  {pct}%  ({done / 1e6:,.0f} of {total / 1e6:,.0f} MB)")
            _out(f"Downloading {brain.MODELS[key]['name']}\u2026")
            _out(f"Saved to {brain.download(key, progress=show)}")
            return 0
        _out(f"Model: {brain.MODELS[key]['name']} ({'downloaded' if brain.model_ready(key) else 'not downloaded'})")
        _out(f"Engine: {brain.server_binary() or 'missing'}")
        _out(f"Models folder: {brain.models_dir()}")
        return 0
    if a.cmd == "undo":
        n, problems = history.undo()
        _out(f"Put back {n} file(s).")
        for pr in problems:
            _out(f"  note: {pr}")
        return 0
    if a.cmd == "why":
        pl = Planner(cfg, use_ai=not a.no_ai)
        it = pl.plan_file(os.path.abspath(a.file), os.path.dirname(os.path.abspath(a.file)))
        _out(f"{it.name} -> {it.new_name}  ({it.status})")
        for line in it.why:
            _out(f"  {line}")
        return 0

    folder = os.path.abspath(a.folder or S.downloads_folder())
    if not os.path.isdir(folder):
        _out(f"No such folder: {folder}")
        return 2
    pl = Planner(cfg, use_ai=not a.no_ai)
    items = pl.plan_folder(folder)
    if a.json:
        _out(json.dumps([{"name": i.name, "status": i.status, "dst": i.dst,
                          "category": i.category, "reason": i.reason, "why": i.why}
                         for i in items], ensure_ascii=False, indent=1))
    else:
        _print_plan(items, folder)
    if a.cmd == "preview":
        return 0
    if not a.yes:
        if input("\nSort these files now? Everything can be undone. [y/N] ").strip().lower() != "y":
            _out("Nothing moved.")
            return 0
    batch, done, failed = history.apply(items)
    _out(f"Moved {len(done)} file(s).")
    for it, err in failed:
        _out(f"  could not move {it.name}: {err}")
    if batch:
        _out("Changed your mind? Run: daftar-cli undo")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
