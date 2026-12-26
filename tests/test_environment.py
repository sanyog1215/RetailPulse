"""Phase 0 environment and PostgreSQL privilege boundary validation tests."""

from __future__ import annotations

import importlib
import subprocess
import sys

from retailpulse.config import (
    BI_DIR,
    DATA_PROCESSED_DIR,
    DATA_RAW_DIR,
    NOTEBOOKS_DIR,
    PROJECT_ROOT,
    SQL_DIR,
    TESTS_DIR,
)
from retailpulse.db import REQUIRED_SCHEMAS, DatabaseHealth


def test_python_version_is_3_12() -> None:
    """Validate Python 3.12.x compatibility (developed on 3.12.10)."""
    assert sys.version_info[:2] == (3, 12), (
        f"Expected Python 3.12.x, got {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    )


def test_core_packages_importable() -> None:
    """Ensure core data engineering and testing dependencies are installed."""
    for module_name in ("pandas", "numpy", "psycopg", "sqlalchemy", "dotenv", "jupyter", "pytest", "retailpulse"):
        mod = importlib.import_module(module_name)
        assert mod is not None


def test_project_directory_structure_exists() -> None:
    """Verify required Phase 0 repository folders and scaffolding exist."""
    for directory in (
        DATA_RAW_DIR,
        DATA_PROCESSED_DIR,
        SQL_DIR,
        NOTEBOOKS_DIR,
        BI_DIR,
        TESTS_DIR,
    ):
        assert directory.is_dir(), f"Missing required directory: {directory}"

    assert (PROJECT_ROOT / ".gitignore").is_file()
    assert (PROJECT_ROOT / ".env.example").is_file()
    assert (SQL_DIR / "00_init_db_and_role.sql").is_file()


def test_env_file_is_gitignored() -> None:
    """Ensure .env is ignored by Git so local credentials cannot be committed."""
    result = subprocess.run(
        ["git", "check-ignore", "-q", ".env"],
        cwd=PROJECT_ROOT,
        check=False,
    )
    assert result.returncode == 0, ".env must be ignored by Git via .gitignore"


def test_postgresql_version_and_database(db_health: DatabaseHealth) -> None:
    """Verify connection targets PostgreSQL 17.x and the dedicated retailpulse database."""
    assert 170000 <= db_health.server_version_num < 180000, (
        f"Expected PostgreSQL 17.x, got {db_health.server_version}"
    )
    assert db_health.current_database == "retailpulse"


def test_dedicated_non_superuser_role(db_health: DatabaseHealth) -> None:
    """Verify the application connects as retailpulse_user without superuser privileges."""
    assert db_health.current_user == "retailpulse_user"
    assert db_health.is_superuser is False
    assert db_health.can_create_db is False
    assert db_health.can_create_role is False


def test_required_schemas_and_ownership(db_health: DatabaseHealth) -> None:
    """Verify raw, core, and analytics schemas exist and are owned by retailpulse_user."""
    for schema_name in REQUIRED_SCHEMAS:
        assert schema_name in db_health.schemas, f"Missing schema '{schema_name}'"
        info = db_health.schemas[schema_name]
        assert info["owner"] == "retailpulse_user", (
            f"Schema '{schema_name}' should be owned by 'retailpulse_user', got {info['owner']!r}"
        )
        assert info["has_usage"] is True
        assert info["has_create"] is True
