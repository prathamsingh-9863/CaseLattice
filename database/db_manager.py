"""Small, parameterised SQLite access layer."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from config import DB_PATH
from database.schema import SCHEMA


class Database:
    def __init__(self, path: Path = DB_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def initialize(self) -> None:
        with self.session() as connection:
            connection.executescript(SCHEMA)
            incident_columns = {row[1] for row in connection.execute("PRAGMA table_info(incidents)")}
            if "deleted_at" not in incident_columns:
                connection.execute("ALTER TABLE incidents ADD COLUMN deleted_at TEXT")

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()
