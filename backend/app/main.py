"""FastAPI application entry point."""
from __future__ import annotations

import logging
import os
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import get_settings, origin_of
from app.db import get_engine, get_sessionmaker
from app.routers import imports, me, steps, subjects, tasks, users
from app.schemas import HealthOut

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    get_engine()  # fails at startup if DATABASE_URL is missing or malformed
    if os.environ.get("ML_PRELOAD", "1") != "0":
        # Load OCR models once, in the background, so the server answers /health right away.
        from app.ml import ocr

        threading.Thread(target=ocr.warm_up, name="ml-warm-up", daemon=True).start()
    scheduler = None
    if os.environ.get("SCHEDULER_ON", "1") != "0":
        from app.scheduler import start_scheduler

        scheduler = start_scheduler()  # FR-14, FR-15, NFR-07
    yield
    if scheduler is not None:
        scheduler.shutdown(wait=False)


def cors_origins(miniapp_url: str) -> list[str]:
    origin = origin_of(miniapp_url)
    return [origin] if origin else []


def health() -> HealthOut:
    try:
        with get_sessionmaker()() as db:
            db.execute(text("SELECT 1"))
        database = "ok"
    except Exception:  # report, don't crash the health check
        log.exception("database health check failed")
        database = "error"
    return HealthOut(status="ok", database=database)


def create_app() -> FastAPI:
    application = FastAPI(title="Study Planner API", version="0.1.0", lifespan=lifespan)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins(get_settings().miniapp_url),
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    application.add_api_route("/health", health, methods=["GET"], response_model=HealthOut)
    for module in (users, me, subjects, tasks, steps, imports):
        application.include_router(module.router)
    application.include_router(imports.bot_router)
    return application


app = create_app()
