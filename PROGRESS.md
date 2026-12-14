# Progress

Status of the build order in CLAUDE.md section 11. Updated after each loop iteration.

| # | Milestone | Status |
|---|---|---|
| 1 | Skeleton | Done |
| 2 | Auth + Tasks API | Done |
| 3 | Mini App (JSX) | Done |
| 4 | Text import + card flow | Done |
| 5 | Image import without a trained model | Done |
| 6 | PDF import | Done, except storing the attached PDF (see questions) |
| 7 | Handwriting (TrOCR) | Built; live app uses PaddleOCR for handwriting for now (your choice) |
| 8 | Detector (YOLOv8 weights) | Code done (tested with a fake detector); needs your trained weights |
| 9 | Reminders, daily summary, cleanup | Done |
| 10 | Evaluation | Script done; real numbers need your labelled test split |

## Milestone 5 notes (2026-12-14)
- Whole-image PaddleOCR (PP-OCRv5 mobile), Tesseract fallback, detector skipped without weights.
- Screenshot vs photo: pixel-flatness check, then Teams words after OCR.
- `POST /bot/imports/image` (raw body, JPEG/PNG/WebP, 20 MB limit); bot handles photos and image files.
- Measured on this PC (CPU): model load 4.0 s at startup; one screenshot 2.5–2.9 s end to end;
  memory 345 MB. NFR-02 target is 5 s.
- Tests: 140 passed.

## Milestone 6 notes (2026-12-14)
- PyMuPDF reads the text layer of the first 5 pages; a page with under 20 characters of text is
  treated as a scan, rendered at 150 dpi and OCR'd. Password-protected or broken PDFs give the
  "Couldn't read this" card.
- `POST /bot/imports/pdf`; the bot handles PDF documents (20 MB limit).
- Library: `pymupdf` (section 2).
- Tests: 150 passed.

## Milestone 9 notes (2026-12-14)
- APScheduler inside the backend: reminders every minute, daily summary checked every 5 min
  (sent once between 20:00 and 21:00 local), cleanup of imports older than 7 days at 03:00.
- Migration 0003 adds `tasks.reminded_at` and `users.summary_sent_on`, so a restart never sends
  twice; moving a due date later opens a new reminder window.
- The backend sends messages straight to the Telegram Bot API (stdlib, no new library).
- Users with nothing due tomorrow get no summary message.
- New optional env `SCHEDULER_ON` (0 = off). Run a single backend worker.
- Tests: 162 passed.

## Milestone 8 notes (2026-12-14)
- With weights at DETECT_WEIGHTS, OCR runs inside each detected box (padded 4 px), top to bottom;
  the `title` box's text becomes the title (confidence 0.95). No boxes, or only empty ones, falls
  back to whole-image OCR. `handwriting_line` boxes use the printed engine until TrOCR exists.
- `ultralytics` is not installed yet: it pulls in `torch` (large), so I'll install it together with
  the weights. Without it the detector is skipped, as before.
- Not done: the "with vs without detector" comparison; it needs the trained weights.
- Tests: 167 passed.

## Milestone 10 notes (2026-12-14)
- `python training/evaluate.py --data training/data/test --weights backend/weights/detect.pt`
  prints the section 12 targets table and the "ready model vs fine-tuned" table. The folder
  layout is in the script's docstring; missing parts show as n/a.
- CER uses a built-in edit distance (no new library); mAP uses ultralytics when installed.
- `training/samples/` has a tiny demo split (2 printed images, 5 extraction cases). On it:
  printed CER 0.0 %, extraction 100 %, pipeline 2.35 s. These are clean synthetic samples, not
  report numbers. `training/data/` is gitignored for real student images.
- Tests: 172 passed.

## Milestone 7 notes (2026-12-14)
- PaddleOCR finds the lines of a handwriting photo, TrOCR reads them (top 8 lines, one batch).
  Photos whose printed text has Teams words stay on the printed path; screenshots never use TrOCR.
- TrOCR runs in `handwriting_service/` (FastAPI, token-protected `/read`), meant for a free
  Hugging Face Space (Docker, 16 GB). The backend calls it with TROCR_URL + HANDWRITING_TOKEN
  (stdlib HTTP, no new library). Without TROCR_URL, handwriting uses the printed engine.
- torch + transformers live only in the service (its own `.venv` locally): installed in the
  backend's environment they slowed PaddleOCR's import from 2.5 s to 16 s.
- Fixes found by testing the real model: its config turns the generation cache off (turned on:
  ~40 % faster), and loose crops made it add junk ("Read chapter 4,000"); line crops are tight.
- `training/trocr_finetune.ipynb`: cut pages into lines with a first-guess label, you correct the
  labels, 70/15/15 split by student, augmentation, training, ready-vs-fine-tuned CER table.
  Not run yet (needs your labelled handwriting).
- Measured on this laptop on battery: TrOCR ~1 s per line; a 4-line photo took 13 s end to end
  with both models on one machine (NFR-02 limit 10 s). The 2.5 s screenshot time earlier was
  measured plugged in; re-measure plugged in, and on the real Space.
- TrOCR uses ~1.6 GB of memory; the service loads it once.
- Tests: 182 passed, 1 skipped (the real-TrOCR test runs only where transformers is installed).

## Decision (2026-12-14): handwriting stays on PaddleOCR for now
Hugging Face now needs PRO for Docker Spaces, so the free TrOCR host fell through. With
TROCR_URL empty, handwriting photos are read by PaddleOCR (less accurate, free). The TrOCR
service and the Colab notebook stay in the repo: set TROCR_URL + HANDWRITING_TOKEN once a host
with ~2 GB exists. Option kept open: measure trocr-small-handwritten for a free 512 MB server.

## Detector training notebook (2026-12-14)
- `training/detect_train.ipynb` (Colab, T4): pre-labels images with PaddleOCR + rules (status,
  due date, title, handwriting), you fix the boxes in makesense.ai (free, in the browser),
  70/15/15 split by student, YOLOv8n at 640 px with rotation ±5°, brightness, perspective and
  no horizontal flips, test-split mAP@0.5 per class, saves `detect.pt` and an ONNX copy to Drive.
- Checked: all code cells parse; the pre-label rules and YOLO label format were run on a sample
  Teams screenshot with real PaddleOCR. Training itself not run (needs your labelled images).
- Watch out: `ultralytics` pulls in `torch`. In one environment with PaddleOCR that slowed start-up
  a lot, and on Render's 512 MB it may not fit. Running the ONNX copy with OpenCV (already
  installed with PaddleOCR) would avoid torch; not built yet.

## Practice images for the detector (2026-12-14)
- `training/make_synthetic.py` draws fake Teams-style screens (assignment page or list, light
  and dark, desktop and phone sizes, many date formats and statuses) and writes YOLO labels for
  title, due_date, status, class_name and body_text. No handwriting (no handwriting fonts).
- detect_train.ipynb puts `synthetic_*` folders in train only; val and test stay real.
- Checked by eye on drawn previews (`training/samples/synthetic_preview.png`) and by tests that
  every box contains ink. Tests: 185 passed, 1 skipped.

## Drive upload, detector without torch, deployment (2026-12-14)
- The 400 practice images are in Google Drive at study-planner/detect/ as synthetic_part1-5.zip
  (the connector takes files up to ~7 MB). detect_train.ipynb unpacks them in step 1.
- detect.py: `detect.onnx` now runs through OpenCV's DNN module (installed with PaddleOCR), so the
  detector needs no torch and fits Render free. `.pt` still uses ultralytics. Fixed: the `.pt`
  path passed RGB to ultralytics, which expects BGR. Decoder tests use hand-made YOLOv8 outputs.
  Checked against a real exported yolov8n.onnx: same 4 objects as ultralytics on its sample
  image, boxes within a few pixels, 148 ms on this CPU. (ultralytics is installed only in
  handwriting_service/.venv, used for that check.)
- Deployment: deploy/Dockerfile + deploy/start.sh (API, scheduler and bot in one free container,
  PaddleOCR models baked into the image, optional DETECT_WEIGHTS_URL download at start),
  render.yaml (API + Mini App static site), DEPLOY.md (BotFather, Supabase, GitHub, Render,
  free pinger so reminders still fire). Docker is not installed here, so the image is unbuilt.
- Tests: 190 passed, 1 skipped; npm run build passes.

## Loop stopped (2026-12-14)
Everything left needs a decision or something only you can provide.

## Open questions for the user
- FR-10 says "The PDF is attached", but the tasks table (section 4) has no attachment column,
  and storing files needs Supabase Storage credentials. Should a saved task link to its PDF
  (new `tasks.attachment_url` column, or reuse `imports.file_url` through a task->import link)?
