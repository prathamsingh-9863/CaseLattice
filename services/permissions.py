"""Central role capability map. UI visibility is not the enforcement boundary."""
CAPABILITIES = {
    "ADMIN": {"manage_users", "manage_incidents", "manage_evidence", "manage_people",
              "manage_timeline", "view_activity", "generate_reports", "manage_settings", "view_permitted_records", "manage_assigned"},
    "INVESTIGATOR": {"manage_assigned", "manage_evidence", "manage_people", "manage_timeline",
                     "generate_reports", "view_permitted_records"},
    "VIEWER": {"view_permitted_records"},
}


def can(role: str, capability: str) -> bool:
    return capability in CAPABILITIES.get(role.upper(), set())


def require(role: str, capability: str) -> None:
    if not can(role, capability):
        raise PermissionError("Your account does not have permission to perform this action.")


def require_assigned(connection, user: dict, incident_id: str) -> None:
    row = connection.execute(
        "SELECT assigned_investigator, deleted_at FROM incidents WHERE id=?",
        (incident_id,),
    ).fetchone()
    if not row or row["deleted_at"] is not None:
        raise ValueError("Incident no longer exists or has been archived.")
    if user["role"] == "INVESTIGATOR" and row["assigned_investigator"] != user["full_name"]:
        raise PermissionError("This incident is not assigned to your account.")
