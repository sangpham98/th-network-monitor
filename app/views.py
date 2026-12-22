from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import DEFAULT_TIMEZONE, settings
from app.models import Store, StoreStatus
from monitor.worker import monitor_is_running, read_monitor_status

BASE_DIR = Path(__file__).resolve().parents[1]
templates = Jinja2Templates(directory=BASE_DIR / "web" / "templates")


@lru_cache(maxsize=8)
def _timezone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return ZoneInfo(DEFAULT_TIMEZONE)


def local_datetime(value: datetime | None) -> str:
    if value is None:
        return "-"
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(_timezone(settings.timezone)).strftime("%Y-%m-%d %H:%M:%S")


def _display_target_status(store: Store, target: str) -> str:
    status = store.status
    if status is None:
        return "UNKNOWN"
    if target == "wan":
        if not store.wan_dns:
            return "UNKNOWN"
        return status.wan_status or "UNKNOWN"
    if not store.ip_tunnel:
        return "UNKNOWN"
    return status.tunnel_status or "UNKNOWN"


def display_wan_status(store: Store) -> str:
    return _display_target_status(store, "wan")


def display_tunnel_status(store: Store) -> str:
    return _display_target_status(store, "tunnel")


def display_overall_status(store: Store) -> str:
    if store.status is None:
        return "UNKNOWN"
    return store.status.overall_status or "UNKNOWN"


def monitor_context(db: Session) -> dict:
    latest = db.query(StoreStatus.last_check_at).order_by(StoreStatus.last_check_at.desc().nulls_last()).first()
    return {
        "monitor_running": monitor_is_running(),
        "monitor_status": read_monitor_status(),
        "latest_check_at": latest[0] if latest else None,
        "auto_refresh_seconds": settings.monitor_interval_seconds,
    }


def _safe_redirect_path(value: str) -> str:
    if value.startswith("/") and not value.startswith("//") and "\r" not in value and "\n" not in value:
        return value
    return "/"


templates.env.filters["local_datetime"] = local_datetime
templates.env.globals["display_wan_status"] = display_wan_status
templates.env.globals["display_tunnel_status"] = display_tunnel_status
templates.env.globals["display_overall_status"] = display_overall_status
