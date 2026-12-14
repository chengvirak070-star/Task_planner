"""Milestone 7, FR-11: photos of handwriting -> PaddleOCR finds lines -> TrOCR reads them."""
from __future__ import annotations

import base64
import io
import json
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.config import get_settings
from app.ml import detect, handwriting, ocr
from app.ml.detect import Region
from app.ml.handwriting import LineText, RemoteTrocr
from app.ml.pipeline import run_image_import
from tests.test_image_pipeline import NOW, SUBJECTS, FakeOcr, as_jpeg, paper_photo, save, screenshot


class FakeTrocr:
    name = "fake-trocr"

    def __init__(self, texts: list[str], score: float = 0.9) -> None:
        self.texts = texts
        self.score = score
        self.batches: list[int] = []

    def read_lines(self, images: list[np.ndarray]) -> list[LineText]:
        self.batches.append(len(images))
        return [LineText(self.texts[i] if i < len(self.texts) else "", self.score) for i in range(len(images))]


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    ocr.reset_printed_ocr()
    handwriting.reset_handwriting_ocr()
    detect.reset_detector()


def photo(tmp_path: Path) -> str:
    return save(as_jpeg(paper_photo()), tmp_path, "notes.jpg")


def run(path: str, weights: str = ""):
    return run_image_import(path, subjects=SUBJECTS, timezone="Asia/Phnom_Penh", now=NOW, weights_path=weights)


def test_FR11_handwriting_photo_is_read_by_trocr(tmp_path: Path) -> None:
    ocr.set_printed_ocr(FakeOcr(["Rcad chaptr 4", "Duc Fridy", "1. sumary"], score=0.4))  # printed engine struggles
    trocr = FakeTrocr(["Read chapter 4", "Due Friday", "1. Write a summary"])
    handwriting.set_handwriting_ocr(trocr)
    result = run(photo(tmp_path))
    assert result.ok and result.kind == "handwriting"
    assert result.title == "Read chapter 4"
    assert result.due_at is not None
    assert result.steps == ["Write a summary"]
    assert trocr.batches == [3]  # all lines in one call


def test_FR11_teams_photo_stays_on_printed_path(tmp_path: Path) -> None:
    ocr.set_printed_ocr(FakeOcr(["Assignments", "Lab 2 - VLANs", "Turned in"]))
    trocr = FakeTrocr(["wrong"])
    handwriting.set_handwriting_ocr(trocr)
    result = run(photo(tmp_path))  # a phone photo of a laptop screen
    assert result.kind == "screenshot" and result.status == "done"
    assert trocr.batches == []


def test_screenshots_never_go_to_trocr(tmp_path: Path) -> None:
    ocr.set_printed_ocr(FakeOcr(["Lab 9", "Due Friday"]))
    trocr = FakeTrocr(["wrong"])
    handwriting.set_handwriting_ocr(trocr)
    run(save(screenshot(), tmp_path))
    assert trocr.batches == []


def test_no_trocr_falls_back_to_printed_engine(tmp_path: Path) -> None:
    ocr.set_printed_ocr(FakeOcr(["Read chapter 4", "Due Friday"]))
    handwriting.set_handwriting_ocr(None)
    assert run(photo(tmp_path)).title == "Read chapter 4"


def test_unsure_trocr_flags_fields(tmp_path: Path) -> None:
    ocr.set_printed_ocr(FakeOcr(["x", "y"]))
    handwriting.set_handwriting_ocr(FakeTrocr(["Read chapter 4", "Due Friday"], score=0.5))
    result = run(photo(tmp_path))
    assert result.title is None and "title" in result.flagged


def test_NFR10_trocr_service_down_gives_empty_result(tmp_path: Path) -> None:
    class Down(FakeTrocr):
        def read_lines(self, images: list[np.ndarray]) -> list[LineText]:
            raise OSError("service asleep")

    ocr.set_printed_ocr(FakeOcr(["a", "b"]))
    handwriting.set_handwriting_ocr(Down([]))
    assert not run(photo(tmp_path)).ok


def test_detector_handwriting_boxes_go_to_trocr(tmp_path: Path) -> None:
    class Detector:
        def detect(self, image: np.ndarray) -> list[Region]:
            return [Region("title", 0.9, (10, 10, 400, 50)), Region("handwriting_line", 0.8, (10, 100, 400, 140))]

    detect.set_detector(Detector(), "w.pt")
    ocr.set_printed_ocr(FakeOcr(["Essay plan"]))
    trocr = FakeTrocr(["Due Friday"])
    handwriting.set_handwriting_ocr(trocr)
    result = run(photo(tmp_path), weights="w.pt")
    assert result.raw_text.splitlines() == ["Essay plan", "Due Friday"]
    assert result.title == "Essay plan" and result.due_at is not None
    assert trocr.batches == [1]


# ---- remote service client -------------------------------------------------------------
def test_remote_trocr_sends_lines_and_token(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps({"model": "m", "lines": [{"text": "Lab 1", "score": 0.91}]}).encode()

    def fake_urlopen(request, timeout: float):
        seen["url"] = request.full_url
        seen["token"] = request.get_header("X-handwriting-token")
        seen["body"] = json.loads(request.data)
        return Resp()

    monkeypatch.setattr(handwriting.urllib.request, "urlopen", fake_urlopen)
    tall = np.full((200, 600, 3), 255, dtype=np.uint8)
    out = RemoteTrocr("https://hw.example", "secret").read_lines([tall])
    assert out == [LineText("Lab 1", 0.91)]
    assert seen["url"] == "https://hw.example/read" and seen["token"] == "secret"
    sent = Image.open(io.BytesIO(base64.b64decode(seen["body"]["lines"][0])))
    assert sent.height == handwriting.LINE_HEIGHT  # scaled down before sending


def test_engine_choice_follows_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TROCR_URL", "https://hw.example/")
    monkeypatch.setenv("HANDWRITING_TOKEN", "t")
    get_settings.cache_clear()
    handwriting.reset_handwriting_ocr()
    engine = handwriting.get_handwriting_ocr()
    assert isinstance(engine, RemoteTrocr) and engine.url == "https://hw.example"
    monkeypatch.setenv("TROCR_URL", "")
    get_settings.cache_clear()
    handwriting.reset_handwriting_ocr()
    assert handwriting.get_handwriting_ocr() is None


def test_only_the_top_lines_go_to_trocr(tmp_path: Path) -> None:
    from app.ml import pipeline

    ocr.set_printed_ocr(FakeOcr([f"line {i}" for i in range(20)]))
    trocr = FakeTrocr([f"Line {i}" for i in range(20)])
    handwriting.set_handwriting_ocr(trocr)
    result = run(photo(tmp_path))
    assert trocr.batches == [pipeline.MAX_HANDWRITING_LINES]
    assert result.raw_text.splitlines()[0] == "Line 0"


@pytest.mark.slow
def test_FR11_real_trocr_reads_lines() -> None:
    pytest.importorskip("transformers")
    import sys

    from PIL import ImageDraw, ImageFont

    from app.config import REPO_ROOT

    sys.path.insert(0, str(REPO_ROOT / "handwriting_service"))
    from trocr_reader import TrocrReader

    font = ImageFont.load_default(size=34)
    imgs = []
    for text in ["Read chapter 4", "Due Friday"]:
        img = Image.new("RGB", (int(font.getlength(text)) + 20, 64), "white")
        ImageDraw.Draw(img).text((10, 12), text, font=font, fill=(20, 20, 60))
        imgs.append(np.asarray(img))
    reads = TrocrReader().read_lines(imgs)
    assert [r.text for r in reads] == ["Read chapter 4", "Due Friday"]
    assert all(0 < r.score <= 1 for r in reads)
