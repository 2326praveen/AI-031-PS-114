"""Owner: Devananda. BR-03, BR-04."""
from datetime import date


def allocate(data, enrolments) -> None:
    """Set batch_id and status on each enrolment, already in processing order (A7).
    Uses enrolment.waiver_pct for the STAR rule."""
    raise NotImplementedError("allocator.allocate (BR-03)")


def check_viability(data, enrolments, on: date) -> list[str]:
    """Merge non-viable batches as of the given date; return report lines."""
    raise NotImplementedError("allocator.check_viability (BR-04)")
