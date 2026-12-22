from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import auth
from app.config import settings
from app.database import Base, get_db
import app.routes.dashboard as main_module
from app.main import app
from app.routes.dashboard import dashboard_time_filter
from app.models import Incident, Store, StoreStatus


def configure_auth(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "admin_username", "admin")
    monkeypatch.setattr(settings, "admin_password", "secret")
    monkeypatch.setattr(settings, "session_secret", "test-secret")
    monkeypatch.setattr(settings, "session_cookie_name", "test_session")
    monkeypatch.setattr(settings, "session_max_age_seconds", 28800)
    monkeypatch.setattr(settings, "timezone", "UTC")


def make_db_override(now: datetime):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    db = SessionLocal()
    stores = [
        Store(store_code="70000100", pc_name="DOWN-PC", wan_dns="down.example", ip_tunnel="10.0.0.1"),
        Store(store_code="70000101", pc_name="TUNNEL-PC", wan_dns="tunnel.example", ip_tunnel="10.0.0.2"),
        Store(store_code="70000102", pc_name="WAN-PC", wan_dns="wan.example", ip_tunnel="10.0.0.3"),
        Store(store_code="70000103", pc_name="NO-INCIDENT", wan_dns="ok.example", ip_tunnel="10.0.0.4"),
        Store(store_code="70000104", pc_name="OLD-PC", wan_dns="old.example", ip_tunnel="10.0.0.5"),
    ]
    db.add_all(stores)
    db.commit()
    for store in stores:
        db.refresh(store)
    db.add_all(
        [
            StoreStatus(store_id=stores[0].id, overall_status="DOWN", last_check_at=now),
            StoreStatus(store_id=stores[1].id, overall_status="TUNNEL_DOWN", last_check_at=now),
            StoreStatus(store_id=stores[2].id, overall_status="WAN_DOWN", last_check_at=now),
            StoreStatus(store_id=stores[3].id, overall_status="UP", last_check_at=now),
            StoreStatus(store_id=stores[4].id, overall_status="UP", last_check_at=now),
            Incident(store_id=stores[0].id, incident_type="DOWN", status="OPEN", started_at=now - timedelta(hours=2)),
            Incident(store_id=stores[1].id, incident_type="TUNNEL_DOWN", status="OPEN", started_at=now - timedelta(minutes=40)),
            Incident(store_id=stores[2].id, incident_type="WAN_DOWN", status="RESOLVED", started_at=now - timedelta(minutes=50), ended_at=now - timedelta(minutes=10)),
            Incident(store_id=stores[4].id, incident_type="DOWN", status="RESOLVED", started_at=now - timedelta(hours=4), ended_at=now - timedelta(hours=3)),
        ]
    )
    db.commit()

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    return db


def clear_overrides():
    app.dependency_overrides.clear()


def authed_client():
    client = TestClient(app)
    client.cookies.set("test_session", auth.create_session_token("admin"))
    return client


def test_dashboard_time_filter_quick_range(monkeypatch):
    monkeypatch.setattr(settings, "timezone", "UTC")
    now = datetime(2026, 5, 5, 12, 0, 0, tzinfo=UTC)

    time_filter = dashboard_time_filter(quick_range="1h", now=now)

    assert time_filter["mode"] == "quick"
    assert time_filter["quick_range"] == "1h"
    assert time_filter["start_utc"] == datetime(2026, 5, 5, 11, 0, 0)
    assert time_filter["end_utc"] == datetime(2026, 5, 5, 12, 0, 0)


def test_dashboard_lists_incident_stores_by_range_and_type(monkeypatch):
    configure_auth(monkeypatch)
    now = datetime.now(UTC).replace(tzinfo=None)
    make_db_override(now)
    client = authed_client()

    response = client.get("/?quick_range=1h")

    clear_overrides()
    assert response.status_code == 200
    assert "100 cửa hàng đầu" not in response.text
    assert "Store DOWN" in response.text
    assert "Store TUNNEL_DOWN" in response.text
    assert "Store WAN_DOWN" in response.text
    assert "70000100" in response.text
    assert "70000101" in response.text
    assert "70000102" in response.text
    assert "70000103" not in response.text
    assert "70000104" not in response.text


def test_dashboard_absolute_range_uses_overlap(monkeypatch):
    configure_auth(monkeypatch)
    now = datetime(2026, 5, 5, 12, 0, 0)
    make_db_override(now)
    client = authed_client()

    response = client.get("/?time_mode=absolute&start=2026-05-05T11:30&end=2026-05-05T11:45")

    clear_overrides()
    assert response.status_code == 200
    assert "70000100" in response.text
    assert "70000101" in response.text
    assert "70000102" in response.text
    assert "70000104" not in response.text


def test_dashboard_contains_map_assets(monkeypatch):
    configure_auth(monkeypatch)
    now = datetime(2026, 5, 5, 12, 0, 0)
    make_db_override(now)
    client = authed_client()

    response = client.get("/")

    clear_overrides()
    assert response.status_code == 200
    assert 'id="dashboard-map"' in response.text
    assert "/api/dashboard-map" in response.text
    assert "dashboard-map.js" in response.text
    assert "leaflet@1.9.4" in response.text


def test_dashboard_map_api_requires_auth(monkeypatch):
    configure_auth(monkeypatch)
    make_db_override(datetime(2026, 5, 5, 12, 0, 0))
    client = TestClient(app)

    response = client.get("/api/dashboard-map", follow_redirects=False)

    clear_overrides()
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


async def noop_geocode(_db, limit=3):
    return 0


def test_dashboard_map_api_returns_mapped_stores_and_counts(monkeypatch):
    configure_auth(monkeypatch)
    db = make_db_override(datetime(2026, 5, 5, 12, 0, 0))
    stores = db.query(Store).order_by(Store.store_code).all()
    stores[0].latitude = 10.7769
    stores[0].longitude = 106.7009
    stores[0].address = "HCM"
    stores[0].geocode_status = "OK"
    stores[1].address = "HN"
    stores[1].geocode_status = "PENDING"
    stores[2].address = "DN"
    stores[2].geocode_status = "FAILED"
    stores[3].address = None
    stores[3].geocode_status = "NO_ADDRESS"
    db.commit()
    monkeypatch.setattr(main_module, "geocode_pending_stores", noop_geocode)
    client = authed_client()

    response = client.get("/api/dashboard-map")

    clear_overrides()
    assert response.status_code == 200
    payload = response.json()
    assert payload["counts"] == {"mapped": 1, "pending_geocode": 1, "failed_geocode": 1, "missing_address": 2}
    assert len(payload["stores"]) == 1
    assert payload["stores"][0]["store_code"] == "70000100"
    assert payload["stores"][0]["overall_status"] == "DOWN"
    assert payload["stores"][0]["lat"] == 10.7769
    assert payload["stores"][0]["lng"] == 106.7009


def test_new_incidents_use_half_open_buckets(monkeypatch):
    configure_auth(monkeypatch)
    now = datetime(2026, 6, 1, 12)
    db = make_db_override(now)
    try:
        # Start exactly on the DOWN event, end exactly on TUNNEL_DOWN.
        window = dashboard_time_filter("absolute", start="2026-06-01T10:00", end="2026-06-01T11:20")
        bins = main_module.incident_histogram(db, window)
        assert len(bins) == 24
        assert bins[0]["counts"]["DOWN"] == 1
        assert bins[21]["counts"]["WAN_DOWN"] == 1
        assert sum(item["total"] for item in bins) == 2
        assert bins[-1]["end"] == "01/06 11:20"
    finally:
        db.close()
        clear_overrides()


def test_empty_dashboard_has_no_fabricated_uptime(monkeypatch):
    configure_auth(monkeypatch)
    monkeypatch.setattr(settings, "auth_enabled", False)
    db = make_db_override(datetime(2026, 6, 1, 12))
    try:
        for model in (Incident, StoreStatus, Store):
            db.query(model).delete()
        db.commit()
        response = TestClient(app).get("/")
        assert response.status_code == 200
        assert "Không có sự cố mới" in response.text
        assert "<strong>—</strong>Up now" in response.text
        assert 'href="/stores?status=DOWN"' in response.text
    finally:
        db.close()
        clear_overrides()
