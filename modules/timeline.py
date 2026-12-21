"""Investigation chronology operations."""
import uuid
from datetime import datetime, timezone
from services.audit import record
from services.permissions import require, require_assigned

CATEGORIES = ("Incident Occurrence", "Witness Statement", "Evidence Collection", "Investigation Update", "Interview", "Administrative Action", "Other")


def _validate_event_fields(data, require_incident=True):
    required = ("incident_id", "title", "description", "event_at") if require_incident else ("title", "description", "event_at")
    if not all(str(data.get(k, "")).strip() for k in required) or data.get("category") not in CATEGORIES:
        raise ValueError("Incident, title, description, date/time and category are required." if require_incident else "Title, description, date/time and category are required.")
    raw_event_at = str(data["event_at"]).strip()
    try:
        datetime.fromisoformat(raw_event_at.replace(" ", "T"))
    except ValueError:
        raise ValueError("Event date/time must use ISO format (YYYY-MM-DD HH:MM or YYYY-MM-DDTHH:MM:SS).") from None
    return raw_event_at


class TimelineService:
    def __init__(self, database):
        self.database = database

    def list(self, user, incident_id="All", query=""):
        require(user["role"], "view_permitted_records")
        sql = "SELECT t.*,i.incident_code FROM timeline_events t JOIN incidents i ON i.id=t.incident_id WHERE i.deleted_at IS NULL"
        args = []
        if user["role"] == "INVESTIGATOR":
            sql += " AND i.assigned_investigator=?"
            args.append(user["full_name"])
        if incident_id != "All":
            sql += " AND t.incident_id=?"
            args.append(incident_id)
        if query.strip():
            escaped = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            term = f"%{escaped}%"
            sql += " AND (t.title LIKE ? ESCAPE '\\' OR t.description LIKE ? ESCAPE '\\')"
            args += [term, term]
        sql += " ORDER BY t.event_at ASC,t.created_at ASC"
        with self.database.session() as c:
            return [dict(r) for r in c.execute(sql, args)]

    def create(self, user, data):
        require(user["role"], "manage_timeline")
        event_at = _validate_event_fields(data, require_incident=True)
        eid = str(uuid.uuid4())
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.database.session() as c:
            require_assigned(c, user, data["incident_id"])
            c.execute(
                "INSERT INTO timeline_events(id,incident_id,title,description,event_at,recorded_by,category,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (eid, data["incident_id"], data["title"].strip(), data["description"].strip(), event_at, user["full_name"], data["category"], stamp),
            )
            record(c, user["id"], "Timeline Event Added", f"Added timeline event: {data['title'].strip()}", eid)
        return eid

    def update(self, user, event_id, data):
        require(user["role"], "manage_timeline")
        event_at = _validate_event_fields(data, require_incident=False)
        with self.database.session() as c:
            row = c.execute("SELECT incident_id,title,description,event_at,category FROM timeline_events WHERE id=?", (event_id,)).fetchone()
            if not row:
                raise ValueError("Timeline event no longer exists.")
            require_assigned(c, user, row["incident_id"])
            c.execute(
                "UPDATE timeline_events SET title=?,description=?,event_at=?,category=? WHERE id=?",
                (data["title"].strip(), data["description"].strip(), event_at, data["category"], event_id),
            )
            record(c, user["id"], "Timeline Event Updated", f"Previous title={row['title']!r}; description={row['description']!r}; occurrence={row['event_at']!r}; category={row['category']!r}. Entry time remains unchanged.", event_id)
