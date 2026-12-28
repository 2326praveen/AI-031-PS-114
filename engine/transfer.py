"""Owner: Devananda. BR-09, BR-10. Amounts come from fees."""
from datetime import date

from . import allocator, fees
from .models import Status
from .money import money


def _require_seated(enrolment, action: str) -> None:
    if enrolment.status not in allocator.OCCUPIED:
        raise ValueError(
            f"enrolment {enrolment.id}: {action} not allowed from {enrolment.status.value}")


def _end_merge_notice(data, enrolment) -> None:
    """Choosing a new batch gives up the merge exit. A suspension stays (BR-06)."""
    fees.get_ledger(data).merge_notice_dates.pop(enrolment.id, None)
    if enrolment.status == Status.MERGE_NOTIFIED:
        enrolment.move_to(Status.CONFIRMED)


def transfer(data, enrolment, new_batch_id: str, on: date):
    """Return the charge as Decimal (BR-09). Bill it with
    fees.record_transfer_fee(data, enrolment, on)."""
    _require_seated(enrolment, "transfer")
    if new_batch_id not in data.batches:
        raise ValueError(f"unknown batch {new_batch_id}")

    new_batch = data.batches[new_batch_id]
    if new_batch.course != enrolment.course:
        raise ValueError(
            f"enrolment {enrolment.id}: transfer batch {new_batch_id} "
            f"is for course {new_batch.course}, not {enrolment.course}")
    if new_batch_id == enrolment.batch_id:
        raise ValueError(f"enrolment {enrolment.id}: already in batch {new_batch_id}")
    if new_batch_id in data.closed_batches:
        raise ValueError(f"batch {new_batch_id}: closed after merge")
    if new_batch.is_star and enrolment.waiver_pct < allocator.STAR_MIN_WAIVER:
        raise ValueError(f"enrolment {enrolment.id}: {new_batch_id} is a STAR batch")
    if not allocator.has_free_seat(data, new_batch, enrolment):
        raise ValueError(f"batch {new_batch_id}: capacity {new_batch.capacity} is full")

    old_batch = data.batches[enrolment.batch_id]
    free = old_batch.centre == new_batch.centre and not enrolment.free_transfer_used
    gross = money("0") if free else fees.record_transfer_fee(data, enrolment, on)
    enrolment.free_transfer_used |= free

    fees.record_original_batch(data, enrolment, old_batch.id)
    enrolment.batch_id = new_batch_id
    enrolment.centre = new_batch.centre
    enrolment.medium = new_batch.medium
    enrolment.timing = new_batch.timing
    _end_merge_notice(data, enrolment)
    return gross


def change_course(data, enrolment, new_course: str, on: date):
    """Upgrade or downgrade; return the amount billed as Decimal (BR-10).
    Bill it with fees.apply_course_change(data, enrolment, new_course, on).

    The student moves to a batch of the new course at the same centre, medium and
    timing. With no seat there, nothing is billed or changed."""
    _require_seated(enrolment, "course change")
    if new_course not in data.courses:
        raise ValueError(f"unknown course {new_course}")
    if new_course == enrolment.course:
        raise ValueError(f"enrolment {enrolment.id}: already on course {new_course}")
    seat = allocator.seat_for(data, enrolment, new_course)
    if seat is None:
        raise ValueError(f"enrolment {enrolment.id}: no seat in a {new_course} batch")

    fees.record_original_batch(data, enrolment, enrolment.batch_id)
    amount = fees.apply_course_change(data, enrolment, new_course, on)
    enrolment.course = new_course
    enrolment.batch_id = seat.id
    _end_merge_notice(data, enrolment)
    return amount
