"""Configuration and path management for RetailPulse."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_RAW_DIR = PROJECT_ROOT / "data" / "raw"
DATA_PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
SQL_DIR = PROJECT_ROOT / "sql"
NOTEBOOKS_DIR = PROJECT_ROOT / "notebooks"
BI_DIR = PROJECT_ROOT / "bi"
REPORTS_DIR = PROJECT_ROOT / "reports"
DOCS_DIR = PROJECT_ROOT / "docs"
TESTS_DIR = PROJECT_ROOT / "tests"


@dataclass(frozen=True)
class DatabaseConfig:
    """PostgreSQL connection settings for the dedicated application role."""

    host: str
    port: int
    database: str
    user: str
    password: str = ""

    def __repr__(self) -> str:
        return (
            f"DatabaseConfig(host={self.host!r}, port={self.port!r}, "
            f"database={self.database!r}, user={self.user!r}, password='***')"
        )


def load_database_config(env_path: Path | None = None) -> DatabaseConfig:
    """Load and validate PostgreSQL application credentials from .env."""
    target_env = env_path or (PROJECT_ROOT / ".env")
    if not target_env.exists():
        raise FileNotFoundError(
            f"Missing {target_env}. Run 'python scripts/provision_postgres.py' "
            "or copy .env.example to .env and configure retailpulse_user credentials."
        )

    load_dotenv(dotenv_path=target_env, override=True)

    host = os.getenv("PGHOST", "").strip()
    port_raw = os.getenv("PGPORT", "").strip()
    database = os.getenv("PGDATABASE", "").strip()
    user = os.getenv("PGUSER", "").strip()
    password = os.getenv("PGPASSWORD", "")

    missing = [
        name
        for name, val in [
            ("PGHOST", host),
            ("PGPORT", port_raw),
            ("PGDATABASE", database),
            ("PGUSER", user),
            ("PGPASSWORD", password),
        ]
        if not val
    ]
    if missing:
        raise ValueError(f"Missing required environment variables in {target_env}: {', '.join(missing)}")

    if password == "CHANGE_ME_LOCAL_ONLY":
        raise ValueError(
            f"PGPASSWORD in {target_env} is still set to the placeholder value. "
            "Provision retailpulse_user or update .env with a real local password."
        )

    if user == "postgres":
        raise ValueError(
            "PGUSER must not be set to the PostgreSQL superuser 'postgres'. "
            "Use the dedicated non-superuser role 'retailpulse_user'."
        )

    return DatabaseConfig(
        host=host,
        port=int(port_raw),
        database=database,
        user=user,
        password=password,
    )
