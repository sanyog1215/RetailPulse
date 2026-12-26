"""Unit tests for safe PostgreSQL provisioning in scripts/provision_postgres.py.

All tests run entirely in memory / temporary directories with mocked connections;
no real PostgreSQL database or real `.env` file is touched.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import psycopg
import pytest
from dotenv import dotenv_values

import scripts.provision_postgres as pp

MUTATING_PREFIXES = ("CREATE ", "ALTER ", "DROP ", "GRANT ", "REVOKE ")
SAMPLE_SCRAM_VERIFIER = (
    b"SCRAM-SHA-256$4096:c2FsdHNhbHRzYWx0c2FsdA=="
    b"$c3RvcmVka2V5c3RvcmVka2V5c3RvcmVka2V5c3RvcmU="
    b":c2VydmVya2V5c2VydmVya2V5c2VydmVya2V5c2VydmU="
)


class FakeConnectionInfo:
    """Minimal connection info exposing client encoding like psycopg.ConnectionInfo."""

    def __init__(self, encoding: str = "utf-8") -> None:
        self.encoding = encoding


class FakePGConn:
    """Fake libpq PGconn exposing encrypt_password()."""

    def __init__(self, response: Any = SAMPLE_SCRAM_VERIFIER) -> None:
        self.calls: list[tuple[bytes, bytes, bytes | None]] = []
        self._response = response

    def encrypt_password(
        self, passwd: bytes, user: bytes, algorithm: bytes | None = None
    ) -> bytes:
        self.calls.append((passwd, user, algorithm))
        return self._response


class FakeCursor:
    """Minimal cursor recording executed SQL while answering preflight inspection queries."""

    def __init__(self, state: dict[str, Any], log: dict[str, Any]) -> None:
        self._state = state
        self._log = log
        self._next_one: Any = None
        self._next_all: list[Any] = []

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, query: Any, params: Any = None) -> None:
        text_q = query.as_string(None) if hasattr(query, "as_string") else str(query)
        self._log["executed"].append((text_q, params))

        fail_on = self._state.get("fail_on_sql_substring")
        if fail_on and fail_on in text_q:
            if self._state.get("record_server_error_log"):
                self._log.setdefault("server_error_logs", []).append(text_q)
            raise RuntimeError(
                f"simulated syntax error near '{self._state.get('secret_leak_probe', '')}' "
                f"in SQL: {text_q}"
            )

        if "FROM pg_roles" in text_q:
            self._next_one = self._state.get("role_row")
        elif "FROM pg_database" in text_q:
            self._next_one = self._state.get("db_row")
        elif text_q.strip().upper() == "SHOW LOG_STATEMENT":
            self._next_one = (self._state.get("log_statement", "none"),)
        elif text_q.strip().upper() == "SHOW LOG_MIN_ERROR_STATEMENT":
            self._next_one = (self._state.get("log_min_error_statement", "error"),)
        elif "FROM pg_namespace" in text_q and "pg_class" not in text_q:
            self._next_all = list(self._state.get("schemas", []))
        elif "FROM pg_class" in text_q:
            self._next_all = list(self._state.get("objects", []))
        else:
            self._next_one = None
            self._next_all = []

    def fetchone(self) -> Any:
        return self._next_one

    def fetchall(self) -> list[Any]:
        return self._next_all


class FakeConnection:
    """Fake psycopg connection tracking autocommit, commits, rollbacks, and SQL calls."""

    def __init__(self, state: dict[str, Any], log: dict[str, Any], **kwargs: Any) -> None:
        self.kwargs = kwargs
        self._state = state
        self._log = log
        self.info = FakeConnectionInfo(encoding=state.get("encoding", "utf-8"))
        self.pgconn = state["pgconn"] if "pgconn" in state else FakePGConn()
        self._log["connections"].append(kwargs)

    def __enter__(self) -> "FakeConnection":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def cursor(self) -> FakeCursor:
        return FakeCursor(self._state, self._log)

    def commit(self) -> None:
        self._log["commits"] += 1

    def rollback(self) -> None:
        self._log["rollbacks"] += 1


def _init_git_repo(repo: Path, *, ignore_env: bool) -> None:
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    if ignore_env:
        (repo / ".gitignore").write_text(".env\n", encoding="utf-8")


def _make_inputs(responses: list[str]):
    it = iter(responses)
    return lambda _prompt: next(it)


def _make_passwords(passwords: list[str]):
    it = iter(passwords)
    return lambda _prompt: next(it)


def _mutating_statements(log: dict[str, Any]) -> list[str]:
    return [
        q
        for q, _ in log["executed"]
        if q.strip().upper().startswith(MUTATING_PREFIXES)
    ]


def test_missing_gitignore_aborts_before_any_action(tmp_path: Path) -> None:
    """Abort immediately when .env is not Git-ignored."""
    _init_git_repo(tmp_path, ignore_env=False)
    env_path = tmp_path / ".env"

    with pytest.raises(pp.ProvisioningAbortedError, match="Git-ignored"):
        pp.provision_postgres(
            project_root=tmp_path,
            env_path=env_path,
            input_fn=_make_inputs([]),
            getpass_fn=_make_passwords([]),
            connect_fn=lambda **_kw: pytest.fail("Should not connect when .gitignore is missing"),
        )

    assert not env_path.exists()


def test_existing_env_requires_explicit_confirmation(tmp_path: Path) -> None:
    """Existing .env must not be overwritten when confirmation is declined."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"
    original_content = "PGPASSWORD=keep_existing_secret\n"
    env_path.write_text(original_content, encoding="utf-8")

    with pytest.raises(pp.ProvisioningAbortedError, match="overwrite declined"):
        pp.provision_postgres(
            project_root=tmp_path,
            env_path=env_path,
            input_fn=_make_inputs(["n"]),
            getpass_fn=_make_passwords([]),
            connect_fn=lambda **_kw: pytest.fail("Should not connect when .env overwrite is declined"),
        )

    assert env_path.read_text(encoding="utf-8") == original_content


def test_empty_administrator_password_rejected(tmp_path: Path) -> None:
    """Empty administrator password raises ValueError before connecting."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"

    with pytest.raises(ValueError, match="Administrator password must not be empty"):
        pp.provision_postgres(
            project_root=tmp_path,
            env_path=env_path,
            input_fn=_make_inputs(["localhost", "5432", "postgres"]),
            getpass_fn=_make_passwords([""]),
            connect_fn=lambda **_kw: pytest.fail("Should not connect with empty admin password"),
        )

    assert not env_path.exists()


@pytest.mark.parametrize("log_mode", ["ddl", "mod", "all"])
def test_ddl_logging_aborts_safely_without_changing_logging_or_db(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], log_mode: str
) -> None:
    """DDL/all/mod statement logging aborts before role DDL, never changes global logging, and leaks no secrets."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"
    admin_pw = "AdminSecret!99"
    app_pw = "ManualApp#Secret99"

    state = {
        "role_row": None,
        "db_row": None,
        "log_statement": log_mode,
    }
    log: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}

    with pytest.raises(pp.ProvisioningAbortedError, match=f"log_statement='{log_mode}'"):
        pp.provision_postgres(
            project_root=tmp_path,
            env_path=env_path,
            input_fn=_make_inputs(["localhost", "5432", "postgres", "n"]),
            getpass_fn=_make_passwords([admin_pw, app_pw, app_pw]),
            connect_fn=lambda **kw: FakeConnection(state, log, **kw),
        )

    assert _mutating_statements(log) == []
    assert not any("ALTER SYSTEM" in q.upper() for q, _ in log["executed"])
    assert not env_path.exists()

    captured = capsys.readouterr()
    assert admin_pw not in (captured.out + captured.err)
    assert app_pw not in (captured.out + captured.err)


def test_existing_role_and_db_declined_causes_zero_mutations(tmp_path: Path) -> None:
    """Declining role or database ownership confirmation results in zero mutating SQL."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"

    # Case A: Existing role declined.
    state_role = {
        "role_row": (False, False, False),
        "db_row": ("postgres",),
        "log_statement": "none",
        "schemas": [],
        "objects": [],
    }
    log_a: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}

    with pytest.raises(pp.ProvisioningAbortedError, match="Declined modification of existing role"):
        pp.provision_postgres(
            project_root=tmp_path,
            env_path=env_path,
            input_fn=_make_inputs(["localhost", "5432", "postgres", "", "n"]),
            getpass_fn=_make_passwords(["AdminSecret!99"]),
            connect_fn=lambda **kw: FakeConnection(state_role, log_a, **kw),
        )

    assert _mutating_statements(log_a) == []
    assert not env_path.exists()

    # Case B: Existing DB ownership change declined after confirming role.
    state_db = {
        "role_row": None,
        "db_row": ("other_owner",),
        "log_statement": "none",
        "schemas": [],
        "objects": [],
    }
    log_b: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}

    with pytest.raises(pp.ProvisioningAbortedError, match="Declined ownership change"):
        pp.provision_postgres(
            project_root=tmp_path,
            env_path=env_path,
            input_fn=_make_inputs(["localhost", "5432", "postgres", "", "n"]),
            getpass_fn=_make_passwords(["AdminSecret!99"]),
            connect_fn=lambda **kw: FakeConnection(state_db, log_b, **kw),
        )

    assert _mutating_statements(log_b) == []
    assert not env_path.exists()


def test_existing_database_permission_changes_require_approval(tmp_path: Path) -> None:
    """Existing database PUBLIC revocations require explicit approval; declining causes zero mutations."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"

    state = {
        "role_row": (False, False, False),
        "db_row": ("retailpulse_user",),
        "log_statement": "none",
        "schemas": [("raw", "retailpulse_user"), ("core", "retailpulse_user"), ("analytics", "retailpulse_user")],
        "objects": [],
    }

    # Declined: zero mutations anywhere (not even ALTER ROLE).
    log_declined: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}
    with pytest.raises(pp.ProvisioningAbortedError, match="Declined permission changes"):
        pp.provision_postgres(
            project_root=tmp_path,
            env_path=env_path,
            input_fn=_make_inputs(["localhost", "5432", "postgres", "", "y", "n"]),
            getpass_fn=_make_passwords(["AdminSecret!99"]),
            connect_fn=lambda **kw: FakeConnection(state, log_declined, **kw),
        )
    assert _mutating_statements(log_declined) == []
    assert not env_path.exists()

    # Approved: restrictive PUBLIC revocations execute inside transactional DB connection.
    log_approved: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}
    pp.provision_postgres(
        project_root=tmp_path,
        env_path=env_path,
        input_fn=_make_inputs(["localhost", "5432", "postgres", "", "y", "y"]),
        getpass_fn=_make_passwords(["AdminSecret!99"]),
        connect_fn=lambda **kw: FakeConnection(state, log_approved, **kw),
    )
    sql_texts = [q.upper() for q, _ in log_approved["executed"]]
    assert any("REVOKE ALL ON DATABASE" in q for q in sql_texts)
    assert any("REVOKE CREATE ON SCHEMA PUBLIC FROM PUBLIC" in q for q in sql_texts)
    assert log_approved["commits"] == 1


def test_schema_confirmation_declined_before_any_mutation(tmp_path: Path) -> None:
    """Declining schema ownership transfer in preflight leaves ALL PostgreSQL state untouched."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"

    state = {
        "role_row": None,
        "db_row": ("retailpulse_user",),
        "log_statement": "none",
        "schemas": [("raw", "other_owner")],
        "objects": [],
    }
    log: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}

    # Inputs: host, port, admin_user, auto-pw='', approve existing DB perms='y', decline schema='n'
    with pytest.raises(pp.ProvisioningAbortedError, match="Declined schema ownership change"):
        pp.provision_postgres(
            project_root=tmp_path,
            env_path=env_path,
            input_fn=_make_inputs(["localhost", "5432", "postgres", "", "y", "n"]),
            getpass_fn=_make_passwords(["AdminSecret!99"]),
            connect_fn=lambda **kw: FakeConnection(state, log, **kw),
        )

    # Crucially, neither role creation nor DB changes ran before schema confirmation was gathered.
    assert _mutating_statements(log) == []
    assert log["commits"] == 0
    assert log["rollbacks"] == 1  # read-only preflight inspection rolled back cleanly
    assert not env_path.exists()


def test_existing_schema_with_foreign_owned_objects_inspected_and_preserved(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Objects owned by another role are inspected, warned about, and never dropped or reassigned."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"

    state = {
        "role_row": (False, False, False),
        "db_row": ("retailpulse_user",),
        "log_statement": "none",
        "schemas": [("raw", "other_schema_owner")],
        "objects": [
            ("raw", "legacy_orders", "r", "legacy_owner"),
            ("raw", "legacy_fn", "function", "legacy_owner"),
        ],
    }

    # Part A: Declining foreign-object warning aborts before ANY mutation.
    log_declined: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}
    with pytest.raises(pp.ProvisioningAbortedError, match="foreign-owned objects"):
        pp.provision_postgres(
            project_root=tmp_path,
            env_path=env_path,
            input_fn=_make_inputs(["localhost", "5432", "postgres", "", "y", "y", "y", "n"]),
            getpass_fn=_make_passwords(["AdminSecret!99"]),
            connect_fn=lambda **kw: FakeConnection(state, log_declined, **kw),
        )

    captured_warn = capsys.readouterr().out
    assert "legacy_orders (table, owner=legacy_owner)" in captured_warn
    assert "does NOT transfer ownership of contained objects" in captured_warn
    assert _mutating_statements(log_declined) == []
    assert not env_path.exists()

    # Part B: Approving alters schema owner ONLY, never drops/reassigns contained objects.
    log_approved: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}
    pp.provision_postgres(
        project_root=tmp_path,
        env_path=env_path,
        input_fn=_make_inputs(["localhost", "5432", "postgres", "", "y", "y", "y", "y"]),
        getpass_fn=_make_passwords(["AdminSecret!99"]),
        connect_fn=lambda **kw: FakeConnection(state, log_approved, **kw),
    )

    sql_texts = [q.upper() for q, _ in log_approved["executed"]]
    assert any('ALTER SCHEMA "RAW" OWNER TO "RETAILPULSE_USER"' in q for q in sql_texts)
    assert not any("REASSIGN OWNED" in q for q in sql_texts)
    assert not any("DROP " in q for q in sql_texts)
    assert not any("ALTER TABLE" in q for q in sql_texts)


def test_fresh_provisioning_autocommit_and_zero_credential_leaks_on_success_and_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Verify autocommit CREATE DATABASE, dotenv special chars, and no secrets in output or exceptions."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"

    admin_pw = "SuperAdmin#Secret99"
    manual_app_pw = "App#Pass 'with' \\slashes & spaces"

    # Part A: Fresh provisioning succeeds without leaking credentials.
    state_ok = {"role_row": None, "db_row": None, "log_statement": "none"}
    log_ok: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}

    pp.provision_postgres(
        project_root=tmp_path,
        env_path=env_path,
        input_fn=_make_inputs(["localhost", "5432", "postgres", "n"]),
        getpass_fn=_make_passwords([admin_pw, manual_app_pw, manual_app_pw]),
        connect_fn=lambda **kw: FakeConnection(state_ok, log_ok, **kw),
    )

    out_err = capsys.readouterr()
    assert admin_pw not in (out_err.out + out_err.err)
    assert manual_app_pw not in (out_err.out + out_err.err)

    # Connection 0 = preflight postgres, Connection 1 = mutation postgres (autocommit=True),
    # Connection 2 = mutation retailpulse (autocommit=False).
    assert log_ok["connections"][1]["autocommit"] is True
    assert log_ok["connections"][1]["dbname"] == "postgres"
    assert log_ok["connections"][2]["autocommit"] is False
    assert log_ok["connections"][2]["dbname"] == "retailpulse"

    parsed = dotenv_values(env_path)
    assert parsed["PGUSER"] == "retailpulse_user"
    assert parsed["PGPASSWORD"] == manual_app_pw
    assert admin_pw not in env_path.read_text(encoding="utf-8")

    # Part B: Simulated role DDL exception redacts any leaked password text.
    env_path.unlink()
    state_err = {
        "role_row": None,
        "db_row": None,
        "log_statement": "none",
        "fail_on_sql_substring": "CREATE ROLE",
        "secret_leak_probe": manual_app_pw,
    }
    log_err: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}

    with pytest.raises(RuntimeError) as exc_info:
        pp.provision_postgres(
            project_root=tmp_path,
            env_path=env_path,
            input_fn=_make_inputs(["localhost", "5432", "postgres", "n"]),
            getpass_fn=_make_passwords([admin_pw, manual_app_pw, manual_app_pw]),
            connect_fn=lambda **kw: FakeConnection(state_err, log_err, **kw),
        )

    assert manual_app_pw not in str(exc_info.value)
    assert admin_pw not in str(exc_info.value)
    assert exc_info.value.__cause__ is None


def test_dotenv_rejects_interpolation_syntax() -> None:
    """Passwords with ${VAR} interpolation syntax are rejected cleanly."""
    with pytest.raises(ValueError, match="variable-expansion syntax"):
        pp.build_env_content(host="localhost", port=5432, app_password="bad${HOME}pass")


@pytest.mark.parametrize("err_level", ["error", "warning", "debug1", "fatal"])
def test_preflight_inspects_log_min_error_statement(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], err_level: str
) -> None:
    """Preflight inspects SHOW log_min_error_statement and informs when errors log SQL."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"

    state = {
        "role_row": None,
        "db_row": None,
        "log_statement": "none",
        "log_min_error_statement": err_level,
    }
    log: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}

    pp.provision_postgres(
        project_root=tmp_path,
        env_path=env_path,
        input_fn=_make_inputs(["localhost", "5432", "postgres", ""]),
        getpass_fn=_make_passwords(["AdminSecret!99"]),
        connect_fn=lambda **kw: FakeConnection(state, log, **kw),
    )

    show_queries = [q.strip().upper() for q, _ in log["executed"] if q.strip().upper().startswith("SHOW ")]
    assert "SHOW LOG_STATEMENT" in show_queries
    assert "SHOW LOG_MIN_ERROR_STATEMENT" in show_queries

    # Verify inspection ran before any mutating DDL.
    first_show_err_idx = next(
        i for i, (q, _) in enumerate(log["executed"]) if q.strip().upper() == "SHOW LOG_MIN_ERROR_STATEMENT"
    )
    first_mutating_idx = next(
        i for i, (q, _) in enumerate(log["executed"]) if q.strip().upper().startswith(MUTATING_PREFIXES)
    )
    assert first_show_err_idx < first_mutating_idx

    out = capsys.readouterr().out
    if err_level == "fatal":
        assert "log_min_error_statement=" not in out
    else:
        assert f"log_min_error_statement='{err_level}'" in out


def test_psycopg_capabilities_has_encrypt_password_and_encoding_decode() -> None:
    """Verify libpq capability check and decoding of encrypt_password bytes via conn.info.encoding."""
    assert psycopg.capabilities.has_encrypt_password() is True

    class TrackingConn:
        def __init__(self, encoding: str) -> None:
            self.info = FakeConnectionInfo(encoding=encoding)
            self.pgconn = FakePGConn()

    for encoding in ("utf-8", "latin-1"):
        conn = TrackingConn(encoding=encoding)
        password = "App#Secret_99_é"
        verifier = pp.encrypt_role_password(conn, pp.APP_ROLE, password)

        assert verifier == SAMPLE_SCRAM_VERIFIER.decode(encoding)
        assert conn.pgconn.calls == [
            (password.encode(encoding), pp.APP_ROLE.encode(encoding), b"scram-sha-256")
        ]


def test_unsupported_libpq_capability_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Provisioning and encrypt_role_password fail closed if libpq lacks encrypt_password()."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"

    monkeypatch.setattr(psycopg.capabilities, "has_encrypt_password", lambda: False)

    with pytest.raises(pp.ProvisioningAbortedError, match="does not support client-side password"):
        pp.provision_postgres(
            project_root=tmp_path,
            env_path=env_path,
            input_fn=_make_inputs([]),
            getpass_fn=_make_passwords([]),
            connect_fn=lambda **_kw: pytest.fail("Should not connect when libpq lacks encrypt_password"),
        )

    assert not env_path.exists()

    dummy_conn = FakeConnection({"pgconn": FakePGConn()}, {"connections": [], "executed": []})
    with pytest.raises(pp.ProvisioningAbortedError, match="does not support client-side password"):
        pp.encrypt_role_password(dummy_conn, pp.APP_ROLE, "SomeSecret!99")


def test_missing_pgconn_or_encoding_fails_closed(tmp_path: Path) -> None:
    """Connections missing pgconn.encrypt_password() or info.encoding fail closed without DDL."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"

    for bad_state in (
        {"role_row": None, "db_row": None, "log_statement": "none", "pgconn": None},
        {"role_row": None, "db_row": None, "log_statement": "none", "encoding": ""},
    ):
        log: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}
        with pytest.raises(pp.ProvisioningAbortedError, match="pgconn.encrypt_password"):
            pp.provision_postgres(
                project_root=tmp_path,
                env_path=env_path,
                input_fn=_make_inputs(["localhost", "5432", "postgres", ""]),
                getpass_fn=_make_passwords(["AdminSecret!99"]),
                connect_fn=lambda s=bad_state, l=log, **kw: FakeConnection(s, l, **kw),
            )
        assert _mutating_statements(log) == []
        assert not env_path.exists()


@pytest.mark.parametrize("role_exists", [False, True])
def test_client_side_encryption_used_before_role_ddl_and_no_plaintext_sql(
    tmp_path: Path, role_exists: bool
) -> None:
    """conn.pgconn.encrypt_password runs before CREATE/ALTER ROLE and SQL never carries plaintext."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"

    admin_pw = "AdminSecret!99"
    app_pw = "PlaintextApp#Secret99"
    fake_pgconn = FakePGConn()

    state: dict[str, Any] = {
        "role_row": (False, False, False) if role_exists else None,
        "db_row": None,
        "log_statement": "none",
        "log_min_error_statement": "error",
        "pgconn": fake_pgconn,
    }
    log: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}

    responses = ["localhost", "5432", "postgres", "n"]
    if role_exists:
        responses.append("y")

    pp.provision_postgres(
        project_root=tmp_path,
        env_path=env_path,
        input_fn=_make_inputs(responses),
        getpass_fn=_make_passwords([admin_pw, app_pw, app_pw]),
        connect_fn=lambda **kw: FakeConnection(state, log, **kw),
    )

    assert fake_pgconn.calls == [
        (app_pw.encode("utf-8"), pp.APP_ROLE.encode("utf-8"), b"scram-sha-256")
    ]

    for query, params in log["executed"]:
        assert app_pw not in query
        assert admin_pw not in query
        if params is not None:
            assert app_pw not in repr(params)
            assert admin_pw not in repr(params)

    expected_stmt = "ALTER ROLE" if role_exists else "CREATE ROLE"
    role_ddls = [q for q, _ in log["executed"] if expected_stmt in q and "PASSWORD " in q]
    assert len(role_ddls) == 1
    assert f"PASSWORD '{SAMPLE_SCRAM_VERIFIER.decode('utf-8')}'" in role_ddls[0]


@pytest.mark.parametrize(
    ("bad_output", "encoding", "expected_match"),
    [
        (b"md5deadbeef0123456789abcdef01234567", "utf-8", "invalid verifier"),
        (b"App#EncryptFailSecret99", "utf-8", "invalid verifier"),
        (
            b"SCRAM-SHA-256$100:c2FsdHNhbHRzYWx0c2FsdA==$c3RvcmVka2V5:c2VydmVya2V5",
            "utf-8",
            "invalid verifier",
        ),
        (SAMPLE_SCRAM_VERIFIER.decode("utf-8"), "utf-8", "Failed to encrypt password"),
        (b"\xff\xfe", "ascii", "Failed to encrypt password"),
    ],
)
def test_incorrect_encryption_output_aborts_before_role_ddl(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    bad_output: Any,
    encoding: str,
    expected_match: str,
) -> None:
    """Invalid, weak, non-bytes, or undecodable libpq output fails closed before role DDL."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"

    admin_pw = "AdminSecret!99"
    app_pw = "App#EncryptFailSecret99"

    state = {
        "role_row": None,
        "db_row": None,
        "log_statement": "none",
        "log_min_error_statement": "error",
        "encoding": encoding,
        "pgconn": FakePGConn(response=bad_output),
    }
    log: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}

    with pytest.raises(RuntimeError, match=expected_match) as exc_info:
        pp.provision_postgres(
            project_root=tmp_path,
            env_path=env_path,
            input_fn=_make_inputs(["localhost", "5432", "postgres", "n"]),
            getpass_fn=_make_passwords([admin_pw, app_pw, app_pw]),
            connect_fn=lambda **kw: FakeConnection(state, log, **kw),
        )

    assert app_pw not in str(exc_info.value)
    assert admin_pw not in str(exc_info.value)
    assert exc_info.value.__cause__ is None
    assert exc_info.value.__context__ is None
    assert _mutating_statements(log) == []
    assert not env_path.exists()

    captured = capsys.readouterr()
    assert app_pw not in (captured.out + captured.err)
    assert admin_pw not in (captured.out + captured.err)


def test_client_encryption_exception_redacts_credentials_before_role_ddl(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Exceptions raised by pgconn.encrypt_password() redact secrets and abort before DDL."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"

    admin_pw = "AdminSecret!99"
    app_pw = "App#EncryptFailSecret99"

    class FailingPGConn:
        def encrypt_password(self, passwd: bytes, user: bytes, algorithm: bytes | None = None) -> bytes:
            raise RuntimeError(f"libpq failure for password={passwd.decode('utf-8')}")

    state_fail = {
        "role_row": None,
        "db_row": None,
        "log_statement": "none",
        "log_min_error_statement": "error",
        "pgconn": FailingPGConn(),
    }
    log_fail: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}

    with pytest.raises(RuntimeError, match="Failed to encrypt password") as exc_fail:
        pp.provision_postgres(
            project_root=tmp_path,
            env_path=env_path,
            input_fn=_make_inputs(["localhost", "5432", "postgres", "n"]),
            getpass_fn=_make_passwords([admin_pw, app_pw, app_pw]),
            connect_fn=lambda **kw: FakeConnection(state_fail, log_fail, **kw),
        )

    assert app_pw not in str(exc_fail.value)
    assert admin_pw not in str(exc_fail.value)
    assert exc_fail.value.__cause__ is None
    assert exc_fail.value.__context__ is None
    assert _mutating_statements(log_fail) == []
    assert not env_path.exists()

    captured = capsys.readouterr()
    assert app_pw not in (captured.out + captured.err)
    assert admin_pw not in (captured.out + captured.err)


@pytest.mark.parametrize("role_exists", [False, True])
def test_role_ddl_failure_protects_credentials_in_logs_and_exceptions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], role_exists: bool
) -> None:
    """When CREATE/ALTER ROLE fails under log_min_error_statement='error', no plaintext leaks."""
    _init_git_repo(tmp_path, ignore_env=True)
    env_path = tmp_path / ".env"

    admin_pw = "AdminSecret!99"
    app_pw = "RoleDdlFail#Secret99"
    fail_stmt = "ALTER ROLE" if role_exists else "CREATE ROLE"

    state = {
        "role_row": (False, False, False) if role_exists else None,
        "db_row": None,
        "log_statement": "none",
        "log_min_error_statement": "error",
        "fail_on_sql_substring": fail_stmt,
        "record_server_error_log": True,
        "secret_leak_probe": app_pw,
    }
    log: dict[str, Any] = {"connections": [], "executed": [], "commits": 0, "rollbacks": 0}

    responses = ["localhost", "5432", "postgres", "n"]
    if role_exists:
        responses.append("y")

    with pytest.raises(RuntimeError, match="details redacted to protect credentials") as exc_info:
        pp.provision_postgres(
            project_root=tmp_path,
            env_path=env_path,
            input_fn=_make_inputs(responses),
            getpass_fn=_make_passwords([admin_pw, app_pw, app_pw]),
            connect_fn=lambda **kw: FakeConnection(state, log, **kw),
        )

    # 1. Server error log captured the failing DDL under log_min_error_statement='error',
    #    and it contains ONLY the SCRAM-SHA-256 verifier — never the plaintext password.
    server_logs = log.get("server_error_logs", [])
    assert len(server_logs) == 1
    assert "SCRAM-SHA-256$4096:" in server_logs[0]
    assert app_pw not in server_logs[0]
    assert admin_pw not in server_logs[0]

    # 2. Exception message and chaining do not expose plaintext or verifier.
    err_text = str(exc_info.value)
    assert app_pw not in err_text
    assert admin_pw not in err_text
    assert "SCRAM-SHA-256" not in err_text
    assert exc_info.value.__cause__ is None
    assert exc_info.value.__context__ is None

    # 3. Output, DB state, and .env remain clean.
    captured = capsys.readouterr()
    assert app_pw not in (captured.out + captured.err)
    assert admin_pw not in (captured.out + captured.err)
    assert not any("CREATE DATABASE" in q.upper() for q, _ in log["executed"])
    assert not env_path.exists()
