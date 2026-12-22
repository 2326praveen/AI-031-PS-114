"""Owner: Praveen. BR-06."""
from datetime import date
from decimal import Decimal


def record_payment(data, enrolment, amount: Decimal, on: date) -> None:
    raise NotImplementedError("latefee.record_payment (BR-06)")


def apply_overdue(data, enrolments, on: date) -> None:
    """End-of-day suspension check, run after the day's payments."""
    raise NotImplementedError("latefee.apply_overdue (BR-06)")
