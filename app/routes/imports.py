import secrets
import shutil
from datetime import datetime
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.auth import require_auth
from app.config import settings
from app.database import get_db
from app.store_utils import (
    STORE_EXCEL_HEADERS,
)
from app.views import (
    templates,
)
from importers.excel_importer import import_excel, preview_excel

router = APIRouter()

UPLOAD_DIR = settings.data_dir / "uploads"
PREVIEW_DIR = settings.data_dir / "import_previews"


@router.get("/import", response_class=HTMLResponse)
def import_page(request: Request, current_user: str = Depends(require_auth)):
    return templates.TemplateResponse(
        request,
        "import.html",
        {"current_user": current_user, "store_excel_headers": STORE_EXCEL_HEADERS},
    )


def _safe_upload_name(filename: str | None) -> str:
    original = Path(filename or "import.xlsx").name
    safe = "".join(char if char.isalnum() or char in {".", "-", "_"} else "_" for char in original)
    if not safe or safe in {".", ".."}:
        safe = "import.xlsx"
    return f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{safe}"


def _pending_import_path(token: str) -> Path:
    if not token or not all(char.isalnum() or char in {"-", "_"} for char in token):
        raise HTTPException(status_code=404, detail="Pending import not found")
    path = PREVIEW_DIR / f"{token}.xlsx"
    if not path.exists() or path.parent != PREVIEW_DIR:
        raise HTTPException(status_code=404, detail="Pending import not found")
    return path


def _import_summary_params(result: dict) -> str:
    params = (
        f"created={result['created']}&updated={result['updated']}&errors={len(result['errors'])}"
        f"&valid_rows={result['valid_rows']}"
        f"&skipped_blank_fields={result['skipped_blank_fields']}"
        f"&skipped_missing_column_fields={result['skipped_missing_column_fields']}"
    )
    if result.get("backup_path"):
        params += "&backup=1"
    return params


def _render_import_preview(request: Request, file: UploadFile, db: Session, current_user: str):
    token = secrets.token_urlsafe(24)
    target = PREVIEW_DIR / f"{token}.xlsx"
    with target.open("wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    preview = preview_excel(db, target)
    return templates.TemplateResponse(
        request,
        "import_preview.html",
        {"token": token, "preview": preview, "current_user": current_user, "store_excel_headers": STORE_EXCEL_HEADERS},
    )


@router.post("/import/preview", response_class=HTMLResponse)
def import_preview(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: str = Depends(require_auth),
):
    return _render_import_preview(request, file, db, current_user)


@router.post("/import")
def import_upload(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: str = Depends(require_auth),
):
    return _render_import_preview(request, file, db, current_user)


@router.post("/import/confirm")
def import_confirm(token: str = Form(""), db: Session = Depends(get_db), _current_user: str = Depends(require_auth)):
    path = _pending_import_path(token)
    result = import_excel(db, path)
    path.unlink(missing_ok=True)
    return RedirectResponse(url=f"/import?{_import_summary_params(result)}", status_code=303)


@router.post("/import/cancel")
def import_cancel(token: str = Form(""), _current_user: str = Depends(require_auth)):
    path = _pending_import_path(token)
    path.unlink(missing_ok=True)
    return RedirectResponse(url="/import?cancelled=1", status_code=303)
