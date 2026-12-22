from datetime import UTC, date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from app.auth import require_auth
from app.config import settings
from app.database import get_db
from app.models import Incident, Store
from app.reports import build_incident_report
from app.views import _timezone, templates

router = APIRouter()


def _boundary(day: str, offset: int = 0):
    try:
        local_day = date.fromisoformat(day) + timedelta(days=offset)
        midnight = datetime.combine(local_day, time.min, tzinfo=_timezone(settings.timezone))
        return midnight.astimezone(UTC).replace(tzinfo=None)
    except (ValueError, OverflowError):
        raise HTTPException(422, "Invalid incident date")


def _incident_query(db: Session, status: str = "", store_code: str = "", from_date: str = "", to_date: str = ""):
    query = db.query(Incident, Store).join(Store, Store.id == Incident.store_id)
    if status:
        query = query.filter(Incident.status == status)
    if store_code:
        query = query.filter(Store.store_code.ilike(f"%{store_code}%"))
    if from_date:
        query = query.filter(Incident.started_at >= _boundary(from_date))
    if to_date:
        query = query.filter(Incident.started_at < _boundary(to_date, 1))
    return query.order_by(Incident.started_at.desc())


@router.get("/incidents", response_class=HTMLResponse)
def incidents(
    request: Request,
    status: str = "",
    store_code: str = "",
    from_date: str = "",
    to_date: str = "",
    db: Session = Depends(get_db),
    current_user: str = Depends(require_auth),
):
    rows = _incident_query(db, status, store_code, from_date, to_date).limit(500).all()
    return templates.TemplateResponse(
        request,
        "incidents.html",
        {
            "rows": rows,
            "current_user": current_user,
            "status": status,
            "store_code": store_code,
            "from_date": from_date,
            "to_date": to_date,
        },
    )


@router.get("/incidents/export")
def incidents_export(
    status: str = "",
    store_code: str = "",
    from_date: str = "",
    to_date: str = "",
    db: Session = Depends(get_db),
    _current_user: str = Depends(require_auth),
):
    rows = _incident_query(db, status, store_code, from_date, to_date).limit(5000).all()
    content = build_incident_report(rows)
    filename = f"incident_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
