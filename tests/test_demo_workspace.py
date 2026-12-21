import tempfile
import unittest
from pathlib import Path

from database.db_manager import Database
from modules.evidence import EvidenceService
from modules.incidents import IncidentService
from services.demo_workspace import open_demo_workspace


class DemoWorkspaceTests(unittest.TestCase):
    def test_demo_is_isolated_seeded_and_repeatable(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            normal_db = Database(root / "caselattice.sqlite3")
            demo_path = root / "demo" / "caselattice_demo.sqlite3"

            database, user = open_demo_workspace(demo_path)
            self.assertEqual(database.path, demo_path)
            self.assertEqual(user["username"], "demo-analyst")
            self.assertEqual(len(IncidentService(database).list(user)), 3)
            evidence_rows = EvidenceService(database, storage_dir=root / "demo" / "evidence").list(user)
            self.assertEqual(len(evidence_rows), 2)
            for row in evidence_rows:
                self.assertTrue(Path(row["stored_path"]).resolve().is_relative_to((root / "demo" / "evidence").resolve()))
                self.assertEqual(EvidenceService(database, storage_dir=root / "demo" / "evidence").verify(user, row["id"]), "INTEGRITY VERIFIED")

            same_database, _ = open_demo_workspace(demo_path)
            with same_database.session() as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM incidents").fetchone()[0], 3)
            with normal_db.session() as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM incidents").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
