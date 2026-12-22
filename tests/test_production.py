import pytest

from app.config import settings, validate_runtime


@pytest.mark.parametrize("name,value", [
    ("database_url", "sqlite:///local.db"),
    ("auth_enabled", False),
    ("admin_password", ""),
    ("metrics_token", ""),
    ("session_secret", "change-me"),
    ("probe_sentinel", ""),
])
def test_production_rejects_unsafe_config(monkeypatch, name, value):
    for key, valid in dict(
        production=True, database_url="postgresql+psycopg:///test",
        auth_enabled=True, admin_password="a" * 24, metrics_token="b" * 32,
        session_secret="c" * 32, probe_sentinel="gateway",
    ).items():
        monkeypatch.setattr(settings, key, valid)
    validate_runtime()
    monkeypatch.setattr(settings, name, value)
    with pytest.raises(RuntimeError):
        validate_runtime()
