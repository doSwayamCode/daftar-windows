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
                        ["no strong keywords"] if top == 0 else hits[best])
        margin = (top - second) / top
        conf = min(1.0, 0.45 + top / 20 + margin * 0.4)
        if margin < 0.5:
            # A close second type (receipt vs ticket) means the rules are
            # really unsure, however many keywords matched.
            conf = min(conf, 0.55)
        return Vote(self.name, best, round(conf, 2), hits[best][:6],
                    {"score": top, "runner_up": ranked[1][0], "runner_score": second})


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

LLM_PROMPT = """You sort documents on someone's computer. Read the document text and answer with JSON only.
Allowed types: {types}, other.
Return: {{"type": one allowed type, "sender": company or person who issued it or null,
"amount": main total as a number or null, "currency": "INR"/"USD"/"EUR"/"GBP" or null,
"date": the document's own date as YYYY-MM-DD or null}}
Copy sender, amount and date exactly from the text; never guess.

Document text:
\"\"\"{text}\"\"\""""


class LocalAIReader:
    """Talks to a local, OpenAI-compatible AI server on this PC (Ollama,
    Microsoft Foundry Local, LM Studio). Off unless one is running."""

    name = "Local AI"
    CANDIDATES = ["http://127.0.0.1:11434"]   # Ollama's default address

    def __init__(self, base_url=None, model=None, timeout=45):
        self.base_url, self.model, self.timeout = base_url, model, timeout
        self.available = False
        try:
            self._connect()
        except Exception:
            self.available = False

    def _get(self, url, t=1.5):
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
                # Prefer small, instruction-following models.
                pref = [m for m in models if re.search(r"qwen|llama3|phi|gemma|mistral", m, re.I)]
                self.model = (pref or models)[0]
            self.base_url, self.available = url, True
            return

    def read(self, text: str) -> Vote:
        types = ", ".join(t.key for t in DOC_TYPES)
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": LLM_PROMPT.format(types=types, text=text[:3500])}],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        req = urllib.request.Request(
            f"{self.base_url}/v1/chat/completions", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                content = json.loads(r.read().decode())["choices"][0]["message"]["content"]
            m = re.search(r"\{.*\}", content, re.S)
            ans = json.loads(m.group(0)) if m else {}
        except Exception as e:
            return Vote(self.name, "error", 0.0, [f"local AI failed: {type(e).__name__}"])
        kind = str(ans.get("type", OTHER)).strip().lower()
        if kind not in BY_KEY:
            kind = OTHER
        return Vote(self.name, kind, 0.8, [f"model {self.model}"], ans)


# ---------------------------------------------------------- the decision

@dataclass
class Decision:
    doc_type: str
    sure: bool
    reason: str
    votes: list


def decide(votes) -> Decision:
    """File automatically only when the readers agree.

    - Rules and word statistics must name the same type, each confidently.
    - If the local AI is running, it must agree too (it can veto, never
      overrule alone).
    """
    real = [v for v in votes if v.doc_type != "error"]
    rule = next(v for v in real if v.reader == RuleReader.name)
    stats = next(v for v in real if v.reader == StatsReader.name)
    ai = next((v for v in real if v.reader == LocalAIReader.name), None)

    if rule.doc_type == stats.doc_type:
        kind = rule.doc_type
        if kind == OTHER:
            # No keyword of any type matched: a plain document, safe to file.
            if rule.confidence >= 0.6:
                return Decision(OTHER, True, "no reader found a known document type", votes)
            return Decision(OTHER, False, "readers were unsure what this is", votes)
        if rule.confidence < 0.6 or stats.confidence < 0.35:
            return Decision(kind, False, "readers agree, but not confidently", votes)
        if ai and ai.doc_type != kind:
            return Decision(kind, False,
                            f"local AI thinks it is {_label(ai.doc_type)}", votes)
        who = "all three readers" if ai else "both readers"
        return Decision(kind, True, f"{who} agree: {_label(kind)}", votes)

    # Disagreement. The AI can break a tie only when it sides with one
    # reader and that reader was confident; otherwise, ask the person.
    if ai and ai.doc_type in (rule.doc_type, stats.doc_type) and ai.doc_type != OTHER:
        sider = rule if ai.doc_type == rule.doc_type else stats
        if sider.confidence >= 0.75:
            return Decision(ai.doc_type, True,
                            f"local AI and {sider.reader.lower()} agree: {_label(ai.doc_type)}", votes)
    guess = rule if rule.confidence >= stats.confidence else stats
    return Decision(guess.doc_type, False,
                    f"readers disagree ({_label(rule.doc_type)} vs {_label(stats.doc_type)})", votes)


def _label(key):
    return BY_KEY[key].label if key in BY_KEY else "something else"
