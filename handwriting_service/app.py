"""Handwriting OCR service: TrOCR behind one HTTP endpoint.

Runs apart from the main backend because TrOCR needs ~1 GB of memory, more than Render's free
tier. Free option: a Hugging Face Space (Docker, CPU basic: 16 GB). See README.md.

POST /read   header X-Handwriting-Token: <HANDWRITING_TOKEN>
             body   {"lines": ["<base64 PNG/JPEG of one line>", ...]}   (at most 60 lines)
             reply  {"model": "...", "lines": [{"text": "...", "score": 0.93}, ...]}
GET  /health
"""
from __future__ import annotations

import base64
import binascii
import hmac
import io
import os
from contextlib import asynccontextmanager

import numpy as np
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.concurrency import run_in_threadpool
from PIL import Image
from pydantic import BaseModel, Field

from trocr_reader import DEFAULT_MODEL, TrocrReader

MAX_LINES = 60
MAX_LINE_BYTES = 2 * 1024 * 1024

reader: TrocrReader | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global reader
    reader = TrocrReader(os.environ.get("TROCR_MODEL", DEFAULT_MODEL))  # load once
    yield


app = FastAPI(title="Handwriting OCR", lifespan=lifespan)


class ReadIn(BaseModel):
    lines: list[str] = Field(..., max_length=MAX_LINES)


class LineOut(BaseModel):
    text: str
    score: float


class ReadOut(BaseModel):
    model: str
    lines: list[LineOut]


def check_token(x_handwriting_token: str = Header(default="")) -> None:
    expected = os.environ.get("HANDWRITING_TOKEN", "")
    if not expected:
        raise HTTPException(503, "HANDWRITING_TOKEN is not set on the service")
    if not hmac.compare_digest(x_handwriting_token, expected):
        raise HTTPException(401, "bad token")


def decode(line: str) -> np.ndarray:
    try:
        data = base64.b64decode(line, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(422, "a line is not valid base64") from exc
    if len(data) > MAX_LINE_BYTES:
        raise HTTPException(413, "a line image is over 2 MB")
    try:
        with Image.open(io.BytesIO(data)) as img:
            return np.asarray(img.convert("RGB"))
    except Exception as exc:
        raise HTTPException(422, "a line is not an image") from exc


@app.get("/health")
def health() -> dict[str, object]:
    return {"status": "ok", "model_loaded": reader is not None}


@app.post("/read", response_model=ReadOut, dependencies=[Depends(check_token)])
async def read(body: ReadIn) -> ReadOut:
    if reader is None:
        raise HTTPException(503, "model is still loading")
    images = [decode(line) for line in body.lines]
    reads = await run_in_threadpool(reader.read_lines, images) if images else []
    return ReadOut(model=reader.model_name, lines=[LineOut(text=r.text, score=r.score) for r in reads])
