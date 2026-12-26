"""Shared pytest fixtures for unit tests."""

import os
from collections.abc import Generator
from pathlib import Path

import pytest

# Ensure required settings are present for unit tests before importing app
os.environ.setdefault("PII_HASH_SECRET", "test-pii-hash-secret")
os.environ.setdefault("DATA_ENCRYPTION_KEY", "test-data-encryption-key")
os.environ.setdefault("CONSOLE_USER", "test-admin")
os.environ.setdefault("CONSOLE_PASSWORD", "test-password")

from app.core.config import get_settings  # noqa: E402
from app.models import Base  # noqa: E402
from app.models.base import get_engine  # noqa: E402


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[str, None, None]:
    """Configure a fresh temporary SQLite database for a test."""
    db_path = tmp_path / "test.db"
    db_url = f"sqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    engine = get_engine(db_url)
    Base.metadata.create_all(bind=engine)
    yield db_url
    engine.dispose()
    get_settings.cache_clear()
