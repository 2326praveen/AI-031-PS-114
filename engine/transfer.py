"""Owner: Devananda. BR-09, BR-10. Amounts come from fees."""
from datetime import date


def transfer(data, enrolment, new_batch_id: str, on: date):
    """Return the charge as Decimal (BR-09). Bill it with
    fees.record_transfer_fee(data, enrolment, on)."""
    raise NotImplementedError("transfer.transfer (BR-09)")


def change_course(data, enrolment, new_course: str, on: date):
    """Upgrade or downgrade; return the amount billed as Decimal (BR-10).
    Bill it with fees.apply_course_change(data, enrolment, new_course, on)."""
    raise NotImplementedError("transfer.change_course (BR-10)")
