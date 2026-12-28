"""Owner: Devananda. BR-03, BR-04."""
from datetime import date

from .models import Status


OCCUPIED = {Status.CONFIRMED, Status.MERGE_NOTIFIED, Status.SUSPENDED}


def allocate(data, enrolments) -> None:
    """Set batch_id and status on each enrolment, already in processing order (A7).
    Uses enrolment.waiver_pct for the STAR rule.

    Called once per enrolment date with only that day's enrolments, so count taken
    seats from all of data.enrolments (batch_id and status), not from this list."""
    if not enrolments:
        return

    for enrolment in sorted(
        enrolments,
        key=lambda e: (e.enrol_date, e.student_id, e.id),
    ):
        matches = [
            batch
            for batch in data.batches.values()
            if batch.course == enrolment.course
            and batch.centre == enrolment.centre
            and batch.medium == enrolment.medium
            and batch.timing == enrolment.timing
        ]
        if not matches:
            if enrolment.status != Status.WAITLISTED:
                enrolment.move_to(Status.WAITLISTED)
            continue

        occupied = {
            batch_id: sum(
                1
                for e in data.enrolments
                if e.batch_id == batch_id and e.status in OCCUPIED
            )
            for batch_id in (batch.id for batch in matches)
        }

        available = [
            batch
            for batch in matches
            if occupied[batch.id] < batch.capacity
        ]

        if enrolment.waiver_pct >= 50:
            star = [batch for batch in available if batch.is_star]
            if star:
                chosen = min(star, key=lambda b: (b.start_date, b.id))
            else:
                non_star = [batch for batch in available if not batch.is_star]
                chosen = min(non_star, key=lambda b: (b.start_date, b.id)) if non_star else None
        else:
            non_star = [batch for batch in available if not batch.is_star]
            chosen = min(non_star, key=lambda b: (b.start_date, b.id)) if non_star else None

        if chosen is None:
            if enrolment.status != Status.WAITLISTED:
                enrolment.move_to(Status.WAITLISTED)
        else:
            enrolment.batch_id = chosen.id
            enrolment.move_to(Status.CONFIRMED)


def check_viability(data, enrolments, on: date) -> list[str]:
    """Merge non-viable batches as of the given date; return report lines."""
    lines: list[str] = []

    for batch in sorted(data.batches.values(), key=lambda b: b.id):
        if (batch.start_date - on).days != 7:
            continue

        members = sorted(
            (
                e for e in enrolments
                if e.batch_id == batch.id
                and e.status == Status.CONFIRMED
            ),
            key=lambda e: (e.enrol_date, e.student_id, e.id),
        )
        confirmed_count = len(members)
        if confirmed_count >= 20:
            continue

        lines.append(
            f"BATCH {batch.id}: non-viable confirmed={confirmed_count} "
            f"(required=20)"
        )

        candidates = [
            target
            for target in data.batches.values()
            if target.id != batch.id
            and target.course == batch.course
            and target.centre == batch.centre
            and target.medium == batch.medium
        ]
        candidates.sort(
            key=lambda b: (
                abs((b.start_date - batch.start_date).days),
                b.start_date,
                b.id,
            )
        )

        unmerged = list(members)
        for target in candidates:
            if not unmerged:
                break
            target_count = sum(
                1
                for e in enrolments
                if e.batch_id == target.id and e.status in OCCUPIED
            )
            free = target.capacity - target_count
            if free <= 0:
                continue

            for enrolment in unmerged[:free]:
                enrolment.batch_id = target.id
                enrolment.move_to(Status.MERGE_NOTIFIED)
                lines.append(
                    f"MERGE {enrolment.id}: {batch.id} -> {target.id}"
                )
            unmerged = unmerged[free:]

        for enrolment in unmerged:
            enrolment.move_to(Status.MERGE_NOTIFIED)
            lines.append(
                f"FULL_REFUND_OFFER {enrolment.id}: no merge batch for {batch.id}"
            )

        # Record the notice date for merge-exit refunds.
        try:
            from .fees import get_ledger
            ledger = get_ledger(data)
            for enrolment in members:
                ledger.merge_notice_dates.setdefault(enrolment.id, on)
        except ImportError:
            pass

    return lines
