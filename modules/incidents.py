"""Incident record operations."""
import uuid
from datetime import date, datetime, time, timezone

from services.audit import record
from services.permissions import require, require_assigned

STATUSES = ("Reported", "Under Investigation", "Pending Review", "Resolved", "Closed")
CATEGORIES = ("Theft", "Missing Property", "Property Damage", "Cyber Incident",
              "Unauthorised Access", "Fraud", "Workplace Incident", "Other")
PRIORITIES = ("Low", "Medium", "High", "Critical")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _validate_incident(data, require_status=False):
    for field in ("title", "category", "description", "occurrence_date"):
        if not str(data.get(field, "")).strip():
            raise ValueError(f"{field.replace('_', ' ').title()} is required.")
    priority = data.get("priority", "Medium")
    status = data.get("status", "Reported")
    if data["category"] not in CATEGORIES or priority not in PRIORITIES:
        raise ValueError("Choose a valid incident category and priority.")
    if require_status and data.get("status") not in STATUSES:
        raise ValueError("Choose valid category, priority and status values.")
    if status not in STATUSES:
        raise ValueError("Choose a valid investigation status.")
    try:
        date.fromisoformat(data["occurrence_date"].strip())
    except ValueError:
        raise ValueError("Occurrence date must use YYYY-MM-DD.") from None
    occurrence_time = str(data.get("occurrence_time", "")).strip()
    if occurrence_time:
        try:
            time.fromisoformat(occurrence_time)
        except ValueError:
            raise ValueError("Occurrence time must use HH:MM or HH:MM:SS.") from None
    return priority, status, occurrence_time


class IncidentService:
    def __init__(self, database):
        self.database = database

    def list(self, user, query="", status="All", category="All", priority="All", date_from="", date_to=""):
        require(user["role"], "view_permitted_records")
        sql = "SELECT * FROM incidents WHERE deleted_at IS NULL"
        args = []
        if user["role"] == "INVESTIGATOR":
            sql += " AND assigned_investigator=?"
            args.append(user["full_name"])
        if query.strip():
            escaped = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            term = f"%{escaped}%"
            sql += " AND (incident_code LIKE ? ESCAPE '\\' OR title LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\')"
            args.extend([term, term, term])
        if status != "All":
            sql += " AND status=?"
            args.append(status)
        if category != "All":
            sql += " AND category=?"
            args.append(category)
        if priority != "All":
            sql += " AND priority=?"
            args.append(priority)
        if date_from:
            sql += " AND occurrence_date>=?"
            args.append(date_from)
        if date_to:
            sql += " AND occurrence_date<=?"
            args.append(date_to)
        sql += " ORDER BY updated_at DESC"
        with self.database.session() as connection:
            return [dict(row) for row in connection.execute(sql, args)]

    def create(self, user, data):
        require(user["role"], "manage_incidents" if user["role"] == "ADMIN" else "manage_assigned")
        priority, status, occurrence_time = _validate_incident(data)
        assigned = user["full_name"] if user["role"] == "INVESTIGATOR" else str(data.get("assigned_investigator", "")).strip()
        stamp = _now()
        year = datetime.now().year
        with self.database.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            last = connection.execute(
                "SELECT MAX(CAST(SUBSTR(incident_code, 10) AS INTEGER)) FROM incidents WHERE incident_code LIKE ?",
                (f"BBX-{year}-%",),
            ).fetchone()[0]
            code = f"BBX-{year}-{(last or 0) + 1:04d}"
            record_id = str(uuid.uuid4())
            connection.execute(
                """INSERT INTO incidents(id,incident_code,title,category,description,location,occurrence_date,occurrence_time,reported_at,reporting_person,assigned_investigator,priority,status,notes,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    record_id, code, data["title"].strip(), data["category"], data["description"].strip(),
                    data.get("location", "").strip(), data["occurrence_date"].strip(), occurrence_time,
                    data.get("reported_at", stamp), data.get("reporting_person", "").strip(),
                    assigned, priority, status, data.get("notes", "").strip(), stamp, stamp,
                ),
            )
            record(connection, user["id"], "Incident Created", f"Created {code}: {data['title'].strip()}", record_id)
        return code

    def change_status(self, user, record_id, status):
        if user["role"] != "ADMIN":
            require(user["role"], "manage_assigned")
        if status not in STATUSES:
            raise ValueError("Choose a valid investigation status.")
        stamp = _now()
        with self.database.session() as connection:
            require_assigned(connection, user, record_id)
            row = connection.execute(
                "SELECT incident_code,status FROM incidents WHERE id=? AND deleted_at IS NULL",
                (record_id,),
            ).fetchone()
            if not row:
                raise ValueError("Incident no longer exists.")
            connection.execute("UPDATE incidents SET status=?,updated_at=? WHERE id=?", (status, stamp, record_id))
            record(connection, user["id"], "Incident Status Changed", f"{row['incident_code']}: {row['status']} → {status}", record_id)

    def update(self, user, record_id, data):
        require(user["role"], "manage_incidents" if user["role"] == "ADMIN" else "manage_assigned")
        priority, status, occurrence_time = _validate_incident(data, require_status=True)
        stamp = _now()
        with self.database.session() as c:
            require_assigned(c, user, record_id)
            row = c.execute(
                "SELECT incident_code, assigned_investigator FROM incidents WHERE id=? AND deleted_at IS NULL",
                (record_id,),
            ).fetchone()
            if not row:
                raise ValueError("Incident no longer exists.")
            assigned = row["assigned_investigator"] if user["role"] == "INVESTIGATOR" else str(data.get("assigned_investigator", "")).strip()
            c.execute(
                "UPDATE incidents SET title=?,category=?,description=?,location=?,occurrence_date=?,occurrence_time=?,reporting_person=?,assigned_investigator=?,priority=?,status=?,notes=?,updated_at=? WHERE id=?",
                (
                    data["title"].strip(), data["category"], data["description"].strip(),
                    data.get("location", "").strip(), data["occurrence_date"].strip(), occurrence_time,
                    data.get("reporting_person", "").strip(), assigned, priority, status,
                    data.get("notes", "").strip(), stamp, record_id,
                ),
            )
            record(c, user["id"], "Incident Updated", f"Updated incident {row['incident_code']}; historical changes are represented by this activity entry.", record_id)

    def delete(self, user, record_id):
        require(user["role"], "manage_incidents")
        stamp = _now()
        with self.database.session() as c:
            row = c.execute("SELECT incident_code,title FROM incidents WHERE id=? AND deleted_at IS NULL", (record_id,)).fetchone()
            if not row:
                raise ValueError("Incident no longer exists.")
            c.execute("UPDATE incidents SET deleted_at=?,updated_at=? WHERE id=?", (stamp, stamp, record_id))
            record(c, user["id"], "Incident Archived", f"Archived {row['incident_code']} ({row['title']}); linked records retained.", record_id)

