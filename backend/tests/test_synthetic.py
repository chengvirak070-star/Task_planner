"""training/make_synthetic.py: practice detector images with correct YOLO labels."""
from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("make_synthetic", REPO / "training" / "make_synthetic.py")
synth = importlib.util.module_from_spec(spec)
sys.modules["make_synthetic"] = synth
spec.loader.exec_module(synth)


def read_labels(path: Path) -> list[tuple[int, float, float, float, float]]:
    rows = []
    for line in path.read_text().split("\n"):
        if line.strip():
            c, *vals = line.split()
            rows.append((int(c), *map(float, vals)))
    return rows


def test_images_and_labels_match_the_notebook_layout(tmp_path: Path) -> None:
    synth.generate(tmp_path, count=12, groups=3, seed=1, today=date(2026, 12, 14))
    images = sorted((tmp_path / "images").rglob("*.jpg"))
    assert len(images) == 12
    assert {p.parent.name for p in images} == {"synthetic_00", "synthetic_01", "synthetic_02"}
    for img in images:
        label = tmp_path / "labels" / img.parent.name / (img.stem + ".txt")
        rows = read_labels(label)
        classes = {r[0] for r in rows}
        assert {synth.TITLE, synth.DUE} <= classes
        assert all(0 <= c < 5 for c in classes)  # never handwriting_line
        assert all(0 <= v <= 1 for r in rows for v in r[1:])


def test_boxes_sit_on_drawn_text(tmp_path: Path) -> None:
    """Every labelled box must contain ink: a mis-placed box would teach the model garbage."""
    synth.generate(tmp_path, count=6, groups=2, seed=2, today=date(2026, 12, 14))
    for img_path in sorted((tmp_path / "images").rglob("*.jpg")):
        rgb = np.asarray(Image.open(img_path).convert("L"), dtype=np.int16)
        h, w = rgb.shape
        for _, cx, cy, bw, bh in read_labels(tmp_path / "labels" / img_path.parent.name / (img_path.stem + ".txt")):
            x0, x1 = int((cx - bw / 2) * w), int((cx + bw / 2) * w)
            y0, y1 = int((cy - bh / 2) * h), int((cy + bh / 2) * h)
            patch = rgb[y0:y1, x0:x1]
            assert patch.size and patch.max() - patch.min() > 60, img_path.name


def test_same_seed_same_images(tmp_path: Path) -> None:
    synth.generate(tmp_path / "a", count=2, seed=7, today=date(2026, 12, 14))
    synth.generate(tmp_path / "b", count=2, seed=7, today=date(2026, 12, 14))
    a = sorted((tmp_path / "a" / "labels").rglob("*.txt"))
    b = sorted((tmp_path / "b" / "labels").rglob("*.txt"))
    assert [p.read_text() for p in a] == [p.read_text() for p in b]
