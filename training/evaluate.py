"""Evaluation for the report (CLAUDE.md sections 11.10 and 12), run on the test split.

    python training/evaluate.py --data training/data/test [--weights backend/weights/detect.pt]

Test split layout (every part is optional; missing parts are reported as "n/a"):

    <data>/
      detect.yaml              YOLO dataset file whose `test:` points at the test images/labels
      ocr_printed/             img.png + img.txt (the exact printed text, one line per line)
      ocr_handwriting/         img.png + img.txt (the exact handwritten text)
      extraction.jsonl         one JSON object per line:
                               {"text": "...", "title": "...", "due_at": "2026-12-18T04:30:00+00:00",
                                "now": "2026-12-14T09:30:00+00:00", "timezone": "Asia/Phnom_Penh"}
                               "image": "file.png" instead of "text" runs OCR first (whole pipeline).

Targets: detection mAP@0.5 >= 0.85, printed CER <= 5 %, handwriting CER <= 15 %,
extraction (title and due date both correct) >= 80 %.

The "ready model vs fine-tuned" table compares the off-the-shelf models with the fine-tuned ones:
detection (none -> --weights). For handwriting, training/trocr_finetune.ipynb prints its own
ready-vs-fine-tuned CER on the test split; this script reports the model TROCR_MODEL points at.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

TARGETS = {"map50": 0.85, "cer_printed": 0.05, "cer_handwriting": 0.15, "extraction": 0.80}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


# ---- metrics --------------------------------------------------------------------------------
def edit_distance(a: str, b: str) -> int:
    """Levenshtein distance (insertions, deletions, substitutions), O(len(a) * len(b))."""
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def normalise(text: str) -> str:
    """Compare text, not layout: collapse whitespace, keep case and punctuation."""
    return " ".join(text.split())


def cer(pairs: Iterable[tuple[str, str]]) -> float | None:
    """Character error rate over a whole set: total edits / total reference characters."""
    edits = chars = 0
    for predicted, truth in pairs:
        truth, predicted = normalise(truth), normalise(predicted)
        edits += edit_distance(predicted, truth)
        chars += len(truth)
    return edits / chars if chars else None


def same_title(predicted: str | None, truth: str) -> bool:
    return normalise(predicted or "").casefold() == normalise(truth).casefold()


def same_due(predicted: datetime | None, truth: str | None) -> bool:
    if not truth:
        return predicted is None
    return predicted is not None and abs((predicted - datetime.fromisoformat(truth)).total_seconds()) < 60


# ---- data -----------------------------------------------------------------------------------
@dataclass
class OcrSample:
    image: Path
    truth: str


def ocr_samples(folder: Path) -> list[OcrSample]:
    if not folder.is_dir():
        return []
    samples = []
    for image in sorted(folder.iterdir()):
        label = image.with_suffix(".txt")
        if image.suffix.lower() in IMAGE_SUFFIXES and label.is_file():
            samples.append(OcrSample(image, label.read_text(encoding="utf-8")))
    return samples


def extraction_samples(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ---- evaluations -----------------------------------------------------------------------------
def evaluate_ocr(samples: list[OcrSample], read: Callable[[Path], str]) -> float | None:
    return cer((read(s.image), s.truth) for s in samples) if samples else None


def printed_reader(weights: str = "", handwritten: bool = False) -> Callable[[Path], str]:
    from app.ml.pipeline import load_image, read_image

    return lambda path: read_image(load_image(str(path)), weights, handwritten=handwritten).text


def evaluate_extraction(samples: list[dict], base: Path, weights: str = "") -> float | None:
    if not samples:
        return None
    from app.ml.extract import ExtractContext, extract
    from app.ml.pipeline import run_image_import

    correct = 0
    for s in samples:
        now = datetime.fromisoformat(s["now"]) if s.get("now") else None
        tz = s.get("timezone", "Asia/Phnom_Penh")
        if "image" in s:
            found = run_image_import(str(base / s["image"]), timezone=tz, now=now, weights_path=weights)
            title, due = found.title, found.due_at
        else:
            found = extract(s["text"], ExtractContext(timezone=tz, now=now))
            title, due = found.title, found.due_at
        correct += same_title(title, s["title"]) and same_due(due, s.get("due_at"))
    return correct / len(samples)


def evaluate_detection(data_yaml: Path, weights: str) -> float | None:
    if not data_yaml.is_file() or not weights or not Path(weights).is_file():
        return None
    try:
        from ultralytics import YOLO
    except ImportError:
        print("  (ultralytics is not installed: skipping mAP)")
        return None
    metrics = YOLO(weights).val(data=str(data_yaml), split="test", imgsz=640, conf=0.001, verbose=False)
    return float(metrics.box.map50)


def time_pipeline(samples: list[OcrSample], weights: str) -> float | None:
    """Median seconds from image file to extracted card (target <= 5 s)."""
    if not samples:
        return None
    from app.ml.pipeline import run_image_import

    times = []
    for s in samples[:10]:
        started = time.perf_counter()
        run_image_import(str(s.image), weights_path=weights)
        times.append(time.perf_counter() - started)
    return sorted(times)[len(times) // 2]


# ---- report ----------------------------------------------------------------------------------
def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f} %"


def verdict(value: float | None, target: float, higher_is_better: bool) -> str:
    if value is None:
        return "n/a"
    ok = value >= target if higher_is_better else value <= target
    return "meets target" if ok else "below target"


def table(rows: list[list[str]], header: list[str]) -> str:
    widths = [max(len(r[i]) for r in [header, *rows]) for i in range(len(header))]
    line = lambda r: "| " + " | ".join(c.ljust(w) for c, w in zip(r, widths)) + " |"  # noqa: E731
    return "\n".join([line(header), "|" + "|".join("-" * (w + 2) for w in widths) + "|", *map(line, rows)])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--data", type=Path, default=REPO / "training" / "data" / "test")
    parser.add_argument("--weights", default=str(REPO / "backend" / "weights" / "detect.pt"))
    args = parser.parse_args(argv)
    data: Path = args.data
    weights = args.weights if Path(args.weights).is_file() else ""

    printed = ocr_samples(data / "ocr_printed")
    handwriting = ocr_samples(data / "ocr_handwriting")
    extraction = extraction_samples(data / "extraction.jsonl")
    print(f"Test split: {data}")
    print(f"  printed OCR samples: {len(printed)}, handwriting: {len(handwriting)}, extraction: {len(extraction)}")
    print(f"  detector weights: {weights or 'none (whole-image OCR)'}\n")

    map50 = evaluate_detection(data / "detect.yaml", weights)
    cer_printed_ready = evaluate_ocr(printed, printed_reader("")) if printed else None
    cer_printed_tuned = evaluate_ocr(printed, printed_reader(weights)) if printed and weights else None
    # Handwriting: PaddleOCR finds lines, TrOCR (TROCR_URL or TROCR_LOCAL=1, model TROCR_MODEL)
    # reads them. Run once with the ready model and once with yours for the comparison table.
    cer_hand_ready = evaluate_ocr(handwriting, printed_reader("", handwritten=True)) if handwriting else None
    extract_ready = evaluate_extraction(extraction, data, "")
    extract_tuned = evaluate_extraction(extraction, data, weights) if weights else None
    seconds = time_pipeline(printed, weights)

    best_printed = cer_printed_tuned if cer_printed_tuned is not None else cer_printed_ready
    best_extract = extract_tuned if extract_tuned is not None else extract_ready
    print("Targets (section 12)")
    print(
        table(
            [
                ["ML-1 detection mAP@0.5", pct(map50), ">= 85 %", verdict(map50, TARGETS["map50"], True)],
                ["ML-2 printed CER", pct(best_printed), "<= 5 %", verdict(best_printed, TARGETS["cer_printed"], False)],
                ["ML-2 handwriting CER", pct(cer_hand_ready), "<= 15 %",
                 verdict(cer_hand_ready, TARGETS["cer_handwriting"], False)],
                ["ML-3 title and due both correct", pct(best_extract), ">= 80 %",
                 verdict(best_extract, TARGETS["extraction"], True)],
                ["Whole pipeline (median)", "n/a" if seconds is None else f"{seconds:.2f} s", "<= 5 s",
                 "n/a" if seconds is None else ("meets target" if seconds <= 5 else "below target")],
            ],
            ["Model", "Result", "Target", "Verdict"],
        )
    )
    print("\nReady model vs fine-tuned")
    print(
        table(
            [
                ["Detection mAP@0.5", "n/a (no detector)", pct(map50)],
                ["Printed CER", pct(cer_printed_ready), pct(cer_printed_tuned)],
                ["Handwriting CER", pct(cer_hand_ready), "see trocr_finetune.ipynb step 7"],
                ["Extraction accuracy", pct(extract_ready), pct(extract_tuned)],
            ],
            ["Metric", "Ready model", "Fine-tuned"],
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
