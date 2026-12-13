import pytest
from app.main import production_checks


def test_production_refuses_unsafe_settings(monkeypatch):
    for k in ("APP_SECRET", "ALLOW_DEV_HEADER", "PUBLIC_BASE_URL", "DATABASE_URL"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(RuntimeError) as e: production_checks()
    assert "APP_SECRET" in str(e.value) and "https" in str(e.value) and "PostgreSQL" in str(e.value)
    monkeypatch.setenv("APP_SECRET", "x" * 40); monkeypatch.setenv("PUBLIC_BASE_URL", "https://a.example"); monkeypatch.setenv("DATABASE_URL", "postgresql://gb_app@db/gb"); monkeypatch.setenv("ALLOW_DEV_HEADER", "1")
    with pytest.raises(RuntimeError, match="ALLOW_DEV_HEADER"): production_checks()
    monkeypatch.setenv("ALLOW_DEV_HEADER", "0"); production_checks()          # a safe configuration starts
