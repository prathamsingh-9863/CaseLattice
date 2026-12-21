"""Application paths and shared configuration."""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "storage"
DB_PATH = DATA_DIR / "caselattice.sqlite3"
EVIDENCE_DIR = DATA_DIR / "evidence"
REPORTS_DIR = DATA_DIR / "reports"
BACKUPS_DIR = DATA_DIR / "backups"
LOG_DIR = BASE_DIR / "logs"
APP_NAME = "CaseLattice"
APP_VERSION = "0.1.0"

for directory in (DATA_DIR, EVIDENCE_DIR, REPORTS_DIR, BACKUPS_DIR, LOG_DIR):
    directory.mkdir(parents=True, exist_ok=True)
