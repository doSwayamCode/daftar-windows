"""The AI path, tested with a pretend AI server that gives scripted answers
(including wrong ones) - so we know how Daftar treats a model that is
right, one that makes things up, and one that is broken."""

import json
import os
import sys
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from daftar.planner import Planner                 # noqa: E402
from daftar.readers import LocalAIReader, verify   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = {"date_position": "start", "currency_style": "symbol", "rename": "all",
       "ai_mode": "smart", "builtin_ai": False, "local_ai": False}

ANSWERS = {}       # file name -> the JSON the pretend model returns
CALLS = []


class FakeAI(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send({"data": [{"id": "fake-model"}]})

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        prompt = req["messages"][0]["content"]
        name = prompt.split("File name: ")[1].split("\n")[0]
        CALLS.append(name)
        ans = ANSWERS.get(name, {"label": "Document", "kind": "other",
                                 "sender": None, "date": None, "amount": None})
        if ans == "broken":
            self._send({"error": "boom"}, 500)
            return
        self._send({"choices": [{"message": {"content": json.dumps(ans)}}]})


@pytest.fixture(scope="module")
def server():
    srv = HTTPServer(("127.0.0.1", 0), FakeAI)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("DAFTAR_HOME", str(tmp_path / "home"))
    ANSWERS.clear()
    CALLS.clear()


def _plan(server, tmp_path, name, src_dir="unusual", cfg=CFG):
    import shutil
    p = tmp_path / name
    shutil.copy(os.path.join(HERE, src_dir, name), p)
    old = time.time() - 3600
    os.utime(p, (old, old))
    reader = LocalAIReader(server, timeout=10)
    assert reader.available
    it = Planner(cfg, ai_reader=reader).plan_file(str(p), str(tmp_path))
    return it, os.path.relpath(it.dst, tmp_path).replace(os.sep, "/")


# ------------------------------------------------------------ verify()

TEXT = open(os.path.join(HERE, "unusual", "prescription.txt"), encoding="utf-8").read()


def test_verify_keeps_what_the_text_confirms():
    v = verify({"label": "Doctor Prescription", "kind": "medical", "sender": "Apollo Clinic",
                "date": "2026-02-09", "amount": None}, TEXT, "medical")
    assert v["label"] == "Doctor Prescription" and v["grounded"]
    assert v["sender"] == "Apollo Clinic" and v["date"] == date(2026, 2, 9)
    assert not v["rejected"]


def test_verify_rejects_made_up_details():
    v = verify({"label": "Prescription", "kind": "medical", "sender": "Fortis Hospital",
                "date": "2026-02-10", "amount": 500}, TEXT, "medical")
    # 500 is in the text ("500 mg"), but not as money: it must not count.
    assert v["sender"] is None and v["date"] is None and v["amount"] is None
    assert set(v["rejected"]) == {"sender not in text", "date not in text", "amount not in text"}


def test_verify_rejects_label_with_unbacked_words():
    puc = open(os.path.join(HERE, "unusual", "puc.txt"), encoding="utf-8").read()
    assert verify({"label": "Vehicle RC"}, puc, "vehicle")["label"] is None
    assert verify({"label": "PUC Certificate"}, puc, "vehicle")["label"] == "PUC Certificate"


def test_verify_shortens_senders():
    v = verify({"sender": "Apollo Clinic, Sector 18 Noida"}, TEXT, "medical")
    assert v["sender"] == "Apollo Clinic"


def test_verify_rejects_ungrounded_label():
    v = verify({"label": "Car Insurance Policy", "kind": "insurance", "sender": None,
                "date": None, "amount": None}, TEXT, "insurance")
    assert v["label"] is None and not v["grounded"]


def test_verify_amount_formats():
    text = "Loan Amount: Rs. 18,00,000\nTotal Amount Paid: Rs 4,720.00"
    assert verify({"amount": 1800000}, text, "other")["amount"] == 1800000
    assert verify({"amount": 4720}, text, "other")["amount"] == 4720
    assert verify({"amount": 472}, text, "other")["amount"] is None


# ------------------------------------------------- planning with the AI

def test_ai_gives_precise_name_and_sender(server, tmp_path):
    ANSWERS["prescription.txt"] = {"label": "Doctor Prescription", "kind": "medical",
                                   "sender": "Apollo Clinic", "date": "2026-02-09", "amount": None}
    it, rel = _plan(server, tmp_path, "prescription.txt")
    assert rel == "Health/2026-02-09 Apollo Clinic Doctor Prescription.txt", it.why


def test_ai_settles_a_file_the_rules_were_unsure_about(server, tmp_path):
    ANSWERS["experience_letter.txt"] = {"label": "Internship Experience Letter", "kind": "work_letter",
                                        "sender": "Greenleaf Foods", "date": "2026-08-05", "amount": None}
    it, rel = _plan(server, tmp_path, "experience_letter.txt")
    assert it.status == "sure"
    assert rel == "Work/2026-08-05 Greenleaf Foods Internship Experience Letter.txt", it.why


def test_ai_names_a_document_of_no_known_kind(server, tmp_path):
    ANSWERS["hindi_notice.txt"] = {"label": "Water Supply Notice", "kind": "other",
                                   "sender": "दिल्ली जल बोर्ड", "date": None, "amount": None}
    it, rel = _plan(server, tmp_path, "hindi_notice.txt")
    # "Water Supply Notice" is not in the Hindi text, so the label is not
    # trusted and the file is not renamed from it.
    assert it.status in ("sure", "not_sure") and "Water Supply" not in rel


def test_made_up_details_never_reach_the_name(server, tmp_path):
    ANSWERS["warranty.txt"] = {"label": "Warranty Card", "kind": "warranty",
                               "sender": "LG Electronics", "date": "2025-10-19", "amount": 45000}
    it, rel = _plan(server, tmp_path, "warranty.txt")
    assert "LG" not in rel and "45" not in rel and "2025-10-19" not in rel
    assert rel == "Home/Warranties/2025-10-18 Samsung Warranty Card.txt", it.why
    assert any("does not confirm" in w for w in it.why)


def test_weak_ai_disagreement_does_not_unsort_a_clear_bill(server, tmp_path):
    ANSWERS["scan0001.pdf"] = {"label": "Bank Statement", "kind": "bank_statement",
                               "sender": "Airtel", "date": None, "amount": None}
    from samples import make_samples   # noqa
    root = make_samples(str(tmp_path / "d"))
    reader = LocalAIReader(server, timeout=10)
    it = Planner(dict(CFG, ai_mode="every"), ai_reader=reader).plan_file(
        os.path.join(root, "scan0001.pdf"), root)
    assert it.status == "sure" and "Airtel Bill" in it.new_name


def test_ai_cannot_call_a_menu_an_invoice(server, tmp_path):
    ANSWERS["restaurant_menu.txt"] = {"label": "GST Invoice", "kind": "gst_invoice",
                                      "sender": "Cafe Lota", "date": None, "amount": 320}
    it, rel = _plan(server, tmp_path, "restaurant_menu.txt")
    assert rel.startswith("Documents/") and "Invoice" not in rel, it.why


def test_broken_ai_falls_back_to_the_readers(server, tmp_path):
    ANSWERS["lab_report.txt"] = "broken"
    it, rel = _plan(server, tmp_path, "lab_report.txt")
    assert rel.startswith("Health/") and it.status == "sure"


def test_smart_mode_skips_the_ai_for_clear_bills(server, tmp_path):
    from samples import make_samples   # noqa
    root = make_samples(str(tmp_path / "d"))
    reader = LocalAIReader(server, timeout=10)
    Planner(CFG, ai_reader=reader).plan_file(os.path.join(root, "scan0001.pdf"), root)
    assert "scan0001.pdf" not in CALLS          # clear Airtel bill: no AI needed
    Planner(dict(CFG, ai_mode="every"), ai_reader=reader).plan_file(os.path.join(root, "scan0001.pdf"), root)
    assert "scan0001.pdf" in CALLS


def test_answers_are_remembered(server, tmp_path):
    from daftar.aicache import AICache
    ANSWERS["puc.txt"] = {"label": "PUC Certificate", "kind": "vehicle",
                          "sender": None, "date": "2026-01-05", "amount": None}
    reader = LocalAIReader(server, timeout=10, cache=AICache(str(tmp_path / "c.json")))
    text = open(os.path.join(HERE, "unusual", "puc.txt"), encoding="utf-8").read()
    reader.read(text, "puc.txt")
    reader.read(text, "puc.txt")
    assert CALLS.count("puc.txt") == 1
