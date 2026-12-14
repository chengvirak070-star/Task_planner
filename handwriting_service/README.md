---
title: Study Planner Handwriting OCR
sdk: docker
app_port: 7860
---

# Handwriting OCR service (TrOCR)

The main backend sends cropped handwriting lines here and gets the text back.
It runs separately because TrOCR needs about 1 GB of memory (Render's free tier has 512 MB).

## Put it on a Hugging Face Space
Note (checked 2026-12-14): Hugging Face now needs a PRO subscription for Docker and Gradio
Spaces, even on CPU basic; only static Spaces are free. Any host with ~2 GB of memory works.

1. On huggingface.co: New Space → SDK **Docker** → hardware **CPU basic**.
2. Upload these files: `README.md`, `Dockerfile`, `requirements.txt`, `app.py`, `trocr_reader.py`.
3. In the Space's Settings → Variables and secrets, add the secret `HANDWRITING_TOKEN`
   (any long random string). After fine-tuning, also set the variable `TROCR_MODEL`
   to your model's Hugging Face repo.
4. In the backend's `.env`: `TROCR_URL=https://<user>-<space>.hf.space` and the same
   `HANDWRITING_TOKEN`.

A free Space sleeps after about 2 days without use; the first import after that waits
while it wakes up.

## Run it locally
```
pip install -r requirements.txt
set HANDWRITING_TOKEN=dev-token
uvicorn app:app --port 7860
```
