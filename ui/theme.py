"""CaseLattice Qt palette and application-wide styles."""
BG = "#0A0F1B"
SIDEBAR = "#101827"
CARD = "#151F31"
ACCENT = "#4C8DFF"
CYAN = "#21B7D5"
SUCCESS = "#2BC784"
WARNING = "#F5AD45"
DANGER = "#E85C67"
TEXT = "#F3F6FB"
MUTED = "#9AA9BD"
BORDER = "#26354B"
FONT_FAMILY = "Inter"

STYLESHEET = f"""
QWidget {{ background: {BG}; color: {TEXT}; font-family: 'Segoe UI'; font-size: 10pt; }}
QMainWindow {{ background: {BG}; }}
QFrame#sidebar {{ background: {SIDEBAR}; border-right: 1px solid {BORDER}; }}
QFrame#mainArea {{ background: {BG}; }}
QLabel#brand {{ font-size: 21pt; font-weight: 700; color: {TEXT}; padding: 3px 8px; }}
QLabel#loginLogo {{ font-size: 25pt; font-weight: 700; color: {TEXT}; }}
QLabel#strapline {{ color: {MUTED}; font-size: 8pt; font-weight: 700; letter-spacing: 1px; }}
QLabel#pageTitle {{ font-size: 23pt; font-weight: 650; }}
QLabel#sectionTitle {{ font-size: 13pt; font-weight: 650; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#statValue {{ font-size: 25pt; font-weight: 700; color: {TEXT}; }}
QLabel#statusBar {{ color: {MUTED}; padding: 8px 10px; border-top: 1px solid {BORDER}; }}
QLabel#demoBadge {{ color: {TEXT}; background: #1D5F52; border: 1px solid #2C8873; border-radius: 5px; padding: 6px 9px; font-size: 8pt; font-weight: 700; }}
QFrame#statCard, QFrame#card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 10px; }}
QFrame#statCard {{ padding: 8px; }}
QFrame#chartTrack {{ background: {ACCENT}; border-radius: 4px; }}
QPushButton {{ background: #1C2940; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 6px; padding: 8px 13px; }}
QPushButton:hover {{ background: #263955; border-color: #3A5274; }}
QPushButton:pressed {{ background: #162238; }}
QPushButton:disabled {{ color: #66758B; background: #141B28; border-color: #202B3C; }}
QPushButton#primaryButton {{ background: {ACCENT}; border-color: {ACCENT}; font-weight: 650; padding: 10px 16px; }}
QPushButton#primaryButton:hover {{ background: #3679EC; }}
QPushButton#navButton {{ text-align: left; background: transparent; border: 0; padding: 10px 12px; color: {MUTED}; }}
QPushButton#navButton:hover {{ color: {TEXT}; background: #1A2639; }}
QPushButton#navButton:checked {{ color: {TEXT}; background: #203B63; border-left: 3px solid {ACCENT}; font-weight: 650; }}
QPushButton#logoutButton {{ text-align: left; background: transparent; border: 0; color: {MUTED}; }}
QLineEdit, QPlainTextEdit, QComboBox {{ background: #0F1726; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 6px; padding: 8px 10px; selection-background-color: {ACCENT}; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {CARD}; color: {TEXT}; selection-background-color: {ACCENT}; border: 1px solid {BORDER}; }}
QCheckBox {{ color: {MUTED}; spacing: 8px; }}
QTableWidget {{ background: {CARD}; alternate-background-color: #182438; gridline-color: {BORDER}; border: 1px solid {BORDER}; border-radius: 7px; selection-background-color: #274A79; selection-color: {TEXT}; }}
QHeaderView::section {{ background: #1B2940; color: {MUTED}; font-weight: 650; padding: 8px; border: 0; border-right: 1px solid {BORDER}; border-bottom: 1px solid {BORDER}; }}
QTableWidget::item {{ padding: 5px; }}
QScrollBar:vertical {{ background: {BG}; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #34445B; border-radius: 5px; min-height: 25px; }}
QScrollBar:horizontal {{ background: {BG}; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: #34445B; border-radius: 5px; min-width: 25px; }}
QDialog {{ background: {BG}; }}
QDialogButtonBox QPushButton {{ min-width: 90px; }}
"""

# Keep the light palette aligned with the dark palette by mapping each shared
# surface/foreground color. This gives both modes the same component styling.
_LIGHT_COLORS = {
    "#0A0F1B": "#F4F7FB", "#101827": "#FFFFFF", "#151F31": "#FFFFFF",
    "#4C8DFF": "#2563EB", "#21B7D5": "#0786A0", "#2BC784": "#138A58",
    "#F5AD45": "#B56A00", "#E85C67": "#C83242", "#F3F6FB": "#172033",
    "#9AA9BD": "#596579", "#26354B": "#D5DCE7", "#1C2940": "#E9EEF5",
    "#263955": "#DCE5F1", "#162238": "#D2DCE9", "#141B28": "#EEF1F5",
    "#202B3C": "#D5DCE7", "#3679EC": "#1D4ED8", "#1A2639": "#E8EEF7",
    "#203B63": "#DCE9FF", "#0F1726": "#FFFFFF", "#182438": "#F4F7FB",
    "#274A79": "#BBD2F7", "#1B2940": "#E9EEF5", "#34445B": "#B8C3D2",
}


def stylesheet_for(mode: str) -> str:
    """Return the application stylesheet for dark or light mode."""
    if mode.lower() != "light":
        result = STYLESHEET
    else:
        result = STYLESHEET
        for dark, light in _LIGHT_COLORS.items():
            result = result.replace(dark, light)
    result = result.replace("'Segoe UI'", f"'{FONT_FAMILY}'")
    return result
