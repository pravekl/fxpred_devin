"""Shared DuckDB warehouse helpers."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("WAREHOUSE_PATH", ROOT / "data" / "warehouse.duckdb"))


def connect(path: str | Path | None = None) -> duckdb.DuckDBPyConnection:
    p = Path(path or DB_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(p))


def upsert(con: duckdb.DuckDBPyConnection, table: str, df: pd.DataFrame, keys: list[str]) -> int:
    """Insert df into table, replacing rows with the same key columns. Creates the table if needed."""
    if df.empty:
        return 0
    con = con.cursor()  # isolated from any unfinished result on the caller's connection
    con.register("_incoming", df)
    con.execute(f"CREATE TABLE IF NOT EXISTS {table} AS SELECT * FROM _incoming LIMIT 0")
    cond = " AND ".join(f"t.{k} IS NOT DISTINCT FROM i.{k}" for k in keys)
    con.execute(f"DELETE FROM {table} t USING _incoming i WHERE {cond}")
    cols = ", ".join(df.columns)
    con.execute(f"INSERT INTO {table} ({cols}) SELECT {cols} FROM _incoming")
    con.unregister("_incoming")
    return len(df)


def last_date(con: duckdb.DuckDBPyConnection, table: str, col: str = "date", where: str = ""):
    try:
        row = con.execute(f"SELECT max({col}) FROM {table} {('WHERE ' + where) if where else ''}").fetchone()
    except duckdb.CatalogException:
        return None
    return row[0] if row else None


def record_health(con, source: str, last_data_date, rows_added: int, status: str) -> None:
    con.execute(
        "CREATE TABLE IF NOT EXISTS source_health (source VARCHAR, last_data_date DATE, "
        "rows_added BIGINT, status VARCHAR, run_at TIMESTAMP)"
    )
    con.execute(
        "INSERT INTO source_health VALUES (?, ?, ?, ?, ?)",
        [source, last_data_date, rows_added, status, datetime.now(timezone.utc).replace(tzinfo=None)],
    )
