"""training/evaluate.py (milestone 10): metric functions and a run on the sample split."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from app.ml import ocr
from tests.test_image_pipeline import FakeOcr

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("evaluate", REPO / "training" / "evaluate.py")
evaluate = importlib.util.module_from_spec(spec)
sys.modules["evaluate"] = evaluate  # dataclasses look their module up here
spec.loader.exec_module(evaluate)


def test_edit_distance() -> None:
    assert evaluate.edit_distance("kitten", "sitting") == 3
    assert evaluate.edit_distance("", "abc") == 3
    assert evaluate.edit_distance("same", "same") == 0


def test_cer_is_total_edits_over_total_chars() -> None:
    assert evaluate.cer([("Lab 1", "Lab 1"), ("Lob  2", "Lab 2")]) == pytest.approx(1 / 10)
    assert evaluate.cer([]) is None


def test_due_and_title_matching() -> None:
    from datetime import UTC, datetime

    assert evaluate.same_title(" lab  3 ", "Lab 3")
    assert evaluate.same_due(datetime(2026, 12, 18, 4, 30, tzinfo=UTC), "2026-12-18T04:30:00+00:00")
    assert evaluate.same_due(None, None) and not evaluate.same_due(None, "2026-12-18T04:30:00+00:00")


def test_sample_extraction_set_meets_target() -> None:
    samples = evaluate.extraction_samples(REPO / "training" / "samples" / "extraction.jsonl")
    accuracy = evaluate.evaluate_extraction(samples, REPO / "training" / "samples")
    assert len(samples) == 5 and accuracy >= evaluate.TARGETS["extraction"]


def test_report_runs_on_sample_split(capsys: pytest.CaptureFixture[str]) -> None:
    ocr.set_printed_ocr(FakeOcr(["Assignment 2 - Normalisation", "Due tomorrow at 11:59 PM", "Assigned"]))
    try:
        assert evaluate.main(["--data", str(REPO / "training" / "samples"), "--weights", "missing.pt"]) == 0
    finally:
        ocr.reset_printed_ocr()
    out = capsys.readouterr().out
    assert "Ready model vs fine-tuned" in out and "ML-3 title and due both correct" in out
