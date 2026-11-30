from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import DATA_ROOT, Settings
from app.db.session import init_db, make_engine, make_session_factory
from app.domain.records import Dataset, ShiftKey
from app.engine.engine import EventEngine
from app.engine.ordering import dataset_to_events
from app.ingest.csv_reader import read_folder
from app.main import create_app

TZ = timezone(timedelta(hours=5))
DATA_DIRS = [DATA_ROOT / "basic" / "S01", DATA_ROOT / "advanced"]


def at(day: int, hh: int, mm: int, ss: int = 0) -> datetime:
    """Local (+05:00) timestamp on 2026-11-<day>."""
    return datetime(2026, 11, day, hh, mm, ss, tzinfo=TZ)


@pytest.fixture(scope="session")
def dataset() -> Dataset:
    combined = Dataset()
    for folder in DATA_DIRS:
        ds, issues = read_folder(folder)
        assert not [i for i in issues if i.level == "error"], issues
        combined = combined.concat(ds)
    return combined


@pytest.fixture(scope="session")
def engine_all(dataset: Dataset) -> EventEngine:
    engine = EventEngine()
    engine.apply_all(dataset_to_events(dataset))
    return engine


@pytest.fixture(scope="session")
def aggs(engine_all: EventEngine):
    return lambda machine, shift: engine_all.get(ShiftKey(machine, shift))


@pytest.fixture
def session_factory():
    engine = make_engine("sqlite://")
    init_db(engine)
    yield make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def client():
    # llm_api_key=None: tests must never hit a real LLM even if backend/.env holds a key
    settings = Settings(database_url="sqlite://", data_dirs=DATA_DIRS, auto_import=True, llm_api_key=None, demo_mode=True)
    with TestClient(create_app(settings), headers={"X-KDR-Request": "1"}) as c:
        assert c.post("/api/auth/demo", json={"role": "director"}).status_code == 200
        yield c
