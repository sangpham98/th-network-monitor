from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import observability
from app.config import validate_runtime
from app.database import init_db
from app.logging_config import configure_logging
from app.routes import backups, dashboard, imports, incidents, operations, stores
from app.views import BASE_DIR


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_runtime()
    configure_logging()
    imports.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    imports.PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    init_db()
    yield


app = FastAPI(title="TH Network Monitor", lifespan=lifespan)
app.middleware("http")(observability.measure_requests)
app.mount("/static", StaticFiles(directory=BASE_DIR / "web" / "static"), name="static")

for module in (operations, dashboard, stores, imports, incidents, backups, observability):
    app.include_router(module.router)
