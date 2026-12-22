from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session, contains_eager

from app.auth import require_auth
from app.config import settings
from app.database import get_db
from app.geocoding import GEOCODE_FAILED, GEOCODE_NO_ADDRESS, geocode_pending_stores
from app.models import Incident, Store, StoreStatus
from app.routes.stores import build_store_timelines
from app.store_utils import (
    clean_store_value,
)
from app.views import (
    _timezone,
    display_overall_status,
    display_tunnel_status,
    display_wan_status,
    local_datetime,
    monitor_context,
    templates,
)

router = APIRouter()


DASHBOARD_QUICK_RANGES = {
    "30m": ("30 phút", timedelta(minutes=30)),
    "1h": ("1 hour", timedelta(hours=1)),
    "12h": ("12 hours", timedelta(hours=12)),
    "1d": ("1 day", timedelta(days=1)),
    "7d": ("7 day", timedelta(days=7)),
    "1w": ("1 week", timedelta(weeks=1)),
    "1mo": ("1 month", timedelta(days=30)),
}
DASHBOARD_INCIDENT_TYPES = ("DOWN", "TUNNEL_DOWN", "WAN_DOWN")


def _parse_datetime_local(value: str, timezone: ZoneInfo) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone)
    return parsed.astimezone(timezone)


def timeline_ticks(range_start: datetime, range_end: datetime) -> list[str]:
    total_seconds = (range_end - range_start).total_seconds()
    if total_seconds <= 3600:
        step = timedelta(minutes=5 if total_seconds <= 1800 else 10)
        fmt = "%H:%M"
    elif total_seconds <= 12 * 3600:
        step = timedelta(hours=1)
        fmt = "%H:%M"
    elif total_seconds <= 24 * 3600:
        step = timedelta(hours=3)
        fmt = "%H:%M"
    elif total_seconds <= 7 * 24 * 3600:
        step = timedelta(hours=12)
        fmt = "%m-%d %H:%M"
    else:
        step = timedelta(days=2)
        fmt = "%m-%d %H:%M"

    ticks = []
    current = range_start
    while current < range_end and len(ticks) < 16:
        ticks.append(current.strftime(fmt))
        current += step
    end_label = range_end.strftime(fmt)
    if not ticks or ticks[-1] != end_label:
        ticks.append(end_label)
    return ticks


def dashboard_time_filter(
    time_mode: str = "quick",
    quick_range: str = "1d",
    start: str = "",
    end: str = "",
    now: datetime | None = None,
) -> dict:
    timezone = _timezone(settings.timezone)
    local_now = now or datetime.now(timezone)
    if local_now.tzinfo is None:
        local_now = local_now.replace(tzinfo=timezone)
    local_now = local_now.astimezone(timezone)
    selected_range = quick_range if quick_range in DASHBOARD_QUICK_RANGES else "1d"
    mode = "absolute" if time_mode == "absolute" else "quick"

    absolute_start = _parse_datetime_local(start, timezone)
    absolute_end = _parse_datetime_local(end, timezone)
    if mode == "absolute" and absolute_start and absolute_end and absolute_end > absolute_start:
        range_start = absolute_start
        range_end = absolute_end
    else:
        mode = "quick"
        range_end = local_now
        range_start = local_now - DASHBOARD_QUICK_RANGES[selected_range][1]

    ticks = timeline_ticks(range_start, range_end)
    return {
        "mode": mode,
        "quick_range": selected_range,
        "start": range_start,
        "end": range_end,
        "start_value": range_start.strftime("%Y-%m-%dT%H:%M"),
        "end_value": range_end.strftime("%Y-%m-%dT%H:%M"),
        "label": f"{range_start.strftime('%Y-%m-%d %H:%M')} → {range_end.strftime('%Y-%m-%d %H:%M')}",
        "ticks": ticks,
        "start_utc": range_start.astimezone(UTC).replace(tzinfo=None),
        "end_utc": range_end.astimezone(UTC).replace(tzinfo=None),
    }


def dashboard_incident_stores(
    db: Session, incident_type: str, range_start: datetime, range_end: datetime
) -> list[Store]:
    rows = (
        db.query(Store)
        .join(Incident, Incident.store_id == Store.id)
        .filter(
            Incident.incident_type == incident_type,
            Incident.started_at < range_end,
            or_(Incident.ended_at.is_(None), Incident.ended_at > range_start),
        )
        .order_by(Incident.started_at.desc(), Store.store_code)
        .all()
    )
    seen = set()
    stores = []
    for store in rows:
        if store.id in seen:
            continue
        seen.add(store.id)
        stores.append(store)
    return stores


def build_dashboard_incident_sections(db: Session, time_filter: dict) -> list[dict]:
    return [
        {
            "type": incident_type,
            "title": f"Store {incident_type}",
            "stores": dashboard_incident_stores(db, incident_type, time_filter["start_utc"], time_filter["end_utc"]),
        }
        for incident_type in DASHBOARD_INCIDENT_TYPES
    ]


def incident_histogram(db: Session, time_filter: dict) -> list[dict]:
    """Count new incidents once, using half-open intervals in UTC."""
    start, end = time_filter["start_utc"], time_filter["end_utc"]
    buckets = [{kind: 0 for kind in DASHBOARD_INCIDENT_TYPES} for _ in range(24)]
    events = db.query(Incident.started_at, Incident.incident_type).filter(
        Incident.started_at >= start, Incident.started_at < end,
        Incident.incident_type.in_(DASHBOARD_INCIDENT_TYPES),
    )
    for timestamp, kind in events:
        buckets[((timestamp - start) * len(buckets)) // (end - start)][kind] += 1

    zone = time_filter["start"].tzinfo
    def label(index):
        point = start + (end - start) * index / len(buckets)
        return point.replace(tzinfo=UTC).astimezone(zone).strftime("%d/%m %H:%M")

    return [
        {"counts": counts, "total": sum(counts.values()), "start": label(i), "end": label(i + 1)}
        for i, counts in enumerate(buckets)
    ]


@router.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    time_mode: str = "quick",
    quick_range: str = "1d",
    start: str = "",
    end: str = "",
    db: Session = Depends(get_db),
    current_user: str = Depends(require_auth),
):
    all_stores = db.query(Store).outerjoin(StoreStatus).options(contains_eager(Store.status)).all()
    total = len(all_stores)
    status_counts: dict[str, int] = {}
    for store in all_stores:
        display_status = display_overall_status(store)
        status_counts[display_status] = status_counts.get(display_status, 0) + 1
    time_filter = dashboard_time_filter(time_mode, quick_range, start, end)
    incident_sections = build_dashboard_incident_sections(db, time_filter)
    timeline_stores = []
    seen_store_ids = set()
    for section in incident_sections:
        for store in section["stores"]:
            if store.id in seen_store_ids:
                continue
            seen_store_ids.add(store.id)
            timeline_stores.append(store)
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "total": total,
            "histogram": incident_histogram(db, time_filter),
            "status_counts": status_counts,
            "time_filter": time_filter,
            "quick_ranges": DASHBOARD_QUICK_RANGES,
            "incident_sections": incident_sections,
            "store_timelines": build_store_timelines(
                db,
                timeline_stores,
                range_start=time_filter["start_utc"],
                range_end=time_filter["end_utc"],
                include_future=True,
            ),
            "timeline_range_label": time_filter["label"],
            "timeline_ticks": time_filter["ticks"],
            "show_timeline": True,
            "current_user": current_user,
            **monitor_context(db),
        },
    )


def _dashboard_map_payload(stores: list[Store]) -> dict:
    counts = {"mapped": 0, "pending_geocode": 0, "failed_geocode": 0, "missing_address": 0}
    mapped_stores = []
    for store in stores:
        address = clean_store_value(store.address)
        has_coordinates = store.latitude is not None and store.longitude is not None
        if has_coordinates:
            counts["mapped"] += 1
            mapped_stores.append(
                {
                    "id": store.id,
                    "store_code": store.store_code,
                    "pc_name": store.pc_name,
                    "region": store.region,
                    "area": store.area,
                    "address": store.address,
                    "lat": store.latitude,
                    "lng": store.longitude,
                    "overall_status": display_overall_status(store),
                    "wan_status": display_wan_status(store),
                    "tunnel_status": display_tunnel_status(store),
                    "last_check_at": local_datetime(store.status.last_check_at if store.status else None),
                    "url": f"/stores/{store.id}",
                }
            )
        elif not address or store.geocode_status == GEOCODE_NO_ADDRESS:
            counts["missing_address"] += 1
        elif store.geocode_status == GEOCODE_FAILED:
            counts["failed_geocode"] += 1
        else:
            counts["pending_geocode"] += 1
    return {"stores": mapped_stores, "counts": counts}


@router.get("/api/dashboard-map")
async def api_dashboard_map(_current_user: str = Depends(require_auth), db: Session = Depends(get_db)):
    if settings.geocoding_enabled:
        try:
            await geocode_pending_stores(db, limit=3)
        except Exception:
            db.rollback()
    stores = db.query(Store).outerjoin(StoreStatus).order_by(Store.store_code).limit(1000).all()
    return _dashboard_map_payload(stores)
