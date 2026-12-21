"""Append-only application audit event writer."""
import uuid
from datetime import datetime, timezone


def record(connection, user_id, action, description, record_id=""):
    connection.execute(
        "INSERT INTO activity_logs(id,user_id,action_type,description,record_id,timestamp) VALUES(?,?,?,?,?,?)",
        (str(uuid.uuid4()), user_id, action, description, record_id,
         datetime.now(timezone.utc).isoformat(timespec="seconds")),
    )
