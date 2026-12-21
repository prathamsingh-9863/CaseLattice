"""Global read-only search across investigation records."""
from services.permissions import require


def _like_term(query: str) -> str:
    escaped = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def global_search(database, user, query):
    require(user["role"], "view_permitted_records")
    if not query.strip():
        return {"incidents": [], "evidence": [], "people": [], "events": []}
    term = _like_term(query)
    is_investigator = user["role"] == "INVESTIGATOR"
    scope = " AND i.assigned_investigator=?" if is_investigator else ""
    extra = [user["full_name"]] if is_investigator else []
    with database.session() as c:
        incidents = [
            dict(r)
            for r in c.execute(
                "SELECT i.id,i.incident_code,i.title,i.category,i.status "
                "FROM incidents i "
                "WHERE i.deleted_at IS NULL "
                "AND (i.incident_code LIKE ? ESCAPE '\\' OR i.title LIKE ? ESCAPE '\\' OR i.description LIKE ? ESCAPE '\\')"
                f"{scope} ORDER BY i.updated_at DESC LIMIT 100",
                [term, term, term, *extra],
            )
        ]
        evidence = [
            dict(r)
            for r in c.execute(
                "SELECT e.id,e.evidence_code,e.title,e.category,i.incident_code "
                "FROM evidence e JOIN incidents i ON i.id=e.incident_id "
                "WHERE i.deleted_at IS NULL "
                "AND (e.evidence_code LIKE ? ESCAPE '\\' OR e.title LIKE ? ESCAPE '\\' OR e.description LIKE ? ESCAPE '\\')"
                f"{scope} LIMIT 100",
                [term, term, term, *extra],
            )
        ]
        people_where = (
            "WHERE i.deleted_at IS NULL AND i.assigned_investigator=?"
            if is_investigator
            else "WHERE (i.id IS NULL OR i.deleted_at IS NULL)"
        )
        people = [
            dict(r)
            for r in c.execute(
                "SELECT p.id,p.full_name,p.role,i.incident_code "
                "FROM people p LEFT JOIN incidents i ON i.id=p.incident_id "
                f"{people_where} AND p.full_name LIKE ? ESCAPE '\\' LIMIT 100",
                [*extra, term],
            )
        ]
        events = [
            dict(r)
            for r in c.execute(
                "SELECT t.id,t.title,t.event_at,i.incident_code "
                "FROM timeline_events t JOIN incidents i ON i.id=t.incident_id "
                "WHERE i.deleted_at IS NULL "
                "AND (t.title LIKE ? ESCAPE '\\' OR t.description LIKE ? ESCAPE '\\')"
                f"{scope} LIMIT 100",
                [term, term, *extra],
            )
        ]
        return {"incidents": incidents, "evidence": evidence, "people": people, "events": events}
