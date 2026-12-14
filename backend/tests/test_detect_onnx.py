"""ML-1 detector without torch: YOLOv8 ONNX output decoded with OpenCV (detect.py)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from app.ml import detect


def raw_output(boxes: list[tuple[float, float, float, float, int, float]], classes: int = 6, anchors: int = 50) -> np.ndarray:
    """A YOLOv8-shaped output (1, 4 + classes, anchors) holding the given (cx, cy, w, h, cls, conf)."""
    out = np.zeros((1, 4 + classes, anchors), dtype=np.float32)
    for i, (cx, cy, w, h, c, conf) in enumerate(boxes):
        out[0, :4, i] = (cx, cy, w, h)
        out[0, 4 + c, i] = conf
    return out


def test_ML1_letterbox_keeps_aspect_ratio_and_pads() -> None:
    image = np.zeros((300, 1200, 3), dtype=np.uint8)
    padded, scale, left, top = detect.letterbox(image)
    assert padded.shape == (640, 640, 3)
    assert scale == pytest.approx(640 / 1200)
    assert (left, top) == (0, (640 - 160) // 2)
    assert padded[0, 0, 0] == 114  # grey padding, as YOLOv8 trains


def test_ML1_decode_maps_boxes_back_to_the_original_image() -> None:
    # Original 1200x300 image -> scale 0.5333, padded 240 px at the top.
    scale, left, top = 640 / 1200, 0, 240
    # A title box at original (120, 30)-(600, 90) -> in letterbox space:
    cx, cy = (120 + 600) / 2 * scale, (30 + 90) / 2 * scale + top
    w, h = 480 * scale, 60 * scale
    regions = detect.decode(raw_output([(cx, cy, w, h, 0, 0.9)]), scale, left, top, 1200, 300)
    assert len(regions) == 1
    r = regions[0]
    assert r.label == "title" and r.confidence == pytest.approx(0.9)
    assert all(abs(a - b) <= 1 for a, b in zip(r.box, (120, 30, 600, 90)))


def test_ML1_decode_drops_low_confidence_and_overlaps() -> None:
    boxes = [
        (100, 100, 80, 20, 1, 0.95),  # due_date
        (102, 101, 80, 20, 1, 0.80),  # same box again: removed by NMS
        (300, 300, 80, 20, 2, 0.40),  # under 0.5: dropped
        (300, 400, 80, 20, 2, 0.70),  # status, kept
    ]
    regions = detect.decode(raw_output(boxes), 1.0, 0, 0, 640, 640)
    assert [(r.label, round(r.confidence, 2)) for r in regions] == [("due_date", 0.95), ("status", 0.7)]


def test_ML1_decode_clips_boxes_to_the_image() -> None:
    regions = detect.decode(raw_output([(5, 5, 40, 40, 4, 0.9)]), 1.0, 0, 0, 640, 640)
    assert regions[0].box[:2] == (0, 0)


def test_ML1_onnx_weights_choose_the_opencv_detector(tmp_path: Path, monkeypatch) -> None:
    weights = tmp_path / "detect.onnx"
    weights.write_bytes(b"x")
    made = []
    monkeypatch.setattr(detect, "OnnxDetector", lambda path: made.append(path) or "onnx-detector")
    detect.reset_detector()
    try:
        assert detect.get_detector(str(weights)) == "onnx-detector"
        assert made == [weights]
    finally:
        detect.reset_detector()
