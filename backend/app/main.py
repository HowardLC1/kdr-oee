"""FastAPI application factory.

Для жюри: точка сборки приложения. Здесь подключаются все разделы API, защита от подделки запросов
(заголовок X-KDR-Request для браузера) и раздача собранного интерфейса. Карта API — в README.md.

Run:  uvicorn --factory app.main:create_app --reload   (from backend/)
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import func, select

from app.ai.service import AIService
from app.api import analytics, auth, coverage, dispatch, imports, ingest, live, materials, pilot, review, shifts, system, tooling
from app.config import Settings, get_settings
from app.db.models import ShiftRow
from app.db.session import init_db, make_engine, make_session_factory
from app.live.manager import LiveManager
from app.services.import_service import ImportService
from app.services.workflow import WorkflowError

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
    @app.middleware("http")
    async def protect_api(request: Request, call_next):
        if not request.url.path.startswith("/api/"):
            return await call_next(request)
        # CSRF guard for browser sessions: a cross-site form cannot set this header. A gateway posting to
        # /api/ingest with a bearer token carries no cookie, so the guard does not apply to it.
        gateway = request.url.path == "/api/ingest" and request.headers.get("authorization", "").lower().startswith("bearer ")
        if (request.method not in {"GET", "HEAD", "OPTIONS"} and not gateway
                and request.headers.get("x-kdr-request") != "1"):
            return JSONResponse({"detail": "Требуется заголовок X-KDR-Request: 1"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(WorkflowError)
    async def workflow_error(_: Request, exc: WorkflowError):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    app.include_router(auth.router)
    app.include_router(dispatch.router)
    app.include_router(tooling.router)
    app.include_router(system.router)
    app.include_router(shifts.router)
    app.include_router(review.router)
    app.include_router(live.router)
    app.include_router(materials.router)
    app.include_router(analytics.router)
    app.include_router(pilot.router)
    app.include_router(imports.router)
    app.include_router(ingest.router)
    app.include_router(coverage.router)
    _mount_frontend(app, settings.static_dir)
    return app


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built React app (frontend/dist) from the same origin — one service for hosting.

    Registered after the API routers, so /api/* keeps priority; unknown /api paths stay 404,
    any other path falls back to index.html for client-side routes like /shift/TPA-01/S01.
    """
    index = dist / "index.html"
    if not index.is_file():
        log.info("frontend build not found at %s — API only (use Vite dev server)", dist)
        return
    root = dist.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (root / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)
        return FileResponse(index)
