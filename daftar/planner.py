"""Look at a folder and work out what should happen to each file.

Nothing moves here. The planner only proposes; history.apply() does the
moving after the person has seen the preview.
"""

import hashlib
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from . import details
from . import fields as F
from . import learning
from .doctypes import (BY_KEY, DOCUMENT_EXTS, EXTENSION_GROUPS, IMAGE_EXTS, OTHER,
                       READABLE_GROUP_EXTS, financial_year)
from .extract import extract
from .naming import is_unclear, safe_name, unique_path
from .readers import LocalAIReader, RuleReader, StatsReader, decide
from .safety import skip_reason

NOT_SURE = "_Not sure"
DUPLICATES = "_Duplicates"


@dataclass
class PlanItem:
    src: str
    dst: str = ""
    status: str = "sure"        # sure | not_sure | duplicate | skip | keep
    category: str = ""
    reason: str = ""
    why: list = field(default_factory=list)   # lines for "Why this name?"
    doc_type: str = ""
    proposed_name: str = ""     # for not-sure files: the name it would get
    text: str = ""              # kept so a correction can teach the reader

    @property
    def name(self):
        return os.path.basename(self.src)

    @property
    def new_name(self):
        return os.path.basename(self.dst) if self.dst else self.name

    @property
    def moves(self):
        return self.status in ("sure", "not_sure", "duplicate") and self.dst \
            and os.path.normcase(self.dst) != os.path.normcase(self.src)


class Planner:
    def __init__(self, settings, use_ai=None):
        self.s = settings
        self.rules = RuleReader()
        self.stats = StatsReader(learning.load())
        ai_on = settings.get("local_ai", True) if use_ai is None else use_ai
        self.ai = None
        if ai_on:
            ai = LocalAIReader(settings.get("local_ai_url"), settings.get("local_ai_model"))
            self.ai = ai if ai.available else None

    @property
    def ai_status(self):
        return f"on ({self.ai.model})" if self.ai else "off (no local AI running)"

    # ---------------------------------------------------------- planning

    def plan_folder(self, folder, dest_root=None, files=None, progress=None):
        dest_root = dest_root or folder
        if files is None:
            files = sorted(
                os.path.join(folder, n) for n in os.listdir(folder)
                if os.path.isfile(os.path.join(folder, n)))
        # Find exact copies first, and keep the original: the one without a
        # "(1)" / "copy" in its name, else the oldest.
        digests = {p: _sha256(p) for p in files if not skip_reason(p)}
        groups = {}
        for p, d in digests.items():
            if d:
                groups.setdefault(d, []).append(p)
        copy_of = {}
        for group in groups.values():
            if len(group) > 1:
                keep = min(group, key=lambda p: (bool(_COPY_MARK.search(os.path.basename(p))),
                                                 _mtime(p), len(p)))
                for p in group:
                    if p != keep:
                        copy_of[p] = keep

        items, taken = [], set()
        for i, path in enumerate(files):
            if progress:
                progress(i, len(files), os.path.basename(path))
            if path in copy_of:
                item = PlanItem(src=path, status="duplicate", category="Duplicates")
                first = os.path.basename(copy_of[path])
                item.reason = f"same content as {first}"
                item.why = [f"Exact copy of {first} (checked byte by byte). Moved aside, never deleted."]
                item.dst = os.path.join(dest_root, DUPLICATES, item.name)
            else:
                item = self.plan_file(path, dest_root)
            if item.status == "skip":
                items.append(item)
                continue
            digest = digests.get(path)
            if item.dst:
                if os.path.exists(item.dst) and _sha256(item.dst) == digest \
                        and os.path.normcase(item.dst) != os.path.normcase(path):
                    item.status, item.category = "duplicate", "Duplicates"
                    item.reason = "already sorted earlier"
                    item.why.append(f"An identical file already exists at {item.dst}.")
                    item.dst = os.path.join(dest_root, DUPLICATES, item.name)
                if os.path.normcase(item.dst) != os.path.normcase(path):
                    item.dst = unique_path(item.dst, taken)
                taken.add(item.dst.lower())
            items.append(item)
        if progress:
            progress(len(files), len(files), "")
        return items

    def plan_file(self, path, dest_root, force_type=None) -> PlanItem:
        """force_type: the person said what this is (right-click > This is a...)."""
        item = PlanItem(src=path)
        why = skip_reason(path)
        if why:
            item.status, item.reason, item.category = "skip", why, "Left alone"
            return item
        ext = os.path.splitext(path)[1].lower()
        group = next((g for g, exts in EXTENSION_GROUPS.items() if ext in exts), None)

        if group and ext not in READABLE_GROUP_EXTS:
            self._file_by_group(item, group, dest_root)
            return item
        if ext not in DOCUMENT_EXTS and ext not in IMAGE_EXTS and not group:
            self._file_by_group(item, "Other files", dest_root)
            return item

        ex = extract(path)
        item.text = ex.text
        item.why.append(f"Read with: {ex.method}"
                        + (f" ({len(ex.text.split())} words found)" if ex.text else ""))
        meaningful = len(re.findall(r"[A-Za-zऀ-ॿ]{3,}", ex.text))

        if ex.image_like and meaningful < 8 and not force_type:
            self._file_photo(item, dest_root, ex)
            return item
        if meaningful < 5 and not force_type:
            if group:
                self._file_by_group(item, group, dest_root)
            else:
                item.status, item.category = "not_sure", "Not sure"
                item.reason = "no readable text" if not ex.text else "too little text to tell"
                item.dst = os.path.join(dest_root, NOT_SURE, item.name)
                item.why.append("Could not find enough text to know what this is."
                                " Please look at it yourself.")
            return item

        votes = [self.rules.read(ex.text), self.stats.read(ex.text)]
        if self.ai:
            votes.append(self.ai.read(ex.text))
        else:
            item.why.append("Local AI: off (no local AI running, using two readers)")
        decision = decide(votes)
        if force_type:
            from .readers import Decision
            decision = Decision(force_type, True, f"you said this is a {BY_KEY[force_type].label.lower()}"
                                if force_type in BY_KEY else "you said this is a plain document", votes)
        for v in votes:
            item.why.append(_describe_vote(v))
        item.doc_type = decision.doc_type

        if decision.doc_type == OTHER:
            if ex.image_like:
                self._file_photo(item, dest_root, ex, has_text=True)
            elif group:
                self._file_by_group(item, group, dest_root)
            else:
                item.category = "Documents"
                y = _file_date(path).year
                item.dst = os.path.join(dest_root, "Documents", str(y), item.name)
                item.status = "sure" if decision.sure else "not_sure"
                item.reason = "a document, but not a bill, ticket or certificate"
                if not decision.sure:
                    item.dst = os.path.join(dest_root, NOT_SURE, item.name)
                    item.reason = decision.reason
            item.why.append(f"Decision: {decision.reason}.")
            return item

        self._file_document(item, decision, ex.text, path, dest_root)
        return item

    # ------------------------------------------------------- the outcomes

    def _file_document(self, item, decision, text, path, dest_root):
        t = BY_KEY[decision.doc_type]
        ai = next((v for v in decision.votes if v.reader == "Local AI" and v.extra), None)
        det = details.for_type(t.key, text)
        sender = F.find_sender(text)
        if det.sender:
            sender = F.Found(det.sender, det.sender)
        amount = F.find_amount(text) if t.uses_amount and not det.drop_amount else None
        when = F.find_date(text)
        _cross_check_ai(item, ai, sender, amount, when, text)

        parts_date = ""
        doc_day = None
        if when:
            v = when.value
            if isinstance(v, tuple):          # ("month", date)
                doc_day, parts_date = v[1], v[1].strftime("%Y-%m")
            else:
                doc_day, parts_date = v, v.isoformat()
            item.why.append(f"Date: {parts_date}, from “{_clip(when.evidence)}”")
        else:
            item.why.append("Date: none found in the document")
        if sender:
            item.why.append(f"Sender: {sender.value}, from “{_clip(sender.evidence)}”")
        else:
            item.why.append("Sender: none found")
        amt_str = ""
        if amount:
            num, sym = amount.value
            amt_str = F.format_amount(num, sym, self.s.get("currency_style", "symbol"))
            item.why.append(f"Amount: {amt_str}, from “{_clip(amount.evidence)}”")
        elif t.uses_amount:
            item.why.append("Amount: none found")

        # Folder: Finance papers by Indian financial year, travel by month.
        basis = doc_day
        if basis is None:
            basis = _file_date(path)
            item.why.append("Folder date: taken from the file itself (no date in the document)")
        fy = det.fy or financial_year(basis.year, basis.month)
        if det.fy:
            item.why.append(f"Financial year: {det.fy}, from the assessment year in the document")
        folder = t.folder.format(fy=fy, ym=basis.strftime("%Y-%m"))
        label = det.label or t.label
        item.category = label

        # Name: only rename when we found enough to make a better name.
        ext = os.path.splitext(path)[1]
        stem = os.path.splitext(item.name)[0]
        if det.name_without_date:
            parts_date = ""
        known = sum(bool(x) for x in (parts_date, sender, amt_str, det.suffix))
        needed = 2 if t.uses_amount and not det.drop_amount else 1
        if det.label and det.label != t.label:
            needed = 1      # "Form 16 AY 2026-27" says enough on its own
        new_stem = stem
        mode = self.s.get("rename", "all")
        if known >= needed and (mode == "all" or (mode == "unclear" and is_unclear(stem))):
            core = details.join_sender_label(sender.value if sender else "", label)
            if t.key == "tax":
                core = f"{label} {det.suffix} {sender.value if sender else ''}".strip()
                pieces = [core]
            else:
                pieces = [core, det.suffix, amt_str]
            if parts_date:
                if self.s.get("date_position", "start") == "end":
                    pieces.append(parts_date)
                else:
                    pieces.insert(0, parts_date)
            new_stem = " ".join(p for p in pieces if p)
        elif known < needed:
            item.why.append("Kept the original name: not enough details found for a better one")
        elif mode == "unclear":
            item.why.append("Kept the original name: it is already clear, and your setting renames only unclear names")
        elif mode == "none":
            item.why.append("Kept the original name: renaming is turned off in Settings")
        new_name = safe_name(new_stem, ext)

        # Evidence check: a real bill, receipt or invoice always carries an
        # amount or a date. If we found neither, don't trust the type.
        if decision.sure and t.uses_amount and not det.drop_amount and not amount and not when \
                and not decision.reason.startswith("you said"):
            decision.sure = False
            decision.reason = f"looks like a {label.lower()}, but no amount or date was found"

        if decision.sure:
            item.status = "sure"
            item.dst = os.path.join(dest_root, *folder.split("/"), new_name)
            item.reason = decision.reason
            item.why.append(f"Decision: {decision.reason}. Goes to {folder}.")
        else:
            item.status, item.category = "not_sure", "Not sure"
            item.proposed_name = new_name
            item.dst = os.path.join(dest_root, NOT_SURE, item.name)
            item.reason = decision.reason
            item.why.append(f"Decision: {decision.reason}. Not moved into a folder;"
                            f" my best guess was “{new_name}” in {folder}.")

    def _file_photo(self, item, dest_root, ex, has_text=False):
        stem = os.path.splitext(item.name)[0].lower()
        shot = "screenshot" in stem or "screen shot" in stem or "snip" in stem or \
            os.path.splitext(item.name)[1].lower() == ".png" and has_text
        when = _photo_date(item.src)
        kind = "Screenshots" if shot else "Photos"
        item.category = kind[:-1]
        item.dst = os.path.join(dest_root, kind, when.strftime("%Y-%m"), item.name)
        item.reason = f"{item.category.lower()} from {when.strftime('%b %Y')}"
        item.why.append(f"Looks like a {item.category.lower()}"
                        + (" (a little text, but not a document)" if has_text else " (no document text)")
                        + f"; filed by the month it was taken: {when.strftime('%B %Y')}.")

    def _file_by_group(self, item, group, dest_root):
        item.category = group
        item.dst = os.path.join(dest_root, group, item.name)
        item.reason = f"{group.lower()} are kept together"
        item.why.append(f"Sorted by file type into {group}. Name unchanged.")


# ---------------------------------------------------------------- helpers

def _describe_vote(v):
    label = BY_KEY[v.doc_type].label if v.doc_type in BY_KEY else (
        "something else" if v.doc_type == OTHER else v.doc_type)
    pct = f"{min(99, round(v.confidence * 100))}%"
    ev = f" — {', '.join(v.evidence[:5])}" if v.evidence else ""
    return f"{v.reader}: {label} ({pct} sure){ev}"


def _cross_check_ai(item, ai, sender, amount, when, text):
    """The local AI's details are trusted only if they appear in the text."""
    if not ai:
        return
    a = ai.extra
    if a.get("amount") not in (None, "") and not amount:
        try:
            n = float(str(a["amount"]).replace(",", ""))
            if re.search(re.escape(f"{n:,.2f}") + "|" + re.escape(f"{n:.0f}"), text):
                item.why.append(f"Local AI found amount {n:,.0f}; confirmed in the text")
        except ValueError:
            pass
    if a.get("sender") and sender and a["sender"].lower() not in sender.value.lower() \
            and sender.value.lower() not in str(a["sender"]).lower():
        item.why.append(f"Note: local AI read the sender as “{a['sender']}”")


def _clip(s, n=70):
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n - 1] + "…"


_COPY_MARK = re.compile(r"\(\d+\)|\bcopy\b|- copy|_copy|\bduplicate\b", re.I)


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0


def _file_date(path) -> date:
    try:
        return datetime.fromtimestamp(os.path.getmtime(path)).date()
    except OSError:
        return date.today()


def _photo_date(path) -> date:
    """When a photo was taken (from the camera's own record), else file date."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            exif = im.getexif()
            raw = exif.get(36867) or exif.get_ifd(0x8769).get(36867) or exif.get(306)
            if raw:
                return datetime.strptime(str(raw)[:19], "%Y:%m:%d %H:%M:%S").date()
    except Exception:
        pass
    return _file_date(path)


def _sha256(path, limit=300 * 1024 * 1024):
    try:
        if os.path.getsize(path) > limit:
            return None
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None
