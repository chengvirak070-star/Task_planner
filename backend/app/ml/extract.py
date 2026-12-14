"""ML-3 Extract: raw text -> task fields, each with a confidence.

v1 uses rules (CLAUDE.md section 6). The rules sit behind the `Extractor` protocol, so a
classifier (TF-IDF + logistic regression) can replace them later without touching callers.
The confidence threshold is applied in `extract()`, outside any one extractor: a field below
0.6 is returned empty and flagged, so the UI can highlight it.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, time
from difflib import SequenceMatcher
from typing import Literal, Protocol
from zoneinfo import ZoneInfo

import dateparser
from dateparser.search import search_dates

MIN_CONFIDENCE = 0.6
FIELDS = ("title", "subject", "due_at", "status", "steps")
Status = Literal["todo", "done"]


# ---- data shapes -------------------------------------------------------------------
@dataclass(frozen=True)
class SubjectRef:
    id: int
    name: str


@dataclass(frozen=True)
class ExtractContext:
    subjects: Sequence[SubjectRef] = ()
    timezone: str = "Asia/Phnom_Penh"
    now: datetime | None = None  # aware; defaults to the current time
    # Text of the detector's `title` box (ML-1). When present it is the title (section 6).
    title_hint: str | None = None


@dataclass(frozen=True)
class Candidates:
    """What an extractor found, before the confidence threshold."""

    title: str | None = None
    subject: SubjectRef | None = None
    due_at: datetime | None = None  # aware
    status: Status = "todo"
    steps: list[str] = field(default_factory=list)
    confidence: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Extraction:
    """Final fields: anything below MIN_CONFIDENCE is None/empty and listed in `flagged`."""

    title: str | None
    subject: SubjectRef | None
    due_at: datetime | None  # UTC
    status: Status
    steps: list[str]
    confidence: dict[str, float]
    flagged: list[str]


class Extractor(Protocol):
    def candidates(self, text: str, ctx: ExtractContext) -> Candidates: ...


# ---- the threshold rule (shared by every extractor) ------------------------------
def apply_threshold(found: Candidates) -> Extraction:
    conf = {name: round(found.confidence.get(name, 0.0), 2) for name in FIELDS}
    ok = {name: conf[name] >= MIN_CONFIDENCE for name in FIELDS}
    has_value = {
        "title": bool(found.title),
        "subject": found.subject is not None,
        "due_at": found.due_at is not None,
        "status": True,
        "steps": bool(found.steps),
    }
    # Flag fields we tried to read but weren't sure about, and a missing title or due date.
    flagged = [n for n in FIELDS if (has_value[n] and not ok[n]) or (n in ("title", "due_at") and not has_value[n])]
    return Extraction(
        title=found.title if ok["title"] else None,
        subject=found.subject if ok["subject"] else None,
        due_at=found.due_at.astimezone(UTC) if found.due_at and ok["due_at"] else None,
        status=found.status if ok["status"] else "todo",
        steps=list(found.steps) if ok["steps"] else [],
        confidence=conf,
        flagged=flagged,
    )


def extract(
    text: str, ctx: ExtractContext, extractor: Extractor | None = None, confidence_scale: float = 1.0
) -> Extraction:
    """`confidence_scale` < 1 passes on OCR doubt: unsure OCR makes every field less certain."""
    found = (extractor or RuleExtractor()).candidates(text, ctx)
    if confidence_scale != 1.0:
        scaled = {name: value * confidence_scale for name, value in found.confidence.items()}
        found = replace(found, confidence=scaled)
    return apply_threshold(found)


# ---- rules ---------------------------------------------------------------------------
DUE_KEYWORD = re.compile(
    r"\b(?P<kw>due(?:\s+date)?|deadline|submit(?:\s+it)?\s+by|hand\s+in\s+by)\b\s*(?:on|at)?\s*[:\-–]?\s*(?P<rest>.+)",
    re.IGNORECASE,
)
BY_KEYWORD = re.compile(r"\bby\s+(?P<rest>.+)", re.IGNORECASE)
HAS_TIME = re.compile(r"\d{1,2}[:.]\d{2}|\d\s*(?:am|pm)\b|\bnoon\b|\bmidnight\b", re.IGNORECASE)
DATE_WORD = re.compile(
    r"\b(?:today|tonight|tomorrow|mon|tue|wed|thu|fri|sat|sun|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b"
    r"|\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?",
    re.IGNORECASE,
)
STEP_NUMBERED = re.compile(r"^\s*\d{1,2}\s*[.)]\s+(?P<text>\S.*)$")
STEP_NAMED = re.compile(r"^\s*(?:task|question|exercise|part)\s+(?:\d{1,2}|[a-z])\b.*$", re.IGNORECASE)
STATUS_NOT_TURNED_IN = re.compile(r"\bnot\s+turned\s+in\b", re.IGNORECASE)
STATUS_TURNED_IN = re.compile(r"\bturned\s+in\b", re.IGNORECASE)
STATUS_TODO = re.compile(r"\b(?:assigned|missing)\b", re.IGNORECASE)
TITLE_LABEL = re.compile(r"^\s*(?:title|assignment\s+title|task)\s*:\s*", re.IGNORECASE)
END_OF_DAY = time(23, 59)
# Microsoft Teams screen labels: never a title on their own.
TEAMS_LABELS = {
    "assignments", "assignment", "instructions", "upcoming", "past due", "completed", "assigned",
    "my work", "reference materials", "points", "grade", "feedback", "turn in", "hand in", "add work",
    "returned", "draft", "view assignment", "no points", "no due date",
    "back", "undo turn in", "undo hand in", "attach", "new", "none", "multiple submissions allowed",
}
# A Teams status bar line such as "Turned in Sun Dec 13, 2026 at 5:03 PM": status, not a title.
NAV_BAR = re.compile(r"^\s*(?:<|back\b)", re.IGNORECASE)  # "< Back ..." top bar
TRAILING_LABEL = re.compile(r"\s+(?:no\s+points|points)\s*$", re.IGNORECASE)  # "Prototype Points"
STATUS_BAR = re.compile(r"^\s*(?:not\s+turned\s+in|turned\s+in|handed\s+in|returned|missing|assigned)\b", re.IGNORECASE)


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _parse_date(fragment: str, ctx: ExtractContext) -> datetime | None:
    """Parse a date phrase; a date with no time means the end of that day."""
    zone = ZoneInfo(ctx.timezone)
    now = (ctx.now or datetime.now(UTC)).astimezone(zone)
    settings = {
        "TIMEZONE": ctx.timezone,
        "RETURN_AS_TIMEZONE_AWARE": True,
        "PREFER_DATES_FROM": "future",
        "RELATIVE_BASE": now.replace(tzinfo=None),
    }
    fragment = fragment.strip(" .,;")
    parsed = dateparser.parse(fragment, languages=["en"], settings=settings)
    matched = fragment
    if parsed is None:
        found = search_dates(fragment, languages=["en"], settings=settings) or []
        good = [(s, d) for s, d in found if DATE_WORD.search(s) or HAS_TIME.search(s)]
        if not good:
            return None
        matched, parsed = good[0]
    if not HAS_TIME.search(matched):
        parsed = datetime.combine(parsed.astimezone(zone).date(), END_OF_DAY, tzinfo=zone)
    return parsed


@dataclass(frozen=True)
class _Due:
    value: datetime | None = None
    confidence: float = 0.0
    line_index: int | None = None
    keyword_start: int | None = None  # where "due ..." begins inside that line


def find_due(lines: list[str], ctx: ExtractContext) -> _Due:
    for pattern, confidence in ((DUE_KEYWORD, 0.9), (BY_KEYWORD, 0.75)):
        for i, line in enumerate(lines):
            m = pattern.search(line)
            if m and (value := _parse_date(m.group("rest"), ctx)):
                return _Due(value, confidence, i, m.start())
    for i, line in enumerate(lines):  # no keyword: a line that is mostly a date
        if DATE_WORD.search(line) and len(line) <= 40 and (value := _parse_date(line, ctx)):
            return _Due(value, 0.65, i, 0)
    return _Due()


def find_status(text: str) -> tuple[Status, float]:
    if STATUS_NOT_TURNED_IN.search(text):
        return "todo", 0.95
    if STATUS_TURNED_IN.search(text):
        return "done", 0.95
    if STATUS_TODO.search(text):
        return "todo", 0.95
    return "todo", 0.7  # nothing said: a new piece of homework is still to do


def find_steps(lines: list[str]) -> list[tuple[int, str]]:
    steps: list[tuple[int, str]] = []
    for i, line in enumerate(lines):
        if m := STEP_NUMBERED.match(line):
            steps.append((i, m.group("text").strip()))
        elif STEP_NAMED.match(line):
            steps.append((i, line))
    return steps


def _similarity(name: str, text: str) -> float:
    """Best match of `name` against same-length word windows in `text` (case-insensitive)."""
    name_l, text_l = name.lower(), text.lower()
    if re.search(rf"(?<!\w){re.escape(name_l)}(?!\w)", text_l):
        return 1.0
    words = re.findall(r"\w+", text_l)
    size = max(1, len(name_l.split()))
    windows = (" ".join(words[i : i + size]) for i in range(max(1, len(words) - size + 1)))
    return max((SequenceMatcher(None, name_l, w).ratio() for w in windows), default=0.0)


def find_subject(text: str, subjects: Sequence[SubjectRef]) -> tuple[SubjectRef | None, float]:
    """Fuzzy-match the student's subjects. Below 0.8 similarity counts as no match."""
    best: tuple[SubjectRef | None, float] = (None, 0.0)
    for subject in subjects:
        score = _similarity(subject.name, text)
        if score > best[1]:
            best = (subject, score)
    return best if best[1] >= 0.8 else (None, 0.0)


def find_title(
    lines: list[str], skip: set[int], due: _Due, subject: SubjectRef | None
) -> tuple[str | None, float]:
    for i, line in enumerate(lines):
        if i in skip:
            continue
        if subject and line.lower() == subject.name.lower():
            continue  # a class-name line, e.g. from Teams
        if i == due.line_index:
            line = line[: due.keyword_start].strip(" -–:,")  # "Lab 3 due Friday" -> "Lab 3"
            if not line:
                continue
        line = TITLE_LABEL.sub("", line).strip()
        if line.lower().strip(" :<>") in TEAMS_LABELS or STATUS_BAR.match(line) or NAV_BAR.match(line):
            continue
        line = TRAILING_LABEL.sub("", line).strip()
        if not line or STATUS_TURNED_IN.fullmatch(line) or STATUS_TODO.fullmatch(line):
            continue
        if len(line) <= 80:
            return line, 0.85
        if len(line) <= 150:
            return line, 0.7
        return line[:100].rsplit(" ", 1)[0] + "…", 0.4  # a paragraph, not a title
    return None, 0.0


class RuleExtractor:
    """v1 rules from CLAUDE.md section 6 (ML-3)."""

    def candidates(self, text: str, ctx: ExtractContext) -> Candidates:
        lines = _lines(text)
        if not lines:
            return Candidates()
        due = find_due(lines, ctx)
        status, status_conf = find_status(text)
        steps = find_steps(lines)
        subject, subject_conf = find_subject(text, ctx.subjects)
        status_lines = {i for i, line in enumerate(lines) if STATUS_TURNED_IN.search(line) and len(line) <= 30}
        due_only_line = {due.line_index} if due.line_index is not None and due.keyword_start == 0 else set()
        skip = {i for i, _ in steps} | status_lines | due_only_line
        title, title_conf = find_title(lines, skip, due, subject)
        hint = " ".join((ctx.title_hint or "").split())
        if hint:
            title, title_conf = hint[:150], 0.95
        return Candidates(
            title=title,
            subject=subject,
            due_at=due.value,
            status=status,
            steps=[s for _, s in steps],
            confidence={
                "title": title_conf,
                "subject": subject_conf if subject else 1.0,
                "due_at": due.confidence,
                "status": status_conf,
                "steps": 0.9 if steps else 1.0,
            },
        )
