"""ML-3 extraction rules on sample strings (milestone 4)."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.ml.extract import (
    Candidates,
    ExtractContext,
    SubjectRef,
    apply_threshold,
    extract,
)

# Monday 14 Dec 2026, 16:30 in Phnom Penh (UTC+7)
NOW = datetime(2026, 12, 14, 9, 30, tzinfo=UTC)
SUBJECTS = [SubjectRef(1, "Database Systems"), SubjectRef(2, "Networking"), SubjectRef(3, "Math")]
CTX = ExtractContext(subjects=SUBJECTS, timezone="Asia/Phnom_Penh", now=NOW)


def pp(day: int, hour: int, minute: int, month: int = 12) -> datetime:
    """A Phnom Penh wall-clock time, as UTC."""
    return datetime(2026, month, day, hour - 7, minute, tzinfo=UTC) if hour >= 7 else datetime(
        2026, month, day - 1, hour + 17, minute, tzinfo=UTC
    )


# ---- due date -------------------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Lab report\nDue Friday 11:30", pp(18, 11, 30)),
        ("Essay\nDue tomorrow at 11:59 PM", pp(15, 23, 59)),
        ("Quiz prep\nDeadline: 20 December 2026 23:59", pp(20, 23, 59)),
        ("Homework 4 due Dec 17 at 5pm", pp(17, 17, 0)),
        ("Project proposal\nSubmit by Thursday 9:00", pp(17, 9, 0)),
        ("Reading\nDue: 12/20/2026 11:59 PM", pp(20, 23, 59)),
    ],
)
def test_FR08_due_date_phrases(text: str, expected: datetime) -> None:
    assert extract(text, CTX).due_at == expected


def test_FR08_date_without_time_means_end_of_day() -> None:
    assert extract("Worksheet\nDue Friday", CTX).due_at == pp(18, 23, 59)


def test_FR08_due_dates_prefer_the_future() -> None:
    # It is Monday afternoon: "Monday" means next week's Monday.
    assert extract("Slides\nDue Monday 10:00", CTX).due_at == pp(21, 10, 0)


def test_FR08_no_date_is_flagged() -> None:
    result = extract("Read chapter 3 of the textbook", CTX)
    assert result.due_at is None
    assert "due_at" in result.flagged


def test_FR08_words_like_by_alone_do_not_make_a_date() -> None:
    result = extract("Notes shared by the teacher", CTX)
    assert result.due_at is None


# ---- title ---------------------------------------------------------------------------
def test_FR08_title_is_first_line_that_is_not_a_date() -> None:
    result = extract("Due tomorrow at 11:59 PM\nER diagram for library system", CTX)
    assert result.title == "ER diagram for library system"


def test_FR08_title_before_inline_due() -> None:
    assert extract("Lab 3 due Friday 11:30", CTX).title == "Lab 3"


def test_FR08_title_label_removed() -> None:
    assert extract("Title: Network topology report\nDue Friday", CTX).title == "Network topology report"


def test_FR08_paragraph_is_not_a_confident_title() -> None:
    long_line = "Please " + "read the attached chapter carefully and take notes " * 5
    result = extract(long_line, CTX)
    assert result.title is None
    assert "title" in result.flagged


# ---- subject -------------------------------------------------------------------------
def test_FR08_subject_exact_and_fuzzy_match() -> None:
    assert extract("Networking\nLab 2\nDue Friday", CTX).subject == SUBJECTS[1]
    assert extract("Databse Systems assignment\nDue Friday", CTX).subject == SUBJECTS[0]  # typo


def test_FR08_class_name_line_is_not_the_title() -> None:
    result = extract("Database Systems\nAssignment 2: ER diagram\nDue Friday 11:30", CTX)
    assert result.subject == SUBJECTS[0]
    assert result.title == "Assignment 2: ER diagram"


def test_FR08_unknown_subject_left_empty_not_flagged() -> None:
    result = extract("Biology lab\nDue Friday", CTX)
    assert result.subject is None
    assert "subject" not in result.flagged


def test_FR08_short_words_do_not_fuzzy_match() -> None:
    assert extract("Pathfinding homework\nDue Friday", CTX).subject is None  # "path" is not "Math"


# ---- steps -----------------------------------------------------------------------------
def test_FR08_numbered_and_named_steps() -> None:
    text = """Assignment 3
Due Friday 11:30
1. Draw the ER diagram
2) Write the SQL schema
Task 3: Insert sample data
Question 4 Explain normalisation
Part A: Report
Part B: Slides"""
    assert extract(text, CTX).steps == [
        "Draw the ER diagram",
        "Write the SQL schema",
        "Task 3: Insert sample data",
        "Question 4 Explain normalisation",
        "Part A: Report",
        "Part B: Slides",
    ]


def test_FR08_steps_are_not_the_title() -> None:
    assert extract("1. Read\n2. Summarise", CTX).title is None


# ---- status (FR-13 rules) -----------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("Lab 1\nTurned in", "done"),
        ("Lab 1\nNot turned in", "todo"),
        ("Lab 1\nAssigned", "todo"),
        ("Lab 1\nMissing", "todo"),
        ("Lab 1\nDue Friday", "todo"),
    ],
)
def test_FR13_status_rules(text: str, status: str) -> None:
    result = extract(text, CTX)
    assert result.status == status
    assert result.title == "Lab 1"


# ---- confidence rule ------------------------------------------------------------------
def test_low_confidence_field_is_returned_empty_and_flagged() -> None:
    found = Candidates(
        title="maybe a title",
        due_at=datetime(2026, 12, 18, tzinfo=UTC),
        steps=["a"],
        confidence={"title": 0.59, "due_at": 0.9, "status": 0.7, "subject": 1.0, "steps": 0.3},
    )
    result = apply_threshold(found)
    assert result.title is None and result.steps == []
    assert result.due_at is not None
    assert set(result.flagged) == {"title", "steps"}


def test_empty_text_gives_empty_flagged_result() -> None:
    result = extract("   \n ", CTX)
    assert result.title is None and result.due_at is None
    assert {"title", "due_at"} <= set(result.flagged)


def test_teams_style_forwarded_message() -> None:
    text = """Assignments
Database Systems
Assignment 2 - Normalisation
Due tomorrow at 11:59 PM
Assigned
Instructions
1. Normalise the tables to 3NF
2. Draw the final ER diagram"""
    result = extract(text, CTX)
    assert result.title == "Assignment 2 - Normalisation"  # Teams labels skipped
    assert result.subject == SUBJECTS[0]
    assert result.due_at == pp(15, 23, 59)
    assert result.status == "todo"
    assert result.steps == ["Normalise the tables to 3NF", "Draw the final ER diagram"]


def test_FR09_teams_page_title_skips_navigation_and_status_bar() -> None:
    """A real Teams 'Turned in' page: the title is the assignment name, not the top bar."""
    text = (
        "< Back\nTurned in Sun Dec 13, 2026 at 5:03 PM\nUndo turn in\nPrototype\nPoints\n"
        "Due yesterday at 11:59 PM · Multiple submissions allowed\nNo points\nInstructions\nNone\nMy work\n"
        "https://www.figma.com/proto/abc/Study\nwww.figma.com\nAttach + New"
    )
    from datetime import datetime, timezone
    from app.ml.extract import ExtractContext, extract

    result = extract(text, ExtractContext(now=datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)))
    assert result.title == "Prototype"
    assert result.status == "done"


def test_FR09_teams_title_when_ocr_joined_the_top_bar() -> None:
    """Even if OCR joins a whole row, the top bar and the 'Points' column don't become the title."""
    text = (
        "< Back Turned in Sun Dec 13, 2026 at 5:03 PM Undo turn in\nPrototype Points\n"
        "Due yesterday at 11:59 PM · Multiple submissions allowed No points\nInstructions\nNone"
    )
    from datetime import datetime, timezone
    from app.ml.extract import ExtractContext, extract

    result = extract(text, ExtractContext(now=datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)))
    assert result.title == "Prototype"
    assert result.status == "done"
