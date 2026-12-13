from __future__ import annotations

from pathlib import Path
import re
import sqlite3
import sys
from types import ModuleType, SimpleNamespace
import uuid

from fastapi.testclient import TestClient
import psycopg
import pytest

from api import app
import src.db_store as db_store
from src.policy_lab import (
    POLICY_A_ID,
    POLICY_B_ID,
    activate_sandbox_policy,
    evaluate_with_active_sandbox_policy,
    get_policy_lab_state,
    record_policy_decision,
    reset_policy_lab_session,
    revert_sandbox_policy,
)
from src.review_workbench import (
    create_review_case,
    get_review_case,
    record_reviewer_action,
    record_simulated_dispatch,
    reset_review_session,
)


def _clear_db_envs(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in db_store.DATABASE_ENV_VARS:
        monkeypatch.delenv(key, raising=False)


class _FakePgInfo:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    @property
    def transaction_status(self) -> psycopg.pq.TransactionStatus:
        return (
            psycopg.pq.TransactionStatus.INTRANS
            if self._conn.in_transaction
            else psycopg.pq.TransactionStatus.IDLE
        )


class _FakePgCursor:
    def __init__(self, sqlite_cur: sqlite3.Cursor) -> None:
        self._cur = sqlite_cur
        self.rowcount = sqlite_cur.rowcount

    def fetchone(self) -> dict | None:
        row = self._cur.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self) -> list[dict]:
        return [dict(r) for r in self._cur.fetchall()]


class _FakePgConnection:
    """In-memory SQLite-backed stand-in that speaks psycopg3 SQL (%s, FOR UPDATE, autocommit)."""

    def __init__(self, backing: sqlite3.Connection, sql_log: list[str], *, fail_next_dispatch_insert: list[bool]) -> None:
        self._backing = backing
        self._sql_log = sql_log
        self._fail_next_dispatch_insert = fail_next_dispatch_insert
        self.info = _FakePgInfo(backing)

    def execute(self, sql: str, params: tuple = ()) -> _FakePgCursor:
        self._sql_log.append(sql)
        assert "rowid" not in sql.lower(), f"SQLite-only rowid used in Postgres query: {sql}"
        assert "pragma" not in sql.lower(), f"SQLite-only PRAGMA used in Postgres query: {sql}"

        if (
            self._fail_next_dispatch_insert
            and self._fail_next_dispatch_insert[0]
            and "select * from simulated_dispatches" in sql.lower()
        ):
            exec_sql = re.sub(r"\s+FOR\s+UPDATE\b", "", sql, flags=re.IGNORECASE).replace("%s", "?")
            cur = self._backing.execute("SELECT * FROM simulated_dispatches WHERE 1=0")
            return _FakePgCursor(cur)

        if (
            self._fail_next_dispatch_insert
            and self._fail_next_dispatch_insert[0]
            and "insert into simulated_dispatches" in sql.lower()
        ):
            self._fail_next_dispatch_insert[0] = False
            raise psycopg.IntegrityError("duplicate key value violates unique constraint simulated_dispatches_pkey")

        exec_sql = re.sub(r"\s+FOR\s+UPDATE\b", "", sql, flags=re.IGNORECASE)
        exec_sql = exec_sql.replace("%s", "?")
        cur = self._backing.execute(exec_sql, params)
        return _FakePgCursor(cur)

    def close(self) -> None:
        pass


def test_env_var_priority_and_postgres_url_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_db_envs(monkeypatch)
    assert db_store.get_database_url() == (None, None)

    monkeypatch.setenv("POSTGRES_URL_NON_POOLING", "postgres://user:pass@nonpool.example/db")
    assert db_store.get_database_url() == (
        "postgresql://user:pass@nonpool.example/db",
        "POSTGRES_URL_NON_POOLING",
    )

    monkeypatch.setenv("POSTGRES_URL", "postgres://user:pass@pool.example/db")
    assert db_store.get_database_url() == ("postgresql://user:pass@pool.example/db", "POSTGRES_URL")

    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@db.example/db")
    assert db_store.get_database_url() == ("postgresql://user:pass@db.example/db", "DATABASE_URL")

    monkeypatch.setenv("DATABASE_URL_POOLED", "postgres://user:pass@ep-1.neon.tech/neondb?sslmode=require")
    assert db_store.get_database_url() == (
        "postgresql://user:pass@ep-1.neon.tech/neondb?sslmode=require",
        "DATABASE_URL_POOLED",
    )

    monkeypatch.setenv("VERIFLOW_DATABASE_URL", "postgresql://override:secret@custom.example/vf")
    assert db_store.get_database_url() == (
        "postgresql://override:secret@custom.example/vf",
        "VERIFLOW_DATABASE_URL",
    )

    status = db_store.get_storage_status()
    assert status["backend"] == "postgres"
    assert status["durable_multi_instance"] is True
    assert status["env_var_used"] == "VERIFLOW_DATABASE_URL"
    assert "secret" not in str(status)
    assert "custom.example" not in str(status)


def test_adapt_sql_and_for_update_clause() -> None:
    sql = "SELECT * FROM t WHERE a = ? AND literal = 'keep?here' AND b = ?"
    assert db_store.adapt_sql(sql, "sqlite") == sql
    assert (
        db_store.adapt_sql(sql, "postgres")
        == "SELECT * FROM t WHERE a = %s AND literal = 'keep?here' AND b = %s"
    )
    assert db_store.for_update_clause("postgres") == " FOR UPDATE"
    assert db_store.for_update_clause("sqlite") == ""


def test_custom_db_path_uses_sqlite_even_when_database_url_set(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _clear_db_envs(monkeypatch)
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@ep-test.neon.tech/neondb")

    def boom(*_args, **_kwargs):
        raise AssertionError("psycopg.connect should not be called for custom test db_path")

    monkeypatch.setattr(psycopg, "connect", boom)

    sid = f"iso-{uuid.uuid4().hex[:8]}"
    pl_db = tmp_path / "iso_policy_lab.sqlite3"
    rv_db = tmp_path / "iso_review.sqlite3"

    state = record_policy_decision(
        sid,
        outcome="approve_sandbox",
        rationale="Isolated SQLite path check.",
        db_path=pl_db,
    )
    assert len(state["decision_history"]) == 1
    assert pl_db.exists()

    case = create_review_case(sid, scenario_id="flagship_75k", db_path=rv_db)
    assert case["status"] == "HELD_FOR_REVIEW"
    assert rv_db.exists()


def test_postgres_adapter_round_trip_for_policy_lab_and_review_workbench(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_db_envs(monkeypatch)
    db_store.reset_initialized_pg_schemas()
    monkeypatch.setenv("DATABASE_URL", "postgres://tester:pgsecret@ep-demo-123.neon.tech/veriflow")

    backing = sqlite3.connect(":memory:", isolation_level=None, check_same_thread=False)
    backing.row_factory = sqlite3.Row
    sql_log: list[str] = []
    connect_kwargs: list[dict] = []
    fail_next_insert: list[bool] = [False]

    def fake_connect(dsn: str, **kwargs):
        connect_kwargs.append({"dsn": dsn, **kwargs})
        assert dsn.startswith("postgresql://")
        assert kwargs.get("prepare_threshold") is None
        assert kwargs.get("autocommit") is True
        return _FakePgConnection(backing, sql_log, fail_next_dispatch_insert=fail_next_insert)

    monkeypatch.setattr(psycopg, "connect", fake_connect)

    sid = f"pg-sess-{uuid.uuid4().hex[:8]}"

    try:
        # --- Policy Lab round-trip via Postgres path ---
        s0 = record_policy_decision(
            sid,
            outcome="keep_baseline",
            rationale="Initial hold-baseline check",
            reviewer_id="analyst_maya",
            review_capacity=100,
        )
        s1 = record_policy_decision(
            sid,
            outcome="approve_sandbox",
            rationale="Enable Policy B in sandbox",
            reviewer_id="approver_david",
            review_capacity=130,
        )
        assert [d["outcome"] for d in s1["decision_history"]] == ["approve_sandbox", "keep_baseline"]
        assert any("decision_id DESC" in q for q in sql_log)

        app_dec_id = s1["decision_history"][0]["decision_id"]
        activated = activate_sandbox_policy(sid, decision_id=app_dec_id, actor_id="approver_david")
        assert activated["active_sandbox_policy"]["active_policy_id"] == POLICY_B_ID
        assert activated["storage"]["backend"] == "postgres"
        assert activated["storage"]["provider_hint"] == "neon"

        ev_b = evaluate_with_active_sandbox_policy(sid)
        assert ev_b["evaluation"]["decision"] == "HOLD"

        reverted = revert_sandbox_policy(sid, actor_id="approver_david", reason="Back to baseline")
        assert reverted["active_sandbox_policy"]["active_policy_id"] == POLICY_A_ID

        reset_res = reset_policy_lab_session(sid)
        assert reset_res["deleted_decisions"] == 2
        assert len(get_policy_lab_state(sid)["decision_history"]) == 0

        # --- Review Workbench round-trip via Postgres path ---
        case = create_review_case(sid, scenario_id="flagship_75k")
        cid = case["case_id"]
        record_reviewer_action(
            sid,
            case_id=cid,
            actor_id="analyst_maya",
            action="recommend_release",
            reason="Verified corporate docs in Postgres path.",
        )
        record_reviewer_action(
            sid,
            case_id=cid,
            actor_id="approver_david",
            action="approve_release",
            reason="Dual-control approver sign-off.",
        )
        assert any("FOR UPDATE" in q for q in sql_log)

        dispatched = record_simulated_dispatch(sid, case_id=cid, actor_id="approver_david")
        assert dispatched["funds_dispatched"] is True
        first_dispatch_id = dispatched["dispatch_record"]["dispatch_id"]

        # Simulate concurrent primary-key collision hitting psycopg.IntegrityError -> StoreIntegrityError
        fail_next_insert[0] = True
        replay = record_simulated_dispatch(sid, case_id=cid, actor_id="approver_david")
        assert replay["idempotent_replay"] is True
        assert replay["dispatch_record"]["dispatch_id"] == first_dispatch_id

        loaded = get_review_case(sid, cid)
        assert loaded["funds_dispatched"] is True

        rev_reset = reset_review_session(sid)
        assert rev_reset["deleted_cases"] == 1
        assert rev_reset["deleted_dispatches"] == 1
        assert len(connect_kwargs) >= 4
    finally:
        db_store.reset_initialized_pg_schemas()
        backing.close()


def test_api_storage_status_never_leaks_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)

    _clear_db_envs(monkeypatch)
    r_sqlite = client.get("/api/storage/status?check=1")
    assert r_sqlite.status_code == 200
    body_sq = r_sqlite.json()
    assert body_sq["backend"] == "sqlite"
    assert body_sq["healthy"] is True

    monkeypatch.setenv("DATABASE_URL", "postgresql://secret_user:top_secret_pw@ep-hidden.neon.tech/db")
    backing = sqlite3.connect(":memory:", isolation_level=None, check_same_thread=False)
    backing.row_factory = sqlite3.Row

    def fake_connect(dsn: str, **kwargs):
        return _FakePgConnection(backing, [], fail_next_dispatch_insert=[False])

    monkeypatch.setattr(psycopg, "connect", fake_connect)
    try:
        r_pg = client.get("/api/storage/status?check=1")
        assert r_pg.status_code == 200
        body_pg = r_pg.json()
        assert body_pg["backend"] == "postgres"
        assert body_pg["provider_hint"] == "neon"
        assert body_pg["durable_multi_instance"] is True
        assert body_pg["healthy"] is True
        serialized = str(body_pg)
        assert "top_secret_pw" not in serialized
        assert "secret_user" not in serialized
        assert "ep-hidden.neon.tech" not in serialized
    finally:
        db_store.reset_initialized_pg_schemas()
        backing.close()
