"""Shared pytest fixtures for RetailPulse validation gates."""

from __future__ import annotations

import pytest

from retailpulse.config import DatabaseConfig, load_database_config
from retailpulse.db import DatabaseHealth, inspect_db_environment


@pytest.fixture(scope="session")
def db_config() -> DatabaseConfig:
    """Load local retailpulse_user configuration from .env."""
    try:
        return load_database_config()
    except (FileNotFoundError, ValueError) as exc:
        pytest.fail(f"Database configuration error: {exc}")


@pytest.fixture(scope="session")
def db_health(db_config: DatabaseConfig) -> DatabaseHealth:
    """Inspect live PostgreSQL 17 database, role privileges, and schemas."""
    try:
        return inspect_db_environment(db_config)
    except Exception as exc:
        pytest.fail(f"Could not connect to PostgreSQL as '{db_config.user}': {exc}")
