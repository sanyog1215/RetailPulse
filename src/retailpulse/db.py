"""PostgreSQL connectivity and environment inspection helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import psycopg
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL

from retailpulse.config import DatabaseConfig, load_database_config

REQUIRED_SCHEMAS = ("raw", "core", "analytics")


@dataclass(frozen=True)
class DatabaseHealth:
    """Observed PostgreSQL instance, role, and schema posture."""

    server_version: str
    server_version_num: int
    current_database: str
    current_user: str
    is_superuser: bool
    can_create_db: bool
    can_create_role: bool
    schemas: dict[str, dict[str, Any]]


def build_sqlalchemy_url(cfg: DatabaseConfig) -> URL:
    """Build a SQLAlchemy URL safely without exposing credentials in strings."""
    return URL.create(
        drivername="postgresql+psycopg",
        username=cfg.user,
        password=cfg.password,
        host=cfg.host,
        port=cfg.port,
        database=cfg.database,
    )


def get_engine(cfg: DatabaseConfig | None = None) -> Engine:
    """Create a SQLAlchemy Engine bound to the configured application user."""
    resolved = cfg or load_database_config()
    return create_engine(build_sqlalchemy_url(resolved), pool_pre_ping=True)


def get_connection(cfg: DatabaseConfig | None = None) -> psycopg.Connection[Any]:
    """Open a direct psycopg connection for the configured application user."""
    resolved = cfg or load_database_config()
    return psycopg.connect(
        host=resolved.host,
        port=resolved.port,
        dbname=resolved.database,
        user=resolved.user,
        password=resolved.password,
    )


def inspect_db_environment(cfg: DatabaseConfig | None = None) -> DatabaseHealth:
    """Query PostgreSQL metadata to verify database, role privileges, and schemas."""
    engine = get_engine(cfg)
    try:
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT
                        version() AS server_version,
                        current_setting('server_version_num')::int AS server_version_num,
                        current_database() AS current_database,
                        current_user AS current_user,
                        r.rolsuper AS is_superuser,
                        r.rolcreatedb AS can_create_db,
                        r.rolcreaterole AS can_create_role
                    FROM pg_roles r
                    WHERE r.rolname = current_user
                    """
                )
            ).mappings().one()

            schema_rows = conn.execute(
                text(
                    """
                    SELECT
                        n.nspname AS schema_name,
                        pg_get_userbyid(n.nspowner) AS owner_name,
                        has_schema_privilege(current_user, n.nspname, 'USAGE') AS has_usage,
                        has_schema_privilege(current_user, n.nspname, 'CREATE') AS has_create
                    FROM pg_namespace n
                    WHERE n.nspname = ANY(:schema_names)
                    ORDER BY n.nspname
                    """
                ),
                {"schema_names": list(REQUIRED_SCHEMAS)},
            ).mappings().all()

            schemas = {
                s["schema_name"]: {
                    "owner": s["owner_name"],
                    "has_usage": bool(s["has_usage"]),
                    "has_create": bool(s["has_create"]),
                }
                for s in schema_rows
            }

            return DatabaseHealth(
                server_version=str(row["server_version"]),
                server_version_num=int(row["server_version_num"]),
                current_database=str(row["current_database"]),
                current_user=str(row["current_user"]),
                is_superuser=bool(row["is_superuser"]),
                can_create_db=bool(row["can_create_db"]),
                can_create_role=bool(row["can_create_role"]),
                schemas=schemas,
            )
    finally:
        engine.dispose()
