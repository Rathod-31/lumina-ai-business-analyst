"""Exercise the import-time paths that can affect existing user data."""
from pathlib import Path

from api import main
from config.settings import settings
from database import system_db
from tests.isolated_data import isolated_data


def test_runtime_paths_are_disposable(seeded_db):
    path = Path(seeded_db.removeprefix("sqlite:///"))
    assert path.is_absolute() and path.is_file()
    assert path.parent.name.startswith("lumina-test-")
    assert settings.business_path == path
    assert path != settings.root_dir / "sample_data" / "business.sqlite3"
    storage = path.parent / "storage"
    assert system_db.DB_PATH == storage / "lumina_system.db"
    assert main.DOCS_DIR == storage / "documents"
    assert main.REPORTS_DIR == storage / "reports"


def test_nested_run_preserves_existing_paths(tmp_path, monkeypatch):
    import os
    sentinel = tmp_path / "sales.sqlite3"
    sentinel.write_bytes(b"existing")
    old = "sqlite:///" + str(sentinel)
    monkeypatch.setenv("SQLITE_URL", old)
    with isolated_data() as url:
        path = Path(url.removeprefix("sqlite:///"))
        assert path != sentinel and not path.exists()
        path.write_bytes(b"temporary")
    assert not path.exists() and os.environ["SQLITE_URL"] == old
    assert sentinel.read_bytes() == b"existing"


def test_failed_evaluation_is_reported(tmp_path, monkeypatch, capsys):
    import json
    import sys
    from tests import ci_summary
    from tests.integration import run_eval_gate, eval_reliability
    path = tmp_path / "eval.json"
    monkeypatch.setattr(sys, "argv", ["gate", "--report", str(path)])
    monkeypatch.setattr(run_eval_gate, "smoke", lambda url: 0)
    monkeypatch.setattr(eval_reliability, "run", lambda: {
        "turns": 1, "passed": False, "failures": [{"metric": "sql_execution", "case": "sample"}]})
    assert run_eval_gate.main() == 1
    assert not json.loads(path.read_text())["passed"]
    (tmp_path / "tests.xml").write_text('<testsuite><testcase name="ok" /></testsuite>')
    assert ci_summary.main(tmp_path) == 1
    assert "sql_execution — sample" in capsys.readouterr().out
