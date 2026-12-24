"""Owner: Praveen. BR-07 (refund ladder), BR-08 (waiver clawback)."""
from datetime import date, timedelta

from .fees import (GST_RATE, RefundDetail, get_ledger, record_original_batch,
                   total_paid_components)
from .models import RefundOrder, Status
from .money import money, percent_of

MATERIAL_REFUND_DAYS = 15
MERGE_EXIT_DAYS = 7
CLAWBACK_WINDOW_DAYS = 15
CLAWBACK_FORFEIT_DAYS = 365


def refund_rate(days_from_start: int | None) -> int:
    """Return the tuition refund percentage for ``days_from_start`` (BR-07, A11).

    ``None`` means waitlisted (no batch started yet) -> treated as before start (90%).
    """
    if days_from_start is None or days_from_start < 0:
        return 90
    if days_from_start <= 15:
        return 75
    if days_from_start <= 30:
        return 50
    if days_from_start <= 60:
        return 25
    return 0


def _is_merge_exit_eligible(ledger, enrolment, was_merge_notified: bool, on: date) -> bool:
    if not was_merge_notified:
        return False
    notice_date = ledger.merge_notice_dates.get(enrolment.id)
    if notice_date is None:
        return True
    return (on - notice_date).days <= MERGE_EXIT_DAYS


def refund(data, enrolment, on: date, material_unopened: bool) -> RefundOrder:
    """Process a dropout and return its RefundOrder (BR-07, BR-08).

    - Base is actual net tuition paid after waiver, sibling, and plan discount.
    - Material fee is refunded only if ``material_unopened`` is True and within
      15 days of batch start (or before start / waitlisted).
    - Exam series, processing, transfer, downgrade penalty, and late fees are
      non-refundable (A3), except that a merge exit
      returns every fee paid apart from late fees (BR-04).
    - GST (18%) is refunded proportionally on the refundable base.
    - A STAR-batch student dropping out on days 0..15 after start forfeits
      scholarship waivers on any enrolment for the next 1 year (BR-08, A11).
    - Enrolment stays DROPPED when refund amount is Rs 0.00; otherwise REFUNDED.
    """
    ledger = get_ledger(data)
    was_merge_notified = enrolment.status == Status.MERGE_NOTIFIED

    # Validate transition before mutating ledger or student state.
    enrolment.move_to(Status.DROPPED)

    if enrolment.batch_id:
        record_original_batch(data, enrolment, enrolment.batch_id)

    orig_batch_id = ledger.original_batches.get(enrolment.id, enrolment.batch_id)
    orig_batch = data.batches.get(orig_batch_id) if orig_batch_id else None
    current_batch = data.batches.get(enrolment.batch_id) if enrolment.batch_id else None

    days_from_start = (on - orig_batch.start_date).days if orig_batch is not None else None
    tuition_paid, material_paid = total_paid_components(data, enrolment.id)

    merge_exit = _is_merge_exit_eligible(ledger, enrolment, was_merge_notified, on)
    if merge_exit:
        rate = 100
        material_eligible = True
    else:
        rate = refund_rate(days_from_start)
        material_eligible = material_unopened and (
            days_from_start is None or days_from_start <= MATERIAL_REFUND_DAYS
        )

    tuition_refund = percent_of(tuition_paid, rate)
    material_refund = material_paid if material_eligible else money("0")
    base = money(tuition_refund + material_refund)
    gst = percent_of(base, GST_RATE)
    breakdown = ledger.breakdowns.get(enrolment.id)
    if merge_exit and breakdown is not None:
        # BR-04 "refund in full": every fee and its GST actually paid, not late fees.
        parts = ("exam", "processing", "material", "tuition", "charge")
        fee_attr = {"exam": "paid_exam_fee", "processing": "paid_processing_fee"}
        base = money(sum(getattr(b, fee_attr.get(p, f"paid_{p}"))
                         for b in breakdown.buckets for p in parts))
        gst = money(sum(getattr(b, f"paid_{p}_gst")
                        for b in breakdown.buckets for p in parts))
    amount = money(base + gst)

    clawback_until: date | None = None
    is_star = bool(current_batch and current_batch.is_star)
    if (not merge_exit
            and is_star
            and days_from_start is not None
            and 0 <= days_from_start <= CLAWBACK_WINDOW_DAYS
            and enrolment.waiver_pct > 0):
        student = data.students[enrolment.student_id]
        candidate = on + timedelta(days=CLAWBACK_FORFEIT_DAYS)
        if student.waiver_forfeited_until is None or candidate > student.waiver_forfeited_until:
            student.waiver_forfeited_until = candidate
        clawback_until = student.waiver_forfeited_until

    if amount > 0:
        enrolment.move_to(Status.REFUNDED)

    ledger.refund_details[enrolment.id] = RefundDetail(
        enrolment_id=enrolment.id,
        tuition_refund=tuition_refund,
        material_refund=material_refund,
        tuition_paid=tuition_paid,
        material_paid=material_paid,
        merge_exit=merge_exit,
        clawback_until=clawback_until,
        final_status=enrolment.status.value,
    )
    return RefundOrder(
        enrolment_id=enrolment.id,
        request_date=on,
        rate=rate,
        base=base,
        gst=gst,
        amount=amount,
    )
