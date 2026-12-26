"""Unit tests for configuration loading and health endpoints."""

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app


def test_settings_defaults() -> None:
    """Verify §5 defaults are loaded properly."""
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.TMS_BASE_URL == "https://d2fx6o52qv8n2b.cloudfront.net"
    assert settings.ENABLE_EVAL_HOOKS is False
    assert settings.REMINDER_AFTER_MIN == 30
    assert settings.HANDOFF_AFTER_MIN == 60
    assert settings.POLL_INTERVAL_SEC == 300
    assert settings.OUTBOUND_ENABLED is False


def test_healthz() -> None:
    """GET /healthz returns 200 ok."""
    client = TestClient(app)
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_readyz_ok(temp_db: str) -> None:
    """GET /readyz returns 200 ready when DB is reachable."""
    client = TestClient(app)
    resp = client.get("/readyz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ready"}
