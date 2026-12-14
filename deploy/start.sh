#!/bin/sh
# Render gives the port in $PORT (default 10000). The bot talks to the API inside the container.
set -e
PORT="${PORT:-8000}"
cd /srv/backend
# CLAUDE.md: weights are gitignored and downloaded at start. Optional; without them the app
# reads whole images. DETECT_WEIGHTS is relative to the repo root (/srv).
if [ -n "$DETECT_WEIGHTS_URL" ] && [ -n "$DETECT_WEIGHTS" ] && [ ! -f "/srv/$DETECT_WEIGHTS" ]; then
  python -c "import os, urllib.request; d = '/srv/' + os.environ['DETECT_WEIGHTS']; os.makedirs(os.path.dirname(d), exist_ok=True); urllib.request.urlretrieve(os.environ['DETECT_WEIGHTS_URL'], d)" \
    || echo "could not download detector weights; using whole-image OCR"
fi
alembic upgrade head
BACKEND_URL="http://127.0.0.1:${PORT}" python /srv/bot/bot.py &
exec uvicorn app.main:app --host 0.0.0.0 --port "$PORT"
