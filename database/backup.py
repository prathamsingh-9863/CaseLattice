"""Database backup helpers."""
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

from config import BACKUPS_DIR, DB_PATH

REQUIRED_COLUMNS = {
    "users": {"id", "username", "password_hash", "role", "full_name", "active", "created_at"},
    "incidents": {"id", "incident_code", "title", "category", "description", "occurrence_date", "status", "priority", "deleted_at"},
    "evidence": {"id", "evidence_code", "incident_id", "title", "category", "stored_path", "sha256", "status"},
    "people": {"id", "full_name", "role", "incident_id", "registered_at"},
    "timeline_events": {"id", "incident_id", "title", "description", "event_at", "category", "created_at"},
    "activity_logs": {"id", "user_id", "action_type", "description", "record_id", "timestamp"},
    "settings": {"key", "value"},
}


def _connect_readonly(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def create_backup(source: Path | None = None, destination_dir: Path | None = None) -> Path:
    src_path = Path(source) if source is not None else DB_PATH
    if not src_path.is_file():
        raise FileNotFoundError(f"Database file not found: {src_path}")
    dest_dir = Path(destination_dir) if destination_dir is not None else BACKUPS_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / f"caselattice-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite3"
    with closing(_connect_readonly(src_path)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
    return target


def validate_backup(path: Path) -> bool:
    db_path = Path(path)
    if not db_path.is_file():
        return False
    try:
        with closing(_connect_readonly(db_path)) as connection:
            result = connection.execute("PRAGMA quick_check").fetchone()
            if result != ("ok",):
                return False
            tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not set(REQUIRED_COLUMNS) <= tables:
                return False
            for table, required in REQUIRED_COLUMNS.items():
                cols = {r[1] for r in connection.execute(f"PRAGMA table_info({table})")}
                if not required <= cols:
                    return False
            return True
    except (sqlite3.Error, OSError, ValueError):
        return False


def restore_backup(source: Path, target: Path | None = None, backup_dir: Path | None = None) -> Path:
    """Validate first, stage a safe copy, and preserve a pre-restore backup."""
    source_path = Path(source)
    target_path = Path(target) if target is not None else DB_PATH
    if not validate_backup(source_path):
        raise ValueError("The selected file is not a valid CaseLattice database backup.")
    if target_path.exists():
        resolved_backup_dir = Path(backup_dir) if backup_dir is not None else (
            BACKUPS_DIR if target_path.resolve() == DB_PATH.resolve() else target_path.parent / "backups"
        )
        create_backup(target_path, resolved_backup_dir)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix="caselattice-restore-", suffix=".sqlite3", dir=target_path.parent, delete=False) as tmp:
        staged = Path(tmp.name)
    try:
        with closing(_connect_readonly(source_path)) as src, closing(sqlite3.connect(staged)) as dst:
            src.backup(dst)
        if not validate_backup(staged):
            raise ValueError("The staged backup failed validation; current data was preserved.")
        os.replace(staged, target_path)
        for suffix in ("-wal", "-shm"):
            sidecar = Path(f"{target_path}{suffix}")
            sidecar.unlink(missing_ok=True)
        return target_path
    finally:
        staged.unlink(missing_ok=True)
