import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_TIMEZONE = "Asia/Ho_Chi_Minh"
ENV_FILE = Path(os.environ.get("THNM_ENV_FILE", BASE_DIR / ".env"))


class Settings(BaseSettings):
    production: bool = False
    metrics_token: str = ""
    probe_sentinel: str = ""
    app_host: str = "0.0.0.0"
    app_port: int = 8080
    database_url: str = "sqlite:///./data/network_monitor.db"
    monitor_interval_seconds: int = 30
    ping_timeout_seconds: int = 2
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    telegram_reminder_interval_seconds: int = 21600
    timezone: str = DEFAULT_TIMEZONE
    log_level: str = "INFO"
    data_dir: Path = BASE_DIR / "data"
    log_dir: Path = BASE_DIR / "logs"
    auth_enabled: bool = True
    admin_username: str = "admin"
    admin_password: str = ""
    session_secret: str = "change-me"
    session_cookie_name: str = "thnm_session"
    session_max_age_seconds: int = 28800
    geocoding_enabled: bool = True
    geocoding_user_agent: str = "THNetworkMonitor/1.0"
    geocoding_timeout_seconds: int = 10
    geocoding_min_interval_seconds: float = 1.1
    geocoding_countrycodes: str = "vn"

    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")


settings = Settings()


def validate_runtime():
    if settings.production:
        if not settings.database_url.startswith("postgresql+psycopg://"):
            raise RuntimeError("Production requires PostgreSQL with psycopg")
        if not settings.auth_enabled or len(settings.admin_password) < 12 or len(settings.session_secret) < 32:
            raise RuntimeError("Production requires authentication and strong credentials")
        if len(settings.metrics_token) < 32:
            raise RuntimeError("Configure a metrics token of at least 32 characters")
        if not settings.probe_sentinel:
            raise RuntimeError("Configure a reliable ICMP sentinel on the monitored network")
