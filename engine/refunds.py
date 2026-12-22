"""Owner: Praveen. BR-07, BR-08."""
from datetime import date


def refund(data, enrolment, on: date, material_unopened: bool):
    """Return a RefundOrder. For a STAR dropout set
    student.waiver_forfeited_until (BR-08)."""
    raise NotImplementedError("refunds.refund (BR-07, BR-08)")
