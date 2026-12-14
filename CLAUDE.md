# Study Planner: Telegram Mini App with ML

This file tells Claude Code what to build, how to build it, and in what order.
Read all of it before writing code. If a requirement is unclear, ask. Don't guess.

## 1. What we are building

This is a Telegram bot and Mini App. Students send homework to the bot from anywhere: a text message, a Microsoft Teams screenshot, a PDF, or a photo of handwriting. Machine learning reads the text and turns it into a **task**. The student checks the task card and presses **Save**.

- **Users:** university students (Year 1–4 ITE, RUPP, Phnom Penh). They use Telegram every day and get assignments in Microsoft Teams.
- **Version 1 has one feature: Tasks.** Students can view, add, edit, complete and delete tasks. They can group tasks by subject, break them into steps, and import them with ML.
- **Out of scope for v1:** timetable, focus timer, AI notes, shared or team tasks, a native mobile app, Khmer OCR, and Microsoft Graph auto-import.

## 2. Tech stack (do not change without asking)

| Part | Technology |
|---|---|
| Mini App (UI) | React + Vite + JavaScript (JSX) + `@telegram-apps/sdk` |
| Bot | Python 3.11 + aiogram 3 |
| Backend API | FastAPI + SQLAlchemy (or supabase-py) + Pydantic |
| Database + files | Supabase (Postgres + Storage) |
| Scheduler | APScheduler, inside the backend process |
| Text detection | YOLOv8 (Ultralytics), `yolov8n` for CPU |
| Printed OCR | PaddleOCR (fallback: Tesseract 5 via pytesseract) |
| Handwriting OCR | TrOCR `microsoft/trocr-base-handwritten` |
| PDF text | PyMuPDF (`fitz`) |
| Date parsing | `dateparser` (timezone `Asia/Phnom_Penh`) |
| Hosting | Render or Railway (one small CPU server) |
| Training | Google Colab notebooks (not run on the server) |

## 3. Repository layout

```
study-planner/
├── CLAUDE.md
├── .env.example
├── docker-compose.yml        # backend + bot for local dev
├── backend/
│   ├── app/
│   │   ├── main.py           # FastAPI app
│   │   ├── config.py         # reads env vars
│   │   ├── auth.py           # Telegram initData verification
│   │   ├── db.py, models.py, schemas.py
│   │   ├── routers/          # tasks.py, subjects.py, steps.py, imports.py
│   │   ├── scheduler.py      # reminders + 20:00 summary
│   │   └── ml/
│   │       ├── pipeline.py   # entry: run_import(file, type) -> ImportResult
│   │       ├── detect.py     # ML-1 YOLOv8
│   │       ├── ocr.py        # ML-2 PaddleOCR / TrOCR / PyMuPDF
│   │       └── extract.py    # ML-3 rules -> fields
│   ├── weights/              # .pt files (gitignored, downloaded at start)
│   └── tests/
├── bot/
│   └── bot.py                # aiogram handlers, calls backend API
├── miniapp/
│   └── src/                  # React screens, api client, theme
└── training/
    ├── detect_train.ipynb    # Colab: YOLOv8 fine-tune
    ├── trocr_finetune.ipynb  # Colab: TrOCR fine-tune
    └── evaluate.py           # mAP, CER, extraction accuracy
```

## 4. Data model (Postgres)

- **users**: `id, telegram_id (unique), name, timezone default 'Asia/Phnom_Penh', daily_summary_on bool default true, created_at`
- **subjects**: `id, user_id → users, name, color`. When a subject is deleted, set `tasks.subject_id = NULL`.
- **tasks**: `id, user_id, subject_id nullable, title (required), note, due_at timestamptz, priority ('low'|'medium'|'high'), status ('todo'|'done'), done_at, remind_before_min default 60, source ('manual'|'text'|'screenshot'|'pdf'|'handwriting'), created_at, updated_at`
- **steps**: `id, task_id → tasks (cascade delete), text, done bool, position int`
- **imports**: `id, user_id, file_type, file_url, raw_text, fields_json jsonb, confidence float, accepted ('yes'|'edited'|'cancelled'|null), created_at`. Delete the file and row after 7 days.

Use migrations (Alembic or Supabase SQL files). Never edit tables by hand.

## 5. Functional requirements

Each one needs at least one test. Put the ID in the test name, for example `test_FR07_delete_subject_moves_tasks`.

| ID | Requirement | Priority |
|---|---|---|
| FR-01 | Open the Mini App from the bot's **Open Planner** button. Sign in automatically with Telegram, with no password. | Must |
| FR-02 | Show tasks in three tabs: **Today, Upcoming, Done**. Each tab shows a count. | Must |
| FR-03 | Add a task with: title (required), subject, due date and time, priority, steps, note, reminder. | Must |
| FR-04 | Edit and delete a task. Deleting asks for confirmation first. | Must |
| FR-05 | Mark a task done. It moves to the Done tab and records `done_at`. | Must |
| FR-06 | Add, tick and remove steps inside a task. Show progress, for example "2 of 4". | Must |
| FR-07 | Add and delete subjects. When a subject is deleted, its tasks show "No subject". | Must |
| FR-08 | A text message (typed or forwarded) to the bot returns a task card. | Must |
| FR-09 | A screenshot (for example a Teams assignment) to the bot is read by ML, which fills in the task. | Must |
| FR-10 | A PDF to the bot gives title, due date, and numbered parts as steps. The PDF is attached. | Should |
| FR-11 | A photo of handwriting is read by ML, which fills in the task. | Should |
| FR-12 | Every imported task is shown as a card with **Save / Edit / Cancel** before it is stored. | Must |
| FR-13 | If a Teams screenshot says "Turned in", the task is saved as Done. | Should |
| FR-14 | Send a reminder message `remind_before_min` minutes before the due time (default 1 hour). | Must |
| FR-15 | Send a daily summary at 20:00 local time listing tomorrow's tasks. | Should |
| FR-16 | Search tasks by title. | Could |
| FR-17 | Microsoft Graph Teams import. | v2, do not build |

## 6. ML pipeline

`backend/app/ml/pipeline.py` exposes one function:

```python
def run_import(path: str, file_type: Literal["text","image","pdf"]) -> ImportResult
# ImportResult: title, subject, due_at, status, steps[list[str]],
#               confidence per field, raw_text, kind ("screenshot"|"handwriting"|"pdf"|"text")
```

The pipeline runs in three stages.

1. **ML-1 Detect (`detect.py`).** YOLOv8 finds text regions. Its classes are `title, due_date, status, class_name, body_text, handwriting_line`. Images are resized to 640 px, and boxes under 0.5 confidence are dropped. Load the weights from the `DETECT_WEIGHTS` path. **If the weights are missing, skip detection and run OCR on the whole image.** The app must work before the model is trained.
2. **ML-2 OCR (`ocr.py`).** Printed text goes to PaddleOCR, run inside each box. `handwriting_line` boxes go to TrOCR. A PDF with real text is read with PyMuPDF and skips OCR. A scanned PDF page (no text layer) is rendered to an image and goes through stages 1 and 2.
3. **ML-3 Extract (`extract.py`).** This stage uses rules (v1):
   - Due date: `dateparser`, with the user's timezone and dates preferred in the future. It understands "Due Friday 11:30" and "Due tomorrow at 11:59 PM".
   - Subject: fuzzy-match against the user's subject list. If nothing matches, leave the subject empty.
   - Steps: lines that start with `1.`, `1)`, `Task 1`, `Question 1`, `Part A`.
   - Status: "Turned in" means done. "Not turned in", "Assigned" or "Missing" means todo.
   - Title: the `title` box, or else the first non-empty line that is not a date.
   - Write the extraction behind an interface so a classifier (TF-IDF + logistic regression) can replace it later.

**ML rules that must never be broken:**
- Never save an import to `tasks` until the student presses Save (NFR-03).
- A field with confidence below 0.6 is returned **empty** and flagged, so the UI can highlight it.
- If any stage throws an error, return an empty result. The bot then replies "Couldn't read this, tap Edit to type it" and shows an Edit button (NFR-10).
- Load models once at startup, not once per request.
- Keep all ML code in `backend/app/ml/`, so it can be tested without Telegram.

## 7. Bot behaviour

- `/start`: create the user, reply with a short welcome and an **Open Planner** Web App button.
- Text, photo, image document or PDF: reply "Reading…" within 1 second. Then call the backend `/imports` endpoint and edit that message into a task card.
- The task card shows title, subject, due date, status and steps, with inline buttons **Save / Edit / Cancel**.
  - **Save** creates the task and sets `imports.accepted = 'yes'`.
  - **Edit** opens the Mini App Add Task screen pre-filled (`startapp=import_<id>`), and sets `accepted = 'edited'` if the student saves.
  - **Cancel** sets `accepted = 'cancelled'`.
- If a file is over 20 MB, reply that it is too large. Allow at most 10 imports per user per hour.
- A photo or image gets a quick check before the ML runs: a screenshot (a flat UI with known Teams words) goes the printed path, and anything else goes the handwriting path. Start with a simple heuristic.

## 8. Mini App screens

These match the Figma design. Use Roboto, a blue primary colour (#2563EB) and a simple style. Follow Telegram's light and dark theme through `themeParams`.

1. **Home:** Today / Upcoming / Done tabs with counts, task cards (title, subject, due, steps progress), and a full-width **+ Add task** button.
2. **Add Task:** title, subject chips (with "Edit" and "+ New" that open Manage Subjects), due date and time, priority, steps (optional), reminder toggle, and note. Save is at the bottom.
3. **Manage Subjects:** a bottom sheet with a list of subjects, a delete button on each, and an add field.
4. **Task Detail:** info box, steps checklist, note, an edit (pencil) button, and **Mark as done**.
5. **Done:** finished tasks and today's progress.

UI rules: no toasts, no coloured tags, no glowing buttons. All text is at least 14 px. Buttons are at least 44 px tall. Keep all user-facing strings in one file (`src/strings.js`) so Khmer can be added later.

## 9. Non-functional requirements

- **NFR-01:** the Mini App opens in ≤ 2 s on 4G. Add, edit or tick a task in ≤ 300 ms. Use optimistic UI updates.
- **NFR-02:** an import returns a card in ≤ 5 s (target) and ≤ 10 s (limit) on a CPU server.
- **NFR-07:** delete uploaded files after 7 days, with a daily cleanup job.
- **NFR-08:** **every API request from the Mini App must verify Telegram `initData` with HMAC-SHA256 and the bot token.** Reject anything that fails or is older than 24 h. The bot token never reaches the frontend.
- **NFR-11:** everything must run on free tiers.

## 10. Environment variables (`.env.example`)

```
TELEGRAM_BOT_TOKEN=
MINIAPP_URL=
SUPABASE_URL=
SUPABASE_SERVICE_KEY=
DATABASE_URL=
DETECT_WEIGHTS=backend/weights/detect.pt
TROCR_MODEL=microsoft/trocr-base-handwritten
DEFAULT_TZ=Asia/Phnom_Penh
```

Never hard-code secrets. Never commit `.env` or model weights.

## 11. Build order (one milestone at a time; stop and show me after each)

1. **Skeleton:** the repo layout, `.env.example`, docker-compose, FastAPI health route, database migrations for the 5 tables, and the bot replying to `/start`.
2. **Auth + Tasks API:** initData verification, then CRUD for tasks, subjects and steps (FR-01–07), with tests.
3. **Mini App:** the 5 screens wired to the API, with Telegram theme support.
4. **Text import:** FR-08, FR-12 card flow, and `extract.py` rules with unit tests on sample strings.
5. **Image import without a trained model:** whole-image PaddleOCR, then extraction (FR-09, FR-13).
6. **PDF import:** PyMuPDF, with a scanned-page fallback (FR-10).
7. **Handwriting:** TrOCR (FR-11).
8. **Detector:** plug in the YOLOv8 weights trained in `training/detect_train.ipynb`, and compare results with and without the detector.
9. **Reminders + daily summary + cleanup job:** FR-14, FR-15, NFR-07.
10. **Evaluation:** `training/evaluate.py` reports mAP@0.5, CER (printed and handwriting) and extraction accuracy on the test split, and prints a "ready model vs fine-tuned" table.

## 12. ML targets (for the report)

| Model | Metric | Target |
|---|---|---|
| ML-1 detection | mAP@0.5 on test set | ≥ 0.85 |
| ML-2 printed OCR | CER | ≤ 5% |
| ML-2 handwriting | CER | ≤ 15% |
| ML-3 extraction | title and due date both correct | ≥ 80% |
| Whole pipeline | image sent to card shown | ≤ 5 s |

- **Data split:** 70 / 15 / 15. The same student's images never appear in two splits.
- **Augmentation:** rotation ±5°, brightness, blur, perspective.

## 13. Working rules for Claude Code

- Ask before adding a library that is not in section 2.
- Write tests along with the code. Run `pytest` (backend) and `npm run build` (miniapp) before saying a milestone is done.
- Keep functions small. Python: type hints. Mini App: plain JavaScript (JSX), no TypeScript.
- **Do not commit or push to git unless I ask.**
- If a requirement here conflicts with what seems better, tell me and explain why. Don't silently change it.
