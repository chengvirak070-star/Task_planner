# One container for Render's free plan: the backend API (with the scheduler) and the bot.
# Build from the repo root:  docker build -f deploy/Dockerfile .
FROM python:3.11-slim
# Render free: 512 MB and a small shared CPU. One OCR thread and two malloc arenas keep
# memory down; more threads would not make it faster there.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
    OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MALLOC_ARENA_MAX=2
# OpenCV and Paddle need these system libraries; python:3.11-slim does not have them.
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY backend/requirements.txt backend/requirements.txt
COPY bot/requirements.txt bot/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt -r bot/requirements.txt
COPY backend backend
COPY bot bot
COPY deploy/start.sh deploy/start.sh
# Download the PaddleOCR models into the image, so a cold start does not fetch them.
RUN cd backend && ML_PRELOAD=0 python -c "from app.ml import ocr; ocr.warm_up(check=True); print('OCR self-test passed')"
CMD ["sh", "deploy/start.sh"]
