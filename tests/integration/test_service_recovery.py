"""Local database lifecycle and service recovery checks."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy.exc import OperationalError

from config.settings import settings
from database import system_db as db
from database.connectors import SQLiteConnector


@pytest.fixture
def system(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "system.db")
    db.init_system_db()
    return db


def test_transaction_closes_on_commit_and_failure(system):
    with system._get_connection() as first:
        first.execute("CREATE TABLE probe (id INTEGER)")
        first.execute("INSERT INTO probe VALUES (1)")
    with pytest.raises(RuntimeError):
        with system._get_connection() as second:
            second.execute("INSERT INTO probe VALUES (2)")
            raise RuntimeError("abort")
    for handle in (first, second):
        with pytest.raises(sqlite3.ProgrammingError):
            handle.execute("SELECT 1")
    with system._get_connection() as reader:
        assert reader.execute("SELECT SUM(id) FROM probe").fetchone()[0] == 1


def test_parallel_sessions(system):
    def write(i):
        system.db_save_session(str(i), "sample", "test", {"index": i})
    with ThreadPoolExecutor(max_workers=8) as workers:
        list(workers.map(write, range(32)))
    assert len(system.db_list_sessions("sample")) == 32


def test_timeout_returns_connection_and_next_query_works(tmp_path, monkeypatch):
    connector = SQLiteConnector(f"sqlite:///{tmp_path / 'sales.db'}")
    monkeypatch.setattr(settings, "SQL_QUERY_TIMEOUT_SECONDS", 1)
    try:
        with pytest.raises(OperationalError, match="interrupted"):
            connector.execute("WITH RECURSIVE seq(x) AS (SELECT 1 UNION ALL "
                              "SELECT x+1 FROM seq WHERE x<100000000) SELECT sum(x) FROM seq")
        assert connector._engine.pool.checkedout() == 0
        assert connector.execute("SELECT 42 AS value") == [{"value": 42}]
    finally:
        connector.close()
