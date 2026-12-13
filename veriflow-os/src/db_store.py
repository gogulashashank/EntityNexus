from __future__ import annotations

from collections.abc import Callable
import os
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any

from config import IS_VERCEL

DATABASE_ENV_VARS: tuple[str, ...] = (
    "VERIFLOW_DATABASE_URL",
    "DATABASE_URL_POOLED",
    "DATABASE_URL",
    "POSTGRES_URL",
    "POSTGRES_URL_NON_POOLING",
)

_DSN_REDACT_RE = re.compile(r"postgres(?:ql)?://[^\s'\"]+", re.IGNORECASE)
_SCHEMA_INIT_LOCK = threading.Lock()
_INITIALIZED_PG_SCHEMAS: set[tuple[str, str]] = set()


class StoreIntegrityError(Exception):
    """Unified unique/constraint error across SQLite and PostgreSQL backends."""


def reset_initialized_pg_schemas() -> None:
    """Clear per-process Postgres schema initialization cache (used by tests)."""
    with _SCHEMA_INIT_LOCK:
        _INITIALIZED_PG_SCHEMAS.clear()


def get_database_url() -> tuple[str | None, str | None]:
    """Resolve Postgres connection URL from environment variables in priority order."""
    for env_name in DATABASE_ENV_VARS:
        raw_val = (os.environ.get(env_name) or "").strip()
        if not raw_val:
            continue
        lower = raw_val.lower()
        if lower.startswith("postgres://"):
            return "postgresql://" + raw_val[len("postgres://") :], env_name
        if lower.startswith("postgresql://"):
            return raw_val, env_name
    return None, None


def get_storage_status() -> dict[str, Any]:
    """Return safe, credential-free metadata describing the active persistence backend."""
    dsn, env_name = get_database_url()
    if dsn:
        provider_hint = "neon" if "neon.tech" in dsn.lower() else "postgres"
        return {
            "backend": "postgres",
            "durable_multi_instance": True,
            "provider_hint": provider_hint,
            "env_var_used": env_name,
            "label": "Shared PostgreSQL (durable across serverless reloads)",
        }
    if IS_VERCEL:
        return {
            "backend": "sqlite",
            "durable_multi_instance": False,
            "provider_hint": "sqlite_tmp",
            "env_var_used": None,
            "label": "Ephemeral /tmp SQLite (connect Neon/Postgres DATABASE_URL for durable Vercel persistence)",
        }
    return {
        "backend": "sqlite",
        "durable_multi_instance": False,
        "provider_hint": "sqlite_local",
        "env_var_used": None,
        "label": "Local SQLite (single-instance dev fallback)",
    }


def _sanitize_error_message(message: str) -> str:
    """Redact any embedded Postgres URLs/credentials before returning error strings."""
    cleaned = _DSN_REDACT_RE.sub("postgresql://[REDACTED]", str(message))
    return re.sub(r"password=\S+", "password=[REDACTED]", cleaned, flags=re.IGNORECASE)


def adapt_sql(sql: str, backend: str) -> str:
    """Translate '?' placeholders to '%s' for Postgres while leaving quoted literals intact."""
    if backend != "postgres" or "?" not in sql:
        return sql

    out: list[str] = []
    in_single = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single = not in_single
        elif ch == "?" and not in_single:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def for_update_clause(backend: str) -> str:
    """Return row-locking clause supported by the active SQL backend."""
    return " FOR UPDATE" if backend == "postgres" else ""


def _is_integrity_exception(exc: Exception) -> bool:
    if isinstance(exc, sqlite3.IntegrityError):
        return True
    try:
        import psycopg

        if isinstance(exc, psycopg.IntegrityError):
            return True
    except ImportError:
        pass
    return type(exc).__name__ == "IntegrityError"


class DBConnection:
    """Thin dual-backend SQL wrapper unifying SQLite and psycopg3 Postgres."""

    def __init__(self, raw: Any, backend: str) -> None:
        self.raw = raw
        self.backend = backend

    def begin(self) -> None:
        sql = "BEGIN" if self.backend == "postgres" else "BEGIN IMMEDIATE"
        self.raw.execute(sql)

    def commit(self) -> None:
        self.raw.execute("COMMIT")

    def _in_transaction(self) -> bool:
        if self.backend == "sqlite":
            return bool(getattr(self.raw, "in_transaction", False))
        info = getattr(self.raw, "info", None)
        if info is not None and hasattr(info, "transaction_status"):
            status = info.transaction_status
            try:
                import psycopg.pq

                return status != psycopg.pq.TransactionStatus.IDLE
            except ImportError:
                pass
            if hasattr(status, "name"):
                return status.name != "IDLE"
            return int(status) != 0
        return bool(getattr(self.raw, "in_transaction", False))

    def rollback(self) -> None:
        if self._in_transaction():
            self.raw.execute("ROLLBACK")

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> Any:
        adapted = adapt_sql(sql, self.backend)
        try:
            return self.raw.execute(adapted, params)
        except Exception as exc:
            if _is_integrity_exception(exc):
                raise StoreIntegrityError(str(exc)) from exc
            raise

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        cur = self.execute(sql, params)
        row = cur.fetchone()
        if row is None:
            return None
        return dict(row)

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        cur = self.execute(sql, params)
        return [dict(row) for row in cur.fetchall()]

    def close(self) -> None:
        self.raw.close()


def connect_store(
    *,
    default_db_path: Path,
    db_path: Path | None,
    schema_key: str,
    init_fn: Callable[[DBConnection], None],
) -> DBConnection:
    """Open a DBConnection using Postgres when configured, or SQLite for local/isolated tests."""
    use_custom_sqlite = db_path is not None and Path(db_path) != Path(default_db_path)
    dsn, _ = (None, None) if use_custom_sqlite else get_database_url()

    if dsn:
        import psycopg
        from psycopg.rows import dict_row

        raw = psycopg.connect(
            dsn,
            row_factory=dict_row,
            autocommit=True,
            prepare_threshold=None,
            connect_timeout=10,
        )
        db = DBConnection(raw, backend="postgres")
        cache_key = (schema_key, dsn)
        try:
            with _SCHEMA_INIT_LOCK:
                if cache_key not in _INITIALIZED_PG_SCHEMAS:
                    init_fn(db)
                    _INITIALIZED_PG_SCHEMAS.add(cache_key)
        except Exception:
            db.close()
            raise
        return db

    target_path = Path(db_path) if db_path is not None else Path(default_db_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    raw_sqlite = sqlite3.connect(
        str(target_path),
        timeout=10.0,
        isolation_level=None,
        check_same_thread=False,
    )
    raw_sqlite.row_factory = sqlite3.Row
    db = DBConnection(raw_sqlite, backend="sqlite")
    try:
        db.execute("PRAGMA journal_mode=WAL")
        init_fn(db)
    except Exception:
        db.close()
        raise
    return db


def check_storage_health(default_db_path: Path) -> dict[str, Any]:
    """Run a live SELECT 1 connectivity check against the active backend without leaking secrets."""
    status = get_storage_status()
    conn: DBConnection | None = None
    try:
        conn = connect_store(
            default_db_path=default_db_path,
            db_path=default_db_path,
            schema_key="__healthcheck__",
            init_fn=lambda _conn: None,
        )
        row = conn.fetchone("SELECT 1 AS ok")
        healthy = bool(row and row.get("ok") == 1)
        return {**status, "healthy": healthy, "error": None if healthy else "Unexpected ping response"}
    except Exception as exc:
        return {**status, "healthy": False, "error": _sanitize_error_message(str(exc))}
    finally:
        if conn is not None:
            conn.close()
