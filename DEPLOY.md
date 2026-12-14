# Putting the Study Planner online (all free)

You need three free accounts: **Telegram (@BotFather)**, **Supabase** and **Render**, plus the
code on **GitHub** (Render deploys from a Git repository). Do the steps in this order.

## 1. Telegram bot
1. In Telegram, open **@BotFather** → `/newbot` → pick a name and a username ending in `bot`.
2. Copy the token it gives you. It is a password: never paste it into the code or a chat.

## 2. Supabase database
1. supabase.com → **New project** (free). Region: Singapore is closest to Phnom Penh.
2. **Connect** (top bar) → **Session pooler** → copy the URI. It looks like
   `postgresql://postgres.xxxx:[YOUR-PASSWORD]@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres`.
   Put your database password in place of `[YOUR-PASSWORD]`. This is `DATABASE_URL`.
3. **Project Settings → API**: copy the Project URL (`SUPABASE_URL`) and the `service_role` key
   (`SUPABASE_SERVICE_KEY`). The tables are created automatically on the first start.

## 3. GitHub
Create a **private** repository and push this folder to it. `.gitignore` already keeps `.env`,
the model weights and `training/data/` (student images) out.

## 4. Render
1. render.com → **New → Blueprint** → choose the repository. It reads `render.yaml` and creates:
   - `study-planner-api`: the backend, the scheduler and the bot in one free container;
   - `study-planner-miniapp`: the Mini App as a free static site.
2. Fill in the secrets it asks for. Two depend on each other, so:
   - first leave `MINIAPP_URL` and `VITE_API_URL` empty and create the Blueprint;
   - then copy each service's `https://….onrender.com` address and set
     `MINIAPP_URL` (on the API) = the Mini App address, and
     `VITE_API_URL` (on the Mini App) = the API address; redeploy both.
3. Open `https://<api address>/health`. It should show `"database": "ok"`.

## 5. Keep it awake (important on the free plan)
Render's free services sleep after 15 minutes without visitors. While asleep the bot does not
answer and **reminders and the 20:00 summary are not sent**. Fix: a free pinger.
- cron-job.org → create a job that opens `https://<api address>/health` **every 10 minutes**.
- One service running all month fits in Render's 750 free hours. The Mini App static site does
  not sleep and does not use those hours.

## 6. Connect the Mini App to the bot
In @BotFather: `/mybots` → your bot → **Bot Settings → Menu Button** → set the Mini App address.
Then send `/start` to your bot: the **Open Planner** button should open the planner.

## Optional
- **Detector:** upload `detect.onnx` (from `training/detect_train.ipynb`) somewhere with a direct
  download link and set `DETECT_WEIGHTS_URL`. Without it, images are read whole, which works.
- **Handwriting with TrOCR:** needs a host with about 2 GB of memory (see
  `handwriting_service/README.md`); then set `TROCR_URL` and `HANDWRITING_TOKEN`.

## Limits of the free setup
- Memory: about 400 MB used of 512 MB. If Render reports "out of memory", move the bot to its
  own service (it then needs its own pinger and shares the 750 hours).
- The first import after a deploy takes longer while PaddleOCR loads (about 5 s).
