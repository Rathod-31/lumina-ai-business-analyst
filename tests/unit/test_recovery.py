import sqlite3
from contextlib import closing

import pytest

from scripts import recovery as rec


@pytest.fixture
def layout(tmp_path):
    source = tmp_path / "original"
    for db, tables in ((rec.SYSTEM, ("users", "account_roles", "sessions", "documents")),
                       (rec.BUSINESS, ("sales",))):
        (source / db).parent.mkdir(parents=True)
        with closing(sqlite3.connect(source / db)) as conn:
            for table in tables:
                conn.execute(f"CREATE TABLE {table}(id INTEGER)")
                conn.execute(f"INSERT INTO {table} VALUES (1)")
            conn.commit()
    for subdir in ("documents", "chromadb", "reports", "logs"):
        folder = source / "storage" / subdir
        folder.mkdir()
        (folder / "sample").write_bytes(b"data")
    return source, tmp_path / "saved", tmp_path / "candidate"


def test_backup_restores_fresh_copy_and_preserves_original(layout):
    source, saved, target = layout
    before = rec.inventory(source)
    rec.transfer("backup", source, saved)
    rec.transfer("restore", target, saved)
    assert rec.inventory(target) == before == rec.verify(saved)
    (target / "storage/documents/sample").write_bytes(b"bad")
    assert rec.inventory(source) == before == rec.verify(saved)
    with pytest.raises(ValueError, match="fresh"):
        rec.transfer("restore", target, saved)
    with pytest.raises(FileExistsError):
        rec.transfer("backup", source, saved)


def test_uncheckpointed_wal(layout):
    source, saved, target = layout
    with closing(sqlite3.connect(source / rec.SYSTEM)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("INSERT INTO sessions VALUES (2)")
        conn.commit()
        rec.transfer("backup", source, saved)
    rec.transfer("restore", target, saved)
    assert rec.validate(target)["sessions"] == 2


@pytest.mark.parametrize("damage", ["missing", "extra", "modified", "manifest", "link", "database"])
def test_corruption_refused_before_write(layout, damage):
    source, saved, target = layout
    rec.transfer("backup", source, saved)
    data = saved / "data"
    doc = data / "storage/documents/sample"
    if damage == "missing":
        doc.unlink()
    elif damage == "extra":
        (data / "storage/extra").touch()
    elif damage == "modified":
        doc.write_bytes(b"modified")
    elif damage == "manifest":
        (saved / "manifest.json").write_text("{}")
    elif damage == "link":
        doc.unlink()
        doc.symlink_to(source / rec.SYSTEM)
    else:
        (data / rec.BUSINESS).write_bytes(b"broken")
    with pytest.raises((ValueError, sqlite3.Error)):
        rec.transfer("restore", target, saved)
    assert not target.exists()


def test_interrupted_copy_has_no_manifest(layout, monkeypatch):
    source, saved, target = layout
    def fail(*args):
        raise OSError("disk full")
    monkeypatch.setattr(rec.shutil, "copyfileobj", fail)
    with pytest.raises(OSError):
        rec.transfer("backup", source, saved)
    assert not (saved / "manifest.json").exists()
    with pytest.raises(FileNotFoundError):
        rec.transfer("restore", target, saved)


def test_source_change_blocks_publication(layout, monkeypatch):
    source, saved, _ = layout
    copy = rec.copy_files
    def change(*args):
        copy(*args)
        (source / "storage/new").touch()
    monkeypatch.setattr(rec, "copy_files", change)
    with pytest.raises(ValueError):
        rec.transfer("backup", source, saved)
    assert not (saved / "manifest.json").exists()


def test_target_link_and_overlapping_paths(layout):
    source, saved, target = layout
    with pytest.raises(ValueError):
        rec.transfer("backup", source, source / "storage/copy")
    rec.transfer("backup", source, saved)
    target.mkdir()
    (target / "storage").symlink_to(source / "storage")
    with pytest.raises(ValueError):
        rec.transfer("restore", target, saved)
