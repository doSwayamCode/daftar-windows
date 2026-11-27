"""Type-specific touches that make names read the way a person would write them.

  Form 16 AY 2026-27 Acme Learning.pdf      (not "Tax Document")
  2026-07-10 University of Delhi Marksheet  (not "Certificate")
  Aditi Rao Resume.docx                     (the person's own name)
  2026-04-18 IRCTC Ticket New Delhi to Lucknow
"""

import re
from dataclasses import dataclass

SMALL = {"of", "and", "the", "for", "in", "on", "at", "to", "by", "&"}


def title(s: str) -> str:
    words = s.strip().split()
    out = []
    for i, w in enumerate(words):
        lw = w.lower()
        if i and lw in SMALL:
            out.append(lw)
        elif w.isupper() and len(w) <= 4 and w.isalpha() and lw not in ("new", "road"):
            out.append(w)               # keep acronyms like IIT, SRCC, DU
        else:
            out.append(lw[:1].upper() + lw[1:])
    return " ".join(out)


@dataclass
class Details:
    label: str = None         # replaces the type's default label
    sender: str = None        # replaces / fills in the sender
    suffix: str = ""          # extra words at the end of the name
    fy: str = None            # financial year to file under, when the doc says
    drop_amount: bool = False
    name_without_date: bool = False


_AY = re.compile(r"assessment\s+year\s*[:\-]?\s*(20\d{2})\s*[-–/]\s*(\d{2,4})", re.I)


def tax(text):
    low = text.lower()
    if "form no. 16" in low or "form 16" in low:
        label = "Form 16"
    elif "26as" in low:
        label = "Form 26AS"
    elif "itr-v" in low or "itr v" in low or "acknowledgement" in low and "return" in low:
        label = "ITR Acknowledgement"
    elif "challan" in low:
        label = "Tax Challan"
    else:
        label = "Tax Document"
    d = Details(label=label)
    m = _AY.search(text)
    if m:
        start = int(m.group(1))
        d.suffix = f"AY {start}-{str(start + 1)[2:]}"
        # Assessment Year 2026-27 is about money earned in FY 2025-26.
        d.fy = f"FY {start - 1}-{str(start)[2:]}"
        d.name_without_date = True
    m = re.search(r"(?:name (?:and address )?of the employer|employer)\s*[:\-]\s*(.+)", text, re.I)
    if m:
        d.sender = _org(m.group(1))
    return d


_INSTITUTION = re.compile(
    r"^(?:.{0,40}\b(?:university|college|institute|school|board of|academy|iit|iim|nit)\b.{0,40})$", re.I)


def education(text):
    low = text.lower()
    if re.search(r"marks? ?sheet|statement of marks|grade card|sgpa|cgpa|marks obtained", low):
        label = "Marksheet"
    elif "admit card" in low or "hall ticket" in low:
        label = "Admit Card"
    elif "fee receipt" in low:
        label = "Fee Receipt"
    else:
        label = "Certificate"
    d = Details(label=label)
    for line in [ln.strip() for ln in text.splitlines() if ln.strip()][:8]:
        if _INSTITUTION.match(line) and not re.search(r"\d{3,}|:", line):
            d.sender = title(line)
            break
    return d


def resume(text):
    for line in [ln.strip() for ln in text.splitlines() if ln.strip()][:4]:
        words = line.split()
        if 2 <= len(words) <= 4 and all(w[:1].isupper() and w.replace(".", "").isalpha() for w in words) \
                and line.lower() not in ("curriculum vitae", "resume"):
            return Details(sender=title(line), name_without_date=True)
    return Details(name_without_date=True)


_ROUTE = re.compile(r"from\s*[:\-]?\s*([A-Za-z .]{3,30}?)\s*(?:\([A-Z]{2,5}\))?\s+to\s*[:\-]?\s*"
                    r"([A-Za-z .]{3,30}?)\s*(?:\([A-Z]{2,5}\)|$)", re.I | re.M)


def ticket(text):
    m = _ROUTE.search(text)
    if not m:
        return Details()
    a, b = (re.sub(r"\b(jn|jn\.|nr|junction)\b", "", x, flags=re.I).strip() for x in m.groups())
    if not a or not b:
        return Details()
    return Details(suffix=f"{title(a)} to {title(b)}", drop_amount=True)


def _org(s):
    s = re.split(r",|\s{2,}|\b(?:pvt|private|ltd|limited|llp)\b", s, flags=re.I)[0]
    s = s.strip(" .")
    return title(s) if 2 <= len(s) <= 40 else None


_ID_KINDS = [
    (r"aadhaar|unique identification authority", "Aadhaar"),
    (r"permanent account number", "PAN Card"),
    (r"passport", "Passport"),
    (r"driving licen[cs]e", "Driving Licence"),
    (r"election commission|elector", "Voter ID"),
]


def id_document(text):
    """ID cards: never put the ID number or date of birth in a file name."""
    low = text.lower()
    label = next((name for rx, name in _ID_KINDS if re.search(rx, low)), "ID Document")
    d = Details(label=label, name_without_date=True)
    m = re.search(r"^\s*name\s*[:\-]\s*([A-Za-z .]{3,40})$", text, re.I | re.M)
    if m:
        d.sender = title(m.group(1).strip())
        d.suffix = ""
    return d


def rent(text):
    m = re.search(r"([A-Z][a-z]+(?: [A-Z][a-z]+){0,2})\s*\(\s*(?i:landlord|lessor|licensor)", text)
    return Details(suffix=f"with {m.group(1)}" if m else "")


HOOKS = {"tax": tax, "education": education, "resume": resume, "travel_ticket": ticket,
         "id_document": id_document, "rent_agreement": rent}


def for_type(key, text) -> Details:
    hook = HOOKS.get(key)
    return hook(text) if hook else Details()


def join_sender_label(sender, label):
    """'HDFC Bank' + 'Bank Statement' -> 'HDFC Bank Statement'."""
    if not sender:
        return label
    s_words, l_words = sender.split(), label.split()
    if s_words and l_words and s_words[-1].lower() == l_words[0].lower():
        return " ".join(s_words + l_words[1:])
    if label.lower() in sender.lower():
        return sender
    return f"{sender} {label}"
