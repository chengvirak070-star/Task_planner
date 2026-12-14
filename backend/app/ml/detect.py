"""ML-1 Detect: YOLOv8 finds text regions.

Classes: title, due_date, status, class_name, body_text, handwriting_line. Images are resized to
640 px and boxes under 0.5 confidence are dropped.

The app must work before the model is trained: if the weights file (DETECT_WEIGHTS) or the
ultralytics package is missing, `get_detector()` returns None and the pipeline runs OCR on the
whole image. Plugging in trained weights is milestone 8.

Two ways to run the weights:
- `detect.onnx` (exported by detect_train.ipynb): OpenCV, which PaddleOCR already installs. No
  torch, so it fits a small free server. Use this in production.
- `detect.pt`: the ultralytics package (brings torch, ~1 GB). Handy for local comparisons.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

CLASSES = ("title", "due_date", "status", "class_name", "body_text", "handwriting_line")
IMAGE_SIZE = 640
MIN_CONFIDENCE = 0.5


@dataclass(frozen=True)
class Region:
    label: str
    confidence: float
    box: tuple[int, int, int, int]  # x0, y0, x1, y1


class Detector:
    def __init__(self, weights: Path) -> None:
        from ultralytics import YOLO  # only when weights exist

        self._model = YOLO(str(weights))
        self._lock = threading.Lock()

    def detect(self, image: np.ndarray) -> list[Region]:
        with self._lock:
            # ultralytics reads numpy arrays as OpenCV BGR; the pipeline gives RGB.
            result = self._model.predict(image[:, :, ::-1], imgsz=IMAGE_SIZE, conf=MIN_CONFIDENCE, verbose=False)[0]
        names = result.names
        regions = []
        for box, conf, cls in zip(result.boxes.xyxy.tolist(), result.boxes.conf.tolist(), result.boxes.cls.tolist()):
            x0, y0, x1, y1 = (int(v) for v in box)
            regions.append(Region(names[int(cls)], float(conf), (x0, y0, x1, y1)))
        return regions


def letterbox(image: np.ndarray, size: int = IMAGE_SIZE) -> tuple[np.ndarray, float, int, int]:
    """Scale to fit size x size keeping the aspect ratio, pad with grey (as YOLOv8 trains)."""
    import cv2

    h, w = image.shape[:2]
    scale = min(size / h, size / w)
    nh, nw = round(h * scale), round(w * scale)
    resized = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_LINEAR)
    top, left = (size - nh) // 2, (size - nw) // 2
    out = np.full((size, size, 3), 114, dtype=np.uint8)
    out[top:top + nh, left:left + nw] = resized
    return out, scale, left, top


def decode(output: np.ndarray, scale: float, left: int, top: int, width: int, height: int,
           names: tuple[str, ...] = CLASSES, min_conf: float = MIN_CONFIDENCE) -> list[Region]:
    """YOLOv8 raw output (1, 4 + classes, anchors) -> regions in original image pixels, after NMS."""
    import cv2

    rows = output[0].T  # anchors x (cx, cy, w, h, class scores...)
    scores = rows[:, 4:]
    cls = scores.argmax(axis=1)
    conf = scores[np.arange(len(rows)), cls]
    keep = conf >= min_conf
    rows, cls, conf = rows[keep], cls[keep], conf[keep]
    if not len(rows):
        return []
    cx, cy, bw, bh = rows[:, 0], rows[:, 1], rows[:, 2], rows[:, 3]
    x0 = np.clip((cx - bw / 2 - left) / scale, 0, width)
    y0 = np.clip((cy - bh / 2 - top) / scale, 0, height)
    x1 = np.clip((cx + bw / 2 - left) / scale, 0, width)
    y1 = np.clip((cy + bh / 2 - top) / scale, 0, height)
    regions = []
    for c in np.unique(cls):  # NMS per class, like ultralytics
        idx = np.where(cls == c)[0]
        boxes = [[float(x0[i]), float(y0[i]), float(x1[i] - x0[i]), float(y1[i] - y0[i])] for i in idx]
        for k in np.array(cv2.dnn.NMSBoxes(boxes, conf[idx].tolist(), min_conf, 0.7)).flatten():
            i = idx[int(k)]
            label = names[int(c)] if int(c) < len(names) else str(int(c))
            regions.append(Region(label, float(conf[i]), (int(x0[i]), int(y0[i]), int(x1[i]), int(y1[i]))))
    return sorted(regions, key=lambda r: (r.box[1], r.box[0]))


class OnnxDetector:
    """detect.onnx through OpenCV's DNN module: no torch needed."""

    def __init__(self, weights: Path, names: tuple[str, ...] = CLASSES) -> None:
        import cv2

        self._net = cv2.dnn.readNetFromONNX(str(weights))
        self._names = names
        self._lock = threading.Lock()

    def detect(self, image: np.ndarray) -> list[Region]:
        import cv2

        h, w = image.shape[:2]
        padded, scale, left, top = letterbox(image)
        blob = cv2.dnn.blobFromImage(padded, 1 / 255.0, (IMAGE_SIZE, IMAGE_SIZE), swapRB=False)
        with self._lock:
            self._net.setInput(blob)
            output = self._net.forward()
        return decode(output, scale, left, top, w, h, self._names)


def load_detector(weights: Path) -> Detector | OnnxDetector:
    return OnnxDetector(weights) if weights.suffix.lower() == ".onnx" else Detector(weights)


_detector: Detector | OnnxDetector | None = None
_loaded_from: str | None = None
_lock = threading.Lock()


def get_detector(weights_path: str) -> Detector | OnnxDetector | None:
    """The shared detector, or None when there are no weights yet (skip detection)."""
    global _detector, _loaded_from
    with _lock:
        if _loaded_from == weights_path:
            return _detector
        _loaded_from = weights_path
        _detector = None
        if not Path(weights_path).is_file():
            log.info("no detector weights at %s: OCR runs on the whole image", weights_path)
            return None
        try:
            _detector = load_detector(Path(weights_path))
        except Exception:
            log.exception("could not load detector weights %s: OCR runs on the whole image", weights_path)
        return _detector


def set_detector(detector: object | None, weights_path: str) -> None:
    """For tests: use this detector whenever `weights_path` is asked for."""
    global _detector, _loaded_from
    with _lock:
        _detector, _loaded_from = detector, weights_path  # type: ignore[assignment]


def reset_detector() -> None:
    global _detector, _loaded_from
    with _lock:
        _detector, _loaded_from = None, None
