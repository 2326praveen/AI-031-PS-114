"""Owner: Devananda. BR-03, BR-04."""
from datetime import date

from . import fees
from .models import Status


OCCUPIED = {Status.CONFIRMED, Status.MERGE_NOTIFIED, Status.SUSPENDED}
STAR_MIN_WAIVER = 50
MIN_CONFIRMED = 20
VIABILITY_DAYS = 7
MERGE_EXIT_DAYS = 7


def _order(e):
    return (e.enrol_date, e.student_id, e.id)


def has_free_seat(data, batch, enrolment) -> bool:
    taken = sum(
        1 for e in data.enrolments
        if e.batch_id == batch.id and e.status in OCCUPIED and e.id != enrolment.id
    )
    return taken < batch.capacity


def may_join(data, batch, enrolment) -> bool:
    """Open batch, STAR only for high waivers (A6), and a seat left."""
    return (batch.id not in data.closed_batches
            and (not batch.is_star or enrolment.waiver_pct >= STAR_MIN_WAIVER)
            and has_free_seat(data, batch, enrolment))


def seat_for(data, enrolment, course: str):
    """The batch this enrolment should take for ``course``, or None (BR-03)."""
    matches = [
        b for b in data.batches.values()
        if b.course == course
        and b.centre == enrolment.centre
        and b.medium == enrolment.medium
        and b.timing == enrolment.timing
        and may_join(data, b, enrolment)
    ]
    # STAR batches first (only eligible students see them), then earliest start.
    return min(matches, key=lambda b: (not b.is_star, b.start_date, b.id), default=None)


def allocate(data, enrolments) -> None:
    """Set batch_id and status on each enrolment, already in processing order (A7).
    Uses enrolment.waiver_pct for the STAR rule.

    Called once per enrolment date with only that day's enrolments, so count taken
    seats from all of data.enrolments (batch_id and status), not from this list.
    Everyone already waitlisted is tried first (FIFO), so an empty list just fills
    freed seats."""
    queue = {e.id: e for e in data.enrolments if e.status == Status.WAITLISTED}
    queue.update((e.id, e) for e in enrolments
                 if e.status in (Status.APPLIED, Status.WAITLISTED))

    for enrolment in sorted(queue.values(), key=_order):
        chosen = seat_for(data, enrolment, enrolment.course)
        if chosen:
            enrolment.batch_id = chosen.id
            enrolment.move_to(Status.CONFIRMED)
        elif enrolment.status != Status.WAITLISTED:
            enrolment.move_to(Status.WAITLISTED)


def check_viability(data, enrolments, on: date) -> list[str]:
    """Merge non-viable batches as of the given date; return report lines.
    Also returns merged students to CONFIRMED once their exit window has passed."""
    lines: list[str] = []
    notices = fees.get_ledger(data).merge_notice_dates

    for e in enrolments:
        if (e.status == Status.MERGE_NOTIFIED and e.id in notices
                and (on - notices[e.id]).days > MERGE_EXIT_DAYS):
            e.move_to(Status.CONFIRMED)

    for batch in sorted(data.batches.values(), key=lambda b: b.id):
        if (batch.start_date - on).days != VIABILITY_DAYS or batch.id in data.closed_batches:
            continue

        members = sorted(
            (e for e in enrolments if e.batch_id == batch.id and e.status in OCCUPIED),
            key=_order,
        )
        if len(members) >= MIN_CONFIRMED:
            continue

        data.closed_batches.add(batch.id)
        lines.append(f"BATCH {batch.id}: non-viable confirmed={len(members)} "
                     f"(required={MIN_CONFIRMED})")

        candidates = sorted(
            (t for t in data.batches.values()
             if t.course == batch.course
             and t.centre == batch.centre
             and t.medium == batch.medium
             and t.id not in data.closed_batches),
            key=lambda t: (abs((t.start_date - batch.start_date).days), t.start_date, t.id),
        )

        for e in members:
            fees.record_original_batch(data, e, batch.id)  # refund clock (A9)
            target = next((t for t in candidates if may_join(data, t, e)), None)
            if target:
                e.batch_id = target.id
                e.timing = target.timing
                lines.append(f"MERGE {e.id}: {batch.id} -> {target.id}")
            else:
                lines.append(f"FULL_REFUND_OFFER {e.id}: no merge batch for {batch.id}")
            notices[e.id] = on
            # A suspended student stays suspended; the notice date still gives the exit.
            if e.status == Status.CONFIRMED:
                e.move_to(Status.MERGE_NOTIFIED)

    return lines
