"""Read-only activity history queries."""
from services.permissions import require


class ActivityService:
    def __init__(self, database):
        self.database = database

    def list(self, user, query=""):
        require(user["role"], "view_activity")
        sql = "SELECT a.*,u.username FROM activity_logs a LEFT JOIN users u ON u.id=a.user_id"
        args = []
        if query.strip():
            escaped = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            term = f"%{escaped}%"
            sql += " WHERE a.action_type LIKE ? ESCAPE '\\' OR a.description LIKE ? ESCAPE '\\' OR a.record_id LIKE ? ESCAPE '\\'"
            args = [term, term, term]
        sql += " ORDER BY a.timestamp DESC"
        with self.database.session() as c:
            return [dict(r) for r in c.execute(sql, args)]
