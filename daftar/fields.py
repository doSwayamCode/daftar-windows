"""Pull sender, amount and date out of a document's text.

Every finder returns the value plus the line it came from, so the app can
show "Why this name?" with the exact evidence.
"""

import re
from dataclasses import dataclass
from datetime import date

# ---------------------------------------------------------------- amounts

CURRENCIES = {
    "₹": "₹", "rs": "₹", "rs.": "₹", "inr": "₹", "rupees": "₹",
    "$": "$", "usd": "$", "us$": "$",
    "€": "€", "eur": "€",
    "£": "£", "gbp": "£",
}

_NUM = r"(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"
_CUR = r"(₹|rs\.?|inr|rupees|us\$|usd|\$|€|eur|£|gbp)"
AMOUNT_RE = re.compile(
    rf"{_CUR}\s*:?\s*{_NUM}|{_NUM}\s*(₹|inr|rupees|usd|eur|gbp)\b", re.IGNORECASE)
BARE_NUM_RE = re.compile(rf"(?<![\w/.-]){_NUM}(?![\w/-])")

# Lines that name the amount that matters, strongest first.
TOTAL_WORDS = [
    "grand total", "total amount payable", "amount payable", "net payable",
    "net pay", "net salary", "total amount", "amount due", "total due",
    "invoice total", "order total", "amount paid", "total paid",
    "net amount", "total fare", "total", "amount", "premium",
]


@dataclass
class Found:
    value: object
    evidence: str   # the line it was read from


def _to_number(s: str) -> float:
    return float(s.replace(",", ""))


def find_amount(text: str):
    """Best guess at the document's main amount, as (number, symbol)."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    best = None   # (rank, -position, amount, symbol, line)
    for i, line in enumerate(lines):
        low = line.lower()
        rank = None
        for r, word in enumerate(TOTAL_WORDS):
            if word in low:
                rank = len(TOTAL_WORDS) - r
                break
        if "sub total" in low or "subtotal" in low:
            rank = 1
        candidates = []
        for m in AMOUNT_RE.finditer(line):
            cur = (m.group(1) or m.group(4) or "").lower()
            num = m.group(2) or m.group(3)
            candidates.append((_to_number(num), CURRENCIES.get(cur, "₹")))
        if not candidates and rank is not None:
            # "Total: 1,234.00" with the currency only in a column header.
            # Take the number after the keyword, ignoring dates and ids.
            after = low.split(next(w for w in TOTAL_WORDS + ["total"] if w in low), 1)[-1]
            for m in BARE_NUM_RE.finditer(after):
                n = _to_number(m.group(1))
                if "." in m.group(1) or "," in m.group(1) or n >= 10:
                    candidates.append((n, None))
        if not candidates:
            continue
        amount, sym = max(candidates)
        if amount <= 0 or amount > 1e8:
            continue
        # Labelled lines: strongest label wins, then the later line (a grand
        # total sits below item totals). Unlabelled: the biggest amount.
        key = (rank or 0, amount if rank is None else i)
        if best is None or key > best[0]:
            best = (key, amount, sym, line)
    if best is None:
        return None
    _, amount, sym, line = best
    if sym is None:
        sym = "₹" if re.search(r"₹|\brs\b|inr|rupee", text, re.I) else (
            "$" if "$" in text else "₹")
    return Found((amount, sym), line)


def format_amount(amount: float, symbol: str, style: str = "symbol") -> str:
    """₹1,234.50 -> '₹1,234.50'; whole numbers drop the paise.

    style 'rs' writes 'Rs 1234' for people who dislike symbols in names.
    Uses Indian digit grouping (1,23,456) for rupees.
    """
    whole = abs(amount - round(amount)) < 0.005
    n = f"{amount:.0f}" if whole else f"{amount:.2f}"
    if symbol == "₹":
        n = _indian_grouping(n)
    else:
        intpart, _, frac = n.partition(".")
        n = f"{int(intpart):,}" + (f".{frac}" if frac else "")
    if style == "rs" and symbol == "₹":
        return f"Rs {n}"
    return f"{symbol}{n}"


def _indian_grouping(n: str) -> str:
    intpart, _, frac = n.partition(".")
    if len(intpart) > 3:
        head, tail = intpart[:-3], intpart[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        intpart = ",".join(groups + [tail])
    return intpart + (f".{frac}" if frac else "")


# ------------------------------------------------------------------ dates

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun",
     "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
MONTHS.update({"sept": 9, "june": 6, "july": 7})
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"

DATE_PATTERNS = [
    # 2026-03-14
    (re.compile(r"\b(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b"), "ymd"),
    # 14/03/2026, 14-03-26, 14.03.2026 (India writes day first)
    (re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](20\d{2}|\d{2})\b"), "dmy"),
    # 14 Mar 2026, 14-Mar-2026, 14th March, 2026
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[\s\-]+{_MON}[\s\-,']+(20\d{{2}}|\d{{2}})\b", re.I), "dMy"),
    # March 14, 2026 / Mar 14 2026
    (re.compile(rf"\b{_MON}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d{{2}})\b", re.I), "Mdy"),
]
MONTH_YEAR_RE = re.compile(rf"\b{_MON}[\s\-,']+(20\d{{2}})\b", re.I)

# Words that mark the date that matters, strongest first.
DATE_WORDS = [
    "invoice date", "bill date", "date of issue", "issue date", "statement date",
    "order date", "date of journey", "journey date", "departure", "check-in",
    "payment date", "transaction date", "dated", "date",
]


def _mk(y: int, m: int, d: int):
    if y < 100:
        y += 2000
    try:
        dt = date(y, m, d)
    except ValueError:
        return None
    if not (2000 <= dt.year <= date.today().year + 1):
        return None
    return dt


def _dates_in(line: str):
    out = []
    for rx, kind in DATE_PATTERNS:
        for m in rx.finditer(line):
            g = m.groups()
            if kind == "ymd":
                dt = _mk(int(g[0]), int(g[1]), int(g[2]))
            elif kind == "dmy":
                dt = _mk(int(g[2]), int(g[1]), int(g[0]))
            elif kind == "dMy":
                dt = _mk(int(g[2]), MONTHS[g[1][:3].lower()] if g[1][:4].lower() != "sept" else 9, int(g[0]))
            else:
                dt = _mk(int(g[2]), MONTHS[g[0][:3].lower()], int(g[1]))
            if dt:
                out.append((m.start(), dt))
    return [d for _, d in sorted(out)]


def find_date(text: str):
    """The document's own date (not today's), as a Found(date, line)."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    labelled, first = None, None
    for i, line in enumerate(lines):
        found = _dates_in(line)
        low = line.lower()
        # A label on one line and the date on the next is common in PDFs.
        if not found and i + 1 < len(lines) and any(w in low for w in DATE_WORDS[:-1]):
            nxt = _dates_in(lines[i + 1])
            if nxt:
                found, line = nxt, f"{line} {lines[i + 1]}"
        if not found:
            continue
        if first is None:
            first = Found(found[0], line)
        for r, word in enumerate(DATE_WORDS):
            if word in low:
                rank = len(DATE_WORDS) - r
                if labelled is None or rank > labelled[0]:
                    labelled = (rank, Found(found[0], line))
                break
    if labelled:
        return labelled[1]
    if first:
        return first
    # "Salary slip for March 2026": a month with no day.
    for line in lines:
        m = MONTH_YEAR_RE.search(line)
        if m:
            dt = _mk(int(m.group(2)), MONTHS[m.group(1)[:3].lower()], 1)
            if dt:
                return Found(("month", dt), line)
    return None


# ----------------------------------------------------------------- sender

# Common Indian senders, written the way they should appear in a file name.
KNOWN_SENDERS = [
    "Airtel", "Jio", "Vodafone Idea", "Vi", "BSNL", "ACT Fibernet", "Hathway",
    "Tata Play", "BSES Rajdhani", "BSES Yamuna", "BSES", "Tata Power",
    "Adani Electricity", "MSEDCL", "BESCOM", "TNEB", "CESC", "Indraprastha Gas",
    "Mahanagar Gas", "Delhi Jal Board",
    "Amazon", "Flipkart", "Myntra", "Meesho", "Nykaa", "Ajio", "Tata CLiQ",
    "BigBasket", "Blinkit", "Zepto", "Swiggy", "Zomato", "Dunzo", "JioMart",
    "Croma", "Reliance Digital", "Lenskart", "Urban Company", "Decathlon",
    "IRCTC", "IndiGo", "Air India", "Vistara", "SpiceJet", "Akasa Air",
    "MakeMyTrip", "Goibibo", "Cleartrip", "EaseMyTrip", "ixigo", "redBus",
    "Uber", "Ola", "Rapido", "OYO", "Airbnb", "Booking.com", "Agoda",
    "Paytm", "PhonePe", "Google Pay", "CRED", "Razorpay",
    "HDFC Bank", "ICICI Bank", "State Bank of India", "SBI", "Axis Bank",
    "Kotak Mahindra Bank", "Kotak", "Yes Bank", "IndusInd Bank", "Bank of Baroda",
    "Punjab National Bank", "Canara Bank", "Union Bank", "IDFC First Bank",
    "AU Small Finance Bank",
    "LIC", "Star Health", "HDFC Ergo", "ICICI Lombard", "Niva Bupa",
    "Care Health", "Bajaj Allianz", "Tata AIG", "Max Life", "SBI Life",
    "Netflix", "Spotify", "YouTube", "Disney+ Hotstar", "JioCinema",
    "Amazon Prime", "Apple", "Google", "Microsoft", "Adobe", "Canva",
    "Zerodha", "Groww", "Upstox", "Income Tax Department", "UIDAI",
    "Samsung", "LG", "Sony", "Whirlpool", "Voltas", "Philips", "Bosch", "Godrej",
    "Havells", "HP", "Dell", "Lenovo", "Asus", "Acer", "Xiaomi", "OnePlus",
    "Realme", "Vivo", "Oppo", "boAt", "Titan", "Vijay Sales", "BookMyShow",
    "Paytm Insider", "District", "cult.fit", "Apollo Clinic", "Apollo Hospitals",
    "Apollo Pharmacy", "Apollo", "Practo", "1mg", "PharmEasy",
    "Dr Lal PathLabs", "Metropolis", "Thyrocare", "VFS Global", "BLS International",
]
_SENDER_RX = [(s, re.compile(rf"(?<![A-Za-z]){re.escape(s)}(?![A-Za-z])", re.I))
              for s in sorted(KNOWN_SENDERS, key=len, reverse=True)]
# Too short or too generic to trust unless they appear near the top.
_WEAK = {"Vi", "SBI", "Ola", "LIC", "Apple", "Google", "Microsoft", "Amazon", "LG", "HP",
         "District", "Apollo", "Titan", "Vivo"}

LABEL_RE = re.compile(
    r"^(?:from|sold by|billed by|issued by|seller|merchant|vendor|company|"
    r"employer|bank|biller|operator|service provider|airline|hotel)\s*[:\-]\s*(.+)$", re.I)
COMPANY_RE = re.compile(
    r"^([A-Z][A-Za-z0-9&.,' \-]{2,60}?)\s+(?:pvt\.?\s*ltd\.?|private limited|limited|ltd\.?|llp|inc\.?)\b",
    re.I)


def find_sender(text: str):
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    top = "\n".join(lines[:12])
    # The brand nearest the top of the page is the issuer; a dealer or
    # payment app mentioned lower down is not. Longest name wins a tie.
    hits = [(m.start(), -len(name), name, m.group(0))
            for name, rx in _SENDER_RX for m in [rx.search(top)] if m]
    if hits:
        _, _, name, matched = min(hits)
        return Found(name, _line_of(lines, matched))
    for line in lines[:40]:
        m = LABEL_RE.match(line)
        if m:
            name = _clean_company(m.group(1))
            if name:
                return Found(name, line)
    for line in lines[:15]:
        m = COMPANY_RE.match(line)
        if m:
            name = _clean_company(m.group(1))
            if name:
                return Found(name, line)
    for name, rx in _SENDER_RX:
        if name in _WEAK:
            continue
        m = rx.search(text)
        if m:
            return Found(name, _line_of(lines, m.group(0)))
    return None


def _line_of(lines, needle):
    for ln in lines:
        if needle.lower() in ln.lower():
            return ln
    return needle


def _clean_company(s: str):
    s = re.split(r"\s{2,}|\||,\s*(?:gstin|address|ph|tel)", s, flags=re.I)[0]
    s = re.sub(r"\b(pvt\.?\s*ltd\.?|private limited|limited|ltd\.?|llp|inc\.?)\b", "", s, flags=re.I)
    s = re.sub(r"[^\w&' .\-]", " ", s).strip(" .-")
    s = re.sub(r"\s+", " ", s)
    if not (2 <= len(s) <= 40) or sum(c.isdigit() for c in s) > 3:
        return None
    if s.isupper() and len(s) > 4:
        s = s.title()
    return s
