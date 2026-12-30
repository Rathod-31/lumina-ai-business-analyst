"""Offline backup and restore for the single-worker Compose layout.

Stop all writers first. Mount the source read-only, keep the backup private,
and restore only into fresh volumes. Discard a failed restore in its entirety.
Checksums detect accidental changes. Use only trusted snapshots.
"""
import argparse
import hashlib
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

SYSTEM = Path("storage/lumina_system.db")
BUSINESS = Path("sample_data/business.sqlite3")
SIDECARS = ("", "-wal", "-shm", "-journal")


def inventory(root):
    """Include nested storage mounts, but only database files from sample_data."""
    files = {}

    def visit(path):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            # Docker's Nginx image may seed the shared volume with stream links.
            if (rel, str(path.readlink())) in {
                ("storage/logs/access.log", "/dev/stdout"),
                ("storage/logs/error.log", "/dev/stderr"),
            }:
                return
            raise ValueError("Unexpected symbolic link")
        if path.is_dir():
            for entry in path.iterdir():
                visit(entry)
        elif path.is_file():
            with path.open("rb") as handle:
                files[rel] = hashlib.file_digest(handle, "sha256").hexdigest()
        else:
            raise ValueError("Unsupported storage entry")

    if (root / "sample_data").is_symlink():
        raise ValueError("Unexpected database directory link")
    storage = root / "storage"
    if storage.exists() or storage.is_symlink():
        visit(storage)
    for suffix in SIDECARS:
        path = root / (str(BUSINESS) + suffix)
        if path.exists() or path.is_symlink():
            if path.is_dir():
                raise ValueError("Invalid business database path")
            visit(path)
    return files


def validate(root):
    counts = {}
    for db, tables in ((SYSTEM, ("users", "account_roles", "sessions", "documents")),
                       (BUSINESS, ("sales",))):
        if not (root / db).is_file():
            raise ValueError("Missing database")
        # Let SQLite replay pending transactions only on a disposable copy.
        with TemporaryDirectory() as tmp:
            for suffix in ("", "-wal", "-journal"):
                path = root / (str(db) + suffix)
                if path.is_file():
                    shutil.copyfile(path, Path(tmp) / path.name)
            with closing(sqlite3.connect(Path(tmp) / db.name)) as conn:
                if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("Database integrity check failed")
                for table in tables:
                    counts[table] = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    return counts


def copy_files(source, target, files):
    for name in files:
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (source / name).open("rb") as src, dest.open("xb") as out:
            shutil.copyfileobj(src, out)
        dest.chmod(0o600)


def verify(snapshot):
    if (snapshot / "data").is_symlink() or (snapshot / "manifest.json").is_symlink():
        raise ValueError("Invalid snapshot")
    manifest = json.loads((snapshot / "manifest.json").read_text())
    data = snapshot / "data"
    files = inventory(data)
    if manifest != dict(version=1, files=files, counts=validate(data)):
        raise ValueError("Snapshot verification failed")
    return files


def transfer(action, root, snapshot):
    root, snapshot = root.resolve(), snapshot.resolve()
    if root == snapshot or root in snapshot.parents or snapshot in root.parents:
        raise ValueError("Keep snapshots outside the application tree")
    if action == "backup":
        files = inventory(root)
        counts = validate(root)
        snapshot.mkdir(mode=0o700)
        data = snapshot / "data"
        copy_files(root, data, files)
        if inventory(data) != files or inventory(root) != files or validate(data) != counts:
            raise ValueError("Source changed or backup incomplete")
        # Publish the manifest last. Incomplete copies cannot be restored.
        (snapshot / "manifest.json").write_text(json.dumps(
            dict(version=1, files=files, counts=counts), sort_keys=True))
    elif action == "restore":
        if inventory(root):
            raise ValueError("Restore requires fresh storage")
        files = verify(snapshot)
        copy_files(snapshot / "data", root, files)
        if inventory(root) != files or validate(root) != validate(snapshot / "data"):
            raise ValueError("Restored data mismatch")
    else:
        raise ValueError("Unknown operation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("backup", "restore", "verify"))
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--root", type=Path, default=Path("/app"))
    args = parser.parse_args()
    if args.action == "verify":
        verify(args.snapshot)
    else:
        transfer(args.action, args.root, args.snapshot)
    print(args.action, "verified")
