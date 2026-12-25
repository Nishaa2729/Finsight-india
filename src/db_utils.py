from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
VALID_STATUSES = frozenset({"PASS", "WARN", "FAIL"})


@dataclass(frozen=True)
class ColumnMeta:
    name: str
    data_type: str
    is_nullable: bool
    default: str | None

    @property
    def required(self) -> bool:
        return (not self.is_nullable) and (self.default is None)


def validate_identifier(name: str) -> str:
    if not _IDENT_RE.fullmatch(name):
        raise ValueError(f"Unsafe SQL identifier rejected: {name!r}")
    return name


def get_connection(*, readonly: bool = False):
    """Open a PostgreSQL connection configured from project .env.

    readonly=True  -> locks the session against writes (EDA, exports, docs)
    readonly=False -> explicit transaction mode (autocommit=False) for ETL
    """
    load_dotenv(ENV_PATH)
    password = os.getenv("DB_PASSWORD")
    if not password:
        raise RuntimeError(f"DB_PASSWORD is missing. Check {ENV_PATH}.")

    conn = psycopg2.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "finsight_india"),
        user=os.getenv("DB_USER", "postgres"),
        password=password,
    )
    if readonly:
        conn.set_session(readonly=True)
    else:
        conn.autocommit = False
    return conn


def get_table_cols(cur, table_name: str, schema: str = "analytics") -> list[ColumnMeta]:
    """Read live column metadata from PostgreSQL information_schema."""
    validate_identifier(schema)
    validate_identifier(table_name)
    cur.execute(
        """
        SELECT column_name, data_type, (is_nullable = 'YES'), column_default
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name = %s
        ORDER BY ordinal_position
        """,
        (schema, table_name),
    )
    return [
        ColumnMeta(name=name, data_type=dtype, is_nullable=bool(nullable), default=default)
        for name, dtype, nullable, default in cur.fetchall()
    ]


def log_etl_run(
    cur,
    *,
    source_code: str,
    target_table: str,
    validation_status: str,
    rows_read: int | None = None,
    rows_loaded: int | None = None,
    null_key_rows: int | None = None,
    notes: str = "",
) -> int:
    """Fail-fast audit writer matching analytics.etl_run_log."""
    src = source_code.strip()
    tgt = target_table.strip()
    status = validation_status.strip().upper()

    if not src:
        raise ValueError("source_code must be non-empty")
    if not tgt:
        raise ValueError("target_table must be non-empty")
    if status not in VALID_STATUSES:
        raise ValueError(f"validation_status must be one of {sorted(VALID_STATUSES)}, got {status!r}")
    for label, val in (
        ("rows_read", rows_read),
        ("rows_loaded", rows_loaded),
        ("null_key_rows", null_key_rows),
    ):
        if val is not None and val < 0:
            raise ValueError(f"{label} cannot be negative: {val}")

    cur.execute(
        """
        INSERT INTO analytics.etl_run_log
            (source_code, target_table, rows_read, rows_loaded, null_key_rows, validation_status, notes)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING run_id
        """,
        (src, tgt, rows_read, rows_loaded, null_key_rows, status, notes),
    )
    return int(cur.fetchone()[0])


def _smoke_test() -> None:
    validate_identifier("etl_run_log")
    try:
        validate_identifier("etl_run_log; DROP TABLE x")
    except ValueError:
        guard_ok = True
    else:
        raise AssertionError("validate_identifier failed to reject unsafe input")

    conn = get_connection(readonly=True)
    try:
        with conn.cursor() as cur:
            cols = get_table_cols(cur, "etl_run_log")
            req_cols = [c.name for c in cols if c.required]
            cur.execute("SELECT COUNT(*) FROM analytics.etl_run_log")
            log_rows = cur.fetchone()[0]
    finally:
        conn.close()

    print(f"[PASS] db_utils smoke test ok | guard={guard_ok} | etl_run_log_rows={log_rows} | required={req_cols}")


if __name__ == "__main__":
    _smoke_test()