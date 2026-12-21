"""CaseLattice desktop application entry point."""
import logging
from logging.handlers import RotatingFileHandler
import sys
from PySide6.QtWidgets import QApplication
from config import APP_NAME, LOG_DIR
from ui.main_window import CaseLatticeApp

_handler = RotatingFileHandler(LOG_DIR / "caselattice.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
logging.basicConfig(level=logging.INFO, handlers=[_handler])


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    window = CaseLatticeApp()
    if window.isVisible():
        sys.exit(app.exec())


if __name__ == "__main__":
    main()
