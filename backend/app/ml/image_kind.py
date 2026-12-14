"""Quick check before the ML runs: screenshot (printed path) or photo (handwriting path).

v1 heuristic (CLAUDE.md section 7: "Start with a simple heuristic"):
1. Before OCR: screenshots are flat. Large areas of neighbouring pixels are exactly equal,
   even after Telegram's JPEG compression. Camera photos have sensor noise, so almost no
   neighbours are equal. Measured: screenshots ~0.95, photos of paper ~0.2.
2. After OCR: known Teams words (e.g. "Turned in", "Assignments") mean a screenshot, even when
   it was a phone photo of a laptop screen.
"""
from __future__ import annotations

import re
from typing import Literal

import numpy as np

FLAT_THRESHOLD = 0.6
MIN_TEAMS_WORDS = 2
TEAMS_WORDS = re.compile(
    r"\b(?:assignments?|turned in|not turned in|assigned|missing|due|points|instructions|"
    r"hand in|turn in|my work|reference materials|microsoft teams|class notebook|grade)\b",
    re.IGNORECASE,
)

ImageKind = Literal["screenshot", "handwriting"]


def flatness(rgb: np.ndarray) -> float:
    """Share of horizontally neighbouring pixels (every 2nd pixel) that are exactly equal."""
    gray = rgb.mean(axis=2).astype(np.int16) if rgb.ndim == 3 else rgb.astype(np.int16)
    sample = gray[::2, ::2]
    if sample.shape[1] < 2:
        return 0.0
    return float((np.diff(sample, axis=1) == 0).mean())


def kind_before_ocr(rgb: np.ndarray) -> ImageKind:
    return "screenshot" if flatness(rgb) >= FLAT_THRESHOLD else "handwriting"


def teams_word_count(text: str) -> int:
    return len({m.group(0).lower() for m in TEAMS_WORDS.finditer(text)})


def kind_after_ocr(first_guess: ImageKind, text: str) -> ImageKind:
    return "screenshot" if teams_word_count(text) >= MIN_TEAMS_WORDS else first_guess
