from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from app.auth import require_auth
from app.backups import (
    create_backup,
    list_backups,
    resolve_backup,
    restore_backup,
    sqlite_db_path,
)
from app.config import settings
from app.views import templates

router = APIRouter()


@router.get("/backups", response_class=HTMLResponse)
def backups_page(request: Request, current_user: str = Depends(require_auth)):
    db_path = "PostgreSQL" if settings.database_url.startswith("postgresql") else sqlite_db_path()
    backups = list_backups() if db_path else []
    return templates.TemplateResponse(
        request,
        "backups.html",
        {
            "current_user": current_user,
            "backend": "SQLite" if sqlite_db_path() else "PostgreSQL",
            "db_path": db_path,
            "backups": backups,
        },
    )


@router.post("/backups/create")
def backups_create(_current_user: str = Depends(require_auth)):
    backup_path = create_backup("manual")
    if backup_path is None:
        return RedirectResponse(url="/backups?unsupported=1", status_code=303)
    return RedirectResponse(url="/backups?created=1", status_code=303)


@router.get("/backups/download/{name}")
def backups_download(name: str, _current_user: str = Depends(require_auth)):
    try:
        path = resolve_backup(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Backup not found")
    return FileResponse(path, media_type="application/octet-stream", filename=path.name)


@router.post("/backups/delete")
def backups_delete(name: str = Form(""), _current_user: str = Depends(require_auth)):
    try:
        path = resolve_backup(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Backup not found")
    path.unlink()
    return RedirectResponse(url="/backups?deleted=1", status_code=303)


@router.post("/backups/restore")
def backups_restore(name: str = Form(""), _current_user: str = Depends(require_auth)):
    try:
        path = resolve_backup(name)
        pre_restore = restore_backup(path)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Backup not found")
    except RuntimeError:
        return RedirectResponse(url="/backups?unsupported=1", status_code=303)
    return RedirectResponse(url=f"/backups?restored=1&pre_restore={pre_restore.name}", status_code=303)
