"""Owner: Devananda. BR-09, BR-10. Amounts come from fees."""
from datetime import date

from . import fees
from .models import Status
from .money import money


_transfer_counts: dict[int, int] = {}


def transfer(data, enrolment, new_batch_id: str, on: date):
    """Return the charge as Decimal (BR-09). Bill it with
    fees.record_transfer_fee(data, enrolment, on)."""
    if enrolment.status not in (Status.CONFIRMED, Status.MERGE_NOTIFIED, Status.SUSPENDED):
        raise ValueError(
            f"enrolment {enrolment.id}: transfer not allowed from {enrolment.status.value}"
        )
    if new_batch_id not in data.batches:
        raise ValueError(f"unknown batch {new_batch_id}")

    new_batch = data.batches[new_batch_id]
    if new_batch.course != enrolment.course:
        raise ValueError(
            f"enrolment {enrolment.id}: transfer batch {new_batch_id} "
            f"is for course {new_batch.course}, not {enrolment.course}"
        )

    occupied = sum(
        1
        for e in data.enrolments
        if e.batch_id == new_batch_id
        and e.status in (Status.CONFIRMED, Status.MERGE_NOTIFIED, Status.SUSPENDED)
        and e.id != enrolment.id
    )
    if occupied >= new_batch.capacity:
        raise ValueError(
            f"batch {new_batch_id}: capacity {new_batch.capacity} is full"
        )

    old_batch = data.batches.get(enrolment.batch_id) if enrolment.batch_id else None
    same_centre_course = bool(
        old_batch
        and old_batch.centre == new_batch.centre
        and old_batch.course == new_batch.course
    )

    key = id(enrolment)
    transfer_count = _transfer_counts.get(key, 0)
    charge = money("0") if same_centre_course and transfer_count == 0 else fees.TRANSFER_FEE

    if charge > 0:
        gross = fees.record_transfer_fee(data, enrolment, on)
    else:
        gross = money("0")

    _transfer_counts[key] = transfer_count + 1
    fees.record_original_batch(data, enrolment, old_batch.id if old_batch else new_batch_id)
    enrolment.batch_id = new_batch_id
    enrolment.centre = new_batch.centre
    enrolment.medium = new_batch.medium
    enrolment.timing = new_batch.timing

    if enrolment.status != Status.CONFIRMED:
        enrolment.move_to(Status.CONFIRMED)
    return gross


def change_course(data, enrolment, new_course: str, on: date):
    """Upgrade or downgrade; return the amount billed as Decimal (BR-10).
    Bill it with fees.apply_course_change(data, enrolment, new_course, on)."""
    if enrolment.status not in (Status.CONFIRMED, Status.MERGE_NOTIFIED, Status.SUSPENDED):
        raise ValueError(
            f"enrolment {enrolment.id}: course change not allowed from {enrolment.status.value}"
        )
    if new_course not in data.courses:
        raise ValueError(f"unknown course {new_course}")

    amount = fees.apply_course_change(data, enrolment, new_course, on)
    enrolment.course = new_course
    if enrolment.status != Status.CONFIRMED:
        enrolment.move_to(Status.CONFIRMED)
    return amount
