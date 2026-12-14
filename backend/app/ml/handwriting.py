"""ML-2 handwriting: TrOCR reads one line of handwriting at a time.

Where TrOCR runs (CLAUDE.md says the server is one small CPU box; TrOCR needs ~1 GB):
- TROCR_URL set   -> the separate handwriting service (handwriting_service/, e.g. a free
                     Hugging Face Space), called over HTTPS with HANDWRITING_TOKEN.
- TROCR_LOCAL=1   -> inside this process (development; needs torch + transformers).
- neither         -> None: the pipeline reads handwriting with the printed engine instead.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import sys
import threading
import urllib.request
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from PIL import Image

from app.config import REPO_ROOT, get_settings

log = logging.getLogger(__name__)

REMOTE_TIMEOUT = 60.0  # a sleeping Space takes a while to wake up
LINE_HEIGHT = 64  # crops are scaled to this height before sending: TrOCR resizes to 384 anyway


@dataclass(frozen=True)
class LineText:
    text: str
    score: float


class HandwritingOcr(Protocol):
    name: str

    def read_lines(self, images: list[np.ndarray]) -> list[LineText]: ...


def to_png_b64(image: np.ndarray) -> str:
    img = Image.fromarray(image).convert("RGB")
    if img.height > LINE_HEIGHT:
        img = img.resize((max(1, round(img.width * LINE_HEIGHT / img.height)), LINE_HEIGHT))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


class RemoteTrocr:
    name = "trocr-remote"

    def __init__(self, url: str, token: str) -> None:
        self.url = url
        self.token = token

    def read_lines(self, images: list[np.ndarray]) -> list[LineText]:
        if not images:
            return []
        body = json.dumps({"lines": [to_png_b64(img) for img in images]}).encode()
        request = urllib.request.Request(
            f"{self.url}/read",
            data=body,
            headers={"Content-Type": "application/json", "X-Handwriting-Token": self.token},
        )
        with urllib.request.urlopen(request, timeout=REMOTE_TIMEOUT) as resp:
            lines = json.loads(resp.read())["lines"]
        if len(lines) != len(images):
            raise RuntimeError("handwriting service returned the wrong number of lines")
        return [LineText(str(line["text"]), float(line["score"])) for line in lines]


class LocalTrocr:
    name = "trocr-local"

    def __init__(self, model_name: str) -> None:
        service_dir = str(REPO_ROOT / "handwriting_service")
        if service_dir not in sys.path:
            sys.path.insert(0, service_dir)
        from trocr_reader import TrocrReader

        self._reader = TrocrReader(model_name)

    def read_lines(self, images: list[np.ndarray]) -> list[LineText]:
        return [LineText(r.text, r.score) for r in self._reader.read_lines(images)]


_engine: HandwritingOcr | None = None
_tried = False
_lock = threading.Lock()


def get_handwriting_ocr() -> HandwritingOcr | None:
    global _engine, _tried
    with _lock:
        if not _tried:
            _tried = True
            settings = get_settings()
            try:
                if settings.trocr_url:
                    _engine = RemoteTrocr(settings.trocr_url, settings.handwriting_token)
                elif settings.trocr_local:
                    _engine = LocalTrocr(settings.trocr_model)
            except Exception:
                log.exception("could not load TrOCR; handwriting uses the printed engine")
                _engine = None
            log.info("handwriting OCR: %s", _engine.name if _engine else "printed engine")
        return _engine


def set_handwriting_ocr(engine: HandwritingOcr | None) -> None:
    global _engine, _tried
    with _lock:
        _engine, _tried = engine, True


def reset_handwriting_ocr() -> None:
    global _engine, _tried
    with _lock:
        _engine, _tried = None, False
