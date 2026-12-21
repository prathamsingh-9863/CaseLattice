import tempfile
import unittest
from pathlib import Path

from database.backup import create_backup, restore_backup, validate_backup
from database.db_manager import Database
from modules.activity_logs import ActivityService
from modules.authentication import AuthenticationService
from modules.dashboard import DashboardService
from modules.evidence import EvidenceService
from modules.incidents import IncidentService
from modules.people import PeopleService
from modules.timeline import TimelineService
from services.integrity import sha256_file, verify_file
from services.report_generator import generate_incident_pdf
from services.search import global_search


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = Database(self.root / "test.sqlite3")
        self.auth = AuthenticationService(self.db)
        self.user = self.auth.create_first_admin("admin-test", "Test Admin", "long-test-password-123")
        self.incidents = IncidentService(self.db)
        self.code = self.incidents.create(self.user, {"title":"Test item missing", "category":"Missing Property", "description":"Temporary test case", "occurrence_date":"2026-01-02"})
        with self.db.session() as c:
            self.incident_id = c.execute("SELECT id FROM incidents WHERE incident_code=?",(self.code,)).fetchone()[0]

    def tearDown(self): self.temp.cleanup()

    def test_authentication_and_passwords(self):
        logged_in = self.auth.login("ADMIN-TEST", "long-test-password-123")
        self.assertIsNotNone(logged_in)
        self.assertNotIn("password_hash", logged_in)
        self.assertNotIn("password_hash", self.user)
        self.assertIsNone(self.auth.login("admin-test", "wrong-password"))
        with self.assertRaises(ValueError):
            self.auth.create_user(self.user, "dup-user", "Space User", "            ", "VIEWER")
        with self.assertRaises(ValueError):
            self.auth.create_user(self.user, "admin-test", "Duplicate Admin", "long-test-password-123", "VIEWER")
        logs = ActivityService(self.db).list(self.user, "Login Failed")
        self.assertTrue(len(logs) >= 1)

    def test_incident_status_archive_retains_audit(self):
        self.incidents.change_status(self.user, self.incident_id, "Under Investigation")
        self.assertEqual(self.incidents.list(self.user)[0]["status"], "Under Investigation")
        self.incidents.delete(self.user, self.incident_id)
        self.assertEqual(self.incidents.list(self.user), [])
        with self.assertRaises(ValueError):
            self.incidents.change_status(self.user, self.incident_id, "Closed")
        with self.db.session() as c:
            self.assertGreaterEqual(c.execute("SELECT COUNT(*) FROM activity_logs WHERE record_id=?",(self.incident_id,)).fetchone()[0],3)

    def test_evidence_copy_hash_and_verify(self):
        source = self.root / "source.txt"
        source.write_text("evidence sample", encoding="utf-8")
        ev_dir = self.root / "evidence"
        service = EvidenceService(self.db, storage_dir=ev_dir)
        code = service.create(self.user, {"incident_id": self.incident_id, "title": "Sample document", "category": "Documents"}, source)
        with self.db.session() as c:
            row = c.execute("SELECT * FROM evidence WHERE evidence_code=?", (code,)).fetchone()
        self.assertTrue(Path(row["stored_path"]).resolve().is_relative_to(ev_dir.resolve()))
        self.assertEqual(sha256_file(Path(row["stored_path"])), row["sha256"])
        self.assertEqual(service.verify(self.user, row["id"]), "INTEGRITY VERIFIED")
        with self.db.session() as c:
            self.assertEqual(c.execute("SELECT status FROM evidence WHERE id=?", (row["id"],)).fetchone()[0], "Verified")
        Path(row["stored_path"]).write_text("modified", encoding="utf-8")
        self.assertEqual(verify_file(row["stored_path"], row["sha256"], base_dir=ev_dir), "INTEGRITY MISMATCH")
        self.assertEqual(verify_file(str(source), row["sha256"], base_dir=ev_dir), "INVALID STORAGE PATH")

    def test_foreign_keys_enabled(self):
        with self.db.session() as c:
            self.assertEqual(c.execute("PRAGMA foreign_keys").fetchone()[0],1)

    def test_invalid_incident_date_rejected(self):
        with self.assertRaises(ValueError):
            self.incidents.create(self.user,{"title":"Bad date","category":"Other","description":"No","occurrence_date":"yesterday"})

    def test_backup_restore_and_report(self):
        backups_dir = self.root / "backups"
        backup = create_backup(self.db.path, backups_dir)
        self.assertTrue(validate_backup(backup))
        self.incidents.create(self.user, {"title": "Extra record", "category": "Other", "description": "data", "occurrence_date": "2026-01-03"})
        restore_backup(backup, self.db.path, backup_dir=backups_dir)
        with self.db.session() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM incidents WHERE deleted_at IS NULL").fetchone()[0], 1)
        report = self.root / "incident.pdf"
        generate_incident_pdf(self.db, self.incident_id, report, "Test Admin", user=self.user)
        self.assertTrue(report.is_file() and report.stat().st_size > 500)
        with self.assertRaises(PermissionError):
            generate_incident_pdf(self.db, self.incident_id, self.root / "unauth.pdf")

    def test_people_timeline_and_global_search(self):
        person_id=PeopleService(self.db).create(self.user,{"full_name":"Alex Example","role":"Witness","incident_id":self.incident_id,"notes":"Statement pending"})
        timeline=TimelineService(self.db)
        event_id=timeline.create(self.user,{"incident_id":self.incident_id,"title":"Initial interview","description":"Witness interview recorded","event_at":"2026-01-03 09:30","category":"Interview"})
        timeline.update(self.user,event_id,{"title":"Interview reviewed","description":"Reviewed with supervisor","event_at":"2026-01-03 09:30","category":"Investigation Update"})
        self.assertEqual(timeline.list(self.user)[0]["title"],"Interview reviewed")
        with self.assertRaises(ValueError):
            timeline.update(self.user, event_id, {"title": "", "description": "x", "event_at": "bad-date", "category": "Bad"})
        results=global_search(self.db,self.user,"Alex Example")
        self.assertEqual(results["people"][0]["id"],person_id)
        self.incidents.delete(self.user, self.incident_id)
        self.assertEqual(global_search(self.db, self.user, "Alex Example")["people"], [])

    def test_roles_and_account_activation(self):
        viewer_id = self.auth.create_user(self.user, "view-test", "View User", "viewer-test-password-123", "VIEWER")
        investigator_id = self.auth.create_user(self.user, "invest-test", "Invest User", "invest-test-password-123", "INVESTIGATOR")
        viewer = self.auth.login("view-test", "viewer-test-password-123")
        investigator = self.auth.login("invest-test", "invest-test-password-123")

        with self.assertRaises(PermissionError):
            self.incidents.create(viewer, {"title": "Forbidden", "category": "Other", "description": "No", "occurrence_date": "2026-01-01"})
        with self.assertRaises(PermissionError):
            self.incidents.change_status(investigator, self.incident_id, "Closed")
        with self.assertRaises(PermissionError):
            generate_incident_pdf(self.db, self.incident_id, self.root / "viewer.pdf", user=viewer)
        with self.assertRaises(PermissionError):
            generate_incident_pdf(self.db, self.incident_id, self.root / "invest.pdf", user=investigator)
        with self.assertRaises(PermissionError):
            PeopleService(self.db).create(investigator, {"full_name": "Unauthorized Link", "role": "Witness", "incident_id": self.incident_id})
        with self.assertRaises(PermissionError):
            ActivityService(self.db).list(viewer)

        viewer_summary = DashboardService(self.db).summary(viewer)
        self.assertEqual(viewer_summary["activity_count"], 0)
        self.assertEqual(viewer_summary["activities"], [])

        ev_service = EvidenceService(self.db, storage_dir=self.root / "evidence")
        ev_code = ev_service.create(self.user, {"incident_id": self.incident_id, "title": "Admin item", "category": "Documents"})
        with self.db.session() as c:
            ev_id = c.execute("SELECT id FROM evidence WHERE evidence_code=?", (ev_code,)).fetchone()[0]
        with self.assertRaises(PermissionError):
            ev_service.verify(investigator, ev_id)

        self.auth.set_active(self.user, viewer_id, False)
        self.assertIsNone(self.auth.login("view-test", "viewer-test-password-123"))
        self.assertIn(investigator_id, {u["id"] for u in self.auth.list_users(self.user)})

        own = self.incidents.create(investigator, {"title": "Assigned case", "category": "Other", "description": "Scoped test", "occurrence_date": "2026-01-04", "assigned_investigator": "Someone Else"})
        rows = self.incidents.list(investigator)
        self.assertEqual([r["incident_code"] for r in rows], [own])
        self.assertEqual(rows[0]["assigned_investigator"], "Invest User")
        self.incidents.update(investigator, rows[0]["id"], {**rows[0], "assigned_investigator": "Hijack Attempt"})
        self.assertEqual(self.incidents.list(investigator)[0]["assigned_investigator"], "Invest User")
        self.assertEqual(DashboardService(self.db).summary(investigator)["incidents"], 1)

    def test_corrupt_backup_rejected(self):
        bad = self.root / "not-a-database.sqlite3"
        bad.write_text("not sqlite", encoding="utf-8")
        self.assertFalse(validate_backup(bad))
        with self.assertRaises(ValueError):
            restore_backup(bad, self.db.path, backup_dir=self.root / "backups")


if __name__ == "__main__":
    unittest.main()
