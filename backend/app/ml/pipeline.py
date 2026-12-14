"""ML import pipeline: one entry point, `run_import`.

Stages (CLAUDE.md section 6): ML-1 detect -> ML-2 OCR -> ML-3 extract.
- text  (milestone 4): straight to ML-3.
- image (milestones 5, 7): quick screenshot/photo check, ML-1 if weights exist (else the
  whole image), then PaddleOCR for printed text; for handwriting, PaddleOCR finds the lines and
  TrOCR reads them (app/ml/handwriting.py). Then ML-3.
- pdf   (milestone 6): PyMuPDF reads the text layer and skips OCR. A scanned page (no text
  layer) is rendered to an image and goes through ML-1 and ML-2 like a photo.

Rule NFR-10: if any stage throws, return an empty result (ok=False). The bot then replies
"Couldn't read this, tap Edit to type it". Nothing here ever writes to the tasks table.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal

import numpy as np
from PIL import Image, ImageOps

from app.ml import detect, handwriting, ocr
from app.ml.extract import FIELDS, ExtractContext, Extraction, SubjectRef, extract
from app.ml.image_kind import kind_after_ocr, kind_before_ocr

log = logging.getLogger(__name__)

FileType = Literal["text", "image", "pdf"]
Kind = Literal["text", "screenshot", "handwriting", "pdf"]
MAX_SIDE = 1600  # larger images are scaled down: OCR time grows with pixels, accuracy barely does
MAX_PDF_PAGES = 5  # the title, due date and parts are near the start; keeps imports under NFR-02
SCANNED_PAGE_CHARS = 20  # a page with less real text than this is treated as a scan
PDF_RENDER_DPI = 150
# TrOCR takes ~1 s per line on a small CPU; the title and due date are near the top of a page.
MAX_HANDWRITING_LINES = 8


@dataclass(frozen=True)
class ImportResult:
    ok: bool
    kind: Kind
    raw_text: str
    title: str | None = None
    subject: SubjectRef | None = None
    due_at: datetime | None = None  # UTC
    status: Literal["todo", "done"] = "todo"
    steps: list[str] = field(default_factory=list)
    confidence: dict[str, float] = field(default_factory=dict)
    flagged: list[str] = field(default_factory=lambda: list(FIELDS))

    @property
    def overall_confidence(self) -> float:
        return round(sum(self.confidence.values()) / len(self.confidence), 2) if self.confidence else 0.0


def empty_result(kind: Kind, raw_text: str = "") -> ImportResult:
    return ImportResult(ok=False, kind=kind, raw_text=raw_text)


def _result(kind: Kind, text: str, found: Extraction) -> ImportResult:
    return ImportResult(
        ok=True,
        kind=kind,
        raw_text=text,
        title=found.title,
        subject=found.subject,
        due_at=found.due_at,
        status=found.status,
        steps=found.steps,
        confidence=found.confidence,
        flagged=found.flagged,
    )


def run_text_import(
    text: str,
    *,
    subjects: Sequence[SubjectRef] = (),
    timezone: str = "Asia/Phnom_Penh",
    now: datetime | None = None,
) -> ImportResult:
    """A typed or forwarded message: straight to ML-3."""
    try:
        found = extract(text, ExtractContext(subjects=subjects, timezone=timezone, now=now))
    except Exception:
        log.exception("text extraction failed")
        return empty_result("text", text)
    return _result("text", text, found)


def load_image(path: str) -> np.ndarray:
    """RGB pixels, upright (phone EXIF rotation applied), at most MAX_SIDE on the long side."""
    with Image.open(path) as img:
        img.draft("RGB", (MAX_SIDE, MAX_SIDE))  # JPEG: decode at reduced size, not all 12 MP
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((MAX_SIDE, MAX_SIDE))
        return np.asarray(img)


@dataclass(frozen=True)
class ImageText:
    text: str
    score: float  # how sure OCR was, 0..1
    title_hint: str | None = None  # text of the detector's `title` box


REGION_PAD = 4  # pixels around each box, so OCR sees whole letters


def crop(rgb: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    h, w = rgb.shape[:2]
    x0, y0, x1, y1 = box
    return rgb[max(0, y0 - REGION_PAD) : min(h, y1 + REGION_PAD), max(0, x0 - REGION_PAD) : min(w, x1 + REGION_PAD)]


def trocr_lines(
    rgb: np.ndarray, boxes: list[tuple[int, int, int, int]], hand: handwriting.HandwritingOcr
) -> list[ocr.OcrLine]:
    """TrOCR on each line box (one call for all lines), keeping the boxes for reading order."""
    reads = hand.read_lines([crop(rgb, b) for b in boxes]) if boxes else []
    return [ocr.OcrLine(r.text, r.score, b) for r, b in zip(reads, boxes, strict=True)]


def read_regions(
    rgb: np.ndarray,
    regions: list[detect.Region],
    engine: ocr.PrintedOcr,
    hand: handwriting.HandwritingOcr | None = None,
) -> ImageText:
    """ML-2 inside each ML-1 box, top to bottom: `handwriting_line` boxes go to TrOCR
    (when available), every other box to the printed engine."""
    ordered = sorted(regions, key=lambda r: (r.box[1], r.box[0]))
    hand_regions = [r for r in ordered if r.label == "handwriting_line"] if hand else []
    hand_text = {id(r): line for r, line in zip(hand_regions, trocr_lines(rgb, [r.box for r in hand_regions], hand))}
    parts: list[tuple[str, float]] = []
    title_hint = None
    for region in ordered:
        if id(region) in hand_text:
            lines = [hand_text[id(region)]]
        else:
            lines = engine.read(crop(rgb, region.box))
        text = ocr.lines_to_text(lines)
        if not text.strip():
            continue
        parts.append((text, ocr.mean_score(lines)))
        if region.label == "title" and title_hint is None:
            title_hint = text.replace("\n", " ")
    if not parts:
        return ImageText("", 0.0)
    return ImageText("\n".join(t for t, _ in parts), sum(s for _, s in parts) / len(parts), title_hint)


def read_image(rgb: np.ndarray, weights_path: str, handwritten: bool = False) -> ImageText:
    """ML-1 + ML-2. With trained weights, OCR runs inside each detected box; without them
    (or when the detector finds nothing), on the whole image. For a photo of handwriting,
    PaddleOCR finds the lines and TrOCR reads them (unless the text turns out to be a
    Teams screen after all)."""
    engine = ocr.get_printed_ocr()
    if engine is None:
        raise RuntimeError("no OCR engine available")
    hand = handwriting.get_handwriting_ocr() if handwritten else None
    detector = detect.get_detector(weights_path)
    if detector is not None:
        regions = detector.detect(rgb)
        if regions:
            found = read_regions(rgb, regions, engine, hand)
            if found.text.strip():
                return found
    lines = engine.read(rgb)
    printed = ImageText(ocr.lines_to_text(lines), ocr.mean_score(lines))
    if hand is None or kind_after_ocr("handwriting", printed.text) == "screenshot":
        return printed
    boxes = sorted((ln.box for ln in lines), key=lambda b: (b[1], b[0]))[:MAX_HANDWRITING_LINES]
    hand_lines = [ln for ln in trocr_lines(rgb, boxes, hand) if ln.text.strip()]
    if not hand_lines:
        return printed
    # TrOCR scores are token probabilities: keep every line, the low ones still count in the mean.
    return ImageText(ocr.lines_to_text(hand_lines, min_score=0.0), ocr.mean_score(hand_lines, min_score=0.0))


def read_image_text(rgb: np.ndarray, weights_path: str) -> tuple[str, float]:
    found = read_image(rgb, weights_path)
    return found.text, found.score


def run_image_import(
    path: str,
    *,
    subjects: Sequence[SubjectRef] = (),
    timezone: str = "Asia/Phnom_Penh",
    now: datetime | None = None,
    weights_path: str = "",
) -> ImportResult:
    """FR-09 (screenshots) and FR-11 (photos of handwriting)."""
    kind: Kind = "screenshot"
    try:
        rgb = load_image(path)
        kind = kind_before_ocr(rgb)
        found = read_image(rgb, weights_path, handwritten=kind == "handwriting")
        if not found.text.strip():
            return empty_result(kind)
        kind = kind_after_ocr(kind, found.text)
        ctx = ExtractContext(subjects=subjects, timezone=timezone, now=now, title_hint=found.title_hint)
        return _result(kind, found.text, extract(found.text, ctx, confidence_scale=found.score))
    except Exception:
        log.exception("image import failed")
        return empty_result(kind)


def pdf_page_texts(path: str, weights_path: str = "") -> tuple[str, float]:
    """Text of the first pages, in order, and how sure we are (1.0 for a real text layer)."""
    import pymupdf  # loaded only for PDFs

    texts: list[str] = []
    scores: list[float] = []
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise ValueError("password-protected PDF")
        for page in doc.pages(0, min(MAX_PDF_PAGES, doc.page_count)):
            text = page.get_text("text").strip()
            if len(text) >= SCANNED_PAGE_CHARS:
                texts.append(text)
                scores.append(1.0)
                continue
            pix = page.get_pixmap(dpi=PDF_RENDER_DPI, colorspace=pymupdf.csRGB, alpha=False)
            rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
            page_text, score = read_image_text(rgb, weights_path)
            if page_text.strip():
                texts.append(page_text)
                scores.append(score)
    return "\n".join(texts), (sum(scores) / len(scores) if scores else 0.0)


def run_pdf_import(
    path: str,
    *,
    subjects: Sequence[SubjectRef] = (),
    timezone: str = "Asia/Phnom_Penh",
    now: datetime | None = None,
    weights_path: str = "",
) -> ImportResult:
    """FR-10: title, due date, and numbered parts as steps."""
    try:
        text, score = pdf_page_texts(path, weights_path)
        if not text.strip():
            return empty_result("pdf")
        ctx = ExtractContext(subjects=subjects, timezone=timezone, now=now)
        return _result("pdf", text, extract(text, ctx, confidence_scale=score))
    except Exception:
        log.exception("pdf import failed")
        return empty_result("pdf")


def run_import(
    path: str,
    file_type: FileType,
    *,
    subjects: Sequence[SubjectRef] = (),
    timezone: str = "Asia/Phnom_Penh",
    now: datetime | None = None,
    weights_path: str = "",
) -> ImportResult:
    """Entry point from CLAUDE.md. Extraction also needs the student's subjects and timezone."""
    if file_type == "text":
        try:
            text = Path(path).read_text(encoding="utf-8")
        except Exception:
            log.exception("could not read text file %s", path)
            return empty_result("text")
        return run_text_import(text, subjects=subjects, timezone=timezone, now=now)
    if file_type == "image":
        return run_image_import(path, subjects=subjects, timezone=timezone, now=now, weights_path=weights_path)
    if file_type == "pdf":
        return run_pdf_import(path, subjects=subjects, timezone=timezone, now=now, weights_path=weights_path)
    log.warning("unknown file type %s", file_type)
    return empty_result("text")
