"""FastAPI application factory.

Run:  uvicorn --factory app.main:create_app --reload   (from backend/)
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from app.ai.service import AIService
from app.api import analytics, coverage, imports, live, materials, pilot, review, shifts, system
from app.config import Settings, get_settings
from app.db.models import ShiftRow
from app.db.session import init_db, make_engine, make_session_factory
from app.live.manager import LiveManager
from app.services.import_service import ImportService

log = logging.getLogger("oee")


def _bootstrap_import(app: FastAPI) -> None:
    settings: Settings = app.state.settings
    factory = app.state.session_factory
    with factory() as session:
        has_data = session.scalar(select(func.count()).select_from(ShiftRow)) > 0
    if has_data:
        return
    report = ImportService(factory).import_folders(settings.data_dirs)
    if report.status != "ok":
        log.error("bootstrap import rejected: %s", report.errors)
    else:
        log.info("bootstrap import: %s", ", ".join(report.shifts))


def create_app(settings: Settings | None = None, ai_transport: httpx.BaseTransport | None = None) -> FastAPI:
    """`ai_transport` lets tests stub the LLM HTTP endpoint."""
    settings = settings or get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    engine = make_engine(settings.database_url)
    init_db(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.auto_import:
            _bootstrap_import(app)
        yield
        await app.state.live.shutdown()
        engine.dispose()

    app = FastAPI(title="KDR OEE — разбор смены ТПА", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.session_factory = make_session_factory(engine)
    app.state.ai = AIService(settings, transport=ai_transport)
    app.state.live = LiveManager(app.state.session_factory)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(system.router)
    app.include_router(shifts.router)
    app.include_router(review.router)
    app.include_router(live.router)
    app.include_router(materials.router)
    app.include_router(analytics.router)
    app.include_router(pilot.router)
    app.include_router(imports.router)
    app.include_router(coverage.router)
    return app
