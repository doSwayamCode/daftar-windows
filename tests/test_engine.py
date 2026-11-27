import os
import sys
import time
from datetime import date

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from daftar import fields as F            # noqa: E402
from daftar import history                # noqa: E402
from daftar.doctypes import financial_year  # noqa: E402
from daftar.naming import is_unclear, safe_name  # noqa: E402
from daftar.planner import Planner        # noqa: E402
from daftar.readers import RuleReader, StatsReader, Vote, decide  # noqa: E402
from daftar.safety import is_project_folder, skip_reason  # noqa: E402
from samples import make_samples          # noqa: E402

CFG = {"date_position": "start", "currency_style": "symbol", "rename": "all", "local_ai": False}


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("DAFTAR_HOME", str(tmp_path / "home"))


# ------------------------------------------------------------- fields

@pytest.mark.parametrize("text,amount,sym", [
    ("Amount Payable Rs. 706.82", 706.82, "₹"),
    ("Grand Total: ₹ 1,23,456.50", 123456.50, "₹"),
    ("Subtotal Rs 900\nGST Rs 162\nTotal Rs 1,062", 1062, "₹"),
    ("Item Rs 289\nItem Rs 120\nOrder Total: Rs 444", 444, "₹"),
    ("Total due $12.99", 12.99, "$"),
    ("Net Pay: INR 35,400.00", 35400, "₹"),
    ("Total Amount (in ₹)\nTotal: 2,999.00", 2999, "₹"),
])
def test_amounts(text, amount, sym):
    f = F.find_amount(text)
    assert f and f.value == (amount, sym)


def test_amount_ignores_dates_and_ids():
    assert F.find_amount("Invoice No 20260314\nDate 14/03/2026") is None


@pytest.mark.parametrize("text,expected", [
    ("Bill Date: 14/03/2026", date(2026, 3, 14)),
    ("Invoice Date 05-Jan-2026", date(2026, 1, 5)),
    ("Dated 2026-02-22", date(2026, 2, 22)),
    ("Date of Journey: 18th April, 2026", date(2026, 4, 18)),
    ("Issued on March 9, 2026", date(2026, 3, 9)),
    ("Due Date 01/04/2026\nBill Date 14/03/2026", date(2026, 3, 14)),
])
def test_dates(text, expected):
    assert F.find_date(text).value == expected


def test_date_rejects_impossible():
    assert F.find_date("Ref 31/02/2026") is None


def test_month_only_date():
    v = F.find_date("Salary slip for the month of February 2026").value
    assert v == ("month", date(2026, 2, 1))


def test_indian_grouping():
    assert F.format_amount(123456.5, "₹") == "₹1,23,456.50"
    assert F.format_amount(2999.0, "₹") == "₹2,999"
    assert F.format_amount(599, "₹", "rs") == "Rs 599"
    assert F.format_amount(1234.5, "$") == "$1,234.50"


def test_sender():
    assert F.find_sender("Tax invoice\nSold by: Kapoor Traders Pvt Ltd\nGSTIN").value == "Kapoor Traders"
    assert F.find_sender("Zomato\nOrder summary").value == "Zomato"
    assert F.find_sender("BSES RAJDHANI POWER LIMITED\nbill").value == "BSES Rajdhani"


def test_financial_year():
    assert financial_year(2026, 3) == "FY 2025-26"
    assert financial_year(2026, 4) == "FY 2026-27"
    assert financial_year(2099, 12) == "FY 2099-00"


# ------------------------------------------------------------- naming

def test_safe_name():
    assert safe_name('Bill: "March"/April?', ".PDF") == "Bill March April.pdf"
    assert safe_name("CON", ".txt") == "File CON.txt"
    assert safe_name("x" * 300, ".pdf").endswith("x.pdf") and len(safe_name("x" * 300, ".pdf")) <= 124


@pytest.mark.parametrize("stem,unclear", [
    ("IMG_20260302_101530", True), ("scan0001", True), ("download (3)", True),
    ("Document(7)", True), ("WhatsApp Image 2026-03-01 at 10.15.22", True),
    ("3f2a9c1e-5b7d-4e8a-9c21-7d4e5f6a8b90", True), ("Screenshot 2026-03-08 211412", True),
    ("Airtel March bill", False), ("Priya resume", False),
])
def test_unclear_names(stem, unclear):
    assert is_unclear(stem) is unclear


# ------------------------------------------------------------- readers

def test_readers_agree_on_clear_bill():
    text = "Electricity bill\nConsumer No 123\nUnits consumed 210 kWh\nBill date 01/02/2026\nAmount payable Rs 1,500"
    votes = [RuleReader().read(text), StatsReader().read(text)]
    d = decide(votes)
    assert d.doc_type == "utility_bill" and d.sure


def test_disagreement_is_not_sure():
    rule = Vote("Rules", "receipt", 0.9)
    stats = Vote("Word statistics", "invoice", 0.8)
    assert not decide([rule, stats]).sure


def test_local_ai_can_veto_only_with_strong_evidence():
    rule = Vote("Rules", "receipt", 0.9)
    stats = Vote("Word statistics", "receipt", 0.9)
    weak = Vote("Local AI", "travel_ticket", 0.8, extra={"kind_hits": 1})
    strong = Vote("Local AI", "travel_ticket", 0.8, extra={"kind_hits": 2})
    assert decide([rule, stats, weak]).sure          # a small model's hunch is ignored
    assert not decide([rule, stats, strong]).sure    # clear evidence for another kind stops it


def test_ai_chooses_among_plausible_kinds():
    rule = Vote("Rules", "event", 0.55, extra={"ranked": [("event", 6), ("hotel_booking", 4)]})
    stats = Vote("Word statistics", "hotel_booking", 0.5)
    ai = Vote("Local AI", "event", 0.8, extra={"kind_hits": 1})
    d = decide([rule, stats, ai])
    assert d.sure and d.doc_type == "event"
    outsider = Vote("Local AI", "gst_invoice", 0.8, extra={"kind_hits": 0})
    assert not decide([rule, stats, outsider]).sure


def test_broken_local_ai_is_ignored():
    rule = Vote("Rules", "receipt", 0.9)
    stats = Vote("Word statistics", "receipt", 0.9)
    ai = Vote("Local AI", "error", 0.0)
    assert decide([rule, stats, ai]).sure


def test_learning_changes_stats_reader():
    text = "Mess fee hostel warden room allotment semester dues"
    before = StatsReader().read(text).doc_type
    after = StatsReader([("education", text)] * 3).read(text).doc_type
    assert after == "education" and before != "education" or before == "education"


# ------------------------------------------------------------- safety

def test_skip_rules(tmp_path):
    p = tmp_path / "movie.mp4.crdownload"
    p.write_bytes(b"x")
    assert skip_reason(str(p))
    fresh = tmp_path / "fresh.pdf"
    fresh.write_bytes(b"x")
    assert skip_reason(str(fresh)) == "still being saved"
    old = time.time() - 3600
    os.utime(fresh, (old, old))
    assert skip_reason(str(fresh)) is None
    assert skip_reason(str(tmp_path / "desktop.ini")) == "system or temporary file"


def test_project_folder(tmp_path):
    (tmp_path / "package.json").write_text("{}")
    assert is_project_folder(str(tmp_path))


# ------------------------------------------------------------- end to end

EXPECTED = {
    "scan0001.pdf": "Finance/FY 2025-26/Bills/2026-03-14 Airtel Bill ₹706.82.pdf",
    "download (3).pdf": "Finance/FY 2025-26/Bills/2026-01-05 BSES Rajdhani Bill ₹2,140.pdf",
    "Document(7).pdf": "Finance/FY 2025-26/Invoices/2026-02-22 Sharma Electronics GST Invoice ₹2,999.pdf",
    "e_ticket.pdf": "Travel/2026-04/2026-04-18 IRCTC Ticket New Delhi to Lucknow.pdf",
    "statement.pdf": "Finance/FY 2025-26/Bank Statements/2026-01-31 HDFC Bank Statement.pdf",
    "payslip.pdf": "Finance/FY 2025-26/Salary/2026-02 Acme Learning Salary Slip ₹35,400.pdf",
    "form16.pdf": "Finance/FY 2025-26/Tax/Form 16 AY 2026-27 Acme Learning.pdf",
    "result.pdf": "Education/2026-07-10 University of Delhi Marksheet.pdf",
    "notes.txt": "Documents/2026/notes.txt",
    "CV final final.docx": "Work/Aditi Rao Resume.docx",
    "IMG_4471.jpg": "Photos/2026-02/IMG_4471.jpg",
    "zoom_installer.exe": "Installers/zoom_installer.exe",
    "scan0001 (1).pdf": "_Duplicates/scan0001 (1).pdf",
}


def _rel(item, root):
    return os.path.relpath(item.dst, root).replace(os.sep, "/")


def test_plan_sample_folder(tmp_path):
    root = make_samples(str(tmp_path / "Downloads"))
    items = {i.name: i for i in Planner(CFG, use_ai=False).plan_folder(root)}
    for name, want in EXPECTED.items():
        assert _rel(items[name], root) == want, (name, items[name].why)
    assert items["movie.mp4.crdownload"].status == "skip"


def test_screenshot_receipt_needs_ocr(tmp_path):
    from daftar import ocr
    if ocr.backend_name() == "unavailable":
        pytest.skip("no OCR engine on this machine")
    root = make_samples(str(tmp_path / "Downloads"))
    it = Planner(CFG, use_ai=False).plan_file(
        os.path.join(root, "Screenshot 2026-03-08 211412.png"), root)
    assert _rel(it, root) == "Finance/FY 2025-26/Receipts/2026-03-08 Swiggy Receipt ₹444.png", it.why


def test_ambiguous_goes_to_not_sure(tmp_path):
    p = tmp_path / "mixed.txt"
    # Half a receipt, half a ticket: the readers should not be confident.
    p.write_text("Booking ID 8812\nPayment received\nPassenger name\nTransaction id 77\nseat")
    old = time.time() - 3600
    os.utime(p, (old, old))
    it = Planner(CFG, use_ai=False).plan_file(str(p), str(tmp_path))
    assert it.status == "not_sure", it.why
    assert "_Not sure" in it.dst


def test_rename_only_unclear_setting(tmp_path):
    root = make_samples(str(tmp_path / "Downloads"))
    os.rename(os.path.join(root, "statement.pdf"), os.path.join(root, "HDFC Jan.pdf"))
    cfg = dict(CFG, rename="unclear")
    items = {i.name: i for i in Planner(cfg, use_ai=False).plan_folder(root)}
    assert items["HDFC Jan.pdf"].new_name == "HDFC Jan.pdf"           # clear name kept
    assert items["scan0001.pdf"].new_name.startswith("2026-03-14 Airtel")  # unclear renamed


def test_date_at_end_setting(tmp_path):
    root = make_samples(str(tmp_path / "Downloads"))
    cfg = dict(CFG, date_position="end", currency_style="rs")
    it = Planner(cfg, use_ai=False).plan_file(os.path.join(root, "scan0001.pdf"), root)
    assert it.new_name == "Airtel Bill Rs 706.82 2026-03-14.pdf"


def test_apply_and_undo_roundtrip(tmp_path):
    root = make_samples(str(tmp_path / "Downloads"))
    before = sorted(os.listdir(root))
    items = Planner(CFG, use_ai=False).plan_folder(root)
    batch, done, failed = history.apply(items)
    assert batch and not failed and len(done) == sum(1 for i in items if i.moves)
    assert os.path.exists(os.path.join(root, *EXPECTED["scan0001.pdf"].split("/")))
    n, problems = history.undo()
    assert n == len(done) and not problems
    assert sorted(os.listdir(root)) == before      # every file back, every new folder gone


def test_never_overwrites(tmp_path):
    root = make_samples(str(tmp_path / "Downloads"))
    items = Planner(CFG, use_ai=False).plan_folder(root)
    target = next(i for i in items if i.name == "scan0001.pdf").dst
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w") as f:
        f.write("someone else's file")         # appears after the preview
    history.apply(items)
    with open(target) as f:
        assert f.read() == "someone else's file"
    assert os.path.exists(target.replace(".pdf", " (2).pdf"))


def test_already_sorted_copy_is_duplicate(tmp_path):
    root = make_samples(str(tmp_path / "Downloads"))
    history.apply(Planner(CFG, use_ai=False).plan_folder(root))
    sorted_bill = os.path.join(root, *EXPECTED["scan0001.pdf"].split("/"))
    again = os.path.join(root, "scan0001.pdf")
    with open(sorted_bill, "rb") as a, open(again, "wb") as b:
        b.write(a.read())
    old = time.time() - 3600
    os.utime(again, (old, old))
    it = {i.name: i for i in Planner(CFG, use_ai=False).plan_folder(root)}["scan0001.pdf"]
    assert it.status == "duplicate"


# ------------------------------------------------- unseen real-world texts

HARD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hard")


@pytest.mark.parametrize("name,want", [
    ("uber.txt", "Finance/FY 2025-26/Receipts/2026-03-12 Uber Receipt ₹312.45.txt"),
    ("oyo.txt", "Travel/2026-05/2026-05-10 OYO Booking ₹6,450.txt"),
    ("insurance.txt", "Finance/Insurance/2026-04-01 Star Health Insurance Policy ₹14,220.txt"),
    ("rent.txt", "Home/2026-06-01 Rent Agreement with Rajesh Gupta.txt"),
    ("aadhaar.txt", "Personal/IDs/Kavya Nair Aadhaar.txt"),      # no ID number, no birth date
    ("creditcard.txt", "Finance/FY 2025-26/Credit Cards/2026-02-18 ICICI Bank Credit Card Statement ₹23,418.60.txt"),
    ("jio.txt", "Finance/FY 2025-26/Bills/2026-02-22 Jio Bill ₹470.82.txt"),
    ("hindi_bill.txt", "Finance/FY 2025-26/Bills/2026-02-10 Bill ₹1,240.txt"),
    ("amazon.txt", "Finance/FY 2025-26/Invoices/2026-03-03 Amazon GST Invoice ₹1,299.txt"),
    ("agenda.txt", None),           # a plain document: filed, not renamed
    ("mixed.txt", "_Not sure/mixed.txt"),
])
def test_unseen_documents(tmp_path, name, want):
    import shutil
    p = tmp_path / name
    shutil.copy(os.path.join(HARD, name), p)
    old = time.time() - 3600
    os.utime(p, (old, old))
    it = Planner(CFG, use_ai=False).plan_file(str(p), str(tmp_path))
    if want is None:
        assert it.status == "sure" and it.new_name == name and "Documents" in it.dst, it.why
    else:
        assert _rel(it, str(tmp_path)) == want, it.why


def test_related_kinds_are_not_a_disagreement():
    rule = Vote("Rules", "gst_invoice", 0.9)
    stats = Vote("Word statistics", "gst_invoice", 0.9)
    ai = Vote("Local AI", "invoice", 0.8, extra={"kind_hits": 3})
    assert decide([rule, stats, ai]).sure
