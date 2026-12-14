"""Practice images for the detector: fake Teams-style assignment screens with YOLO labels.

    python training/make_synthetic.py --out training/data/synthetic --count 400

Writes  <out>/images/synthetic_<k>/<n>.png  and  <out>/labels/synthetic_<k>/<n>.txt
(the folder layout detect_train.ipynb reads). Copy both folders into Drive under
study-planner/detect/images and study-planner/detect/labels.

Limits, say them in the report:
- These only LOOK like Teams. Mix them with real screenshots; never put them in the test split
  (detect_train.ipynb keeps folders named synthetic_* in train/val only).
- No handwriting: there are no handwriting fonts here, so `handwriting_line` needs real photos.

Classes (same order as the app and the notebook):
0 title, 1 due_date, 2 status, 3 class_name, 4 body_text, 5 handwriting_line
"""
from __future__ import annotations

import argparse
import io
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

CLASSES = ["title", "due_date", "status", "class_name", "body_text", "handwriting_line"]
TITLE, DUE, STATUS, CLASS_NAME, BODY = range(5)

FONT_DIRS = [Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype"), Path("/Library/Fonts")]
REGULAR = ["segoeui.ttf", "arial.ttf", "calibri.ttf", "verdana.ttf", "tahoma.ttf", "DejaVuSans.ttf",
           "LiberationSans-Regular.ttf"]
BOLD = ["segoeuib.ttf", "seguisb.ttf", "arialbd.ttf", "calibrib.ttf", "DejaVuSans-Bold.ttf",
        "LiberationSans-Bold.ttf"]

SUBJECTS = ["Database Systems", "Computer Networks", "Web Programming", "Data Structures", "Linear Algebra",
            "Operating Systems", "Software Engineering", "Statistics", "English for IT", "Discrete Mathematics",
            "Machine Learning", "Mobile Development", "Computer Architecture", "Probability"]
SECTIONS = ["Y2 ITE A", "Y3 ITE B", "Y1 ITE", "Y4 ITE A", "Group 2", "Morning", "Evening"]
TASK_TYPES = ["Assignment", "Lab", "Homework", "Project", "Quiz", "Exercise", "Report", "Presentation"]
TOPICS = ["Normalisation", "SQL Queries", "Subnetting", "VLANs", "Linked Lists", "Sorting Algorithms",
          "REST API", "React Components", "Matrix Inverse", "Process Scheduling", "ER Diagram", "Hash Tables",
          "Regression", "Final Proposal", "Unit Testing", "Responsive Layout", "Binary Trees", "Paging"]
STATUSES = ["Assigned", "Turned in", "Missing", "Not turned in", "Handed in late", "Returned"]
STEP_VERBS = ["Write", "Draw", "Explain", "Implement", "Answer", "Submit", "Read", "Design", "Test", "Compare"]
STEP_OBJECTS = ["the ER diagram", "questions 1 to 5", "a short report", "the login page", "your source code",
                "chapter 4", "the network topology", "three examples", "the final table", "a 2-page summary"]
LABELS = ["Instructions", "My work", "Reference materials", "Points", "Assignments", "Upcoming", "Past due",
          "Completed", "Add work", "View assignment"]


@dataclass
class Theme:
    bg: tuple[int, int, int]
    card: tuple[int, int, int]
    bar: tuple[int, int, int]
    text: tuple[int, int, int]
    muted: tuple[int, int, int]
    accent: tuple[int, int, int]


LIGHT = Theme((245, 245, 245), (255, 255, 255), (70, 71, 117), (36, 36, 36), (97, 97, 97), (98, 100, 167))
DARK = Theme((31, 31, 31), (41, 41, 41), (45, 44, 44), (240, 240, 240), (173, 173, 173), (127, 133, 245))


@dataclass
class Canvas:
    img: Image.Image
    draw: ImageDraw.ImageDraw
    boxes: list[tuple[int, tuple[int, int, int, int]]] = field(default_factory=list)

    def text(self, xy: tuple[int, int], text: str, font: ImageFont.FreeTypeFont, fill, cls: int | None) -> int:
        """Draw text; label it with class `cls` (None = not labelled). Returns the text's bottom y."""
        self.draw.text(xy, text, font=font, fill=fill)
        x0, y0, x1, y1 = self.draw.textbbox(xy, text, font=font)
        if cls is not None:
            self.boxes.append((cls, (x0 - 2, y0 - 2, x1 + 2, y1 + 2)))
        return y1


def find_font(names: list[str]) -> list[Path]:
    found = []
    for name in names:
        for d in FONT_DIRS:
            hits = list(d.rglob(name)) if d.is_dir() else []
            if hits:
                found.append(hits[0])
                break
    return found


class Fonts:
    def __init__(self) -> None:
        self.regular = find_font(REGULAR)
        self.bold = find_font(BOLD) or self.regular

    def get(self, size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
        paths = self.bold if bold else self.regular
        if not paths:
            return ImageFont.load_default(size=size)
        return ImageFont.truetype(str(random.choice(paths)), size)


# ---- random content ----------------------------------------------------------------------------
def due_text(today: date) -> str:
    d = today + timedelta(days=random.randint(-5, 20))
    hour, minute = random.choice([(23, 59), (11, 30), (17, 0), (8, 0), (12, 0), (21, 0)])
    ampm = f"{(hour - 1) % 12 + 1}:{minute:02d} {'PM' if hour >= 12 else 'AM'}"
    options = [
        f"Due {d:%b} {d.day}, {d.year} {ampm}",
        f"Due {d:%A} {hour}:{minute:02d}",
        f"Due tomorrow at {ampm}",
        f"Due today at {ampm}",
        f"Due {d:%a}, {d:%b} {d.day}",
        f"Due {d.day} {d:%B} {d.year} {hour:02d}:{minute:02d}",
        f"Due {d.month}/{d.day}/{d.year} {ampm}",
    ]
    return random.choice(options)


def title_text() -> str:
    n = random.randint(1, 9)
    return random.choice(
        [f"{random.choice(TASK_TYPES)} {n} - {random.choice(TOPICS)}", f"{random.choice(TASK_TYPES)} {n}: {random.choice(TOPICS)}",
         f"{random.choice(TOPICS)} {random.choice(TASK_TYPES).lower()}", f"{random.choice(TASK_TYPES)} {n}"]
    )


def class_text() -> str:
    return random.choice([random.choice(SUBJECTS), f"{random.choice(SUBJECTS)} - {random.choice(SECTIONS)}"])


def step_lines() -> list[str]:
    style = random.choice(["{n}. ", "{n}) ", "Task {n}: ", "Question {n}: ", "Part {a}: "])
    lines = []
    for i in range(random.randint(0, 5)):
        prefix = style.format(n=i + 1, a="ABCDE"[i])
        lines.append(f"{prefix}{random.choice(STEP_VERBS)} {random.choice(STEP_OBJECTS)}")
    return lines


# ---- layouts --------------------------------------------------------------------------------------
def top_bar(c: Canvas, t: Theme, fonts: Fonts, w: int, scale: float) -> int:
    h = int(48 * scale)
    c.draw.rectangle([0, 0, w, h], fill=t.bar)
    c.text((int(16 * scale), int(12 * scale)), "Microsoft Teams" if random.random() < 0.5 else "Assignments",
           fonts.get(int(18 * scale)), (255, 255, 255), BODY)
    return h


def detail_page(c: Canvas, t: Theme, fonts: Fonts, w: int, h: int, scale: float, today: date) -> None:
    y = top_bar(c, t, fonts, w, scale) + int(24 * scale)
    x = int(random.uniform(24, 120) * scale)
    if random.random() < 0.6:
        y = c.text((x, y), "< Back", fonts.get(int(15 * scale)), t.accent, BODY) + int(18 * scale)
    y = c.text((x, y), title_text(), fonts.get(int(random.uniform(24, 34) * scale), bold=True), t.text, TITLE)
    y += int(14 * scale)
    status = random.choice(STATUSES)
    # The status sits either top-right (like a button/chip) or on its own line.
    if random.random() < 0.5:
        font = fonts.get(int(15 * scale), bold=True)
        tw = c.draw.textlength(status, font=font)
        sx, sy = w - int(40 * scale) - int(tw), int(70 * scale)
        c.draw.rounded_rectangle([sx - 12, sy - 6, sx + tw + 12, sy + int(26 * scale)], radius=6, outline=t.accent)
        c.text((sx, sy), status, font, t.accent, STATUS)
    else:
        y = c.text((x, y), status, fonts.get(int(15 * scale)), t.muted, STATUS) + int(10 * scale)
    y = c.text((x, y), due_text(today), fonts.get(int(16 * scale)), t.muted, DUE) + int(8 * scale)
    if random.random() < 0.85:
        y = c.text((x, y), class_text(), fonts.get(int(15 * scale)), t.muted, CLASS_NAME) + int(8 * scale)
    if random.random() < 0.6:
        y = c.text((x, y), f"Points {random.choice([10, 20, 50, 100])}", fonts.get(int(15 * scale)), t.muted, BODY)
    y += int(26 * scale)
    y = c.text((x, y), "Instructions", fonts.get(int(18 * scale), bold=True), t.text, BODY) + int(12 * scale)
    for line in step_lines() or [f"{random.choice(STEP_VERBS)} {random.choice(STEP_OBJECTS)}."]:
        if y > h - int(60 * scale):
            break
        y = c.text((x, y), line, fonts.get(int(16 * scale)), t.text, BODY) + int(10 * scale)


def list_page(c: Canvas, t: Theme, fonts: Fonts, w: int, h: int, scale: float, today: date) -> None:
    y = top_bar(c, t, fonts, w, scale) + int(20 * scale)
    x = int(random.uniform(20, 80) * scale)
    y = c.text((x, y), random.choice(["Upcoming", "Assigned", "Past due", "Completed"]),
               fonts.get(int(20 * scale), bold=True), t.text, BODY) + int(16 * scale)
    card_h = int(random.uniform(96, 120) * scale)
    while y + card_h < h - int(10 * scale):
        c.draw.rounded_rectangle([x, y, w - x, y + card_h], radius=8, fill=t.card)
        cy = y + int(12 * scale)
        cy = c.text((x + int(16 * scale), cy), title_text(), fonts.get(int(18 * scale), bold=True), t.text, TITLE)
        cy = c.text((x + int(16 * scale), cy + int(6 * scale)), due_text(today), fonts.get(int(14 * scale)), t.muted, DUE)
        c.text((x + int(16 * scale), cy + int(6 * scale)), class_text(), fonts.get(int(14 * scale)), t.muted, CLASS_NAME)
        if random.random() < 0.7:
            font = fonts.get(int(14 * scale))
            status = random.choice(STATUSES)
            c.text((w - x - int(20 * scale) - int(c.draw.textlength(status, font=font)), y + int(14 * scale)),
                   status, font, t.accent, STATUS)
        y += card_h + int(12 * scale)


# ---- one image ------------------------------------------------------------------------------------
SIZES = [(1366, 768), (1920, 1080), (1280, 800), (1440, 900), (750, 1334), (1080, 2340), (1024, 768)]


def make_image(fonts: Fonts, today: date) -> tuple[Image.Image, list[tuple[int, tuple[int, int, int, int]]]]:
    w, h = random.choice(SIZES)
    scale = max(w, h) / 1366 * random.uniform(0.85, 1.15)
    theme = DARK if random.random() < 0.3 else LIGHT
    img = Image.new("RGB", (w, h), theme.bg)
    canvas = Canvas(img, ImageDraw.Draw(img))
    (detail_page if random.random() < 0.6 else list_page)(canvas, theme, fonts, w, h, scale, today)
    boxes = [(cls, clip(box, w, h)) for cls, box in canvas.boxes]
    return degrade(img), [(cls, b) for cls, b in boxes if b[2] - b[0] > 2 and b[3] - b[1] > 2]


def clip(box: tuple[int, int, int, int], w: int, h: int) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = box
    return max(0, x0), max(0, y0), min(w, x1), min(h, y1)


def degrade(img: Image.Image) -> Image.Image:
    """Telegram-style JPEG compression, sometimes a little blur (as when a photo is resized)."""
    if random.random() < 0.3:
        img = img.filter(ImageFilter.GaussianBlur(random.uniform(0.3, 0.9)))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=random.randint(60, 92))
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGB")


def yolo_lines(boxes: list[tuple[int, tuple[int, int, int, int]]], w: int, h: int) -> list[str]:
    out = []
    for cls, (x0, y0, x1, y1) in boxes:
        out.append(f"{cls} {(x0 + x1) / 2 / w:.6f} {(y0 + y1) / 2 / h:.6f} {(x1 - x0) / w:.6f} {(y1 - y0) / h:.6f}")
    return out


def generate(out: Path, count: int, groups: int = 10, seed: int = 0, today: date | None = None) -> int:
    random.seed(seed)
    fonts = Fonts()
    today = today or date.today()
    for n in range(count):
        group = f"synthetic_{n % groups:02d}"
        img, boxes = make_image(fonts, today)
        (out / "images" / group).mkdir(parents=True, exist_ok=True)
        (out / "labels" / group).mkdir(parents=True, exist_ok=True)
        img.save(out / "images" / group / f"{n:05d}.jpg", quality=95)
        (out / "labels" / group / f"{n:05d}.txt").write_text("\n".join(yolo_lines(boxes, *img.size)) + "\n")
    return count


def draw_preview(image: Path, label: Path, dest: Path) -> None:
    """The image with its labelled boxes drawn on, to check the labels by eye."""
    img = Image.open(image).convert("RGB")
    d = ImageDraw.Draw(img)
    w, h = img.size
    colours = [(220, 38, 38), (37, 99, 235), (22, 163, 74), (217, 119, 6), (124, 58, 237), (8, 145, 178)]
    for line in label.read_text().split("\n"):
        if not line.strip():
            continue
        cls, cx, cy, bw, bh = line.split()
        cx, cy, bw, bh = float(cx) * w, float(cy) * h, float(bw) * w, float(bh) * h
        box = [cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2]
        d.rectangle(box, outline=colours[int(cls)], width=3)
        d.text((box[0], max(0, box[1] - 14)), CLASSES[int(cls)], fill=colours[int(cls)])
    img.save(dest)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make practice Teams-style images with YOLO labels.")
    parser.add_argument("--out", type=Path, default=Path("training/data/synthetic"))
    parser.add_argument("--count", type=int, default=400)
    parser.add_argument("--groups", type=int, default=10, help="folders, so the split has several groups")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    fonts = Fonts()
    print(f"fonts: {len(fonts.regular)} regular, {len(fonts.bold)} bold" + ("" if fonts.regular else " (using Pillow's default)"))
    generate(args.out, args.count, args.groups, args.seed)
    print(f"wrote {args.count} images and labels to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
