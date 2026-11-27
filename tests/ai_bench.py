"""Benchmark a real built-in AI model: accuracy and speed.

Runs on GitHub's Windows machines (see .github/workflows/ai-bench.yml):
  python tests/ai_bench.py qwen2.5-1.5b

Needs DAFTAR_LLAMA_SERVER (path to llama-server.exe) and the model already
downloaded into DAFTAR_MODELS. Prints a table and writes it to the GitHub
run summary.
"""

import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from daftar import brain                       # noqa: E402
from daftar.aicache import AICache             # noqa: E402
from daftar.planner import Planner             # noqa: E402
from daftar.readers import LocalAIReader       # noqa: E402

# What a good result looks like for documents the rules alone handle badly.
EXPECT = {
    "prescription.txt": {"folder": ["Health"], "any": ["Prescription"], "sender": "Apollo"},
    "lab_report.txt": {"folder": ["Health"], "any": ["Blood", "CBC", "Lab", "Test"], "sender": "Lal"},
    "offer_letter.txt": {"folder": ["Work"], "any": ["Offer"], "sender": "Brightpath"},
    "wedding_invite.txt": {"folder": ["Personal/Events"], "any": ["Wedding"]},
    "visa_appointment.txt": {"folder": ["Personal/Government", "Travel"], "any": ["Visa"], "sender": "VFS"},
    "mutual_fund.txt": {"folder": ["Finance/FY 2025-26/Investments", "Finance/FY 2026-27/Investments"],
                        "any": ["Mutual", "Fund", "Account Statement", "Consolidated", "CAS"]},
    "puc.txt": {"folder": ["Personal/Vehicle"], "any": ["PUC", "Pollution"]},
    "warranty.txt": {"folder": ["Home/Warranties"], "any": ["Warranty"], "sender": "Samsung"},
    "event_ticket.txt": {"folder": ["Personal/Events"], "any": ["Ticket", "Concert", "Booking"],
                         "sender": "BookMyShow"},
    "loan_sanction.txt": {"folder": ["Finance/Loans"], "any": ["Loan"], "sender": "Credila"},
    "property_tax.txt": {"folder": ["Home"], "any": ["Property Tax"], "sender": "Municipal"},
    "college_circular.txt": {"folder": ["Education"], "any": ["Notice", "Circular"], "sender": "Shri Ram"},
    "hindi_notice.txt": {"folder": ["Documents", "_Not sure", "Home", "Personal/Government"]},
    "restaurant_menu.txt": {"folder": ["Documents"], "any": ["Menu"]},
    "gym_membership.txt": {"folder": ["Finance/FY 2025-26/Receipts"], "any": ["Receipt", "Membership"],
                           "sender": "cult"},
    "discharge_summary.txt": {"folder": ["Health"], "any": ["Discharge"], "sender": "Max"},
    "experience_letter.txt": {"folder": ["Work"], "any": ["Experience"], "sender": "Greenleaf"},
}
CFG = {"date_position": "start", "currency_style": "symbol", "rename": "all",
       "builtin_ai": False, "local_ai": False}


def score(rel, exp):
    folder = os.path.dirname(rel)
    ok_folder = any(folder == f or folder.startswith(f + "/") for f in exp["folder"])
    name = os.path.basename(rel).lower()
    ok_name = True if "any" not in exp else any(w.lower() in name for w in exp["any"])
    ok_sender = True if "sender" not in exp else exp["sender"].lower() in name
    return ok_folder, ok_name, ok_sender


def copy_set(src, dst):
    os.makedirs(dst, exist_ok=True)
    for n in os.listdir(src):
        if os.path.isfile(os.path.join(src, n)):
            shutil.copy(os.path.join(src, n), os.path.join(dst, n))
            old = time.time() - 3600
            os.utime(os.path.join(dst, n), (old, old))
    return dst


RAW = {}


def plan(folder, reader, mode):
    cfg = dict(CFG, ai_mode=mode)
    p = Planner(cfg, ai_reader=reader) if reader else Planner(cfg, use_ai=False)
    t0 = time.time()
    items = p.plan_folder(folder)
    for i in items:
        if i.ai_answer:
            RAW[i.name] = i.ai_answer
    return {i.name: os.path.relpath(i.dst, folder).replace(os.sep, "/") for i in items if i.dst}, \
        time.time() - t0


def main():
    key = sys.argv[1] if len(sys.argv) > 1 else brain.DEFAULT_MODEL
    os.environ["DAFTAR_HOME"] = tempfile.mkdtemp()
    b = brain.Brain(key)
    t0 = time.time()
    if not b.start(wait=600):
        print("Could not start the AI:", b.error)
        log = os.path.join(brain.models_dir(), "llama-server.log")
        if os.path.exists(log):
            print(open(log, encoding="utf-8", errors="replace").read()[-3000:])
        sys.exit(1)
    load_s = time.time() - t0
    reader = LocalAIReader(b.url, model=key, timeout=300)
    work = tempfile.mkdtemp()
    unusual = copy_set(os.path.join(HERE, "unusual"), os.path.join(work, "unusual"))

    base, _ = plan(unusual, None, "smart")
    # A fresh, empty memory for each run so every answer is a real model call.
    reader.cache = None
    smart, smart_s = plan(unusual, reader, "smart")
    raw = RAW.copy()

    rows, tot = [], {"base": [0, 0, 0], "ai": [0, 0, 0]}
    for name, exp in EXPECT.items():
        b_ok, a_ok = score(base[name], exp), score(smart[name], exp)
        for i in range(3):
            tot["base"][i] += b_ok[i]
            tot["ai"][i] += a_ok[i]
        rows.append((name, base[name], smart[name], a_ok))

    # Known documents: make sure the AI does not make them worse.
    known = copy_set(os.path.join(HERE, "hard"), os.path.join(work, "hard"))
    from samples import make_samples
    make_samples(known)
    kb, _ = plan(known, None, "smart")
    every, every_s = plan(known, reader, "every")
    changed = [(n, kb[n], every[n]) for n in kb if kb[n] != every.get(n)]
    b.stop()

    n = len(EXPECT)
    out = [f"## Built-in AI benchmark: `{key}`", "",
           f"Model load: {load_s:.0f}s. Unusual documents: {n} files in {smart_s:.0f}s "
           f"({smart_s / n:.1f}s per file, smart mode). Known documents, AI on every file: "
           f"{len(kb)} files in {every_s:.0f}s ({every_s / max(len(kb), 1):.1f}s per file).", "",
           "| | Right folder | Precise name | Sender in name |", "|---|---|---|---|",
           f"| Rules only | {tot['base'][0]}/{n} | {tot['base'][1]}/{n} | {tot['base'][2]}/{n} |",
           f"| With AI | **{tot['ai'][0]}/{n}** | **{tot['ai'][1]}/{n}** | **{tot['ai'][2]}/{n}** |", "",
           "| File | Rules only | With AI | ok? | AI said (before checks) |", "|---|---|---|---|---|"]
    for name, b_rel, a_rel, ok in rows:
        r = raw.get(name, {})
        said = f"{r.get('kind')} / {r.get('label')} / {r.get('sender')} / {r.get('date')}" if r else "not asked"
        out.append(f"| {name} | {b_rel} | {a_rel} | {'✓' if all(ok) else '✗ ' + ','.join(x for x, o in zip(('folder', 'name', 'sender'), ok) if not o)} | {said} |")
    out += ["", f"Known documents changed by the AI: {len(changed)} of {len(kb)}"]
    for name, before, after in changed:
        out.append(f"- {name}: `{before}` → `{after}`")
    report = "\n".join(out)
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(report + "\n\n")
    with open(os.path.join(os.environ.get("RUNNER_TEMP", work), f"bench-{key}.json"), "w") as f:
        json.dump({"key": key, "totals": tot, "n": n, "sec_per_file": smart_s / n,
                   "every_sec_per_file": every_s / max(len(kb), 1), "load_s": load_s,
                   "changed_known": len(changed)}, f)


if __name__ == "__main__":
    main()
