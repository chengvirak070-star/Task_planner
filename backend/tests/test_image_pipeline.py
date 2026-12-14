"""Image import without a trained model (milestone 5): FR-09, FR-13, NFR-10."""
from __future__ import annotations

import io
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from app.ml import detect, ocr
from app.ml.extract import SubjectRef
from app.ml.image_kind import flatness, kind_after_ocr, kind_before_ocr
from app.ml.ocr import OcrLine
from app.ml.pipeline import run_image_import, run_import

NOW = datetime(2026, 12, 14, 9, 30, tzinfo=UTC)  # Monday 16:30 in Phnom Penh
SUBJECTS = [SubjectRef(1, "Database Systems")]

TEAMS_LINES = [
    "Assignments",
    "Database Systems",
    "Assignment 2 - Normalisation",
    "Due tomorrow at 11:59 PM",
    "Assigned",
    "Instructions",
    "1. Normalise the tables to 3NF",
    "2. Draw the final ER diagram",
]


# ---- test images -------------------------------------------------------------------
def screenshot(lines: list[str] = TEAMS_LINES) -> Image.Image:
    """A flat, Teams-like UI with real text (Pillow's built-in font: no font files needed)."""
    img = Image.new("RGB", (900, 100 + 60 * len(lines)), "white")
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 900, 60], fill=(70, 71, 117))
    font = ImageFont.load_default(size=24)
    for i, line in enumerate(lines):
        draw.text((40, 90 + 60 * i), line, font=font, fill=(36, 36, 36))
    return img


def paper_photo() -> Image.Image:
    """Uneven light and sensor noise, like a phone photo of a notebook page."""
    rng = np.random.default_rng(0)
    yy, xx = np.mgrid[0:600, 0:800]
    paper = 200 + 30 * xx / 800 - 25 * yy / 600 + rng.normal(0, 6, (600, 800))
    rgb = np.clip(np.stack([paper, paper * 0.97, paper * 0.9], -1), 0, 255).astype(np.uint8)
    return Image.fromarray(rgb)


def as_jpeg(img: Image.Image, quality: int = 75) -> Image.Image:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGB")


def save(img: Image.Image, tmp_path: Path, name: str = "img.png") -> str:
    path = tmp_path / name
    img.save(path)
    return str(path)


class FakeOcr:
    """Returns fixed lines, top to bottom; records what it was given."""

    name = "fake"

    def __init__(self, lines: list[str], score: float = 0.98) -> None:
        self.lines = lines
        self.score = score
        self.calls = 0

    def read(self, image: np.ndarray) -> list[OcrLine]:
        self.calls += 1
        return [OcrLine(t, self.score, (10, 40 * i, 400, 40 * i + 30)) for i, t in enumerate(self.lines)]


@pytest.fixture(autouse=True)
def restore_engine() -> Iterator[None]:
    yield
    ocr.reset_printed_ocr()


def run(path: str, **kwargs: object):
    return run_image_import(path, subjects=SUBJECTS, timezone="Asia/Phnom_Penh", now=NOW, **kwargs)


# ---- screenshot or photo? -------------------------------------------------------------
def test_screenshots_are_flat_even_after_jpeg() -> None:
    assert flatness(np.asarray(screenshot())) > 0.9
    assert flatness(np.asarray(as_jpeg(screenshot(), 60))) > 0.8
    assert kind_before_ocr(np.asarray(as_jpeg(screenshot()))) == "screenshot"


def test_paper_photos_are_not_flat() -> None:
    assert flatness(np.asarray(paper_photo())) < 0.4
    assert kind_before_ocr(np.asarray(as_jpeg(paper_photo()))) == "handwriting"


def test_teams_words_turn_a_photo_into_a_screenshot() -> None:
    assert kind_after_ocr("handwriting", "Assignments\nLab 2\nTurned in") == "screenshot"
    assert kind_after_ocr("handwriting", "Lab 2 notes\nread chapter 4") == "handwriting"


# ---- OCR text ---------------------------------------------------------------------------
def test_lines_join_by_row_in_reading_order() -> None:
    lines = [
        OcrLine("Due", 0.99, (10, 100, 50, 120)),
        OcrLine("Title", 0.99, (10, 10, 80, 30)),
        OcrLine("Friday 11:30", 0.97, (60, 102, 200, 122)),  # same row as "Due"
        OcrLine("smudge", 0.2, (10, 200, 60, 220)),  # too unsure: dropped
    ]
    assert ocr.lines_to_text(lines) == "Title\nDue Friday 11:30"
    assert ocr.mean_score(lines) == pytest.approx((0.99 + 0.99 + 0.97) / 3)


# ---- pipeline with a fake OCR engine -----------------------------------------------------
def test_FR09_screenshot_fills_in_the_task(tmp_path: Path) -> None:
    ocr.set_printed_ocr(FakeOcr(TEAMS_LINES))
    result = run(save(screenshot(), tmp_path))
    assert result.ok and result.kind == "screenshot"
    assert result.title == "Assignment 2 - Normalisation"
    assert result.subject == SUBJECTS[0]
    assert result.due_at == datetime(2026, 12, 15, 16, 59, tzinfo=UTC)  # 23:59 Phnom Penh
    assert result.status == "todo"
    assert result.steps == ["Normalise the tables to 3NF", "Draw the final ER diagram"]
    assert "Turned in" not in result.raw_text and "Assignments" in result.raw_text


def test_FR13_turned_in_screenshot_is_done(tmp_path: Path) -> None:
    ocr.set_printed_ocr(FakeOcr(["Assignments", "Lab 1 - Subnetting", "Turned in", "Due Dec 10"]))
    result = run(save(screenshot(), tmp_path))
    assert result.status == "done"
    assert result.title == "Lab 1 - Subnetting"


def test_unsure_ocr_flags_fields(tmp_path: Path) -> None:
    ocr.set_printed_ocr(FakeOcr(TEAMS_LINES, score=0.6))  # 0.85 title confidence * 0.6 < 0.6
    result = run(save(screenshot(), tmp_path))
    assert result.title is None and "title" in result.flagged


def test_photo_kind_is_handwriting(tmp_path: Path) -> None:
    ocr.set_printed_ocr(FakeOcr(["Read chapter 4", "Due Friday"]))
    result = run(save(as_jpeg(paper_photo()), tmp_path, "photo.jpg"))
    assert result.kind == "handwriting" and result.title == "Read chapter 4"


def test_large_images_are_scaled_down(tmp_path: Path) -> None:
    seen: list[tuple[int, ...]] = []

    class Recorder(FakeOcr):
        def read(self, image: np.ndarray) -> list[OcrLine]:
            seen.append(image.shape)
            return super().read(image)

    ocr.set_printed_ocr(Recorder(["Lab"]))
    run(save(Image.new("RGB", (4000, 3000), "white"), tmp_path))
    assert max(seen[0][:2]) == 1600


def test_detector_skipped_without_weights(tmp_path: Path) -> None:
    assert detect.get_detector(str(tmp_path / "missing.pt")) is None
    ocr.set_printed_ocr(FakeOcr(TEAMS_LINES))
    result = run(save(screenshot(), tmp_path), weights_path=str(tmp_path / "missing.pt"))
    assert result.ok  # the app works before the model is trained


# ---- NFR-10: any failure gives an empty result --------------------------------------------
def test_NFR10_ocr_crash_gives_empty_result(tmp_path: Path) -> None:
    class Broken(FakeOcr):
        def read(self, image: np.ndarray) -> list[OcrLine]:
            raise RuntimeError("model crashed")

    ocr.set_printed_ocr(Broken([]))
    result = run(save(screenshot(), tmp_path))
    assert not result.ok and result.title is None and result.steps == []


def test_NFR10_no_ocr_engine_gives_empty_result(tmp_path: Path) -> None:
    ocr.set_printed_ocr(None)
    assert not run(save(screenshot(), tmp_path)).ok


def test_NFR10_not_an_image_gives_empty_result(tmp_path: Path) -> None:
    path = tmp_path / "fake.png"
    path.write_bytes(b"this is not an image")
    assert not run(str(path)).ok


def test_NFR10_blank_image_gives_empty_result(tmp_path: Path) -> None:
    ocr.set_printed_ocr(FakeOcr([]))
    assert not run(save(Image.new("RGB", (300, 300), "white"), tmp_path)).ok


def test_run_import_routes_images(tmp_path: Path) -> None:
    ocr.set_printed_ocr(FakeOcr(TEAMS_LINES))
    result = run_import(save(screenshot(), tmp_path), "image", subjects=SUBJECTS, now=NOW)
    assert result.ok and result.kind == "screenshot"


# ---- the real PaddleOCR engine -------------------------------------------------------------
@pytest.mark.slow
def test_FR09_real_paddleocr_reads_teams_screenshot(tmp_path: Path) -> None:
    pytest.importorskip("paddleocr")
    ocr.reset_printed_ocr()
    engine = ocr.get_printed_ocr()
    if engine is None or engine.name != "paddleocr":
        pytest.skip("PaddleOCR could not load (models need a first-time download)")
    path = save(as_jpeg(screenshot(), 85), tmp_path, "teams.jpg")  # as Telegram sends photos
    started = time.perf_counter()
    result = run(path)
    elapsed = time.perf_counter() - started
    assert result.ok and result.kind == "screenshot"
    assert result.title == "Assignment 2 - Normalisation"
    assert result.subject == SUBJECTS[0]
    assert result.due_at == datetime(2026, 12, 15, 16, 59, tzinfo=UTC)
    assert result.steps == ["Normalise the tables to 3NF", "Draw the final ER diagram"]
    assert elapsed < 10  # NFR-02 limit (target 5 s)


def test_FR09_ocr_rows_split_at_wide_gaps() -> None:
    from app.ml.ocr import OcrLine, lines_to_text

    lines = [
        OcrLine("< Back", 0.99, (20, 10, 80, 30)),
        OcrLine("Turned in Sun Dec 13", 0.99, (700, 12, 900, 30)),
        OcrLine("Undo turn in", 0.99, (950, 10, 1050, 30)),
        OcrLine("Prototype", 0.99, (20, 60, 140, 84)),
        OcrLine("Points", 0.99, (500, 60, 560, 80)),
        OcrLine("Due", 0.99, (20, 100, 50, 116)),
        OcrLine("Friday", 0.99, (56, 100, 110, 116)),  # small gap: same line
    ]
    assert lines_to_text(lines).split("\n") == [
        "< Back", "Turned in Sun Dec 13", "Undo turn in", "Prototype", "Points", "Due Friday",
    ]
