"""Calculate Stage A retention dates from UTC record metadata."""

from datetime import timedelta

from scripts.labeling_rehearsal import timestamp


def plan_retention(
    *, last_activity_at: str, idle_days: int, retention_days: int, closure_at: str | None = None
) -> dict[str, str]:
    """Report deadlines using the earlier of recorded closure and idle closure due."""
    if type(idle_days) is not int or idle_days < 1:
        raise ValueError("Idle period must be a positive number of days")
    if type(retention_days) is not int or retention_days < 1:
        raise ValueError("Retention period must be a positive number of days")

    activity = timestamp(last_activity_at)
    closure = timestamp(closure_at) if closure_at is not None else None
    if closure is not None and closure < activity:
        raise ValueError("Closure precedes the last recorded study activity")

    try:
        idle_due = activity + timedelta(days=idle_days)
        anchor = min(closure, idle_due) if closure is not None else idle_due
        retention_due = anchor + timedelta(days=retention_days)
    except OverflowError:
        raise ValueError("Retention dates are outside the supported range") from None

    return {
        "idle_closure_due_at": idle_due.isoformat().replace("+00:00", "Z"),
        "retention_anchor_at": anchor.isoformat().replace("+00:00", "Z"),
        "retention_due_at": retention_due.isoformat().replace("+00:00", "Z"),
    }
