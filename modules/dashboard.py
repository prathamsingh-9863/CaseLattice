"""Database-backed dashboard summaries."""
from services.permissions import can, require


class DashboardService:
    def __init__(self, database):
        self.database = database

    def summary(self, user):
        require(user["role"], "view_permitted_records")
        scoped = user["role"] == "INVESTIGATOR"
        can_view_all_activity = can(user["role"], "view_activity")
        assignee_clause = " AND assigned_investigator=?" if scoped else ""
        incident_args = (user["full_name"],) if scoped else ()
        with self.database.session() as c:
            def count(sql, args=()):
                return c.execute(sql, args).fetchone()[0]

            incident_base = " FROM incidents WHERE deleted_at IS NULL" + assignee_clause
            evidence_scope = " AND i.assigned_investigator=?" if scoped else ""
            person_query = (
                "SELECT COUNT(*) FROM people p JOIN incidents i ON i.id=p.incident_id "
                "WHERE i.deleted_at IS NULL AND i.assigned_investigator=?"
                if scoped
                else "SELECT COUNT(*) FROM people p LEFT JOIN incidents i ON i.id=p.incident_id "
                "WHERE i.id IS NULL OR i.deleted_at IS NULL"
            )
            if can_view_all_activity:
                activity_count = count("SELECT COUNT(*) FROM activity_logs")
                activities = [
                    dict(r)
                    for r in c.execute(
                        "SELECT a.action_type,a.description,a.timestamp "
                        "FROM activity_logs a ORDER BY a.timestamp DESC LIMIT 8"
                    )
                ]
            elif scoped:
                activity_args = (user["full_name"], user["id"])
                activity_where = " FROM activity_logs a LEFT JOIN incidents i ON i.id=a.record_id WHERE (i.assigned_investigator=? OR a.user_id=?)"
                activity_count = count("SELECT COUNT(*)" + activity_where, activity_args)
                activities = [
                    dict(r)
                    for r in c.execute(
                        "SELECT a.action_type,a.description,a.timestamp" + activity_where + " ORDER BY a.timestamp DESC LIMIT 8",
                        activity_args,
                    )
                ]
            else:
                activity_count = 0
                activities = []

            return {
                "incidents": count("SELECT COUNT(*)" + incident_base, incident_args),
                "open": count("SELECT COUNT(*)" + incident_base + " AND status NOT IN ('Resolved','Closed')", incident_args),
                "closed": count("SELECT COUNT(*)" + incident_base + " AND status IN ('Resolved','Closed')", incident_args),
                "evidence": count("SELECT COUNT(*) FROM evidence e JOIN incidents i ON i.id=e.incident_id WHERE i.deleted_at IS NULL" + evidence_scope, incident_args),
                "people": count(person_query, incident_args),
                "activity_count": activity_count,
                "recent": [dict(r) for r in c.execute("SELECT incident_code,title,category,reported_at,status" + incident_base + " ORDER BY created_at DESC LIMIT 8", incident_args)],
                "activities": activities,
                "categories": [dict(r) for r in c.execute("SELECT category,COUNT(*) AS count" + incident_base + " GROUP BY category ORDER BY count DESC", incident_args)],
            }
