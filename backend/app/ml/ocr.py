"""ML-2 OCR: image -> lines of text.

Printed text: PaddleOCR (PP-OCRv5 mobile models, made for CPU). If PaddleOCR can't load,
Tesseract 5 (pytesseract) is the fallback. Handwriting (TrOCR) arrives in milestone 7, and
PDFs with a text layer (PyMuPDF) in milestone 6.

Models load once (CLAUDE.md: "Load models once at startup, not once per request"): `warm_up()`
runs from the app's startup, and later calls reuse the same engine.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Protocol

import numpy as np

log = logging.getLogger(__name__)

MIN_LINE_SCORE = 0.5  # lines OCR is less sure about than this are dropped


@dataclass(frozen=True)
class OcrLine:
    text: str
    score: float  # 0..1
    box: tuple[int, int, int, int]  # x0, y0, x1, y1 in image pixels


class PrintedOcr(Protocol):
    name: str

    def read(self, image: np.ndarray) -> list[OcrLine]: ...


class PaddlePrinted:
    name = "paddleocr"

    def __init__(self) -> None:
        from paddleocr import PaddleOCR  # heavy import: only when actually used

        self._engine = PaddleOCR(
            text_detection_model_name="PP-OCRv5_mobile_det",
            text_recognition_model_name="en_PP-OCRv5_mobile_rec",
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
            # Paddle 3.3's oneDNN backend raises NotImplementedError at predict time with these
            # models (seen on Windows and on Render's Linux). Off everywhere; it also saves memory.
            enable_mkldnn=False,
            # Memory on a 512 MB server: the text finder works on at most 736 px (full-size
            # photos peaked at ~890 MB, this at ~460 MB, and is 4x faster); lines are then read
            # from the full image one at a time, so small screenshot text stays sharp.
            text_det_limit_type="max",
            text_det_limit_side_len=DETECT_SIDE,
            text_recognition_batch_size=1,
        )
        self._lock = threading.Lock()  # one prediction at a time on our single CPU server

    def read(self, image: np.ndarray) -> list[OcrLine]:
        with self._lock:
            result = self._engine.predict(image)[0]
        lines = []
        for text, score, box in zip(result["rec_texts"], result["rec_scores"], result["rec_boxes"], strict=False):
            x0, y0, x1, y1 = (int(v) for v in box)
            lines.append(OcrLine(str(text), float(score), (x0, y0, x1, y1)))
        return lines


class TesseractPrinted:
    name = "tesseract"

    def __init__(self) -> None:
        import pytesseract

        pytesseract.get_tesseract_version()  # raises if the tesseract program isn't installed
        self._tesseract = pytesseract

    def read(self, image: np.ndarray) -> list[OcrLine]:
        data = self._tesseract.image_to_data(image, output_type=self._tesseract.Output.DICT)
        rows: dict[tuple[int, int, int], list[int]] = {}
        for i, word in enumerate(data["text"]):
            if word.strip() and float(data["conf"][i]) >= 0:
                rows.setdefault((data["block_num"][i], data["par_num"][i], data["line_num"][i]), []).append(i)
        lines = []
        for idx in rows.values():
            text = " ".join(data["text"][i] for i in idx)
            score = sum(float(data["conf"][i]) for i in idx) / len(idx) / 100
            x0 = min(data["left"][i] for i in idx)
            y0 = min(data["top"][i] for i in idx)
            x1 = max(data["left"][i] + data["width"][i] for i in idx)
            y1 = max(data["top"][i] + data["height"][i] for i in idx)
            lines.append(OcrLine(text, score, (x0, y0, x1, y1)))
        return lines


_engine: PrintedOcr | None = None
_engine_tried = False
_engine_lock = threading.Lock()


def get_printed_ocr() -> PrintedOcr | None:
    """The shared printed-text engine: PaddleOCR, else Tesseract, else None (OCR unavailable)."""
    global _engine, _engine_tried
    with _engine_lock:
        if not _engine_tried:
            _engine_tried = True
            for factory in (PaddlePrinted, TesseractPrinted):
                try:
                    _engine = factory()
                    log.info("printed OCR engine: %s", _engine.name)
                    break
                except Exception:
                    log.exception("could not load %s", factory.__name__)
        return _engine


def warm_up(check: bool = False) -> None:
    """Load the OCR models now, so the first student doesn't wait for them.

    check=True also reads a small test image and raises if that fails. The Docker build uses it,
    so a broken OCR setup fails the deploy instead of failing quietly on a student's photo.
    """
    engine = get_printed_ocr()
    if not check:
        return
    if engine is None:
        raise RuntimeError("no OCR engine could be loaded")
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (320, 80), "white")
    ImageDraw.Draw(img).text((10, 25), "Due Friday 5pm", fill="black", font_size=28)
    lines = engine.read(np.asarray(img))
    if not lines:
        raise RuntimeError("OCR self-test read no text")
    log.info("OCR self-test read: %s", " ".join(line.text for line in lines))


def reset_printed_ocr() -> None:
    """For tests: forget the engine so the next call loads a real one."""
    global _engine, _engine_tried
    with _engine_lock:
        _engine, _engine_tried = None, False


def set_printed_ocr(engine: PrintedOcr | None) -> None:
    """For tests: use this engine instead of loading a real one."""
    global _engine, _engine_tried
    with _engine_lock:
        _engine, _engine_tried = engine, True


DETECT_SIDE = 736  # PaddleOCR text finder input size, long side
COLUMN_GAP = 1.5  # a gap wider than this many line heights starts a new piece of text


def split_row(row: list[OcrLine]) -> list[list[OcrLine]]:
    """Boxes on one row, left to right, split where a wide gap separates them.

    A Teams screen puts unrelated things on one row ("< Back" ... "Turned in ..." ... "Undo turn in",
    or "Prototype" in one column and "Points" in another); joining them would make nonsense lines.
    """
    row = sorted(row, key=lambda ln: ln.box[0])
    pieces = [[row[0]]]
    for prev, line in zip(row, row[1:]):
        height = max(prev.box[3] - prev.box[1], line.box[3] - line.box[1], 1)
        if line.box[0] - prev.box[2] > COLUMN_GAP * height:
            pieces.append([line])
        else:
            pieces[-1].append(line)
    return pieces


def lines_to_text(lines: list[OcrLine], min_score: float = MIN_LINE_SCORE) -> str:
    """Reading order: top to bottom; boxes on the same row are joined left to right, unless a wide
    gap shows they are separate items."""
    kept = sorted((ln for ln in lines if ln.score >= min_score and ln.text.strip()), key=lambda ln: ln.box[1])
    rows: list[list[OcrLine]] = []
    for line in kept:
        if rows:
            last = rows[-1][-1]
            middle = (line.box[1] + line.box[3]) / 2
            if last.box[1] <= middle <= last.box[3]:  # vertically overlaps the previous row
                rows[-1].append(line)
                continue
        rows.append([line])
    return "\n".join(
        " ".join(ln.text.strip() for ln in piece) for row in rows for piece in split_row(row)
    )


def mean_score(lines: list[OcrLine], min_score: float = MIN_LINE_SCORE) -> float:
    kept = [ln.score for ln in lines if ln.score >= min_score and ln.text.strip()]
    return sum(kept) / len(kept) if kept else 0.0
