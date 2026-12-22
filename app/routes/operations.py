from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from alerts.telegram import send_telegram
from app.auth import auth_configured, clear_login_cookie, require_auth, set_login_cookie
from app.views import _safe_redirect_path, templates
from monitor.worker import run_once

router = APIRouter()


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(
        request,
        "login.html",
        {"error": "", "auth_configured": auth_configured()},
    )


@router.post("/login")
def login_submit(request: Request, username: str = Form(""), password: str = Form("")):
    from app.auth import credentials_valid

    if not credentials_valid(username, password):
        return templates.TemplateResponse(
            request,
            "login.html",
            {
                "error": "Sai thông tin đăng nhập hoặc auth chưa được cấu hình an toàn.",
                "auth_configured": auth_configured(),
            },
            status_code=401,
        )

    response = RedirectResponse(url="/", status_code=303)
    set_login_cookie(response, username)
    return response


@router.post("/logout")
def logout():
    response = RedirectResponse(url="/login", status_code=303)
    clear_login_cookie(response)
    return response


@router.post("/monitor/run-once")
async def monitor_run_once(return_to: str = Form(""), _current_user: str = Depends(require_auth)):
    result = await run_once()
    if return_to:
        return RedirectResponse(url=_safe_redirect_path(return_to), status_code=303)
    return result


@router.post("/telegram/test")
async def telegram_test(_current_user: str = Depends(require_auth)):
    ok = await send_telegram("✅ TH Network Monitor test alert")
    return {"sent": ok}
