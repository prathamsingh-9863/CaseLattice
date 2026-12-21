"""People associated with investigations."""
import uuid
from datetime import datetime, timezone
from services.audit import record
from services.permissions import require, require_assigned

ROLES = ("Witness", "Reporting Individual", "Investigator", "Other Associated Individual")


class PeopleService:
    def __init__(self, database):
        self.database = database

    def list(self, user, query=""):
        require(user["role"], "view_permitted_records")
        with self.database.session() as c:
            sql = "SELECT p.*,i.incident_code FROM people p LEFT JOIN incidents i ON i.id=p.incident_id WHERE (i.deleted_at IS NULL OR i.id IS NULL)"
            args = []
            if user["role"] == "INVESTIGATOR":
                sql += " AND i.assigned_investigator=?"
                args.append(user["full_name"])
            if query.strip():
                escaped = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                term = f"%{escaped}%"
                sql += " AND (p.full_name LIKE ? ESCAPE '\\' OR p.role LIKE ? ESCAPE '\\')"
                args.extend([term, term])
            sql += " ORDER BY p.full_name"
            return [dict(r) for r in c.execute(sql, args)]

    def create(self, user, data):
        require(user["role"], "manage_people")
        if not data.get("full_name", "").strip() or data.get("role") not in ROLES:
            raise ValueError("Name and valid person role are required.")
        incident_id = data.get("incident_id") or None
        if user["role"] == "INVESTIGATOR" and not incident_id:
            raise PermissionError("Investigators must link new people to an assigned incident.")
        pid = str(uuid.uuid4())
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.database.session() as c:
            if incident_id:
                require_assigned(c, user, incident_id)
            c.execute(
                "INSERT INTO people(id,full_name,role,contact_info,incident_id,notes,registered_at) VALUES(?,?,?,?,?,?,?)",
                (pid, data["full_name"].strip(), data["role"], data.get("contact_info", "").strip(), incident_id, data.get("notes", "").strip(), stamp),
            )
            record(c, user["id"], "Person Registered", f"Registered {data['full_name'].strip()} ({data['role']})", pid)
        return pid

    def update(self, user, person_id, data):
        require(user["role"], "manage_people")
        if not data.get("full_name", "").strip() or data.get("role") not in ROLES:
            raise ValueError("Name and valid person role are required.")
        next_incident = data.get("incident_id") or None
        if user["role"] == "INVESTIGATOR" and not next_incident:
            raise PermissionError("Investigators must keep people linked to an assigned incident.")
        with self.database.session() as c:
            row = c.execute("SELECT incident_id,full_name FROM people WHERE id=?", (person_id,)).fetchone()
            if not row:
                raise ValueError("Person record not found.")
            if row["incident_id"]:
                require_assigned(c, user, row["incident_id"])
            if next_incident:
                require_assigned(c, user, next_incident)
            c.execute(
                "UPDATE people SET full_name=?,role=?,contact_info=?,incident_id=?,notes=? WHERE id=?",
                (data["full_name"].strip(), data["role"], data.get("contact_info", "").strip(), next_incident, data.get("notes", "").strip(), person_id),
            )
            record(c, user["id"], "Person Updated", f"Updated associated person {row['full_name']}", person_id)
