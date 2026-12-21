"""CaseLattice desktop application entry point."""
import logging
import os
from logging.handlers import RotatingFileHandler
import sys
from PySide6.QtWidgets import QApplication
from config import APP_NAME, LOG_DIR
from ui.main_window import CaseLatticeApp

_handler = RotatingFileHandler(LOG_DIR / "caselattice.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
logging.basicConfig(level=logging.INFO, handlers=[_handler, logging.StreamHandler(sys.stdout)])


def main() -> None:
    logging.getLogger("caselattice.startup").info(
        "Starting desktop (public_demo=%s, display=%s)",
        os.getenv("CASE_LATTICE_PUBLIC_DEMO", "0").strip() == "1",
        os.getenv("DISPLAY", ""),
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    window = CaseLatticeApp()
    if window.isVisible():
        logging.getLogger("caselattice.startup").info("CaseLattice main window is visible")
        sys.exit(app.exec())
    logging.getLogger("caselattice.startup").error("CaseLattice main window did not become visible")
    sys.exit(1)


if __name__ == "__main__":
    main()
