"""Synthetic end-to-end batch test. Each run owns a private PostgreSQL schema."""

import asyncio
from time import perf_counter
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from app import database, observability
from app.config import settings
from app.main import app
from app.models import Incident, Store, StoreStatus
from monitor import worker, coordination

pytestmark = pytest.mark.skipif(
    database.engine.url.database != "thnm_test" or database.engine.dialect.name != "postgresql",
    reason="Requires disposable thnm_test PostgreSQL database",
)


@pytest.fixture
def isolated_schema(monkeypatch):
    name = "scale_" + uuid4().hex
    admin = database.engine
    with admin.begin() as conn:
        conn.execute(CreateSchema(name))
    engine = create_engine(admin.url, connect_args={"options": f"-c search_path={name}"})
    sessions = sessionmaker(bind=engine, autoflush=False)
    try:
        database.Base.metadata.create_all(engine)
        for module in (database, observability, worker):
            monkeypatch.setattr(module, "SessionLocal", sessions)
        for module in (database, observability, coordination):
            monkeypatch.setattr(module, "engine", engine)
        yield sessions
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(DropSchema(name, cascade=True))


@pytest.mark.parametrize("size", [500, 1000])
def test_batch_capacity(isolated_schema, monkeypatch, tmp_path, size):
    sessions = isolated_schema
    monkeypatch.setattr(settings, "telegram_bot_token", "")
    monkeypatch.setattr(settings, "auth_enabled", False)
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "probe_sentinel", "gateway")
    with sessions.begin() as db:
        db.add_all(
            Store(store_code=str(70000000 + i), wan_dns=f"{i}.invalid", ip_tunnel="192.0.2.1") for i in range(size)
        )

    recovered = False

    async def probe(host, *args):
        await asyncio.sleep(0)
        return recovered or not host.endswith(".invalid") or int(host.split(".")[0]) % 10 != 0

    monkeypatch.setattr(worker, "check_wan", probe)
    monkeypatch.setattr(worker, "ping_host", probe)
    with TestClient(app) as client:
        for cycle, expected_open in enumerate((0, size // 10, 0), start=1):
            recovered = cycle == 3
            start = perf_counter()
            assert asyncio.run(worker.run_once())["checked"] == size
            elapsed = perf_counter() - start
            with sessions() as db:
                assert db.scalar(select(func.count(StoreStatus.store_id))) == size
                assert db.scalar(select(func.count(Incident.id)).where(Incident.status == "OPEN")) == expected_open
                if recovered:
                    assert db.scalar(select(func.count(Incident.id)).where(Incident.status == "RESOLVED")) == size // 10
            start = perf_counter()
            response = client.get("/")
            assert response.status_code == 200 and "Dashboard" in response.text
            print(f"stores={size} cycle={cycle} simulated_round={elapsed:.3f}s dashboard={perf_counter() - start:.3f}s")
