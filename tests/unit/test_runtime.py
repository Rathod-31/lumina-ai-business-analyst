"""Backend readiness and error contract. No external services required."""
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api import main
from api.runtime import LocalChecks, prepare_database, rag_available
from config.settings import Settings
from database import system_db


@pytest.mark.parametrize("values", [
    {"APP_ENV": "prod", "DEBUG": False, "JWT_SECRET": "short"},
    {"APP_ENV": "production", "DEBUG": True, "JWT_SECRET": "s"*40},
    {"APP_ENV": "prduction"}, {"SQL_MAX_ROWS": 0},
    {"SQL_QUERY_TIMEOUT_SECONDS": -1}, {"API_RATE_LIMIT_PER_MIN": 0},
    {"SQLITE_URL": "sqlite:///:memory:"},
])
def test_invalid_settings(values):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)


def test_no_create_custom_db(tmp_path):
    path = tmp_path / "customer.sqlite3"
    config = Settings(_env_file=None, SQLITE_URL="sqlite:///" + str(path))
    assert config.business_path == path
    with pytest.raises(FileNotFoundError):
        prepare_database(config)
    assert not path.exists()
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE existing(id int)")
    prepare_database(config)
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT name FROM sqlite_master").fetchall() == [("existing",)]


def test_init_twice_preserves_rows(tmp_path):
    path = tmp_path / "sample_data" / "business.sqlite3"
    config = SimpleNamespace(business_path=path, root_dir=tmp_path, SQLITE_URL="sqlite:///"+str(path))
    prepare_database(config)
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO regions VALUES (1,'North','IN')")
    prepare_database(config)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT name FROM regions").fetchall() == [("North",)]
        assert db.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 0


def test_probe_failures_are_isolated(tmp_path, monkeypatch):
    connector = Mock()
    connector.execute.side_effect = RuntimeError("database unavailable")
    monkeypatch.setattr(system_db, "DB_PATH", tmp_path / "missing.db")
    result = LocalChecks(connector, [tmp_path / "missing"], None).run()
    assert not any(result[x] for x in ("database", "system_db", "storage", "rag"))
    assert not system_db.DB_PATH.exists()


def test_lazy_embedding_not_advertised_as_ready():
    pipeline = Mock()
    pipeline.embedder.provider = "chromadb-default"
    pipeline.store.collection.count.return_value = 0
    assert not rag_available(pipeline)
    pipeline.embedder.provider = "sentence-transformers"
    assert rag_available(pipeline)
    pipeline.store.collection.count.side_effect = RuntimeError("down")
    assert not rag_available(pipeline)


def test_health_transitions():
    probe = Mock()
    checks = dict(database=True, business_data=True, storage=True, system_db=True, rag=True)
    probe.run.return_value = checks
    with TestClient(main.create_app(orchestrator=object(), health_checker=probe)) as c:
        assert c.get("/health").json()["status"] == "ok"
        checks["rag"] = False
        assert c.get("/ready").json()["status"] == "degraded"
        assert c.head("/health").status_code == 200
        checks["database"] = False
        assert c.get("/ready").status_code == 503
        probe.run.side_effect = RuntimeError("private")
        assert c.get("/health").status_code == 503
        assert c.get("/live").status_code == 200


def test_safe_errors_and_ids():
    app = main.create_app(orchestrator=object())
    @app.get("/fault")
    def fail():
        raise RuntimeError("private")

    @app.get("/dependency")
    def unavailable():
        raise HTTPException(503, "private")

    with TestClient(app) as c:
        a, b = c.get("/fault"), c.get("/dependency")
        assert (a.status_code, b.status_code) == (500, 503)
        assert "private" not in a.text + b.text
        assert a.headers["x-request-id"] != b.headers["x-request-id"]
        assert c.get("/api/databases").status_code == 401


def test_lifecycle_closes_owned_connection(monkeypatch):
    connector = Mock()
    monkeypatch.setattr(main, "_build_orchestrator", lambda: (object(), connector))
    with TestClient(main.create_app()) as c:
        assert c.get("/live").status_code == 200
    connector.close.assert_called_once()


@pytest.mark.parametrize("origin", [
    "null", "https://portal.example.org/path", "https://portal.example.org/",
    "https://portal.example.org?debug", "https://portal.example.org#section",
    "https://user@portal.example.org", "https://portal.example.org:99999",
    "https://bad host.example.org", "http://portal.example.org", "https://",
    "https://valid.example.org,null",
])
def test_production_requires_explicit_browser_origins(origin):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, APP_ENV="production", DEBUG=False,
                 JWT_SECRET="s"*48, CORS_ORIGINS=origin)


@pytest.mark.parametrize("origins", [
    "", "https://portal.example.org, https://reports.example.org:8443",
    "http://localhost:8080", "http://127.0.0.1:3000", "https://[::1]:8443",
])
def test_valid_managed_origins(origins):
    Settings(_env_file=None, APP_ENV="staging", DEBUG=False,
             JWT_SECRET="s"*48, CORS_ORIGINS=origins)


def test_settings_display_omits_connection_details():
    marker = "private-example-marker"
    values = {field: "https://example.org/" + marker for field in Settings.model_fields
              if field.endswith(("_URL", "_ENDPOINT")) and field != "SQLITE_URL"}
    settings = Settings(_env_file=None, **values)
    assert marker not in str(settings) and marker not in repr(settings)
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, LOG_LEVEL=marker)
    assert marker not in str(error.value).lower()


def test_gateway_defaults():
    from pathlib import Path
    import yaml
    root = Path(__file__).resolve().parents[2]
    services = yaml.safe_load((root / "docker-compose.yml").read_text())["services"]
    assert services["nginx"]["ports"] == ["127.0.0.1:80:80"]
    assert not services["backend"].get("ports")
    config = (root / "nginx.conf").read_text()
    log = config.split("log_format main", 1)[1].split(";", 1)[0]
    assert "$uri" in log and "$request_uri" not in log and '"$request"' not in log
