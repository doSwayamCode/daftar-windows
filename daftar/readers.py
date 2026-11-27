"""Three independent readers each guess what a document is.

1. RuleReader   - fixed keyword rules ("GSTIN" + "CGST" means a GST invoice).
2. StatsReader  - word statistics learned from example documents and from
                  the person's own corrections (a small "naive Bayes" model:
                  it counts which words show up in which kind of document).
3. LocalAIReader - optional: a local AI model already running on the PC
                  (Ollama or Microsoft Foundry Local). Nothing is sent online.

A file is filed automatically only when the readers agree. See decide().
"""

import json
import math
import re
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .doctypes import BY_KEY, DOC_TYPES, OTHER
from .seed_corpus import SEED


@dataclass
class Vote:
    reader: str
    doc_type: str
    confidence: float          # 0..1
    evidence: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)


# ------------------------------------------------------------ rule reader

class RuleReader:
    name = "Rules"

    def __init__(self):
        self._rx = {
            t.key: [(kw, w, re.compile(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])"))
                    for kw, w in t.keywords.items()]
            for t in DOC_TYPES
        }

    def read(self, text: str) -> Vote:
        low = text.lower()
        scores, hits = {}, {}
        for key, items in self._rx.items():
            s, h = 0, []
            for kw, w, rx in items:
                if rx.search(low):
                    s += w
                    h.append(kw)
            scores[key], hits[key] = s, h
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        (best, top), (_, second) = ranked[0], ranked[1]
        # A GST invoice is also an invoice: don't let the general type
        # count as a rival when the specific one is clearly present.
        if best == "gst_invoice" and ranked[1][0] == "invoice":
            second = ranked[2][1]
        if top < 3:
            # One weak hint ("plan") is not evidence of anything.
            return Vote(self.name, OTHER, 0.6 if top <= 1 else 0.4,
                        ["no strong keywords"] if top == 0 else hits[best], {"ranked": []})
        margin = (top - second) / top
        conf = min(1.0, 0.45 + top / 20 + margin * 0.4)
        if margin < 0.5:
            # A close second type (receipt vs ticket) means the rules are
            # really unsure, however many keywords matched.
            conf = min(conf, 0.55)
        return Vote(self.name, best, round(conf, 2), hits[best][:6],
                    {"score": top, "runner_up": ranked[1][0], "runner_score": second,
                     "ranked": [(k, v) for k, v in ranked[:4] if v >= 3]})


# ----------------------------------------------------------- stats reader

_TOKEN = re.compile(r"[a-z][a-z\-]{1,}")
_STOP = set("""the and for with from this that are was you your our has have
not but all any can will per its into been being their them they there here
of to in on at by an or as is it be we i a""".split())


def tokens(text: str):
    words = [w for w in _TOKEN.findall(text.lower()) if w not in _STOP]
    return words + [f"{a}_{b}" for a, b in zip(words, words[1:])]


class StatsReader:
    name = "Word statistics"

    def __init__(self, extra_examples=None):
        self.word_counts = defaultdict(Counter)
        self.doc_counts = Counter()
        for key, examples in SEED.items():
            for ex in examples:
                self._add(key, ex)
        for key, ex in (extra_examples or []):
            if key in BY_KEY or key == OTHER:
                # The person's own corrections count three times as much.
                for _ in range(3):
                    self._add(key, ex)
        self.vocab = set()
        for c in self.word_counts.values():
            self.vocab.update(c)
        self.totals = {k: sum(c.values()) for k, c in self.word_counts.items()}

    def _add(self, key, text):
        self.doc_counts[key] += 1
        self.word_counts[key].update(set(tokens(text)))

    def read(self, text: str) -> Vote:
        toks = [t for t in set(tokens(text)) if t in self.vocab]
        if len(toks) < 2:
            return Vote(self.name, OTHER, 0.3, ["too little known text"])
        n_docs = sum(self.doc_counts.values())
        V = len(self.vocab)
        logp = {}
        for key, counts in self.word_counts.items():
            lp = math.log(self.doc_counts[key] / n_docs)
            for t in toks:
                lp += math.log((counts[t] + 0.5) / (self.totals[key] + 0.5 * V))
            logp[key] = lp
        # Naive Bayes is famously over-confident; soften by text length.
        scale = 1 / max(1.0, math.sqrt(len(toks)) / 2)
        mx = max(logp.values())
        exp = {k: math.exp((v - mx) * scale) for k, v in logp.items()}
        z = sum(exp.values())
        probs = sorted(((v / z, k) for k, v in exp.items()), reverse=True)
        p, best = probs[0]
        strongest = sorted(toks, key=lambda t: self.word_counts[best][t], reverse=True)
        evidence = [t.replace("_", " ") for t in strongest[:5] if self.word_counts[best][t]]
        return Vote(self.name, best, round(p, 2), evidence,
                    {"runner_up": probs[1][1], "runner_p": round(probs[1][0], 2)})


# -------------------------------------------------------- local AI reader

KIND_HELP = {
    "gst_invoice": "tax invoice showing GSTIN / CGST / SGST / IGST",
    "invoice": "invoice for goods or services without GST details",
    "receipt": "payment receipt, order summary, ride, food or membership payment",
    "utility_bill": "electricity, water, gas, mobile or broadband bill",
    "credit_card": "credit card statement",
    "bank_statement": "bank account statement",
    "salary_slip": "salary slip or payslip",
    "tax": "income tax papers: Form 16, ITR, 26AS, tax challan (not property tax)",
    "insurance": "insurance policy or premium notice",
    "travel_ticket": "train, flight or bus ticket, boarding pass",
    "hotel_booking": "hotel or homestay booking",
    "rent_agreement": "rent, lease or licence agreement",
    "education": "marksheet, certificate, admit card, college or school notice or circular, fee receipt",
    "resume": "resume or CV",
    "id_document": "Aadhaar, PAN, passport, driving licence, voter ID",
    "medical": "prescription, lab or test report, hospital papers, vaccination",
    "work_letter": "offer, appointment, experience, internship completion or relieving letter from an employer",
    "investment": "mutual fund, demat or shares statement",
    "loan": "loan sanction letter, EMI or loan statement",
    "government": "visa or passport appointment, government certificate or application",
    "vehicle": "vehicle RC, PUC certificate, FASTag, vehicle papers",
    "warranty": "warranty card or product manual",
    "event": "invitation, or a ticket for a concert, movie or event",
    "property": "property tax receipt, society maintenance, sale deed",
    "other": "anything else",
}

AI_PROMPT = """You help organise files on a computer in India. Read the document and describe it.

Kinds:
{kinds}

Reply with JSON:
- "label": the document's own title if it has one, shortened to 2 to 4 English words in Title Case (for example "Pollution Under Control Certificate" becomes "PUC Certificate"). If it has no title, 2 to 4 words naming exactly what it is, like "Blood Test Report", "Internship Offer Letter", "Concert Ticket". No person names, dates or amounts.
- "kind": the best kind from the list.
- "sender": the company, institution or office that issued it, copied exactly as written, or null.
- "date": the document's own date (issue, bill, appointment or event date) as YYYY-MM-DD, or null. Never a date of birth.
- "amount": the main total paid or payable as a number, or null.

File name: {filename}
Document:
\"\"\"
{text}
\"\"\""""

AI_SCHEMA = {
    "type": "object",
    "properties": {
        "label": {"type": "string"},
        "kind": {"type": "string", "enum": list(KIND_HELP)},
        "sender": {"type": ["string", "null"]},
        "date": {"type": ["string", "null"]},
        "amount": {"type": ["number", "null"]},
    },
    "required": ["label", "kind", "sender", "date", "amount"],
}
PROMPT_VERSION = 3
MAX_CHARS = 1800   # the top of a document carries what matters; keeps it fast


class LocalAIReader:
    """Asks an AI model running on this PC: Daftar's built-in one (llama.cpp),
    or one the person already runs (Ollama, Microsoft Foundry Local).

    Its answers are never taken on trust: verify() checks every detail
    against the document text, and a label must be grounded in the text."""

    name = "Local AI"
    CANDIDATES = ["http://127.0.0.1:11434"]   # Ollama's default address

    def __init__(self, base_url=None, model=None, timeout=120, cache=None):
        self.base_url, self.model, self.timeout = base_url, model, timeout
        self.cache = cache
        self.available = False
        self._schema_ok = True
        try:
            self._connect()
        except Exception:
            self.available = False

    def _get(self, url, t=2):
        with urllib.request.urlopen(url, timeout=t) as r:
            return json.loads(r.read().decode())

    def _connect(self):
        urls = [self.base_url] if self.base_url else self.CANDIDATES
        for url in urls:
            url = url.rstrip("/")
            try:
                data = self._get(f"{url}/v1/models")
                models = [m["id"] for m in data.get("data", [])]
            except Exception:
                continue
            if not models:
                continue
            if self.model not in models:
                pref = [m for m in models if re.search(r"qwen|llama|phi|gemma|mistral", m, re.I)]
                self.model = (pref or models)[0]
            self.base_url, self.available = url, True
            return

    def _ask(self, prompt):
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": 160,
        }
        if self._schema_ok:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "doc", "schema": AI_SCHEMA}}
        else:
            body["response_format"] = {"type": "json_object"}
        req = urllib.request.Request(
            f"{self.base_url}/v1/chat/completions", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode())["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:
            if e.code == 400 and self._schema_ok:      # older server: no schema support
                self._schema_ok = False
                return self._ask(prompt)
            raise

    def read(self, text: str, filename: str = "") -> Vote:
        snippet = _snippet(text)
        key = None
        if self.cache is not None:
            key = f"{PROMPT_VERSION}|{self.model}|{filename}|{snippet}"
            hit = self.cache.get(key)
            if hit:
                return self._vote(hit, text, cached=True)
        kinds = "\n".join(f"- {k}: {v}" for k, v in KIND_HELP.items())
        prompt = AI_PROMPT.format(kinds=kinds, filename=filename or "unknown", text=snippet)
        t0 = time.time()
        try:
            content = self._ask(prompt)
            m = re.search(r"\{.*\}", content, re.S)
            ans = json.loads(m.group(0)) if m else {}
        except Exception as e:
            return Vote(self.name, "error", 0.0, [f"local AI failed: {type(e).__name__}"])
        ans["_seconds"] = round(time.time() - t0, 1)
        if self.cache is not None:
            self.cache.put(key, ans)
        return self._vote(ans, text)

    def _vote(self, ans, text, cached=False):
        kind = str(ans.get("kind") or OTHER).strip().lower()
        if kind not in KIND_HELP:
            kind = OTHER
        checked = verify(ans, text, kind)
        ev = [f"label “{checked['label']}”" if checked.get("label") else "no usable label"]
        if checked["rejected"]:
            ev.append("rejected: " + ", ".join(checked["rejected"]))
        if cached:
            ev.append("remembered from an earlier scan")
        elif ans.get("_seconds") is not None:
            ev.append(f"{ans['_seconds']}s")
        return Vote(self.name, kind, 0.8, ev, checked)


def _snippet(text):
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    return text[:MAX_CHARS]


# ------------------------------------------------- checking the AI's answers

_SYNONYMS = {
    "prescription": ["rx"], "invite": ["invitation", "cordially invite"],
    "invitation": ["invite"], "ticket": ["booking id", "ticket s"], "receipt": ["amount paid", "paid"],
    "payslip": ["salary slip", "pay slip"], "medical": ["patient", "diagnosis"],
    "doctor": ["dr", "mbbs"], "experience": ["worked with", "to whomsoever it may concern"],
    "appointment": ["appointment date", "appointment confirmation"],
}

_GENERIC = {"document", "documents", "letter", "form", "file", "copy", "page", "details",
            "record", "records", "information", "official", "general", "other", "notice",
            "confirmation", "summary", "statement", "report", "card"}


def _norm(s):
    return re.sub(r"[^a-z0-9ऀ-ॿ]+", " ", str(s).lower()).strip()


def verify(ans, text, kind):
    """Keep only what the document itself confirms.

    - sender: its words must appear in the text
    - date: must be a date the text actually contains
    - amount: the number must appear in the text
    - label: at least one meaningful word must appear in the text, or the
      rules must have found a keyword for the chosen kind ("grounded")
    """
    from . import fields as F
    from .doctypes import BY_KEY as _BY

    low = _norm(text)
    out = {"label": None, "sender": None, "date": None, "amount": None,
           "grounded": False, "rejected": [], "raw": {k: ans.get(k) for k in
                                                     ("label", "kind", "sender", "date", "amount")}}

    label = re.sub(r"[^A-Za-z0-9 &'\-]", " ", str(ans.get("label") or "")).strip()
    label = re.sub(r"\s+", " ", label)
    kind_hits = 0
    vocab = set()
    if kind in _BY:
        for kw in _BY[kind].keywords:
            n = _norm(kw)
            if n and re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", low):
                kind_hits += 1
                vocab.update(w[:5] for w in n.split() if len(w) >= 2)   # only keywords really present
    # A few words documents rarely spell out: a prescription says "Rx".
    for word, signs in _SYNONYMS.items():
        if any(re.search(rf"(?<![a-z0-9]){re.escape(x)}(?![a-z0-9])", low) for x in signs):
            vocab.add(word[:5])
    out["kind_hits"] = kind_hits
    out["grounded"] = kind_hits >= 1
    words = [w for w in label.split() if len(w) >= 2]
    if 1 <= len(words) <= 6 and len(label) <= 40:
        meaningful = [w.lower() for w in words if w.lower() not in _GENERIC and w.lower() not in ("and", "of", "for", "the")]
        backed = [w for w in meaningful if w[:5] in low or w[:5] in vocab]
        # Every meaningful word must come from the document (or a keyword
        # of this kind that the document really contains). "Vehicle RC" or
        # "Vehicle Registration" on a pollution certificate fails.
        if meaningful and len(backed) == len(meaningful):
            out["label"] = _title(label)
        else:
            out["rejected"].append("label not supported by the text")

    sender = ans.get("sender")
    if sender and isinstance(sender, str):
        sw = [w for w in _norm(sender).split() if len(w) >= 2]
        found = [w for w in sw if re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", low)]
        if sw and len(found) / len(sw) >= 0.7:
            out["sender"] = _clean_sender(sender)
        else:
            out["rejected"].append("sender not in text")

    d = ans.get("date")
    if d and isinstance(d, str):
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", d.strip())
        if m:
            want = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
            present = set()
            for line in text.splitlines():
                for dt in F._dates_in(line):
                    present.add((dt.year, dt.month, dt.day))
            if want in present:
                from datetime import date as _date
                out["date"] = _date(*want)
            else:
                out["rejected"].append("date not in text")

    a = ans.get("amount")
    if isinstance(a, (int, float)) and a > 0:
        digits = f"{a:.2f}".rstrip("0").rstrip(".")
        num_rx = re.compile(rf"(?<!\d)(?<!\d\.){re.escape(digits)}(?:\.0+)?(?![\d])")
        ok = False
        for line in text.splitlines():
            flat = re.sub(r"(?<=\d),(?=\d)", "", line)
            # The number must sit on a line that talks about money, so
            # "500 mg" on a prescription never counts as an amount.
            if num_rx.search(flat) and _MONEY.search(line):
                ok = True
                break
        if ok:
            out["amount"] = float(a)
        else:
            out["rejected"].append("amount not in text")
    return out


_MONEY = re.compile(r"₹|\brs\.?|\binr\b|rupee|\$|€|£|amount|total|paid|payable|fee|price|"
                    r"premium|emi|stipend|salary|fare|balance|due|value|cost", re.I)


def _title(label):
    from .details import title
    return title(label)


def _clean_sender(s):
    s = re.split(r",|\s[-\u2013|]\s|\d", s)[0]                    # drop addresses
    s = re.sub(r"^(mr|mrs|ms|dr|shri|smt)\.?\s+", "", s.strip(), flags=re.I)
    s = re.sub(r"\b(pvt\.?\s*ltd\.?|private limited|limited|ltd\.?|llp|inc\.?|co\.?)$", "", s.strip(), flags=re.I)
    s = " ".join(s.split()[:4])
    s = re.sub(r"\b(pvt\.?\s*ltd\.?|private limited|limited|ltd\.?|llp|inc\.?)\b", "", s, flags=re.I)
    s = re.sub(r"[^\w&' .\-]", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" .-,")
    if s.isupper() and len(s) > 5:
        from .details import title
        s = title(s)
    return s[:40] or None


# ---------------------------------------------------------- the decision

@dataclass
class Decision:
    doc_type: str
    sure: bool
    reason: str
    votes: list


def decide(votes) -> Decision:
    """File automatically only when the evidence agrees.

    The AI is a small model: good at reading names and details, unreliable
    at overruling. So it mostly CHOOSES among the kinds the rules already
    find plausible, and overrules them only with strong evidence (two or
    more of that kind's own keywords in the text).

    1. Rules and word statistics confidently agree: file it. The AI can
       veto only with strong evidence for a different kind.
    2. Otherwise the AI's kind is accepted if the rules or statistics found
       it plausible, or the text strongly supports it.
    3. No reader recognises anything: a plain document.
    4. Anything else: Not sure.
    """
    real = [v for v in votes if v.doc_type != "error"]
    rule = next(v for v in real if v.reader == RuleReader.name)
    stats = next(v for v in real if v.reader == StatsReader.name)
    ai = next((v for v in real if v.reader == LocalAIReader.name), None)
    ai_kind = ai.doc_type if ai else None
    ai_strong = bool(ai and ai.extra.get("kind_hits", 0) >= 2)
    ai_label = ai.extra.get("label") if ai else None

    plausible = {k for k, _ in rule.extra.get("ranked", [])}
    plausible.add(stats.doc_type)
    if stats.extra.get("runner_p", 0) >= 0.2:
        plausible.add(stats.extra.get("runner_up"))
    plausible.discard(OTHER)

    agree = rule.doc_type == stats.doc_type and rule.doc_type != OTHER \
        and rule.confidence >= 0.6 and stats.confidence >= 0.35
    if agree:
        kind = rule.doc_type
        if ai and ai_kind not in (kind, OTHER) and ai_strong and not _compatible(kind, ai_kind):
            return Decision(kind, False, f"the AI thinks it is {_label(ai_kind)}", votes)
        if ai and ai_kind == kind:
            return Decision(kind, True, f"all three readers agree: {_label(kind)}", votes)
        return Decision(kind, True, f"both readers agree: {_label(kind)}", votes)

    if ai and ai_kind not in plausible and not ai_strong:
        # A near miss: the AI's kind is a cousin of a plausible one ("concert
        # ticket" filed as a train ticket), or its own label names one
        # ("Property Tax Receipt" -> property). Use the plausible kind.
        order = [k for k, _ in rule.extra.get("ranked", [])] + [stats.doc_type]
        by_family = [k for k in order if k in plausible and _compatible(k, ai_kind)]
        raw_label = str((ai.extra.get("raw") or {}).get("label") or "").lower()
        by_label = [k for k in order if k in plausible and k in BY_KEY and any(
            len(kw) > 4 and kw in raw_label for kw in BY_KEY[k].keywords)]
        pick = (by_label or by_family or [None])[0]
        if pick:
            return Decision(pick, True, f"the AI read it as {ai_label or _label(pick)}, "
                                        "and the rules also found it likely", votes)

    if ai and ai_kind != OTHER and (ai_kind in plausible or ai_strong):
        why = "the rules also found it likely" if ai_kind in plausible else "the text clearly supports it"
        return Decision(ai_kind, True,
                        f"the AI read it as {ai_label or _label(ai_kind)}, and {why}", votes)

    if rule.doc_type == stats.doc_type == OTHER or (rule.doc_type == OTHER and rule.confidence >= 0.6):
        if rule.confidence >= 0.6:
            reason = f"the AI read it as {ai_label}" if ai_label and ai_kind == OTHER else \
                "no reader found a known document type"
            return Decision(OTHER, True, reason, votes)
        return Decision(OTHER, False, "readers were unsure what this is", votes)
    if rule.doc_type == stats.doc_type:
        return Decision(rule.doc_type, False, "readers agree, but not confidently", votes)
    guess = rule if rule.confidence >= stats.confidence else stats
    return Decision(guess.doc_type, False,
                    f"readers disagree ({_label(rule.doc_type)} vs {_label(stats.doc_type)})", votes)


# Kinds a small model may reasonably mix up without being wrong about
# where the file belongs: never treated as a disagreement.
_FAMILIES = [{"gst_invoice", "invoice", "receipt"}, {"bank_statement", "credit_card"},
             {"travel_ticket", "hotel_booking", "event"}, {"education", "work_letter"},
             {"utility_bill", "invoice"}, {"investment", "bank_statement"}]


def _compatible(a, b):
    return any(a in f and b in f for f in _FAMILIES)


def _label(key):
    return BY_KEY[key].label if key in BY_KEY else "something else"
