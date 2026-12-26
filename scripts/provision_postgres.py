"""Interactive local PostgreSQL provisioning for RetailPulse.

This script safely provisions:
1. Dedicated non-superuser role `retailpulse_user`
2. Dedicated database `retailpulse` (executed OUTSIDE a transaction block via autocommit)
3. Schemas `raw`, `core`, and `analytics` owned by `retailpulse_user`
4. Local `.env` containing ONLY `retailpulse_user` credentials (never admin credentials)

Security & Operational Controls:
- Administrator credentials are collected via `getpass.getpass()` in memory only
  and are never written to disk, logged, or passed as CLI arguments.
- Preflight inspects role, database, log_statement, log_min_error_statement,
  schema ownership, and existing schema object ownership BEFORE gathering
  confirmations and BEFORE executing any mutating SQL.
- If `log_statement` is `'ddl'`, `'mod'`, or `'all'`, provisioning aborts before
  executing `CREATE/ALTER ROLE` DDL and never alters global server logging
  configuration.
- The application role password is encrypted client-side via libpq's
  `conn.pgconn.encrypt_password(..., b"scram-sha-256")` (verified with
  `psycopg.capabilities.has_encrypt_password()`) before role DDL is sent, failing
  closed if unsupported. No plaintext application password ever appears in SQL sent
  to PostgreSQL (protecting credentials even when `log_min_error_statement` logs
  failed statements).
- Restrictive `PUBLIC` permission revocations are applied automatically only to
  a newly created dedicated database; existing databases require explicit user
  approval.
- Changing schema ownership does NOT transfer ownership of existing objects
  contained in that schema; existing objects are inspected and preserved as-is.
"""

from __future__ import annotations

import getpass
import io
import os
import re
import secrets
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import psycopg
from dotenv import dotenv_values
from psycopg import sql

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = PROJECT_ROOT / ".env"

APP_ROLE = "retailpulse_user"
APP_DATABASE = "retailpulse"
APP_SCHEMAS = ("raw", "core", "analytics")

_SAFE_UNQUOTED_DOTENV_RE = re.compile(r"^[A-Za-z0-9_.\-/:@]+$")
_DOTENV_INTERPOLATION_RE = re.compile(r"\$\{[^}]*\}")
_DDL_LOGGING_MODES = frozenset({"ddl", "mod", "all"})
_SAFE_ERROR_STATEMENT_MODES = frozenset({"log", "fatal", "panic"})
_MIN_SCRAM_ITERATIONS = 4096
_SCRAM_VERIFIER_RE = re.compile(
    r"^SCRAM-SHA-256\$(\d+):[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+$"
)

_RELKIND_LABELS = {
    "r": "table",
    "p": "partitioned table",
    "v": "view",
    "m": "materialized view",
    "S": "sequence",
    "f": "foreign table",
}


class ProvisioningAbortedError(RuntimeError):
    """Raised when provisioning is aborted safely prior to or without mutation."""


@dataclass(frozen=True)
class SchemaObject:
    """Metadata for an existing object inside a target schema."""

    schema_name: str
    object_name: str
    object_kind: str
    owner_name: str


@dataclass(frozen=True)
class ClusterState:
    """Observed PostgreSQL cluster state prior to any mutation."""

    role_exists: bool
    role_is_privileged: bool
    db_exists: bool
    db_owner: str | None
    log_statement: str
    log_min_error_statement: str


@dataclass(frozen=True)
class DatabaseObjectState:
    """Observed schema and object ownership inside an existing target database."""

    existing_schemas: dict[str, str]
    foreign_objects: tuple[SchemaObject, ...]


def verify_env_gitignored(project_root: Path, env_path: Path) -> None:
    """Verify `.env` is ignored by Git before any credentials are written."""
    try:
        rel_target = str(env_path.relative_to(project_root))
    except ValueError:
        rel_target = str(env_path)

    try:
        git_check = subprocess.run(
            ["git", "check-ignore", "-q", rel_target],
            cwd=project_root,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise ProvisioningAbortedError(
            f"Unable to run 'git check-ignore' to verify .env protection: {exc}"
        ) from exc

    if git_check.returncode != 0:
        raise ProvisioningAbortedError(
            "Safety abort: .env is NOT confirmed as Git-ignored. "
            "Add '.env' to .gitignore inside a valid Git repository before provisioning."
        )


def validate_dotenv_value(key: str, value: str) -> str:
    """Validate and safely format a `.env` value so python-dotenv preserves it verbatim."""
    if any(ch in value for ch in ("\r", "\n", "\x00")):
        raise ValueError(f"{key} contains unsupported control/newline characters.")
    if _DOTENV_INTERPOLATION_RE.search(value):
        raise ValueError(
            f"{key} contains '${{...}}' variable-expansion syntax, which python-dotenv "
            "interpolates during load_dotenv()."
        )

    if value and _SAFE_UNQUOTED_DOTENV_RE.match(value):
        return value

    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped}'"


def build_env_content(host: str, port: int, app_password: str) -> str:
    """Build `.env` text and verify round-trip parsing via python-dotenv."""
    pairs = {
        "PGHOST": host,
        "PGPORT": str(port),
        "PGDATABASE": APP_DATABASE,
        "PGUSER": APP_ROLE,
        "PGPASSWORD": app_password,
    }
    lines = ["# Local RetailPulse application credentials (gitignored)"]
    for key, val in pairs.items():
        formatted = validate_dotenv_value(key, val)
        lines.append(f"{key}={formatted}")
    content = "\n".join(lines) + "\n"

    parsed = dotenv_values(stream=io.StringIO(content), interpolate=True)
    for key, expected in pairs.items():
        if parsed.get(key) != expected:
            raise ValueError(
                f"Generated .env failed round-trip validation for '{key}'."
            )
    return content


def write_local_env(
    host: str,
    port: int,
    app_password: str,
    *,
    project_root: Path = PROJECT_ROOT,
    env_path: Path = ENV_PATH,
    allow_overwrite: bool = False,
) -> None:
    """Safely write application-only credentials to `.env` after git-ignore check."""
    verify_env_gitignored(project_root, env_path)

    if env_path.exists() and not allow_overwrite:
        raise ProvisioningAbortedError(
            f"Existing {env_path} detected and overwrite was not confirmed; aborted."
        )

    content = build_env_content(host=host, port=port, app_password=app_password)
    env_path.write_text(content, encoding="utf-8", newline="\n")
    if os.name != "nt":
        os.chmod(env_path, 0o600)


def _prompt_non_empty(
    prompt_text: str,
    default: str | None = None,
    *,
    input_fn: Callable[[str], str] = input,
) -> str:
    suffix = f" [{default}]" if default else ""
    value = input_fn(f"{prompt_text}{suffix}: ").strip()
    if not value and default is not None:
        return default
    if not value:
        raise ValueError(f"Input required for: {prompt_text}")
    return value


def _confirm_action(
    prompt_text: str,
    *,
    input_fn: Callable[[str], str] = input,
) -> bool:
    """Require explicit 'y'/'yes' confirmation (defaults to False)."""
    answer = input_fn(f"{prompt_text} [y/N]: ").strip().lower()
    return answer in ("y", "yes")


def inspect_cluster_state(cur: Any, role_name: str, db_name: str) -> ClusterState:
    """Read-only inspection of existing role, database, and DDL logging configuration."""
    cur.execute(
        "SELECT rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname = %s",
        (role_name,),
    )
    role_row = cur.fetchone()
    role_exists = role_row is not None
    role_is_privileged = bool(role_row and any(role_row))

    cur.execute(
        "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = %s",
        (db_name,),
    )
    db_row = cur.fetchone()
    db_exists = db_row is not None
    db_owner = str(db_row[0]) if db_row is not None else None

    cur.execute("SHOW log_statement")
    log_row = cur.fetchone()
    log_statement = str(log_row[0]).lower() if log_row is not None else "unknown"

    cur.execute("SHOW log_min_error_statement")
    err_log_row = cur.fetchone()
    log_min_error_statement = (
        str(err_log_row[0]).lower() if err_log_row is not None else "unknown"
    )

    return ClusterState(
        role_exists=role_exists,
        role_is_privileged=role_is_privileged,
        db_exists=db_exists,
        db_owner=db_owner,
        log_statement=log_statement,
        log_min_error_statement=log_min_error_statement,
    )


def _validate_scram_verifier(verifier: str, plaintext_password: str) -> None:
    """Validate SCRAM-SHA-256 verifier format without reimplementing cryptography."""
    match = _SCRAM_VERIFIER_RE.fullmatch(verifier)
    if not match or int(match.group(1)) < _MIN_SCRAM_ITERATIONS:
        raise ValueError("Encrypted password is not a valid SCRAM-SHA-256 verifier.")
    if plaintext_password in verifier:
        raise ValueError("Encrypted verifier must not contain plaintext password.")


def _require_encrypt_password_capability() -> None:
    """Fail closed if installed libpq does not support PGconn.encrypt_password()."""
    if not psycopg.capabilities.has_encrypt_password():
        raise ProvisioningAbortedError(
            "Safety abort: installed libpq does not support client-side password "
            "encryption (PGconn.encrypt_password()). Upgrade libpq (>= 10) before provisioning."
        )


def encrypt_role_password(conn: Any, role_name: str, password: str) -> str:
    """Encrypt a role password client-side exclusively via libpq's encrypt_password().

    Requires ``psycopg.capabilities.has_encrypt_password()`` and a connection
    exposing ``conn.pgconn.encrypt_password`` and ``conn.info.encoding``. Fails
    closed on missing capability/API or invalid output without chaining credentials.
    """
    _require_encrypt_password_capability()

    pgconn = getattr(conn, "pgconn", None)
    encrypt_fn = getattr(pgconn, "encrypt_password", None)
    encoding = getattr(getattr(conn, "info", None), "encoding", None)
    if pgconn is None or not callable(encrypt_fn) or not isinstance(encoding, str) or not encoding:
        raise ProvisioningAbortedError(
            "Safety abort: database connection does not expose libpq "
            "pgconn.encrypt_password() and conn.info.encoding."
        )

    encrypt_failed = False
    verifier: str | None = None
    try:
        raw = encrypt_fn(
            password.encode(encoding),
            role_name.encode(encoding),
            b"scram-sha-256",
        )
        if not isinstance(raw, (bytes, bytearray)):
            encrypt_failed = True
        else:
            verifier = bytes(raw).decode(encoding)
    except Exception:
        encrypt_failed = True

    if encrypt_failed or verifier is None:
        raise RuntimeError(
            f"Failed to encrypt password for role '{role_name}' client-side "
            "(details redacted to protect credentials)."
        ) from None

    validation_failed = False
    try:
        _validate_scram_verifier(verifier, password)
    except Exception:
        validation_failed = True

    if validation_failed:
        raise RuntimeError(
            f"Client-side password encryption for role '{role_name}' produced an invalid "
            "verifier (details redacted to protect credentials)."
        ) from None

    return verifier


def inspect_database_state(
    cur: Any,
    schema_names: tuple[str, ...],
    app_role: str,
) -> DatabaseObjectState:
    """Read-only inspection of target schemas and contained objects in an existing database."""
    cur.execute(
        "SELECT nspname, pg_get_userbyid(nspowner) "
        "FROM pg_namespace WHERE nspname = ANY(%s) ORDER BY nspname",
        (list(schema_names),),
    )
    existing_schemas = {str(name): str(owner) for name, owner in cur.fetchall()}

    foreign_objects: list[SchemaObject] = []
    if existing_schemas:
        cur.execute(
            """
            SELECT
                n.nspname AS schema_name,
                c.relname AS object_name,
                c.relkind::text AS object_kind,
                pg_get_userbyid(c.relowner) AS owner_name
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = ANY(%s)
              AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
            UNION ALL
            SELECT
                n.nspname AS schema_name,
                p.proname AS object_name,
                'function' AS object_kind,
                pg_get_userbyid(p.proowner) AS owner_name
            FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname = ANY(%s)
            ORDER BY 1, 2
            """,
            (list(existing_schemas.keys()), list(existing_schemas.keys())),
        )
        for schema_name, obj_name, obj_kind, owner_name in cur.fetchall():
            if str(owner_name) != app_role:
                foreign_objects.append(
                    SchemaObject(
                        schema_name=str(schema_name),
                        object_name=str(obj_name),
                        object_kind=_RELKIND_LABELS.get(str(obj_kind), str(obj_kind)),
                        owner_name=str(owner_name),
                    )
                )

    return DatabaseObjectState(
        existing_schemas=existing_schemas,
        foreign_objects=tuple(foreign_objects),
    )


def provision_postgres(
    *,
    project_root: Path = PROJECT_ROOT,
    env_path: Path = ENV_PATH,
    input_fn: Callable[[str], str] = input,
    getpass_fn: Callable[[str], str] = getpass.getpass,
    connect_fn: Callable[..., Any] = psycopg.connect,
) -> None:
    """Run safe, non-destructive interactive PostgreSQL provisioning."""
    print("=== RetailPulse Phase 0: Interactive PostgreSQL Provisioning ===")
    print("Admin credentials are used in memory only and will NEVER be saved or logged.\n")

    # 1. Fail closed before any prompt or DB call if .env is not protected by .gitignore
    #    or if libpq lacks client-side password encryption support.
    verify_env_gitignored(project_root, env_path)
    _require_encrypt_password_capability()

    # 2. Never silently overwrite an existing .env.
    overwrite_env = False
    if env_path.exists():
        overwrite_env = _confirm_action(
            f"Existing '{env_path.name}' detected. Overwrite it after provisioning?",
            input_fn=input_fn,
        )
        if not overwrite_env:
            raise ProvisioningAbortedError(
                "Existing .env overwrite declined; aborted with no changes made."
            )

    host = _prompt_non_empty("PostgreSQL host", "localhost", input_fn=input_fn)
    port_raw = _prompt_non_empty("PostgreSQL port", "5432", input_fn=input_fn)
    port = int(port_raw)
    if not (1 <= port <= 65535):
        raise ValueError(f"PostgreSQL port must be between 1 and 65535, got {port}.")

    admin_user = _prompt_non_empty("PostgreSQL admin user", "postgres", input_fn=input_fn)
    admin_password = getpass_fn(f"Password for admin user '{admin_user}': ")
    if not admin_password:
        raise ValueError("Administrator password must not be empty.")

    print(f"\nConfigure password for dedicated non-superuser role '{APP_ROLE}':")
    choice = input_fn("Generate a strong random password automatically? [Y/n]: ").strip().lower()
    if choice in ("", "y", "yes"):
        app_password = secrets.token_urlsafe(24)
        print(f"Generated strong local password for '{APP_ROLE}' (stored only in .env).")
    elif choice in ("n", "no"):
        app_password = getpass_fn(f"Enter password for '{APP_ROLE}': ")
        confirm = getpass_fn(f"Confirm password for '{APP_ROLE}': ")
        if app_password != confirm or not app_password:
            raise ValueError("Application passwords did not match or were empty.")
    else:
        raise ValueError("Invalid choice; enter 'Y' or 'n'.")

    # Validate dotenv compatibility early before any PostgreSQL interaction.
    build_env_content(host=host, port=port, app_password=app_password)

    # 3. PREFLIGHT (READ-ONLY): Inspect cluster state, DDL logging, and existing DB objects
    #    BEFORE collecting confirmations or executing ANY mutation.
    with connect_fn(
        host=host,
        port=port,
        dbname="postgres",
        user=admin_user,
        password=admin_password,
        autocommit=True,
    ) as inspect_conn:
        with inspect_conn.cursor() as cur:
            state = inspect_cluster_state(cur, APP_ROLE, APP_DATABASE)

    # Abort before role DDL if PostgreSQL statement logging would record DDL statements.
    if state.log_statement in _DDL_LOGGING_MODES:
        raise ProvisioningAbortedError(
            f"Safety abort: PostgreSQL log_statement='{state.log_statement}' would record "
            "CREATE/ALTER ROLE DDL in server logs. Temporarily adjust server logging outside "
            "this script or provision manually."
        )

    if state.log_min_error_statement not in _SAFE_ERROR_STATEMENT_MODES:
        print(
            f"[INFO] PostgreSQL log_min_error_statement='{state.log_min_error_statement}' "
            "logs failed SQL statements; encrypting role password client-side (SCRAM-SHA-256) "
            "so no plaintext password is sent in SQL."
        )

    db_state = DatabaseObjectState(existing_schemas={}, foreign_objects=())
    if state.db_exists:
        with connect_fn(
            host=host,
            port=port,
            dbname=APP_DATABASE,
            user=admin_user,
            password=admin_password,
            autocommit=False,
        ) as inspect_db_conn:
            try:
                with inspect_db_conn.cursor() as cur:
                    db_state = inspect_database_state(cur, APP_SCHEMAS, APP_ROLE)
            finally:
                inspect_db_conn.rollback()

    # 4. GATHER ALL REQUIRED CONFIRMATIONS BEFORE ANY MUTATION.
    if state.role_exists:
        priv_note = (
            " (currently has elevated attributes)"
            if state.role_is_privileged
            else ""
        )
        if not _confirm_action(
            f"Role '{APP_ROLE}' already exists{priv_note}. "
            "Update its password and enforce NOSUPERUSER/NOCREATEDB/NOCREATEROLE?",
            input_fn=input_fn,
        ):
            raise ProvisioningAbortedError(
                f"Declined modification of existing role '{APP_ROLE}'; no changes made."
            )

    alter_db_owner = False
    apply_db_permissions = not state.db_exists
    if state.db_exists:
        if state.db_owner != APP_ROLE:
            alter_db_owner = _confirm_action(
                f"Database '{APP_DATABASE}' already exists (owner: '{state.db_owner}'). "
                f"Change ownership to '{APP_ROLE}' (existing data will be preserved)?",
                input_fn=input_fn,
            )
            if not alter_db_owner:
                raise ProvisioningAbortedError(
                    f"Declined ownership change for existing database '{APP_DATABASE}'; no changes made."
                )

        apply_db_permissions = _confirm_action(
            f"Database '{APP_DATABASE}' already exists. Apply restrictive PUBLIC permission "
            f"changes (REVOKE ALL ON DATABASE {APP_DATABASE} FROM PUBLIC; "
            "REVOKE CREATE ON SCHEMA public FROM PUBLIC)?",
            input_fn=input_fn,
        )
        if not apply_db_permissions:
            raise ProvisioningAbortedError(
                f"Declined permission changes on existing database '{APP_DATABASE}'; no changes made."
            )

    schemas_needing_owner_change = [
        s
        for s in APP_SCHEMAS
        if s in db_state.existing_schemas and db_state.existing_schemas[s] != APP_ROLE
    ]
    if schemas_needing_owner_change:
        if not _confirm_action(
            f"Existing schema(s) {schemas_needing_owner_change} have a different owner. "
            f"Transfer schema ownership to '{APP_ROLE}' (note: changing schema ownership "
            "does NOT transfer ownership of existing objects inside the schema)?",
            input_fn=input_fn,
        ):
            raise ProvisioningAbortedError(
                "Declined schema ownership change; no changes made."
            )

    if db_state.foreign_objects:
        preview = ", ".join(
            f"{obj.schema_name}.{obj.object_name} ({obj.object_kind}, owner={obj.owner_name})"
            for obj in db_state.foreign_objects[:5]
        )
        extra = (
            f" (+{len(db_state.foreign_objects) - 5} more)"
            if len(db_state.foreign_objects) > 5
            else ""
        )
        print(
            f"[WARN] Existing schema(s) contain {len(db_state.foreign_objects)} object(s) "
            f"owned by other role(s): {preview}{extra}. "
            "Changing schema ownership does NOT transfer ownership of contained objects."
        )
        if not _confirm_action(
            f"Proceed while preserving those existing objects under their current owner(s) "
            f"(no objects will be dropped or reassigned to '{APP_ROLE}')?",
            input_fn=input_fn,
        ):
            raise ProvisioningAbortedError(
                "Declined proceeding with foreign-owned objects in target schema(s); no changes made."
            )

    # 5. CLUSTER-LEVEL MUTATIONS IN AUTOCOMMIT MODE.
    # PostgreSQL forbids CREATE DATABASE inside a transaction block.
    with connect_fn(
        host=host,
        port=port,
        dbname="postgres",
        user=admin_user,
        password=admin_password,
        autocommit=True,
    ) as admin_conn:
        encrypted_app_password = encrypt_role_password(admin_conn, APP_ROLE, app_password)
        role_ddl = sql.SQL(
            "{stmt} {role} WITH LOGIN NOSUPERUSER NOCREATEDB "
            "NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD {pwd}"
        ).format(
            stmt=sql.SQL("ALTER ROLE" if state.role_exists else "CREATE ROLE"),
            role=sql.Identifier(APP_ROLE),
            pwd=sql.Literal(encrypted_app_password),
        )

        with admin_conn.cursor() as cur:
            role_ddl_failed = False
            try:
                cur.execute(role_ddl)
            except Exception:
                role_ddl_failed = True

            if role_ddl_failed:
                raise RuntimeError(
                    f"Failed to configure role '{APP_ROLE}' (details redacted to protect credentials)."
                ) from None

            if state.role_exists:
                print(f"[OK] Updated existing role '{APP_ROLE}' with least-privilege attributes.")
            else:
                print(f"[OK] Created non-superuser role '{APP_ROLE}'.")

            if not state.db_exists:
                cur.execute(
                    sql.SQL(
                        "CREATE DATABASE {db} WITH OWNER = {role} "
                        "ENCODING = 'UTF8' TEMPLATE = template0"
                    ).format(
                        db=sql.Identifier(APP_DATABASE),
                        role=sql.Identifier(APP_ROLE),
                    )
                )
                print(f"[OK] Created database '{APP_DATABASE}' outside transaction block.")
            elif alter_db_owner:
                cur.execute(
                    sql.SQL("ALTER DATABASE {db} OWNER TO {role}").format(
                        db=sql.Identifier(APP_DATABASE),
                        role=sql.Identifier(APP_ROLE),
                    )
                )
                print(f"[OK] Updated owner of existing database '{APP_DATABASE}' to '{APP_ROLE}'.")
            else:
                print(f"[OK] Database '{APP_DATABASE}' already exists and is owned by '{APP_ROLE}'.")

    # 6. DATABASE-LEVEL MUTATIONS IN AN EXPLICIT TRANSACTION.
    with connect_fn(
        host=host,
        port=port,
        dbname=APP_DATABASE,
        user=admin_user,
        password=admin_password,
        autocommit=False,
    ) as db_conn:
        try:
            with db_conn.cursor() as cur:
                if apply_db_permissions:
                    cur.execute(
                        sql.SQL("REVOKE ALL ON DATABASE {db} FROM PUBLIC").format(
                            db=sql.Identifier(APP_DATABASE)
                        )
                    )
                    cur.execute(
                        sql.SQL("GRANT CONNECT, TEMP ON DATABASE {db} TO {role}").format(
                            db=sql.Identifier(APP_DATABASE),
                            role=sql.Identifier(APP_ROLE),
                        )
                    )
                    cur.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
                else:
                    cur.execute(
                        sql.SQL("GRANT CONNECT, TEMP ON DATABASE {db} TO {role}").format(
                            db=sql.Identifier(APP_DATABASE),
                            role=sql.Identifier(APP_ROLE),
                        )
                    )

                for schema_name in APP_SCHEMAS:
                    if schema_name not in db_state.existing_schemas:
                        cur.execute(
                            sql.SQL("CREATE SCHEMA IF NOT EXISTS {schema} AUTHORIZATION {role}").format(
                                schema=sql.Identifier(schema_name),
                                role=sql.Identifier(APP_ROLE),
                            )
                        )
                    elif schema_name in schemas_needing_owner_change:
                        cur.execute(
                            sql.SQL("ALTER SCHEMA {schema} OWNER TO {role}").format(
                                schema=sql.Identifier(schema_name),
                                role=sql.Identifier(APP_ROLE),
                            )
                        )

                cur.execute(
                    sql.SQL(
                        "ALTER ROLE {role} IN DATABASE {db} "
                        "SET search_path TO analytics, core, raw, public"
                    ).format(
                        role=sql.Identifier(APP_ROLE),
                        db=sql.Identifier(APP_DATABASE),
                    )
                )
            db_conn.commit()
        except Exception:
            db_conn.rollback()
            raise RuntimeError(
                f"Database-level provisioning failed on '{APP_DATABASE}'; transaction rolled back."
            ) from None
        print(f"[OK] Provisioned schemas {APP_SCHEMAS} owned by '{APP_ROLE}'.")

    # 7. Write .env for application role only (after git-ignore re-check).
    write_local_env(
        host=host,
        port=port,
        app_password=app_password,
        project_root=project_root,
        env_path=env_path,
        allow_overwrite=overwrite_env,
    )
    print(f"[OK] Wrote local application configuration to {env_path}.")
    print("\nProvisioning complete. Run '.\\.venv\\Scripts\\python.exe -m pytest -v' to pass the Phase 0 gate.")


def main() -> None:
    provision_postgres()


if __name__ == "__main__":
    main()
