"""Run only on an isolated, freshly migrated CI database named thnm_test."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.backups import create_backup, restore_backup
from app.config import settings
from app.database import SessionLocal, engine
from app.main import app
from app.models import Incident, Store
from monitor import worker
from monitor.coordination import round_lock

pytestmark = pytest.mark.skipif(
    engine.url.database != "thnm_test" or engine.dialect.name != "postgresql",
    reason="Requires disposable thnm_test PostgreSQL database",
)


def test_production_cycle(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "metrics_token", "scrape")
    monkeypatch.setattr(settings, "telegram_bot_token", "")
    monkeypatch.setattr(settings, "auth_enabled", False)
    monkeypatch.setattr(settings, "probe_sentinel", "gateway")
    with SessionLocal.begin() as db:
        assert db.scalar(select(Store)) is None
        db.add(Store(store_code="TH001", wan_dns="wan", ip_tunnel="10.0.0.1"))

    with round_lock() as acquired:
        assert acquired and worker.monitor_is_running()
        assert asyncio.run(worker.run_once())["status"] == "skipped"

    reachable = False

    async def ping(host, *args):
        return reachable and host == "gateway"

    monkeypatch.setattr(worker, "ping_host", ping)
    monkeypatch.setattr(worker, "check_wan", ping)
    with pytest.raises(RuntimeError, match="sentinel"):
        asyncio.run(worker.run_once())
    with SessionLocal() as db:
        assert db.scalar(select(Store)).status is None
    reachable = True
    for _ in range(2):
        assert asyncio.run(worker.run_once())["checked"] == 1
    assert not worker.monitor_is_running()
    with TestClient(app) as client:
        for url in (
            "/",
            "/stores",
            "/incidents?from_date=2020-01-01&to_date=2030-01-01",
            "/backups",
            "/health/live",
            "/health/ready",
        ):
            assert client.get(url).status_code == 200
        assert client.get("/metrics").status_code == 401
        output = client.get("/metrics", headers={"Authorization": "Bearer scrape"}).text
        assert 'thnm_stores_by_status{status="down"} 1.0' in output
        assert "thnm_open_incidents 1.0" in output
        assert "thnm_db_pool_checked_out " in output
        assert "thnm_db_pool_idle " in output
        assert "thnm_http_request_duration_seconds_bucket" in output
        assert 'thnm_http_requests_total{route="/health/ready",status="200"}' in output
        assert "from_date" not in output
    path = create_backup()
    with SessionLocal.begin() as db:
        db.add(Store(store_code="TH002"))
    assert restore_backup(path).exists()
    with SessionLocal.begin() as db:
        assert len(db.scalars(select(Store)).all()) == 1
        assert db.scalar(select(Incident)).status == "OPEN"
        db.add(Store(store_code="TH003"))
