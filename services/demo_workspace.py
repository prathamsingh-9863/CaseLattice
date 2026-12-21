"""Create and open CaseLattice's isolated fictional demonstration workspace."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import secrets

from database.db_manager import Database
from modules.authentication import AuthenticationService
from modules.evidence import EvidenceService
from modules.incidents import IncidentService
from modules.people import PeopleService
from modules.timeline import TimelineService


DEMO_DB_PATH = Path(__file__).resolve().parent.parent / "storage" / "demo" / "caselattice_demo.sqlite3"
DEMO_DATA_DIR = DEMO_DB_PATH.parent
DEMO_EVIDENCE_DIR = DEMO_DATA_DIR / "evidence"
DEMO_SEED_VERSION = "1"


def open_demo_workspace(database_path=DEMO_DB_PATH):
    """Return a separate demo DB and a fictional admin session, with sample data."""
    database_path = Path(database_path)
    data_dir = database_path.parent
    evidence_dir = data_dir / "evidence"
    database = Database(database_path)
    auth = AuthenticationService(database)
    if not auth.has_users():
        user = auth.create_first_admin("demo-analyst", "Jordan Lee (Demo)", secrets.token_urlsafe(24))
    else:
        with database.session() as connection:
            row = connection.execute(
                "SELECT id,username,role,full_name,active FROM users WHERE username=? COLLATE NOCASE",
                ("demo-analyst",),
            ).fetchone()
        if row is None:
            raise RuntimeError("The demo workspace is missing its demo analyst account.")
        user = dict(row)

    with database.session() as connection:
        seeded = connection.execute("SELECT value FROM settings WHERE key=?", ("demo_seed_version",)).fetchone()
    if not seeded:
        _seed_records(database, user, data_dir, evidence_dir)
        with database.session() as connection:
            connection.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", ("demo_seed_version", DEMO_SEED_VERSION))
    return database, user


def _seed_records(database, user, demo_data_dir, demo_evidence_dir):
    incidents = IncidentService(database)
    evidence = EvidenceService(database, storage_dir=demo_evidence_dir)
    people = PeopleService(database)
    timeline = TimelineService(database)
    today = date.today()

    samples = [
        {"title": "Training exercise: unapproved file transfer", "category": "Cyber Incident",
         "description": "Fictional exercise record. A sample transfer alert was raised for review.",
         "location": "North Office · Training Environment", "occurrence_date": (today - timedelta(days=2)).isoformat(),
         "occurrence_time": "09:20", "reporting_person": "Taylor Example", "assigned_investigator": user["full_name"],
         "priority": "High", "status": "Under Investigation", "notes": "All names and activity are invented for product demonstration."},
        {"title": "Training exercise: equipment access discrepancy", "category": "Workplace Incident",
         "description": "Fictional exercise record. A training workstation showed an unexpected access event.",
         "location": "Lab 02 · Training Environment", "occurrence_date": (today - timedelta(days=5)).isoformat(),
         "occurrence_time": "14:05", "reporting_person": "Morgan Sample", "assigned_investigator": user["full_name"],
         "priority": "Medium", "status": "Pending Review", "notes": "Synthetic record for demonstrating review workflows."},
        {"title": "Training exercise: misplaced access badge", "category": "Missing Property",
         "description": "Fictional exercise record. A training badge was reported missing and later located.",
         "location": "West Reception · Training Environment", "occurrence_date": (today - timedelta(days=9)).isoformat(),
         "occurrence_time": "11:40", "reporting_person": "Casey Demo", "assigned_investigator": user["full_name"],
         "priority": "Low", "status": "Resolved", "notes": "No real person, device, or incident is represented."},
    ]
    codes = [incidents.create(user, item) for item in samples]
    with database.session() as connection:
        ids = {row["incident_code"]: row["id"] for row in connection.execute(
            "SELECT id,incident_code FROM incidents WHERE incident_code IN (?,?,?)", codes)}

    people.create(user, {"full_name": "Taylor Example", "role": "Reporting Individual", "contact_info": "demo@example.invalid", "incident_id": ids[codes[0]], "notes": "Fictional demo contact; do not use for real correspondence."})
    people.create(user, {"full_name": "Morgan Sample", "role": "Witness", "contact_info": "demo@example.invalid", "incident_id": ids[codes[1]], "notes": "Fictional witness for demonstration only."})
    people.create(user, {"full_name": "Casey Demo", "role": "Reporting Individual", "contact_info": "demo@example.invalid", "incident_id": ids[codes[2]], "notes": "Fictional demo contact."})

    for days_ago, title, description, category in [
        (2, "Exercise record opened", "A synthetic report was registered in the training workspace.", "Incident Occurrence"),
        (1, "Sample log reviewed", "A generated text attachment was checked as part of the exercise.", "Evidence Collection"),
        (0, "Review note added", "The demo record is ready for a reviewer walkthrough.", "Investigation Update"),
    ]:
        event_time = datetime.combine(today - timedelta(days=days_ago), datetime.min.time(), timezone.utc).replace(hour=10 + days_ago).isoformat(timespec="seconds")
        timeline.create(user, {"incident_id": ids[codes[0]], "title": title, "description": description,
                               "event_at": event_time, "category": category})

    demo_data_dir.mkdir(parents=True, exist_ok=True)
    attachments = [
        ("training_alert_summary.txt", "CaseLattice FICTIONAL TRAINING SAMPLE\n\nSynthetic alert summary for the unapproved file transfer exercise.\nNo real system, person, or event is represented.\n"),
        ("training_review_notes.txt", "CaseLattice FICTIONAL TRAINING SAMPLE\n\nSample reviewer notes: check the alert context and document the decision.\nThis file is generated for the demo workspace only.\n"),
    ]
    for filename, text in attachments:
        source_dir = demo_data_dir / "sample_sources"
        source_dir.mkdir(parents=True, exist_ok=True)
        source_path = source_dir / filename
        if not source_path.exists():
            source_path.write_text(text, encoding="utf-8")
        evidence.create(user, {"incident_id": ids[codes[0]], "title": filename.replace("_", " ").removesuffix(".txt").title(),
                               "category": "Digital Files", "description": "Generated fictional text attachment for the CaseLattice product demo.",
                               "collected_by": user["full_name"]}, source_path)
