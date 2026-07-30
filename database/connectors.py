"""Concrete DB connectors + factory (Phase 4.1-4.3).

SQLite/Postgres/MySQL via SQLAlchemy; BigQuery is a stub. All implement the
DatabaseConnector ABC (Phase 1.10). The factory picks a connector from a URL.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy import create_engine, inspect, text

from database.base_connector import DatabaseConnector


class _SQLAlchemyConnector(DatabaseConnector):
    """Shared SQLAlchemy-backed implementation."""
    dialect = "generic"

    def __init__(self, url: str) -> None:
        super().__init__(url)
        self._engine = None

    def connect(self) -> None:
        connect_args = {"check_same_thread": False} if self.url.startswith("sqlite") else {}
        self._engine = create_engine(self.url, future=True, connect_args=connect_args)

    def _ensure(self):
        if self._engine is None:
            self.connect()
        return self._engine

    def execute(self, sql: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        with self._ensure().begin() as conn:
            res = conn.execute(text(sql), params or {})
            if res.returns_rows:
                return [dict(r._mapping) for r in res]
            return [{"affected_rows": res.rowcount}]

    def list_tables(self) -> List[str]:
        return inspect(self._ensure()).get_table_names()

    def get_schema(self, table: str) -> Dict[str, Any]:
        cols = inspect(self._ensure()).get_columns(table)
        return {"table": table,
                "columns": [{"name": c["name"], "type": str(c["type"])} for c in cols]}

    def close(self) -> None:
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None


class SQLiteConnector(_SQLAlchemyConnector):
    dialect = "sqlite"


class PostgresConnector(_SQLAlchemyConnector):
    dialect = "postgres"


class MySQLConnector(_SQLAlchemyConnector):
    dialect = "mysql"


class BigQueryConnector(DatabaseConnector):
    """[stub] Phase 4.3 — interface only."""
    dialect = "bigquery"

    def connect(self) -> None:
        raise NotImplementedError("BigQuery connector is a stub (Phase 4.3).")

    def execute(self, sql, params=None):
        raise NotImplementedError("BigQuery connector is a stub (Phase 4.3).")

    def list_tables(self):
        raise NotImplementedError("BigQuery connector is a stub (Phase 4.3).")

    def get_schema(self, table):
        raise NotImplementedError("BigQuery connector is a stub (Phase 4.3).")

    def close(self):
        pass


def make_connector(url: str) -> DatabaseConnector:
    """Factory: choose a connector from the URL scheme."""
    u = url.lower()
    if u.startswith("sqlite"):
        return SQLiteConnector(url)
    if u.startswith("postgres"):
        return PostgresConnector(url)
    if u.startswith("mysql"):
        return MySQLConnector(url)
    if u.startswith("bigquery"):
        return BigQueryConnector(url)
    raise ValueError(f"Unsupported DB URL scheme: {url}")
