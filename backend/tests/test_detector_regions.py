"""Milestone 8 code path: OCR inside detector boxes (a fake detector stands in for the
YOLOv8 weights, which are trained in Colab)."""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest

from app.ml import detect, ocr
from app.ml.detect import Region
from app.ml.ocr import OcrLine
from app.ml.pipeline import crop, run_image_import
from tests.test_image_pipeline import NOW, SUBJECTS, save, screenshot

WEIGHTS = "fake/detect.pt"


class FakeDetector:
    def __init__(self, regions: list[Region]) -> None:
        self.regions = regions

    def detect(self, image: np.ndarray) -> list[Region]:
        return self.regions


class OcrByTopEdge:
    """Returns the text planted for the crop starting at that y position (minus padding)."""

    name = "fake"

    def __init__(self, texts: dict[int, str], whole: list[str] | None = None) -> None:
        self.texts = texts
        self.whole = whole or []
        self.crops: list[tuple[int, ...]] = []

    def read(self, image: np.ndarray) -> list[OcrLine]:
        self.crops.append(image.shape)
        key = image.shape[0]  # crop height identifies the box in these tests
        if key in self.texts:
            return [OcrLine(self.texts[key], 0.97, (0, 0, 100, 20))]
        return [OcrLine(t, 0.97, (0, 30 * i, 100, 30 * i + 20)) for i, t in enumerate(self.whole)]


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    detect.reset_detector()
    ocr.reset_printed_ocr()


def box(y: int, height: int) -> tuple[int, int, int, int]:
    return (20, y, 600, y + height)


def run(path: str):
    return run_image_import(path, subjects=SUBJECTS, timezone="Asia/Phnom_Penh", now=NOW, weights_path=WEIGHTS)


def test_crop_pads_and_stays_inside_image() -> None:
    rgb = np.zeros((100, 200, 3), dtype=np.uint8)
    assert crop(rgb, (10, 10, 50, 30)).shape == (28, 48, 3)
    assert crop(rgb, (0, 0, 200, 100)).shape == (100, 200, 3)


def test_title_box_becomes_the_title(tmp_path: Path) -> None:
    # Heights 30/40/50 (+8 padding) identify the boxes to the fake OCR.
    detect.set_detector(
        FakeDetector(
            [
                Region("due_date", 0.9, box(200, 40)),
                Region("class_name", 0.9, box(100, 30)),
                Region("title", 0.9, box(150, 50)),
            ]
        ),
        WEIGHTS,
    )
    ocr.set_printed_ocr(OcrByTopEdge({38: "Database Systems", 58: "Normalisation", 48: "Due tomorrow at 11:59 PM"}))
    result = run(save(screenshot(), tmp_path))
    assert result.title == "Normalisation"  # a short title box still wins over other lines
    assert result.confidence["title"] >= 0.9
    assert result.raw_text.splitlines() == ["Database Systems", "Normalisation", "Due tomorrow at 11:59 PM"]
    assert result.due_at is not None and result.subject == SUBJECTS[0]


def test_no_regions_falls_back_to_whole_image(tmp_path: Path) -> None:
    detect.set_detector(FakeDetector([]), WEIGHTS)
    engine = OcrByTopEdge({}, whole=["Lab 4 - VLANs", "Due Friday"])
    ocr.set_printed_ocr(engine)
    result = run(save(screenshot(), tmp_path))
    assert result.title == "Lab 4 - VLANs" and len(engine.crops) == 1


def test_empty_boxes_fall_back_to_whole_image(tmp_path: Path) -> None:
    detect.set_detector(FakeDetector([Region("body_text", 0.8, box(100, 30))]), WEIGHTS)
    ocr.set_printed_ocr(OcrByTopEdge({38: "   "}, whole=["Lab 5", "Due Friday"]))
    assert run(save(screenshot(), tmp_path)).title == "Lab 5"


def test_detector_crash_gives_empty_result(tmp_path: Path) -> None:
    class Broken(FakeDetector):
        def detect(self, image: np.ndarray) -> list[Region]:
            raise RuntimeError("bad weights")

    detect.set_detector(Broken([]), WEIGHTS)
    ocr.set_printed_ocr(OcrByTopEdge({}, whole=["Lab"]))
    assert not run(save(screenshot(), tmp_path)).ok  # NFR-10
