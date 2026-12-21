import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog, QLabel

from database.db_manager import Database
from ui.main_window import CaseLatticeApp, LoginDialog
from services.demo_workspace import open_demo_workspace


class QtScreenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_every_screen_builds_and_replaces_previous_screen(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Database(Path(temp_dir) / "qt-test.sqlite3")
            with patch.object(LoginDialog, "exec", return_value=QDialog.DialogCode.Rejected):
                window = CaseLatticeApp(database=database)

            window.user = {"id": "qt-test-id", "username": "qt-test", "full_name": "UI Test", "role": "ADMIN"}
            window._build_shell()
            try:
                for page_name in [*window.PAGES, "Global Search"]:
                    with self.subTest(page=page_name):
                        window.show_page(page_name)
                        self.assertEqual(window.page_title.text(), page_name)
                        self.assertEqual(window.stack.count(), 1)
                        self.assertIsNotNone(window.stack.currentWidget())
                        self.app.processEvents()
                window.toggle_theme()
                self.assertEqual(window.theme_mode, "light")
                with database.session() as connection:
                    self.assertEqual(connection.execute("SELECT value FROM settings WHERE key='ui_theme'").fetchone()[0], "light")
            finally:
                window.close()

    def test_login_can_open_isolated_demo_workspace(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            normal_db = Database(root / "normal.sqlite3")
            demo_db, _ = open_demo_workspace(root / "demo" / "caselattice_demo.sqlite3")

            def choose_demo(dialog):
                dialog.demo_mode = True
                return QDialog.DialogCode.Accepted

            with patch("ui.main_window.open_demo_workspace", return_value=(demo_db, {
                "id": "demo-user", "username": "demo-analyst", "full_name": "Jordan Lee (Demo)", "role": "ADMIN"
            })), patch.object(LoginDialog, "exec", choose_demo):
                window = CaseLatticeApp(database=normal_db)
            try:
                self.assertTrue(window.demo_mode)
                self.assertEqual(window.db.path, demo_db.path)
                self.assertFalse(window.nav["Settings"].isEnabled())
                self.assertIsNotNone(window.findChild(QLabel, "demoBadge"))
                self.assertIn("DEMO DATA · ISOLATED", window.status.text())
                self.assertEqual(window.stack.count(), 1)
            finally:
                window.close()


if __name__ == "__main__":
    unittest.main()
