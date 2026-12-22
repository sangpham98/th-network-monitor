import secrets
from time import perf_counter

from fastapi import APIRouter, Header, HTTPException, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import QueuePool

from app.config import settings
from app.database import SessionLocal, engine
from app.models import Incident, Store, StoreStatus
from monitor.worker import read_monitor_status

router = APIRouter(include_in_schema=False)


_http = CollectorRegistry()
_requests = Counter("thnm_http_requests", "Requests by route and response code", ["route", "status"], registry=_http)
_duration = Histogram("thnm_http_request_duration_seconds", "Time to response headers", ["route"], registry=_http)


async def measure_requests(request, call_next):
    start = perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        # Use route patterns only. Never export identifiers, query strings or file names.
        route = getattr(request.scope.get("route"), "path", "unmatched")
        _requests.labels(route, str(status)).inc()
        _duration.labels(route).observe(perf_counter() - start)


@router.get("/health/live")
def live():
    return {"status": "ok"}


@router.get("/health/ready")
def ready():
    try:
        with SessionLocal() as db:
            db.execute(select(Store.id).limit(1))
    except SQLAlchemyError:
        raise HTTPException(503, "Database unavailable")
    return {"status": "ready"}


@router.get("/metrics")
def metrics(authorization: str = Header("")):
    if settings.metrics_token and not secrets.compare_digest(
        authorization.encode(), f"Bearer {settings.metrics_token}".encode()
    ):
        raise HTTPException(401, "Invalid scrape token")
    registry = CollectorRegistry()
    with SessionLocal() as db:
        counts = dict(
            db.execute(
                select(StoreStatus.overall_status, func.count(Store.id))
                .select_from(Store)
                .outerjoin(StoreStatus)
                .where(Store.enabled.is_(True))
                .group_by(StoreStatus.overall_status)
            ).all()
        )
        incidents = db.scalar(select(func.count(Incident.id)).where(Incident.status == "OPEN"))
    by_status = Gauge("thnm_stores_by_status", "Enabled stores", ["status"], registry=registry)
    for status in ("UP", "WAN_DOWN", "TUNNEL_DOWN", "DOWN", "UNKNOWN"):
        count = counts.get(status, 0)
        if status == "UNKNOWN":
            count += counts.get(None, 0)
        by_status.labels(status.lower()).set(count)
    state = read_monitor_status()
    for name, value, help_text in (
        ("stores_total", sum(counts.values()), "Enabled inventory"),
        ("open_incidents", incidents, "Unresolved incidents"),
        ("monitor_cycle_duration_seconds", state.get("duration", 0), "Last completed cycle"),
        ("worker_last_success_timestamp_seconds", state.get("last_success", 0), "Last completed cycle UTC"),
        ("monitor_failed", state.get("failed", False), "Latest cycle failed"),
        ("telegram_failed", state.get("telegram_failed", 0), "Failures in last cycle"),
    ):
        Gauge("thnm_" + name, help_text, registry=registry).set(value)
    if isinstance(engine.pool, QueuePool):
        Gauge("thnm_db_pool_checked_out", "Web connections in use", registry=registry).set(engine.pool.checkedout())
        Gauge("thnm_db_pool_idle", "Web connections available", registry=registry).set(engine.pool.checkedin())
    return Response(generate_latest(registry) + generate_latest(_http), media_type=CONTENT_TYPE_LATEST)
