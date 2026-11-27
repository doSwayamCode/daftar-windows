"""The kinds of document Daftar recognises, and where each one is filed.

Each type lists keywords for the rules reader. A keyword's weight says how
strongly it points to that type: 3 = nearly proof on its own, 1 = a hint.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class DocType:
    key: str
    label: str              # word used in the new file name, e.g. "Bill"
    folder: str             # folder path under the sorting root
    keywords: dict = field(default_factory=dict)
    uses_amount: bool = True
    by_financial_year: bool = True   # Finance papers go under "FY 2025-26"


DOC_TYPES = [
    DocType("gst_invoice", "GST Invoice", "Finance/{fy}/Invoices", {
        "gstin": 3, "tax invoice": 3, "cgst": 3, "sgst": 3, "igst": 3,
        "hsn": 2, "sac": 1, "place of supply": 3, "taxable value": 2,
        "invoice no": 1, "invoice number": 1,
    }),
    DocType("invoice", "Invoice", "Finance/{fy}/Invoices", {
        "invoice": 2, "invoice no": 2, "invoice number": 2, "invoice date": 2,
        "bill to": 2, "billed to": 2, "amount due": 2, "subtotal": 1,
        "sold by": 1, "due date": 1,
    }),
    DocType("receipt", "Receipt", "Finance/{fy}/Receipts", {
        "receipt": 3, "payment received": 3, "payment successful": 3,
        "order id": 2, "order summary": 2, "thank you for your order": 3,
        "transaction id": 2, "upi ref": 2, "upi transaction": 2, "paid via": 2,
        "order total": 2, "item total": 1, "delivered": 1,
        "thanks for riding": 3, "trip fare": 3, "booking fee": 1, "ride": 1,
        "paid": 1, "payment": 1, "rasid": 2, "रसीद": 3,
    }),
    DocType("utility_bill", "Bill", "Finance/{fy}/Bills", {
        "electricity": 3, "units consumed": 3, "kwh": 3, "consumer no": 3,
        "ca no": 2, "meter": 2, "bill date": 2, "bill period": 2,
        "billing period": 2, "postpaid": 3, "broadband": 3, "data usage": 2,
        "plan": 1, "due date": 1, "amount payable": 1, "mobile number": 1,
        "water bill": 3, "gas bill": 3, "connection": 1,
        "बिल": 2, "विद्युत": 3, "बिजली": 3, "उपभोक्ता": 2,
    }),
    DocType("credit_card", "Credit Card Statement", "Finance/{fy}/Credit Cards", {
        "credit card statement": 3, "card statement": 2, "minimum amount due": 3,
        "total amount due": 2, "payment due date": 2, "credit limit": 3,
        "available credit": 3, "reward points": 2, "card number": 1,
    }),
    DocType("bank_statement", "Bank Statement", "Finance/{fy}/Bank Statements", {
        "statement of account": 3, "account statement": 3, "opening balance": 3,
        "closing balance": 3, "ifsc": 2, "withdrawal": 2, "deposit": 1,
        "cheque": 1, "narration": 3, "value date": 2, "account number": 1,
    }, uses_amount=False),
    DocType("salary_slip", "Salary Slip", "Finance/{fy}/Salary", {
        "salary slip": 3, "payslip": 3, "pay slip": 3, "net pay": 3,
        "gross earnings": 3, "basic": 1, "hra": 2, "house rent allowance": 2,
        "provident fund": 2, "deductions": 1, "employee code": 2,
        "employee id": 1, "professional tax": 2, "earnings": 1,
    }),
    DocType("tax", "Tax Document", "Finance/{fy}/Tax", {
        "form 16": 3, "form no. 16": 3, "26as": 3, "income tax return": 3,
        "itr-": 2, "itr v": 3, "assessment year": 3, "tds": 2,
        "tax deducted": 2, "acknowledgement number": 2, "e-filing": 2,
        "pan of the employee": 3, "tan of the deductor": 3,
    }, uses_amount=False),
    DocType("insurance", "Insurance Policy", "Finance/Insurance", {
        "policy number": 3, "policy no": 3, "sum insured": 3, "sum assured": 3,
        "premium": 2, "policyholder": 3, "policy holder": 3, "insured": 1,
        "nominee": 2, "policy period": 2, "insurance": 2,
    }, by_financial_year=False),
    DocType("travel_ticket", "Ticket", "Travel/{ym}", {
        "pnr": 3, "irctc": 3, "e-ticket": 3, "boarding": 2, "boarding pass": 3,
        "departure": 2, "arrival": 1, "passenger": 2, "seat": 1, "coach": 2,
        "berth": 3, "train no": 3, "flight": 2, "gate": 1, "bus": 1,
        "journey": 2, "itinerary": 2, "quota": 1,
    }, by_financial_year=False),
    DocType("hotel_booking", "Booking", "Travel/{ym}", {
        "check-in": 3, "check in": 2, "check-out": 3, "check out": 2,
        "booking id": 2, "booking confirmed": 3, "hotel": 2, "guests": 2,
        "room type": 3, "nights": 2, "stay": 1,
    }, by_financial_year=False),
    DocType("rent_agreement", "Rent Agreement", "Home", {
        "rent agreement": 3, "rental agreement": 3, "lease agreement": 3,
        "landlord": 3, "tenant": 3, "lessor": 3, "lessee": 3,
        "monthly rent": 3, "security deposit": 2, "premises": 2,
    }, uses_amount=False, by_financial_year=False),
    DocType("education", "Certificate", "Education", {
        "marksheet": 3, "mark sheet": 3, "grade card": 3, "statement of marks": 3,
        "this is to certify": 3, "certificate": 2, "university": 2,
        "semester": 2, "cgpa": 3, "sgpa": 3, "roll no": 2, "enrolment": 1,
        "examination": 2, "college": 1, "circular": 2, "notice board": 2,
        "all students": 2, "principal": 1,
    }, uses_amount=False, by_financial_year=False),
    DocType("resume", "Resume", "Work", {
        "curriculum vitae": 3, "resume": 2, "work experience": 2,
        "experience": 1, "education": 1, "skills": 2, "projects": 1,
        "linkedin": 2, "internship": 1, "achievements": 1,
    }, uses_amount=False, by_financial_year=False),
    DocType("id_document", "ID Document", "Personal/IDs", {
        "aadhaar": 3, "unique identification authority": 3,
        "permanent account number": 3, "government of india": 2,
        "income tax department": 1, "passport": 2, "driving licence": 3,
        "driving license": 3, "election commission": 3, "voter": 2,
        "date of birth": 1, "dob": 1,
    }, uses_amount=False, by_financial_year=False),
    # ---- Kinds added with the built-in AI. The rules know a little about
    # each; the AI gives every file its own precise label ("Blood Test
    # Report", "Internship Offer Letter") within these folders.
    DocType("medical", "Medical Record", "Health", {
        "prescription": 3, "rx": 1, "diagnosis": 2, "patient": 2, "mbbs": 3,
        "haemoglobin": 3, "hemoglobin": 3, "reference range": 3, "test report": 2,
        "lab report": 3, "pathology": 3, "pathlabs": 3, "discharge summary": 3,
        "date of admission": 3, "vaccination": 3, "vaccine": 2, "clinic": 2,
        "hospital": 2, "dosage": 2, "tab.": 1, "opd": 2, "uhid": 3,
        "doctor": 1, "report status": 2, "sample collected": 3,
    }, uses_amount=False, by_financial_year=False),
    DocType("work_letter", "Letter", "Work", {
        "offer letter": 3, "pleased to offer": 3, "appointment letter": 3,
        "experience letter": 3, "relieving letter": 3, "date of joining": 3,
        "joining date": 3, "stipend": 2, "to whomsoever it may concern": 2,
        "no objection certificate": 3, "worked with": 2, "designation": 1,
        "internship": 1, "hr team": 2, "authorised signatory": 1,
    }, uses_amount=False, by_financial_year=False),
    DocType("investment", "Investment Statement", "Finance/{fy}/Investments", {
        "mutual fund": 3, "folio": 3, "nav": 2, "sip": 2, "demat": 3,
        "holding statement": 3, "consolidated account statement": 3, "isin": 3,
        "dp id": 3, "units": 1, "scheme": 1, "market value": 2, "cams": 2, "kfintech": 2,
    }, uses_amount=False),
    DocType("loan", "Loan Document", "Finance/Loans", {
        "loan account": 3, "sanction letter": 3, "sanctioned": 2, "emi": 3,
        "rate of interest": 2, "tenure": 2, "repayment schedule": 3,
        "loan amount": 3, "disbursement": 2, "moratorium": 3, "principal": 1,
    }, uses_amount=False, by_financial_year=False),
    DocType("government", "Government Document", "Personal/Government", {
        "passport seva": 3, "vfs": 3, "visa": 3, "visa application": 3,
        "application reference": 2, "appointment confirmation": 2,
        "domicile certificate": 3, "income certificate": 3, "birth certificate": 3,
        "ration card": 3, "e-district": 3, "embassy": 3, "consulate": 3,
    }, uses_amount=False, by_financial_year=False),
    DocType("vehicle", "Vehicle Document", "Personal/Vehicle", {
        "registration certificate": 3, "vehicle no": 3, "chassis": 3, "engine no": 3,
        "puc": 3, "pollution under control": 3, "rto": 3, "fastag": 3,
        "two wheeler": 2, "four wheeler": 2, "motor vehicle": 2,
    }, uses_amount=False, by_financial_year=False),
    DocType("warranty", "Warranty", "Home/Warranties", {
        "warranty": 3, "warranty card": 3, "guarantee": 2, "serial number": 2,
        "model no": 2, "user manual": 3, "instruction manual": 3,
        "date of purchase": 2, "service center": 2, "compressor": 1,
    }, uses_amount=False, by_financial_year=False),
    DocType("event", "Invitation", "Personal/Events", {
        "cordially invite": 3, "invitation": 2, "wedding": 3, "reception": 2,
        "rsvp": 3, "venue": 2, "save the date": 3, "bookmyshow": 3,
        "concert": 3, "show time": 3, "tour": 1, "ticket(s)": 2, "event": 1,
    }, uses_amount=False, by_financial_year=False),
    DocType("property", "Property Document", "Home", {
        "property tax": 3, "property id": 3, "maintenance charges": 3, "society": 2,
        "flat no": 2, "sale deed": 3, "khasra": 3, "mutation": 2,
        "municipal corporation": 2, "owner": 1,
    }, by_financial_year=False),
]

# Kinds where the AI's own label is used in the name (it is more precise
# than the generic one: "Blood Test Report" rather than "Medical Record").
OPEN_LABEL_KINDS = {"medical", "work_letter", "investment", "loan", "government",
                    "vehicle", "warranty", "event", "property", "education", "other"}

BY_KEY = {t.key: t for t in DOC_TYPES}
OTHER = "other"


# Files sorted by what they are, not by what they say.
EXTENSION_GROUPS = {
    "Installers": {".exe", ".msi", ".msix", ".appx", ".dmg", ".apk"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".tgz"},
    "Videos": {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".3gp"},
    "Audio": {".mp3", ".m4a", ".wav", ".aac", ".ogg", ".opus", ".flac", ".amr"},
    "Spreadsheets": {".xlsx", ".xls", ".csv", ".ods"},
    "Presentations": {".pptx", ".ppt", ".key", ".odp"},
    "Code": {".py", ".js", ".ts", ".java", ".c", ".cpp", ".ipynb", ".html",
             ".css", ".json", ".sql", ".sh", ".bat", ".ps1"},
}

DOCUMENT_EXTS = {".pdf", ".docx", ".txt", ".rtf", ".odt", ".md"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".heic"}
# Text we can still try to read and classify even though they also have a group.
READABLE_GROUP_EXTS = {".xlsx", ".pptx", ".csv"}


def financial_year(year: int, month: int) -> str:
    """Indian financial year runs April to March: Mar 2026 -> FY 2025-26."""
    start = year if month >= 4 else year - 1
    return f"FY {start}-{(start + 1) % 100:02d}"
