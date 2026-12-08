"""Summarize protected client receipts. Read-only and never replays a step."""
IN_FLIGHT = frozenset(("PLANNED", "CREATING", "CREATED", "APPROVING", "APPROVED", "EXECUTING",
                       "CONFIRMING", "UNCERTAIN"))


def bundle_progress(journal, operation_id, expected_steps):
    with journal.transaction(write=False) as data:
        submitted = operation_id in data.get("confirmed_bundles", {})
        rows = {row["id"]: row for row in data["operations"]}
    steps = []
    for i in range(expected_steps):
        row = rows.get(f"{operation_id}-{i}")
        raw = row["status"] if row else None
        if raw in IN_FLIGHT or not raw and submitted:
            status = "EXECUTION_UNCERTAIN"
        else:
            status = raw or "PLANNED"
        steps.append({"index": i + 1, "status": status, "row": row})
    statuses = {step["status"] for step in steps}
    if not submitted and statuses == {"PLANNED"}:
        overall = "WAITING_CONFIRMATION"
    elif "EXECUTION_UNCERTAIN" in statuses or "PLANNED" in statuses:
        overall = "EXECUTION_UNCERTAIN"
    elif len(statuses) == 1 and "ERROR" not in statuses:
        overall = next(iter(statuses))
    elif "RELEASED" in statuses:
        overall = "PARTIALLY_COMPLETED"
    elif "PENDING_REVIEW" in statuses:
        overall = "PENDING_REVIEW"
    else:
        overall = "NOT_RELEASED"
    return overall, steps
