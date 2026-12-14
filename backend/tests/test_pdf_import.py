"""PDF import (milestone 6, FR-10): text layer via PyMuPDF, scanned pages via OCR."""
from __future__ import annotations

import io
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.auth import bot_secret
from app.ml import ocr, pipeline
from app.ml.pipeline import run_import, run_pdf_import
from tests.conftest import TEST_TOKEN
from tests.test_image_pipeline import NOW, SUBJECTS, TEAMS_LINES, FakeOcr, screenshot

BOT = {"X-Bot-Secret": bot_secret(TEST_TOKEN)}

ASSIGNMENT = [
    "Database Systems",
    "Assignment 3: SQL Queries",
    "Due Friday 11:30",
    "Question 1 Write a query that lists all students",
    "Question 2 Join the enrolment table",
    "Question 3 Explain your indexes",
]


def text_pdf(lines: list[str] = ASSIGNMENT, pages: int = 1) -> bytes:
    doc = pymupdf.open()
    for _ in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), "\n".join(lines), fontsize=12)
    return doc.tobytes()


def scanned_pdf() -> bytes:
    """A page that is only a picture: no text layer, like a phone scan."""
    buf = io.BytesIO()
    screenshot().save(buf, "PNG")
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, stream=buf.getvalue())
    return doc.tobytes()


def save(data: bytes, tmp_path: Path) -> str:
    path = tmp_path / "doc.pdf"
    path.write_bytes(data)
    return str(path)


class Recorder(FakeOcr):
    def __init__(self, lines: list[str]) -> None:
        super().__init__(lines)
        self.shapes: list[tuple[int, ...]] = []

    def read(self, image: np.ndarray):
        self.shapes.append(image.shape)
        return super().read(image)


@pytest.fixture(autouse=True)
def fake_ocr() -> Iterator[Recorder]:
    engine = Recorder(TEAMS_LINES)
    ocr.set_printed_ocr(engine)
    yield engine
    ocr.reset_printed_ocr()


def run(path: str):
    return run_pdf_import(path, subjects=SUBJECTS, timezone="Asia/Phnom_Penh", now=NOW)


def test_FR10_text_pdf_gives_title_due_and_parts(tmp_path: Path, fake_ocr: Recorder) -> None:
    result = run(save(text_pdf(), tmp_path))
    assert result.ok and result.kind == "pdf"
    assert result.title == "Assignment 3: SQL Queries"
    assert result.subject == SUBJECTS[0]
    assert result.due_at == datetime(2026, 12, 18, 4, 30, tzinfo=UTC)  # Fri 11:30 Phnom Penh
    assert result.steps == [
        "Question 1 Write a query that lists all students",
        "Question 2 Join the enrolment table",
        "Question 3 Explain your indexes",
    ]
    assert fake_ocr.calls == 0  # real text skips OCR


def test_FR10_scanned_page_goes_through_ocr(tmp_path: Path, fake_ocr: Recorder) -> None:
    result = run(save(scanned_pdf(), tmp_path))
    assert fake_ocr.calls == 1 and fake_ocr.shapes[0][2] == 3  # an RGB page image
    assert result.ok and result.title == "Assignment 2 - Normalisation"


def test_only_the_first_pages_are_read(tmp_path: Path) -> None:
    result = run(save(text_pdf(pages=pipeline.MAX_PDF_PAGES + 3), tmp_path))
    assert result.raw_text.count("Assignment 3") == pipeline.MAX_PDF_PAGES


def test_NFR10_broken_pdf_gives_empty_result(tmp_path: Path) -> None:
    assert not run(save(b"%PDF-1.7 broken", tmp_path)).ok


def test_NFR10_password_pdf_gives_empty_result(tmp_path: Path) -> None:
    doc = pymupdf.open(stream=text_pdf(), filetype="pdf")
    data = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner")
    assert not run(save(data, tmp_path)).ok


def test_run_import_routes_pdfs(tmp_path: Path) -> None:
    result = run_import(save(text_pdf(), tmp_path), "pdf", subjects=SUBJECTS, now=NOW)
    assert result.ok and result.kind == "pdf"


# ---- endpoint ---------------------------------------------------------------------------
def post_pdf(client: TestClient, data: bytes):
    return client.post(
        "/bot/imports/pdf",
        params={"telegram_id": 1001, "name": "Dara"},
        content=data,
        headers={**BOT, "Content-Type": "application/pdf"},
    )


def test_FR10_pdf_endpoint_card_then_save(client: TestClient, me: dict) -> None:
    card = post_pdf(client, text_pdf()).json()
    assert card["kind"] == "pdf" and len(card["steps"]) == 3
    assert client.get("/tasks", headers=me).json() == []  # NFR-03
    task = client.post(f"/bot/imports/{card['id']}/save", json={"telegram_id": 1001}, headers=BOT).json()
    assert task["source"] == "pdf" and task["steps_total"] == 3


def test_pdf_endpoint_refuses_images(client: TestClient) -> None:
    res = client.post(
        "/bot/imports/pdf",
        params={"telegram_id": 1001},
        content=b"\xff\xd8",
        headers={**BOT, "Content-Type": "image/jpeg"},
    )
    assert res.status_code == 415
