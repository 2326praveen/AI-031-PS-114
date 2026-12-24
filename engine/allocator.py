"""Owner: Devananda. BR-03, BR-04."""
from datetime import date


def allocate(data, enrolments) -> None:
    """Set batch_id and status on each enrolment, already in processing order (A7).
    Uses enrolment.waiver_pct for the STAR rule.

    Called once per enrolment date with only that day's enrolments, so count taken
    seats from all of data.enrolments (batch_id and status), not from this list."""
    raise NotImplementedError("allocator.allocate (BR-03)")


def check_viability(data, enrolments, on: date) -> list[str]:
    """Merge non-viable batches as of the given date; return report lines."""
    raise NotImplementedError("allocator.check_viability (BR-04)")
