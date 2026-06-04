import asyncio
from datetime import UTC, datetime

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Store

GEOCODE_OK = "OK"
GEOCODE_FAILED = "FAILED"
GEOCODE_NO_ADDRESS = "NO_ADDRESS"
GEOCODE_PENDING = "PENDING"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


_last_geocode_at = 0.0


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def normalize_address(value: str | None) -> str:
    return " ".join((value or "").strip().split())


def mark_store_no_address(store: Store) -> None:
    store.latitude = None
    store.longitude = None
    store.geocode_address = None
    store.geocode_status = GEOCODE_NO_ADDRESS
    store.geocode_error = None
    store.geocoded_at = utc_now()


def store_needs_geocode(store: Store) -> bool:
    address = normalize_address(store.address)
    if not address:
        return store.geocode_status != GEOCODE_NO_ADDRESS or store.latitude is not None or store.longitude is not None
    if normalize_address(store.geocode_address) != address:
        return True
    if store.geocode_status == GEOCODE_FAILED:
        return False
    if store.latitude is None or store.longitude is None:
        return True
    return store.geocode_status != GEOCODE_OK


async def _throttle() -> None:
    global _last_geocode_at
    interval = max(0.0, settings.geocoding_min_interval_seconds)
    loop = asyncio.get_running_loop()
    now = loop.time()
    wait_for = interval - (now - _last_geocode_at)
    if wait_for > 0:
        await asyncio.sleep(wait_for)
    _last_geocode_at = loop.time()


async def geocode_store(store: Store) -> bool:
    address = normalize_address(store.address)
    if not address:
        mark_store_no_address(store)
        return True

    await _throttle()
    params = {"q": address, "format": "json", "limit": "1"}
    if settings.geocoding_countrycodes:
        params["countrycodes"] = settings.geocoding_countrycodes
    headers = {"User-Agent": settings.geocoding_user_agent}

    try:
        async with httpx.AsyncClient(timeout=settings.geocoding_timeout_seconds, headers=headers) as client:
            response = await client.get(NOMINATIM_URL, params=params)
            response.raise_for_status()
            results = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        store.latitude = None
        store.longitude = None
        store.geocode_address = address
        store.geocode_status = GEOCODE_FAILED
        store.geocode_error = str(exc)[:500]
        store.geocoded_at = utc_now()
        return False

    if not results:
        store.latitude = None
        store.longitude = None
        store.geocode_address = address
        store.geocode_status = GEOCODE_FAILED
        store.geocode_error = "No geocoding result"
        store.geocoded_at = utc_now()
        return False

    first = results[0]
    try:
        latitude = float(first["lat"])
        longitude = float(first["lon"])
    except (KeyError, TypeError, ValueError):
        store.latitude = None
        store.longitude = None
        store.geocode_address = address
        store.geocode_status = GEOCODE_FAILED
        store.geocode_error = "Invalid geocoding result"
        store.geocoded_at = utc_now()
        return False

    store.latitude = latitude
    store.longitude = longitude
    store.geocode_address = address
    store.geocode_status = GEOCODE_OK
    store.geocode_error = None
    store.geocoded_at = utc_now()
    return True


async def geocode_pending_stores(db: Session, limit: int = 3) -> int:
    if not settings.geocoding_enabled or limit <= 0:
        return 0

    stores = db.query(Store).filter(Store.enabled.is_(True)).order_by(Store.updated_at.desc(), Store.store_code).limit(1000).all()
    processed = 0
    for store in stores:
        if processed >= limit:
            break
        if not store_needs_geocode(store):
            continue
        await geocode_store(store)
        processed += 1
        db.commit()
    return processed
