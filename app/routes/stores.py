from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import require_auth
from app.config import settings
from app.database import get_db
from app.models import Incident, Store, StoreStatus
from app.reports import build_store_report
from app.store_utils import (
    IP_FIELDS,
    STORE_EXCEL_COLUMNS,
    STORE_FORM_FIELDS,
    clean_store_value,
    ensure_store_status,
    set_store_optional_fields,
    valid_ip,
    valid_store_code_format,
)
from app.views import _timezone, display_overall_status, monitor_context, templates

router = APIRouter()


def _store_form_data(values: dict | Store | None = None, enabled: bool = True) -> dict:
    if values is None:
        values = {}
    data: dict[str, object] = {
        field: clean_store_value(getattr(values, field, None) if isinstance(values, Store) else values.get(field))
        for field in STORE_FORM_FIELDS
    }
    data["enabled"] = bool(getattr(values, "enabled", enabled) if isinstance(values, Store) else enabled)
    return data


def _validate_store_form(db: Session, data: dict, store_id: int | None = None) -> list[str]:
    errors = []
    store_code = data.get("store_code")
    if store_id is None:
        if not valid_store_code_format(store_code):
            errors.append("Mã CH không đúng định dạng (cần 7 hoặc 8 số, bắt đầu bằng 70000).")
        elif db.query(Store.id).filter(Store.store_code == store_code).first() is not None:
            errors.append("Mã CH đã tồn tại.")

    for field in IP_FIELDS:
        if not valid_ip(data.get(field)):
            errors.append(f"{field} không hợp lệ.")
    return errors


def _store_form_context(current_user: str, data: dict, errors: list[str], store: Store | None = None) -> dict:
    if store:
        return {
            "store": store,
            "form": data,
            "errors": errors,
            "current_user": current_user,
            "title": f"Sửa store {data['store_code']}",
            "form_action": f"/stores/{store.id}/edit",
            "cancel_url": f"/stores/{store.id}",
            "store_code_readonly": True,
        }
    return {
        "store": None,
        "form": data,
        "errors": errors,
        "current_user": current_user,
        "title": "Thêm store",
        "form_action": "/stores",
        "cancel_url": "/stores",
        "store_code_readonly": False,
    }


def _store_rows(db: Session, q: str = "", status: str = "") -> list[Store]:
    query = db.query(Store).outerjoin(StoreStatus)
    if q:
        like = f"%{q}%"
        query = query.filter(
            Store.store_code.ilike(like) | Store.pc_name.ilike(like) | Store.ip_tunnel.ilike(like) | Store.area.ilike(like)
        )
    rows = query.order_by(Store.store_code).all()
    if status:
        rows = [store for store in rows if display_overall_status(store) == status]
    return sorted(
        rows,
        key=lambda store: (
            store.status is None or store.status.last_changed_at is None,
            -store.status.last_changed_at.timestamp() if store.status and store.status.last_changed_at else 0,
            store.store_code,
        ),
    )


def _store_report_rows(stores: list[Store]) -> list[dict]:
    return [{header: getattr(store, field) for header, field in STORE_EXCEL_COLUMNS} for store in stores]


def _daily_timeline_window(now: datetime | None = None) -> tuple[datetime, datetime, datetime]:
    timezone = _timezone(settings.timezone)
    local_now = now or datetime.now(timezone)
    if local_now.tzinfo is None:
        local_now = local_now.replace(tzinfo=timezone)
    local_now = local_now.astimezone(timezone)
    day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return local_now, day_start, day_start + timedelta(days=1)


def _timeline_label(start: datetime, end: datetime, status: str) -> str:
    duration_minutes = max(1, int((end - start).total_seconds() // 60))
    hours, minutes = divmod(duration_minutes, 60)
    duration = f"{hours}h {minutes}m" if hours else f"{minutes}m"
    return " | ".join(
        [
            f"Status: {status}",
            f"Down: {start.strftime('%Y-%m-%d %H:%M')}",
            f"Up/End: {end.strftime('%Y-%m-%d %H:%M')}",
            f"Duration: {duration}",
        ]
    )


def build_store_timelines(
    db: Session,
    stores: list[Store],
    now: datetime | None = None,
    range_start: datetime | None = None,
    range_end: datetime | None = None,
    include_future: bool = False,
) -> dict[int, list[dict]]:
    store_ids = [store.id for store in stores]
    if not store_ids:
        return {}

    timezone = _timezone(settings.timezone)
    local_now, day_start, day_end = _daily_timeline_window(now)
    timeline_start = range_start.replace(tzinfo=UTC).astimezone(timezone) if range_start else day_start
    timeline_end = range_end.replace(tzinfo=UTC).astimezone(timezone) if range_end else day_end
    if timeline_end <= timeline_start:
        return {store_id: [] for store_id in store_ids}

    timeline_start_utc = timeline_start.astimezone(UTC).replace(tzinfo=None)
    timeline_end_utc = timeline_end.astimezone(UTC).replace(tzinfo=None)
    local_now_utc = local_now.astimezone(UTC).replace(tzinfo=None)
    incidents = (
        db.query(Incident)
        .filter(
            Incident.store_id.in_(store_ids),
            Incident.started_at < timeline_end_utc,
            or_(Incident.ended_at.is_(None), Incident.ended_at > timeline_start_utc),
        )
        .order_by(Incident.started_at.asc())
        .all()
    )
    total_seconds = (timeline_end - timeline_start).total_seconds()
    timelines = {store_id: [] for store_id in store_ids}
    future_start = max(local_now, timeline_start)
    if include_future and timeline_end > future_start:
        left = ((future_start - timeline_start).total_seconds() / total_seconds) * 100
        width = ((timeline_end - future_start).total_seconds() / total_seconds) * 100
        for store_id in store_ids:
            timelines[store_id].append(
                {
                    "left": round(left, 3),
                    "width": round(width, 3),
                    "status": "FUTURE",
                    "label": f"Future: {future_start.strftime('%Y-%m-%d %H:%M')} → {timeline_end.strftime('%Y-%m-%d %H:%M')}",
                }
            )

    for incident in incidents:
        started_at = incident.started_at.replace(tzinfo=UTC).astimezone(timezone)
        raw_end = incident.ended_at or local_now_utc
        ended_at = raw_end.replace(tzinfo=UTC).astimezone(timezone)
        segment_start = max(started_at, timeline_start)
        segment_end = min(ended_at, timeline_end)
        if segment_end <= segment_start:
            continue
        left = ((segment_start - timeline_start).total_seconds() / total_seconds) * 100
        width = ((segment_end - segment_start).total_seconds() / total_seconds) * 100
        timelines[incident.store_id].append(
            {
                "left": round(left, 3),
                "width": round(width, 3),
                "status": incident.incident_type,
                "label": _timeline_label(segment_start, segment_end, incident.incident_type),
            }
        )
    return timelines


@router.get("/stores", response_class=HTMLResponse)
def stores(
    request: Request,
    q: str = "",
    status: str = "",
    db: Session = Depends(get_db),
    current_user: str = Depends(require_auth),
):
    rows = _store_rows(db, q, status)
    visible_stores = rows[:1000]
    filtered_count = len(rows)
    return templates.TemplateResponse(
        request,
        "stores.html",
        {
            "stores": visible_stores,
            "store_timelines": build_store_timelines(db, visible_stores),
            "timeline_range_label": "00:00 → 24:00",
            "timeline_ticks": ["00", "06", "12", "18", "24"],
            "filtered_count": filtered_count,
            "q": q,
            "status": status,
            "current_user": current_user,
            **monitor_context(db),
        },
    )


@router.get("/stores/export")
def stores_export(
    q: str = "", status: str = "", db: Session = Depends(get_db), _current_user: str = Depends(require_auth)
):
    content = build_store_report(_store_report_rows(_store_rows(db, q, status)))
    filename = f"store_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return Response(
        content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/stores/new", response_class=HTMLResponse)
def store_new(request: Request, current_user: str = Depends(require_auth)):
    data = _store_form_data()
    return templates.TemplateResponse(request, "store_form.html", _store_form_context(current_user, data, []))


@router.post("/stores")
def store_create(
    request: Request,
    store_code: str = Form(""),
    pc_name: str = Form(""),
    ip_local: str = Form(""),
    ip_tunnel: str = Form(""),
    wan_dns: str = Form(""),
    region: str = Form(""),
    area: str = Form(""),
    address: str = Form(""),
    enabled: str = Form("0"),
    db: Session = Depends(get_db),
    current_user: str = Depends(require_auth),
):
    data = _store_form_data(
        {
            "store_code": store_code,
            "pc_name": pc_name,
            "ip_local": ip_local,
            "ip_tunnel": ip_tunnel,
            "wan_dns": wan_dns,
            "region": region,
            "area": area,
            "address": address,
        },
        enabled == "1",
    )
    errors = _validate_store_form(db, data)
    if errors:
        return templates.TemplateResponse(
            request,
            "store_form.html",
            _store_form_context(current_user, data, errors),
            status_code=400,
        )

    store = Store(store_code=data["store_code"], enabled=data["enabled"])
    set_store_optional_fields(store, data)
    db.add(store)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        errors = ["Mã CH đã tồn tại."]
        return templates.TemplateResponse(
            request,
            "store_form.html",
            _store_form_context(current_user, data, errors),
            status_code=400,
        )
    ensure_store_status(db, store)
    db.commit()
    return RedirectResponse(url=f"/stores/{store.id}?created=1", status_code=303)


@router.get("/stores/{store_id}/edit", response_class=HTMLResponse)
def store_edit(
    request: Request, store_id: int, db: Session = Depends(get_db), current_user: str = Depends(require_auth)
):
    store = db.query(Store).filter(Store.id == store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")
    data = _store_form_data(store)
    return templates.TemplateResponse(request, "store_form.html", _store_form_context(current_user, data, [], store))


@router.post("/stores/{store_id}/edit")
def store_update(
    request: Request,
    store_id: int,
    pc_name: str = Form(""),
    ip_local: str = Form(""),
    ip_tunnel: str = Form(""),
    wan_dns: str = Form(""),
    region: str = Form(""),
    area: str = Form(""),
    address: str = Form(""),
    enabled: str = Form("0"),
    db: Session = Depends(get_db),
    current_user: str = Depends(require_auth),
):
    store = db.query(Store).filter(Store.id == store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")

    data = _store_form_data(
        {
            "store_code": store.store_code,
            "pc_name": pc_name,
            "ip_local": ip_local,
            "ip_tunnel": ip_tunnel,
            "wan_dns": wan_dns,
            "region": region,
            "area": area,
            "address": address,
        },
        enabled == "1",
    )
    errors = _validate_store_form(db, data, store_id=store.id)
    if errors:
        return templates.TemplateResponse(
            request,
            "store_form.html",
            _store_form_context(current_user, data, errors, store),
            status_code=400,
        )

    set_store_optional_fields(store, data)
    store.enabled = data["enabled"]
    db.commit()
    return RedirectResponse(url=f"/stores/{store.id}?updated=1", status_code=303)


@router.post("/stores/{store_id}/delete")
def store_delete(store_id: int, db: Session = Depends(get_db), _current_user: str = Depends(require_auth)):
    store = db.query(Store).filter(Store.id == store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")

    db.query(Incident).filter(Incident.store_id == store.id).delete(synchronize_session=False)
    db.query(StoreStatus).filter(StoreStatus.store_id == store.id).delete(synchronize_session=False)
    db.delete(store)
    db.commit()
    return RedirectResponse(url="/stores?deleted=1", status_code=303)


@router.get("/stores/{store_id}", response_class=HTMLResponse)
def store_detail(
    request: Request, store_id: int, db: Session = Depends(get_db), current_user: str = Depends(require_auth)
):
    store = db.query(Store).filter(Store.id == store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")
    incidents = (
        db.query(Incident).filter(Incident.store_id == store.id).order_by(Incident.started_at.desc()).limit(100).all()
    )
    return templates.TemplateResponse(
        request,
        "store_detail.html",
        {"store": store, "incidents": incidents, "current_user": current_user, **monitor_context(db)},
    )


@router.get("/api/stores")
def api_stores(_current_user: str = Depends(require_auth), db: Session = Depends(get_db)):
    return db.query(Store).outerjoin(StoreStatus).order_by(Store.store_code).limit(1000).all()
