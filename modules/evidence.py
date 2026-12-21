"""Evidence registry operations."""
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from services.audit import record
from services.integrity import store_evidence, verify_file
from services.permissions import require, require_assigned

CATEGORIES = ("Documents", "Images", "Videos", "Audio", "Digital Files", "Physical Evidence", "Other")
STATUSES = ("Registered", "Under Review", "Verified", "Mismatch", "Missing")


class EvidenceService:
    def __init__(self, database, storage_dir=None):
        self.database = database
        self.storage_dir = storage_dir

    def list(self, user, query="", incident_id="All", category="All"):
        require(user["role"], "view_permitted_records")
        sql = "SELECT e.*, i.incident_code FROM evidence e JOIN incidents i ON i.id=e.incident_id WHERE i.deleted_at IS NULL"
        args = []
        if user["role"] == "INVESTIGATOR":
            sql += " AND i.assigned_investigator=?"
            args.append(user["full_name"])
        if query.strip():
            escaped = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            term = f"%{escaped}%"
            sql += " AND (e.evidence_code LIKE ? ESCAPE '\\' OR e.title LIKE ? ESCAPE '\\' OR e.description LIKE ? ESCAPE '\\')"
            args += [term, term, term]
        if incident_id != "All":
            sql += " AND e.incident_id=?"
            args.append(incident_id)
        if category != "All":
            sql += " AND e.category=?"
            args.append(category)
        sql += " ORDER BY e.created_at DESC"
        with self.database.session() as c:
            return [dict(r) for r in c.execute(sql, args)]

    def create(self, user, data, source_path=None):
        require(user["role"], "manage_evidence")
        for key in ("incident_id", "title", "category"):
            if not str(data.get(key, "")).strip():
                raise ValueError(f"{key.replace('_', ' ').title()} is required.")
        if data["category"] not in CATEGORIES:
            raise ValueError("Choose a valid evidence category.")
        status = data.get("status", "Registered")
        if status not in STATUSES:
            raise ValueError("Choose a valid evidence status.")
        record_id = str(uuid.uuid4())
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        year = datetime.now().year
        stored = digest = size = None
        try:
            with self.database.session() as c:
                c.execute("BEGIN IMMEDIATE")
                require_assigned(c, user, data["incident_id"])
                last = c.execute(
                    "SELECT MAX(CAST(SUBSTR(evidence_code, 10) AS INTEGER)) FROM evidence WHERE evidence_code LIKE ?",
                    (f"EVD-{year}-%",),
                ).fetchone()[0]
                code = f"EVD-{year}-{(last or 0) + 1:04d}"
                if source_path:
                    stored, digest, size = store_evidence(Path(source_path), record_id, self.storage_dir)
                c.execute(
                    """INSERT INTO evidence(id,evidence_code,incident_id,title,category,description,collected_at,collected_by,original_filename,stored_path,file_size,sha256,status,created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        record_id, code, data["incident_id"], data["title"].strip(), data["category"],
                        data.get("description", "").strip(), data.get("collected_at", stamp),
                        data.get("collected_by", user["full_name"]),
                        Path(source_path).name if source_path else "",
                        str(stored) if stored else "", size, digest, status, stamp,
                    ),
                )
                record(c, user["id"], "Evidence Registered", f"Registered {code}: {data['title'].strip()}", record_id)
            return code
        except Exception:
            if stored is not None:
                shutil.rmtree(Path(stored).parent, ignore_errors=True)
            raise

    def update_description(self, user, record_id, description):
        require(user["role"], "manage_evidence")
        with self.database.session() as c:
            row = c.execute("SELECT evidence_code,incident_id,description FROM evidence WHERE id=?", (record_id,)).fetchone()
            if not row:
                raise ValueError("Evidence record not found.")
            require_assigned(c, user, row["incident_id"])
            c.execute("UPDATE evidence SET description=? WHERE id=?", (description.strip(), record_id))
            record(c, user["id"], "Evidence Modified", f"Updated {row['evidence_code']}; previous description was {row['description']!r}.", record_id)

    def verify(self, user, record_id):
        require(user["role"], "view_permitted_records")
        with self.database.session() as c:
            row = c.execute(
                "SELECT incident_id,stored_path,sha256,evidence_code FROM evidence WHERE id=?",
                (record_id,),
            ).fetchone()
            if not row:
                raise ValueError("Evidence record not found.")
            require_assigned(c, user, row["incident_id"])
            result = verify_file(row["stored_path"], row["sha256"], base_dir=self.storage_dir)
            next_status = {
                "INTEGRITY VERIFIED": "Verified",
                "INTEGRITY MISMATCH": "Mismatch",
                "FILE NOT FOUND": "Missing",
            }.get(result)
            if next_status:
                c.execute("UPDATE evidence SET status=? WHERE id=?", (next_status, record_id))
            record(c, user["id"], "Integrity Verification Performed", f"{row['evidence_code']}: {result}", record_id)
            return result
