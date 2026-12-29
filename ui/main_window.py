"""PySide6 desktop interface for CaseLattice."""
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QSize
from PySide6.QtGui import QFontDatabase, QIcon
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
    QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from config import APP_VERSION, DB_PATH, REPORTS_DIR
from database.backup import create_backup, restore_backup
from database.db_manager import Database
from modules.activity_logs import ActivityService
from modules.authentication import AuthenticationService
from modules.dashboard import DashboardService
from modules.evidence import CATEGORIES as EVIDENCE_CATEGORIES, EvidenceService
from modules.incidents import CATEGORIES as INCIDENT_CATEGORIES, PRIORITIES, STATUSES, IncidentService
from modules.people import ROLES as PEOPLE_ROLES, PeopleService
from modules.timeline import CATEGORIES as EVENT_CATEGORIES, TimelineService
from services.audit import record
from services.demo_workspace import DEMO_DB_PATH, DEMO_EVIDENCE_DIR, open_demo_workspace
from services.report_generator import generate_incident_pdf
from services.search import global_search
from ui import theme

logger = logging.getLogger("caselattice.ui")


class RecordDialog(QDialog):
    """Compact, validated data-entry dialog."""
    def __init__(self, parent, title, fields):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(510)
        self.values = {}
        layout = QVBoxLayout(self)
        form = QFormLayout(); form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        for key, kind, default in fields:
            if isinstance(kind, (tuple, list)):
                widget = QComboBox(); widget.addItems([str(x) for x in kind])
                if default is not None: widget.setCurrentText(str(default))
            elif kind == "text":
                widget = QPlainTextEdit(); widget.setPlainText(str(default or "")); widget.setMinimumHeight(85)
            elif kind == "password":
                widget = QLineEdit(); widget.setEchoMode(QLineEdit.EchoMode.Password); widget.setText(str(default or ""))
            else:
                widget = QLineEdit(); widget.setText(str(default or ""))
            self.values[key] = widget
            form.addRow(key.replace("_", " ").title(), widget)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); layout.addWidget(buttons)

    def data(self):
        result = {}
        for key, widget in self.values.items():
            if isinstance(widget, QComboBox): result[key] = widget.currentText().strip()
            elif isinstance(widget, QPlainTextEdit): result[key] = widget.toPlainText().strip()
            else: result[key] = widget.text().strip()
        return result


class LoginDialog(QDialog):
    def __init__(self, auth, parent=None):
        super().__init__(parent)
        self.auth = auth; self.user = None; self.demo_mode = False; self.first_run = not auth.has_users()
        self.setWindowTitle("CaseLattice · Secure sign in"); self.setFixedWidth(460)
        layout = QVBoxLayout(self); layout.setContentsMargins(30, 28, 30, 26); layout.setSpacing(10)
        logo = QLabel("CaseLattice"); logo.setObjectName("loginLogo"); layout.addWidget(logo)
        subtitle = QLabel("Create the local administrator account" if self.first_run else "Sign in to your investigation workspace")
        subtitle.setObjectName("muted"); layout.addWidget(subtitle); layout.addSpacing(8)
        self.fields = {}
        labels = (["full_name", "username", "password", "confirm_password"] if self.first_run else ["username", "password"])
        for key in labels:
            entry = QLineEdit(); entry.setPlaceholderText(key.replace("_", " ").title())
            if "password" in key: entry.setEchoMode(QLineEdit.EchoMode.Password)
            layout.addWidget(entry); self.fields[key] = entry
        if not self.first_run:
            reveal = QCheckBox("Show password")
            reveal.toggled.connect(lambda checked: self.fields["password"].setEchoMode(QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password))
            layout.addWidget(reveal)
        button = QPushButton("Create administrator" if self.first_run else "Sign in")
        button.setObjectName("primaryButton"); button.clicked.connect(self.submit); layout.addSpacing(8); layout.addWidget(button)
        demo_button = QPushButton("Explore demo workspace")
        demo_button.setToolTip("Open fictional sample records in a database separate from your workspace.")
        demo_button.clicked.connect(self.open_demo); layout.addWidget(demo_button)
        demo_note = QLabel("Fictional sample data · stored separately from your records")
        demo_note.setObjectName("muted"); demo_note.setWordWrap(True); layout.addWidget(demo_note)
        self.fields[labels[-1]].returnPressed.connect(self.submit)

    def open_demo(self):
        self.demo_mode = True
        self.accept()

    def submit(self):
        try:
            if self.first_run:
                if self.fields["password"].text() != self.fields["confirm_password"].text():
                    raise ValueError("The passwords do not match.")
                self.auth.create_first_admin(self.fields["username"].text(), self.fields["full_name"].text(), self.fields["password"].text())
                QMessageBox.information(self, "Administrator created", "Your local administrator account is ready. Sign in with it.")
                self.accept(); return
            self.user = self.auth.login(self.fields["username"].text(), self.fields["password"].text())
            if not self.user: raise ValueError("Username or password is incorrect.")
            self.accept()
        except (ValueError, PermissionError) as exc: QMessageBox.warning(self, "Sign in", str(exc))
        except Exception:
            logger.exception("Authentication dialog failed")
            QMessageBox.critical(self, "Sign in", "CaseLattice could not complete that action. Check the local application log.")


class CaseLatticeApp(QMainWindow):
    PAGES = ["Dashboard", "Incidents", "Evidence Vault", "Investigation Timeline",
             "People and Witnesses", "Activity Logs", "Reports", "Settings", "About CaseLattice"]

    def __init__(self, database=None):
        super().__init__()
        self.setWindowTitle(f"CaseLattice · Digital Incident Investigation | v{APP_VERSION}")
        self.resize(1280, 820); self.setMinimumSize(980, 650)
        self.public_demo = os.getenv("CASE_LATTICE_PUBLIC_DEMO", "0").strip() == "1"
        self.demo_mode = False
        self.user = None
        if self.public_demo:
            public_database, public_user = open_demo_workspace()
            self.demo_mode = True
            self._bind_database(public_database)
            self.user = {**public_user, "role": "VIEWER"}
        else:
            self._bind_database(database or Database())
        self.theme_mode = self._load_theme_mode()
        font_path = Path(__file__).resolve().parent.parent / "assets" / "fonts" / "Inter.ttf"
        if font_path.exists():
            font_id = QFontDatabase.addApplicationFont(str(font_path))
            if font_id >= 0:
                theme.FONT_FAMILY = QFontDatabase.applicationFontFamilies(font_id)[0]
        QApplication.instance().setStyleSheet(theme.stylesheet_for(self.theme_mode))
        if self.user is None:
            self._build_login()
        else:
            self.setWindowTitle(f"CaseLattice · Public demo | v{APP_VERSION}")
            self._build_shell(); self.show_page("Dashboard"); self.showMaximized()
        self.clock = QTimer(self); self.clock.timeout.connect(self._update_status)
        if self.user is not None:
            self.clock.start(30000 if self.public_demo else 1000)

    def _build_login(self):
        # Give Qt a visible owner before running the modal login/setup dialog.
        if not self.isVisible():
            super().show()
        dialog = LoginDialog(self.auth, self)
        result = dialog.exec()
        if result == QDialog.DialogCode.Accepted and dialog.demo_mode:
            try:
                database, user = open_demo_workspace()
                self.demo_mode = True
                self._bind_database(database)
                self.user = user
                self.setWindowTitle(f"CaseLattice · Demonstration workspace | v{APP_VERSION}")
                self._build_shell(); self.show_page("Dashboard"); self.show()
            except Exception:
                logger.exception("Could not open the isolated demo workspace")
                QMessageBox.critical(self, "Demo workspace", "CaseLattice could not prepare its fictional demo data. Check the application log.")
                self._bind_database(Database(DB_PATH))
                self._build_login()
        elif result == QDialog.DialogCode.Accepted and dialog.user:
            self.user = dialog.user; self._build_shell(); self.show_page("Dashboard"); self.show()
        elif result == QDialog.DialogCode.Accepted:
            # First-run setup created the admin; reopen to sign in.
            self._build_login()
        else:
            self.close()

    def _bind_database(self, database):
        self.db = database
        self.auth = AuthenticationService(self.db)
        evidence_dir = DEMO_EVIDENCE_DIR if getattr(self, "demo_mode", False) and self.db.path == DEMO_DB_PATH else None
        self.incidents = IncidentService(self.db)
        self.evidence = EvidenceService(self.db, storage_dir=evidence_dir)
        self.people = PeopleService(self.db)
        self.timeline = TimelineService(self.db)
        self.activities = ActivityService(self.db)
        self.dashboard = DashboardService(self.db)

    def _build_shell(self):
        central = QWidget(); self.setCentralWidget(central)
        root = QHBoxLayout(central); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)
        sidebar = QFrame(); sidebar.setObjectName("sidebar"); sidebar.setFixedWidth(248)
        side = QVBoxLayout(sidebar); side.setContentsMargins(16, 22, 16, 16); side.setSpacing(5)
        logo = QLabel("CaseLattice"); logo.setObjectName("brand"); side.addWidget(logo)
        strap = QLabel("INVESTIGATION MANAGEMENT"); strap.setObjectName("strapline"); side.addWidget(strap); side.addSpacing(23)
        self.nav = {}
        nav_icons = {"Dashboard": "files", "Incidents": "folder-open", "Evidence Vault": "shield-check",
                     "Investigation Timeline": "clock-3", "People and Witnesses": "users",
                     "Activity Logs": "files", "Reports": "files", "Settings": "settings-2", "About CaseLattice": "shield-check"}
        icon_dir = Path(__file__).resolve().parent.parent / "assets" / "icons"
        for name in self.PAGES:
            button = QPushButton(name); button.setObjectName("navButton"); button.setCheckable(True)
            icon_path = icon_dir / f"{nav_icons[name]}.svg"
            if icon_path.exists():
                button.setIcon(QIcon(str(icon_path))); button.setIconSize(QSize(18, 18))
            button.clicked.connect(lambda checked=False, page=name: self.show_page(page))
            if not self.public_demo and (
                (name == "Activity Logs" and self.user["role"] != "ADMIN")
                or (name == "Settings" and (self.user["role"] != "ADMIN" or self.demo_mode))
                or (name == "Reports" and self.user["role"] == "VIEWER")
            ):
                button.setEnabled(False)
            side.addWidget(button); self.nav[name] = button
        side.addStretch(1)
        side.addWidget(self._label("LOCAL WORKSPACE", "strapline"))
        side.addWidget(QLabel(f"{self.user['full_name']} · {self.user['role']}"))
        if not self.public_demo:
            logout = QPushButton("Log out"); logout.setObjectName("logoutButton"); logout.clicked.connect(self.logout); side.addWidget(logout)
        root.addWidget(sidebar)
        main = QWidget(); main.setObjectName("mainArea"); body = QVBoxLayout(main); body.setContentsMargins(28, 22, 28, 14); body.setSpacing(14)
        bar = QHBoxLayout(); self.page_title = QLabel(); self.page_title.setObjectName("pageTitle"); bar.addWidget(self.page_title); bar.addStretch(1)
        if self.demo_mode:
            badge = QLabel("DEMO · FICTIONAL DATA"); badge.setObjectName("demoBadge")
            badge.setToolTip(f"This workspace is isolated at {DEMO_DB_PATH}")
            bar.addWidget(badge)
        self.global_query = QLineEdit(); self.global_query.setPlaceholderText("Search incidents, evidence, people…"); self.global_query.setMaximumWidth(360); self.global_query.returnPressed.connect(self.open_search)
        search = QPushButton("Search"); search.clicked.connect(self.open_search); bar.addWidget(self.global_query); bar.addWidget(search)
        self.theme_button = QPushButton(); self.theme_button.clicked.connect(self.toggle_theme)
        bar.addWidget(self.theme_button); self._update_theme_button()
        body.addLayout(bar)
        self.stack = QStackedWidget(); body.addWidget(self.stack, 1)
        self.status = QLabel(); self.status.setObjectName("statusBar"); body.addWidget(self.status)
        root.addWidget(main, 1); self._update_status()

    def show_page(self, name):
        if not self.public_demo:
            if name == "Activity Logs" and self.user["role"] != "ADMIN":
                QMessageBox.warning(self, "Permission denied", "Only administrators can view activity logs.")
                return
            if name == "Settings" and (self.user["role"] != "ADMIN" or self.demo_mode):
                QMessageBox.warning(self, "Unavailable", "Settings are restricted to administrators outside demo mode.")
                return
            if name == "Reports" and self.user["role"] == "VIEWER":
                QMessageBox.warning(self, "Permission denied", "Viewer accounts cannot generate reports.")
                return
        self.page_title.setText(name)
        for label, button in self.nav.items(): button.setChecked(label == name)
        while self.stack.count():
            old = self.stack.widget(0)
            self.stack.removeWidget(old)
            old.deleteLater()
        page = self._build_page(name); self.stack.addWidget(page); self.stack.setCurrentWidget(page)

    def _page(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(12)
        return page, layout

    def _load_theme_mode(self):
        try:
            with self.db.session() as connection:
                row = connection.execute("SELECT value FROM settings WHERE key=?", ("ui_theme",)).fetchone()
            return "light" if row and row[0] == "light" else "dark"
        except Exception:
            return "dark"

    def _update_theme_button(self):
        if hasattr(self, "theme_button"):
            self.theme_button.setText("☀ Light" if self.theme_mode == "dark" else "☾ Dark")
            self.theme_button.setToolTip("Switch to the light theme" if self.theme_mode == "dark" else "Switch to the dark theme")

    def toggle_theme(self):
        self.theme_mode = "light" if self.theme_mode == "dark" else "dark"
        QApplication.instance().setStyleSheet(theme.stylesheet_for(self.theme_mode))
        if not self.public_demo:
            with self.db.session() as connection:
                connection.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", ("ui_theme", self.theme_mode))
        self._update_theme_button()

    def _build_page(self, name):
        method = {"Dashboard": self._dashboard_page, "Incidents": self._incident_page,
                  "Evidence Vault": self._evidence_page, "Investigation Timeline": self._timeline_page,
                  "People and Witnesses": self._people_page, "Activity Logs": self._activity_page,
                  "Reports": self._report_page, "Settings": self._settings_page,
                  "Global Search": self._search_page}.get(name)
        return method() if method else self._about_page()

    def _button(self, text, callback, primary=False):
        button = QPushButton(text)
        if primary: button.setObjectName("primaryButton")
        button.clicked.connect(callback); return button

    @staticmethod
    def _label(text, object_name=None):
        label=QLabel(text)
        if object_name:label.setObjectName(object_name)
        return label

    def _table(self, parent, columns, rows, id_key="id"):
        table = QTableWidget(len(rows), len(columns), parent); table.setHorizontalHeaderLabels([x.replace("_", " ").title() for x in columns])
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows); table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers); table.setAlternatingRowColors(True); table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setStretchLastSection(True)
        for r,row in enumerate(rows):
            item_id = row.get(id_key, "")
            for c,key in enumerate(columns):
                raw = row.get(key)
                text = "—" if raw in (None, "") else str(raw)
                cell = QTableWidgetItem(text); cell.setData(Qt.ItemDataRole.UserRole, item_id); table.setItem(r,c,cell)
        return table

    def _selected_id(self, table):
        row = table.currentRow()
        return table.item(row, 0).data(Qt.ItemDataRole.UserRole) if row >= 0 and table.item(row, 0) else None

    def _dialog(self, title, fields, callback):
        dialog = RecordDialog(self, title, fields)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try: callback(dialog.data())
            except (ValueError, PermissionError) as exc: QMessageBox.warning(self, "Could not save", str(exc))
            except Exception:
                logger.exception("Save failed")
                QMessageBox.critical(self, "Could not save", "CaseLattice could not save that record. Check the local log for details.")

    def _filter_bar(self, layout, placeholder, callback, action=None, action_text="Add"):
        row = QHBoxLayout(); search = QLineEdit(); search.setPlaceholderText(placeholder); search.returnPressed.connect(lambda: callback(search.text())); row.addWidget(search, 1)
        row.addWidget(self._button("Search", lambda: callback(search.text())))
        if action: row.addStretch(1); row.addWidget(self._button(action_text, action, True))
        layout.addLayout(row); return search

    def _dashboard_page(self):
        page, layout = self._page(); data = self.dashboard.summary(self.user)
        cards = QHBoxLayout()
        for label,key in (("Total incidents","incidents"),("Open investigations","open"),("Resolved / closed","closed"),("Evidence records","evidence"),("People","people"),("Activities","activity_count")):
            card=QFrame(); card.setObjectName("statCard"); box=QVBoxLayout(card); title=QLabel(label.upper()); title.setObjectName("muted"); value=QLabel(str(data[key])); value.setObjectName("statValue"); box.addWidget(title);box.addWidget(value);cards.addWidget(card)
        layout.addLayout(cards)
        recent = QFrame(); recent.setObjectName("card"); box=QVBoxLayout(recent); box.addWidget(self._label("Recent incidents","sectionTitle"));box.addWidget(self._table(recent,("incident_code","title","category","reported_at","status"),data["recent"],"incident_code"));layout.addWidget(recent,1)
        bottom=QHBoxLayout(); cats=QFrame();cats.setObjectName("card");cl=QVBoxLayout(cats);cl.addWidget(self._label("Incident categories","sectionTitle"))
        max_count = max((item["count"] for item in data["categories"]), default=1) or 1
        for item in data["categories"]:
            row=QHBoxLayout();row.addWidget(QLabel(item["category"]))
            track=QHBoxLayout();track.setContentsMargins(0,0,0,0)
            bar=QFrame();bar.setObjectName("chartTrack");bar.setFixedHeight(10)
            bar.setFixedWidth(max(12, int(240 * item["count"] / max_count)))
            track.addWidget(bar);track.addStretch(1)
            row.addLayout(track,1);row.addWidget(QLabel(str(item["count"])));cl.addLayout(row)
        if not data["categories"]:cl.addWidget(QLabel("No incidents recorded yet."))
        bottom.addWidget(cats,1); activity=QFrame();activity.setObjectName("card");al=QVBoxLayout(activity);al.addWidget(self._label("Recent activity","sectionTitle"))
        for item in data["activities"][:5]: al.addWidget(QLabel(f"{item['timestamp'][:16]} · {item['action_type']}\n{item['description']}"))
        if not data["activities"]:al.addWidget(QLabel("No recorded activity."))
        bottom.addWidget(activity,1);layout.addLayout(bottom);return page

    def _incident_page(self):
        page,layout=self._page(); holder=QVBoxLayout(); layout.addLayout(holder)
        def add():
            fields=[("title","entry",""),("category",INCIDENT_CATEGORIES,INCIDENT_CATEGORIES[0]),("description","text",""),("location","entry",""),("occurrence_date","entry",datetime.now().strftime("%Y-%m-%d")),("occurrence_time","entry",""),("reporting_person","entry",""),("assigned_investigator","entry",""),("priority",PRIORITIES,"Medium"),("status",STATUSES,"Reported"),("notes","text","")]
            self._dialog("Create incident",fields,lambda d:(self.incidents.create(self.user,d),refresh()))
        def refresh(query="",status="All",category="All",priority="All",date_from="",date_to=""):
            self._clear(holder);self._filter_bar(holder,"Search incidents…",lambda q:refresh(q,status,category,priority,date_from,date_to),add,"Create incident")
            filters=QHBoxLayout(); picks=[]
            for choices,current in [(("All",)+STATUSES,status),(("All",)+INCIDENT_CATEGORIES,category),(("All",)+PRIORITIES,priority)]:
                cb=QComboBox();cb.addItems(choices);cb.setCurrentText(current);filters.addWidget(cb);picks.append(cb)
            start=QLineEdit(date_from);start.setPlaceholderText("From YYYY-MM-DD");end=QLineEdit(date_to);end.setPlaceholderText("To YYYY-MM-DD");filters.addWidget(start);filters.addWidget(end)
            filters.addWidget(self._button("Apply filters",lambda:refresh(query,picks[0].currentText(),picks[1].currentText(),picks[2].currentText(),start.text(),end.text())))
            holder.addLayout(filters)
            rows=self.incidents.list(self.user,query,*[x.currentText() for x in picks],start.text(),end.text());table=self._table(page,("incident_code","title","category","occurrence_date","priority","status"),rows);holder.addWidget(table,1)
            actions=QHBoxLayout();actions.addStretch(1)
            def selected():
                rid=self._selected_id(table)
                if not rid:QMessageBox.information(self,"Select incident","Choose a row first.")
                return rid
            def status_edit():
                rid=selected()
                if rid:
                    cb=QComboBox();cb.addItems(STATUSES);d=QDialog(self);d.setWindowTitle("Change status");l=QVBoxLayout(d);l.addWidget(cb);b=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel);b.accepted.connect(d.accept);b.rejected.connect(d.reject);l.addWidget(b)
                    if d.exec()==QDialog.DialogCode.Accepted:
                        try:
                            self.incidents.change_status(self.user,rid,cb.currentText())
                            refresh(query,status,category,priority,date_from,date_to)
                        except (ValueError, PermissionError) as exc:
                            QMessageBox.warning(self, "Could not update status", str(exc))
            actions.addWidget(self._button("Change status",status_edit))
            def edit():
                rid=selected();row=next((x for x in rows if x["id"]==rid),None)
                if row:self._dialog("Edit incident",[(k,"text" if k in ("description","notes") else (INCIDENT_CATEGORIES if k=="category" else PRIORITIES if k=="priority" else STATUSES if k=="status" else "entry"),row.get(k,"")) for k in ("title","category","description","location","occurrence_date","occurrence_time","reporting_person","assigned_investigator","priority","status","notes")],lambda d:(self.incidents.update(self.user,rid,d),refresh(query,status,category,priority,date_from,date_to)))
            actions.addWidget(self._button("Edit",edit))
            if self.user["role"]=="ADMIN":
                def archive():
                    rid=selected()
                    if rid and QMessageBox.question(self,"Archive incident?","Linked records and audit history will be retained.")==QMessageBox.StandardButton.Yes:self.incidents.delete(self.user,rid);refresh(query,status,category,priority,date_from,date_to)
                actions.addWidget(self._button("Archive",archive))
            holder.addLayout(actions)
        refresh();return page

    def _incident_choices(self):
        rows=self.incidents.list(self.user)
        return [(f"{x['incident_code']} · {x['title']}",x["id"]) for x in rows]

    def _evidence_page(self):
        page,layout=self._page();holder=QVBoxLayout();layout.addLayout(holder)
        def add():
            choices=self._incident_choices()
            if not choices:QMessageBox.information(self,"No incidents","Create an incident first.");return
            fields=[("title","entry",""),("incident_id",[x[0] for x in choices],choices[0][0]),("category",EVIDENCE_CATEGORIES,EVIDENCE_CATEGORIES[0]),("description","text",""),("collected_by","entry",self.user["full_name"])]
            def save(d):
                d["incident_id"]=dict((label,rid) for label,rid in choices)[d["incident_id"]]
                source,_=QFileDialog.getOpenFileName(self,"Attach evidence file (optional)","","All files (*.*)")
                self.evidence.create(self.user,d,source or None);refresh()
            self._dialog("Register evidence",fields,save)
        def refresh(query="",category="All",incident="All"):
            self._clear(holder);self._filter_bar(holder,"Search evidence…",lambda q:refresh(q,category,incident),add,"Register evidence")
            filters=QHBoxLayout();cat=QComboBox();cat.addItems(("All",)+EVIDENCE_CATEGORIES);cat.setCurrentText(category);filters.addWidget(cat)
            choices=self._incident_choices();labels={rid:label for label,rid in choices};reverse={v:k for k,v in labels.items()};inc=QComboBox();inc.addItem("All");inc.addItems(list(labels.values()));inc.setCurrentText("All" if incident=="All" else labels.get(incident,"All"));filters.addWidget(inc);filters.addWidget(self._button("Apply filters",lambda:refresh(query,cat.currentText(),reverse.get(inc.currentText(),"All"))));holder.addLayout(filters)
            rows=self.evidence.list(self.user,query,incident,category);table=self._table(page,("evidence_code","incident_code","title","category","status"),rows)
            def get_row():
                rid=self._selected_id(table);return next((x for x in rows if x["id"]==rid),None)
            workbench=QHBoxLayout();workbench.addWidget(table, 1)
            inspector=QFrame();inspector.setObjectName("card");inspector.setMinimumWidth(245);inspector.setMaximumWidth(310)
            details=QVBoxLayout(inspector);details.setContentsMargins(16,16,16,16);details.setSpacing(10)
            details.addWidget(self._label("Evidence details", "sectionTitle"))
            detail_title=QLabel("Select an evidence record to inspect its details.");detail_title.setWordWrap(True);details.addWidget(detail_title)
            detail_status=self._label("Integrity status · Not checked", "muted");detail_status.setWordWrap(True);details.addWidget(detail_status)
            hash_label=QLabel("SHA-256\nNot available");hash_label.setWordWrap(True);hash_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse);details.addWidget(hash_label)
            detail_description=QLabel("");detail_description.setWordWrap(True);details.addWidget(detail_description)
            details.addStretch(1);workbench.addWidget(inspector);holder.addLayout(workbench,1)
            def show_selected_details():
                row=get_row()
                if not row:
                    detail_title.setText("Select an evidence record to inspect its details.");detail_status.setText("Integrity status · Not checked")
                    hash_label.setText("SHA-256\nNot available");detail_description.setText("");return
                detail_title.setText(f"{row['evidence_code']} · {row['title']}")
                detail_status.setText(f"{row['status']} · Collected by {row['collected_by'] or 'Unspecified'}")
                hash_label.setText(f"SHA-256\n{row['sha256'] or 'No file attached'}")
                detail_description.setText(row["description"] or "No description provided.")
            table.itemSelectionChanged.connect(show_selected_details)
            actions=QHBoxLayout();actions.addStretch(1)
            actions.addWidget(self._button("View details",lambda:self._show_details("Evidence details",get_row()) if get_row() else QMessageBox.information(self,"Select evidence","Choose a row first.")))
            def verify():
                row=get_row()
                if row:
                    try:
                        result=self.evidence.verify(self.user,row["id"])
                        QMessageBox.information(self,"Integrity result",result+"\nA matching hash does not independently prove authenticity or chain of custody.")
                        refresh(query,category,incident)
                    except (ValueError, PermissionError) as exc:
                        QMessageBox.warning(self,"Could not verify",str(exc))
                else:QMessageBox.information(self,"Select evidence","Choose a row first.")
            actions.addWidget(self._button("Verify integrity",verify))
            def edit():
                row=get_row()
                if row:self._dialog("Edit evidence description",[("description","text",row["description"])],lambda d:(self.evidence.update_description(self.user,row["id"],d["description"]),refresh(query,category,incident)))
                else:QMessageBox.information(self,"Select evidence","Choose a row first.")
            actions.addWidget(self._button("Edit description",edit));holder.addLayout(actions)
        refresh();return page

    def _timeline_page(self):
        page,layout=self._page();holder=QVBoxLayout();layout.addLayout(holder)
        def add():
            choices=self._incident_choices()
            if not choices:QMessageBox.information(self,"No incidents","Create an incident first.");return
            def save(d):d["incident_id"]=dict((label,rid) for label,rid in choices)[d["incident_id"]];self.timeline.create(self.user,d);refresh()
            self._dialog("Add investigation event",[("incident_id",[x[0] for x in choices],choices[0][0]),("title","entry",""),("description","text",""),("event_at","entry",datetime.now(timezone.utc).isoformat(timespec="seconds")),("category",EVENT_CATEGORIES,EVENT_CATEGORIES[0])],save)
        def refresh(query=""):
            self._clear(holder);self._filter_bar(holder,"Search timeline…",refresh,add,"Add event");rows=self.timeline.list(self.user,query=query);table=self._table(page,("event_at","incident_code","title","category","recorded_by","created_at","description"),rows);holder.addWidget(table,1)
            actions=QHBoxLayout();actions.addStretch(1)
            def edit():
                rid=self._selected_id(table);row=next((x for x in rows if x["id"]==rid),None)
                if row:self._dialog("Edit timeline event",[("title","entry",row["title"]),("description","text",row["description"]),("event_at","entry",row["event_at"]),("category",EVENT_CATEGORIES,row["category"])],lambda d:(self.timeline.update(self.user,rid,d),refresh(query)))
                else:QMessageBox.information(self,"Select event","Choose an event first.")
            actions.addWidget(self._button("View details",lambda:self._show_details("Timeline event",next((x for x in rows if x["id"]==self._selected_id(table)),{})) if self._selected_id(table) else QMessageBox.information(self,"Select event","Choose an event first.")))
            actions.addWidget(self._button("Edit event",edit));holder.addLayout(actions)
        refresh();return page

    def _people_page(self):
        page,layout=self._page();holder=QVBoxLayout();layout.addLayout(holder)
        def add():
            choices=[("Unassigned",None)]+self._incident_choices()
            def save(d):d["incident_id"]=dict(choices)[d["incident_id"]];self.people.create(self.user,d);refresh()
            self._dialog("Register associated person",[("full_name","entry",""),("role",PEOPLE_ROLES,PEOPLE_ROLES[0]),("incident_id",[x[0] for x in choices],choices[0][0]),("contact_info","entry",""),("notes","text","")],save)
        def refresh(query=""):
            self._clear(holder);self._filter_bar(holder,"Search people…",refresh,add,"Add person");rows=self.people.list(self.user,query);table=self._table(page,("full_name","role","incident_code","contact_info","registered_at"),rows);holder.addWidget(table,1)
            actions=QHBoxLayout();actions.addStretch(1)
            def edit():
                rid=self._selected_id(table);row=next((x for x in rows if x["id"]==rid),None)
                if not row:QMessageBox.information(self,"Select person","Choose a person first.");return
                choices=[("Unassigned",None)]+self._incident_choices(); labels={rid:label for label,rid in choices};current=labels.get(row.get("incident_id"),"Unassigned")
                def save(d):d["incident_id"]=dict(choices)[d["incident_id"]];self.people.update(self.user,rid,d);refresh(query)
                self._dialog("Edit person",[("full_name","entry",row["full_name"]),("role",PEOPLE_ROLES,row["role"]),("incident_id",[x[0] for x in choices],current),("contact_info","entry",row["contact_info"]),("notes","text",row["notes"])],save)
            actions.addWidget(self._button("View details",lambda:self._show_details("Person details",next((x for x in rows if x["id"]==self._selected_id(table)),{})) if self._selected_id(table) else QMessageBox.information(self,"Select person","Choose a person first.")))
            actions.addWidget(self._button("Edit person",edit));holder.addLayout(actions)
        refresh();return page

    def _activity_page(self):
        page,layout=self._page();holder=QVBoxLayout();layout.addLayout(holder)
        read_user = {**self.user, "role": "ADMIN"} if self.public_demo else self.user
        def refresh(query=""):
            self._clear(holder)
            if self.public_demo:
                note=self._label("Read-only fictional activity log shown for the public demo workspace.","muted")
                holder.addWidget(note)
            self._filter_bar(holder,"Search activity…",refresh);rows=self.activities.list(read_user,query);table=self._table(page,("timestamp","username","action_type","record_id","description"),rows);holder.addWidget(table,1)
        refresh();return page

    def _report_page(self):
        page,layout=self._page();card=QFrame();card.setObjectName("card");form=QFormLayout(card);form.addRow(QLabel("Export or preview an incident report"))
        choices=self._incident_choices();cb=QComboBox();cb.addItems([x[0] for x in choices]);form.addRow("Incident",cb)
        if self.public_demo:
            form.addRow(self._label("Public demo reports are generated inside the isolated demo workspace.", "muted"))
        layout.addWidget(card);layout.addStretch(1)
        def preview():
            if not choices:QMessageBox.information(self,"No incidents","There are no incidents to report.");return
            incident_id=dict((label,rid) for label,rid in choices)[cb.currentText()]
            with self.db.session() as c:
                incident=c.execute("SELECT incident_code,title,category,priority,status,location,occurrence_date,assigned_investigator,description FROM incidents WHERE id=?",(incident_id,)).fetchone()
                ev_count=c.execute("SELECT COUNT(*) FROM evidence WHERE incident_id=?",(incident_id,)).fetchone()[0]
                ppl_count=c.execute("SELECT COUNT(*) FROM people WHERE incident_id=?",(incident_id,)).fetchone()[0]
                tl_count=c.execute("SELECT COUNT(*) FROM timeline_events WHERE incident_id=?",(incident_id,)).fetchone()[0]
            if not incident:
                QMessageBox.warning(self,"Report preview","Incident not found.");return
            summary={**dict(incident),"evidence_records":ev_count,"people_records":ppl_count,"timeline_events":tl_count}
            self._show_details("Incident report preview (Demo)",summary)
        def export():
            if not self.public_demo and self.user["role"] not in {"ADMIN","INVESTIGATOR"}:QMessageBox.warning(self,"Permission denied","Viewer accounts cannot generate reports.");return
            if not choices:QMessageBox.information(self,"No incidents","There are no incidents to report.");return
            report_user = {**self.user, "role": "ADMIN"} if self.public_demo else self.user
            code = cb.currentText().split(" · ")[0]
            if self.public_demo:
                out_dir = self.db.path.parent / "reports"; out_dir.mkdir(parents=True, exist_ok=True)
                path = str(out_dir / f"{code}-report.pdf")
            else:
                suggested=str(REPORTS_DIR / f"{code}-report.pdf");path,_=QFileDialog.getSaveFileName(self,"Save incident PDF",suggested,"PDF reports (*.pdf)")
                if not path:return
            try:
                incident_id=dict((label,rid) for label,rid in choices)[cb.currentText()];generate_incident_pdf(self.db,incident_id,path,self.user["full_name"],user=report_user)
                if not self.public_demo:
                    with self.db.session() as c:record(c,self.user["id"],"Report Generated",f"Generated incident PDF report for {incident_id}",incident_id)
                QMessageBox.information(self,"Report exported",f"Saved to {path}")
            except (ValueError, PermissionError) as exc:
                QMessageBox.warning(self,"Report error",str(exc))
            except Exception:
                logger.exception("PDF report generation failed");QMessageBox.critical(self,"Report error","Could not generate the PDF. Check the local application log.")
        actions=QHBoxLayout();actions.addStretch(1);actions.addWidget(self._button("Preview report",preview));actions.addWidget(self._button("Generate PDF report",export,True));layout.addLayout(actions);return page

    def _settings_page(self):
        active_db = self.db.path
        page,layout=self._page();card=QFrame();card.setObjectName("card");box=QVBoxLayout(card)
        if self.public_demo:
            box.addWidget(self._label("Public demo settings (read-only)","sectionTitle"))
            box.addWidget(QLabel(f"Workspace: Isolated fictional demo\nDatabase: {active_db}\nEvidence storage: {active_db.parent/'evidence'}\nTheme: {self.theme_mode.title()}\n\nDatabase backup/restore and user account management are disabled in the shared public demo."))
            box.addWidget(self._button("Toggle light / dark theme",self.toggle_theme,True))
            layout.addWidget(card);layout.addStretch(1);return page
        box.addWidget(self._label("Local data management","sectionTitle"));box.addWidget(QLabel(f"Database: {active_db}\nEvidence storage: {active_db.parent/'evidence'}\nReports: {REPORTS_DIR}"))
        box.addWidget(self._button("Create timestamped backup",lambda:self._backup(),True));box.addWidget(self._button("Restore from backup…",self._restore));layout.addWidget(card)
        if self.user["role"]=="ADMIN":
            users=self.auth.list_users(self.user);table=self._table(page,("username","full_name","role","active","created_at"),users);card2=QFrame();card2.setObjectName("card");u=QVBoxLayout(card2);u.addWidget(self._label("User access","sectionTitle"));u.addWidget(self._button("Create user account",self._add_user,True));u.addWidget(table)
            def toggle():
                rid=self._selected_id(table);row=next((x for x in users if x["id"]==rid),None)
                if not row:QMessageBox.information(self,"Select account","Choose a user first.");return
                try:self.auth.set_active(self.user,rid,not bool(row["active"]));self.show_page("Settings")
                except Exception as e:QMessageBox.warning(self,"User access",str(e))
            u.addWidget(self._button("Toggle selected account access",toggle));layout.addWidget(card2)
        layout.addStretch(1);return page

    def _add_user(self):
        def save(d):
            if d["password"] != d["confirm_password"]:
                raise ValueError("The passwords do not match.")
            self.auth.create_user(self.user,d["username"],d["full_name"],d["password"],d["role"])
            self.show_page("Settings")
        self._dialog("Create user",[("full_name","entry",""),("username","entry",""),("password","password",""),("confirm_password","password",""),("role",("ADMIN","INVESTIGATOR","VIEWER"),"INVESTIGATOR")],save)

    def _backup(self):
        try:QMessageBox.information(self,"Backup created",f"Database backup saved to:\n{create_backup(self.db.path)}")
        except Exception:
            logger.exception("Database backup failed");QMessageBox.critical(self,"Backup failed","Could not create the database backup.")

    def _restore(self):
        path,_=QFileDialog.getOpenFileName(self,"Select CaseLattice backup","","SQLite database (*.sqlite3 *.db);;All files (*.*)")
        if not path:return
        if QMessageBox.question(self,"Restore database?","A backup of the current database will be created before restoring. You will be signed out after restore. Continue?")!=QMessageBox.StandardButton.Yes:return
        try:
            restore_backup(path, self.db.path)
            QMessageBox.information(self,"Restore complete","Database restored. Please sign in again.")
            self.logout()
        except Exception as e:QMessageBox.warning(self,"Restore failed",str(e))

    def open_search(self):
        self.show_page("Global Search")

    def _search_page(self):
        page,layout=self._page();query=self.global_query.text().strip()
        if not query:layout.addWidget(QLabel("Search incidents, evidence IDs, people, and timeline events."));return page
        results=global_search(self.db,self.user,query);layout.addWidget(QLabel(f"{sum(len(x) for x in results.values())} results for ‘{query}’"))
        for title,key,columns in (("Incidents","incidents",("incident_code","title","category","status")),("Evidence","evidence",("evidence_code","incident_code","title","category")),("People","people",("full_name","role","incident_code")),("Timeline","events",("event_at","incident_code","title"))):
            if results[key]:layout.addWidget(QLabel(f"{title} · {len(results[key])}"));layout.addWidget(self._table(page,columns,results[key]))
        layout.addStretch(1);return page

    def _about_page(self):
        active_path = self.db.path
        page,layout=self._page();card=QFrame();card.setObjectName("card");box=QVBoxLayout(card);box.addWidget(self._label("CaseLattice","sectionTitle"));box.addWidget(QLabel(f"Version {APP_VERSION}\nLocal digital incident investigation and evidence record management.\n\nDatabase: {active_path}\n\nSHA-256 matches are fingerprints, not independent proof of authenticity or chain of custody. Application activity history is not a tamper-proof security log."));layout.addWidget(card);layout.addStretch(1);return page

    def _show_details(self,title,row):
        if not row:QMessageBox.information(self,"Select a record","Choose a row first.");return
        dialog=QDialog(self);dialog.setWindowTitle(title);dialog.resize(620,540);layout=QVBoxLayout(dialog);scroll=QScrollArea();scroll.setWidgetResizable(True);inside=QWidget();form=QFormLayout(inside)
        for key,value in row.items():form.addRow(key.replace("_"," ").title(),QLabel(str(value or "—")))
        scroll.setWidget(inside);layout.addWidget(scroll);buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close);buttons.rejected.connect(dialog.reject);buttons.accepted.connect(dialog.accept);layout.addWidget(buttons);dialog.exec()

    @staticmethod
    def _clear(layout):
        while layout.count():
            item=layout.takeAt(0);widget=item.widget()
            if widget:widget.deleteLater()
            elif item.layout():CaseLatticeApp._clear(item.layout())

    def _update_status(self):
        if hasattr(self,"status") and self.user:
            workspace = "DEMO DATA · ISOLATED" if self.demo_mode else "Local SQLite"
            stamp = f"{datetime.now():%Y-%m-%d %H:%M}" if self.public_demo else f"{datetime.now():%Y-%m-%d %H:%M:%S}"
            self.status.setText(f"●  Database connected     ·     {workspace}     ·     {self.user['username']}     ·     {stamp}")

    def logout(self):
        if self.public_demo:
            return
        if self.user:
            with self.db.session() as c:record(c,self.user["id"],"User Logout",f"User {self.user['username']} logged out",self.user["id"])
        self.user = None
        if self.demo_mode:
            self.demo_mode = False
            self._bind_database(Database(DB_PATH))
            self.setWindowTitle(f"CaseLattice · Digital Incident Investigation | v{APP_VERSION}")
        self._build_login()
