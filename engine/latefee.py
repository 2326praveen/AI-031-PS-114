"""Owner: Praveen. BR-06 (late fee, suspension) and BR-11 referral trigger."""
from datetime import date
from decimal import Decimal

from .fees import (GST_RATE, REFERRAL_CREDIT, apply_referral_credit, get_ledger,
                   record_original_batch)
from .models import Status
from .money import money

GRACE_DAYS = 10
LATE_FEE_PER_DAY = money("100")
LATE_FEE_CAP = money("3000")
SUSPENSION_DAYS = 30


def compute_late_fee(due_date: date, on: date) -> Decimal:
    """Late fee for one instalment as of ``on`` (A5).

    Days 0..10 overdue are in grace (Rs 0). Day 11 overdue is Rs 100, increasing
    by Rs 100/day up to Rs 3,000 per instalment.
    """
    overdue_days = (on - due_date).days
    if overdue_days <= GRACE_DAYS:
        return money("0")
    chargeable = overdue_days - GRACE_DAYS
    return min(money(chargeable * LATE_FEE_PER_DAY), LATE_FEE_CAP)


def _is_settled(inst) -> bool:
    return inst.paid >= money(inst.amount + inst.late_fee)


def _accrue_if_unsettled(inst, on: date) -> None:
    if _is_settled(inst):
        return
    accrued = compute_late_fee(inst.due_date, on)
    if accrued > inst.late_fee:
        inst.late_fee = accrued


def _has_suspension_overdue(statement, on: date) -> bool:
    return any(
        not _is_settled(inst) and (on - inst.due_date).days >= SUSPENSION_DAYS
        for inst in statement.instalments
    )


def _allocate_to_bucket(inst, bucket, amount: Decimal) -> Decimal:
    """Apply ``amount`` to late fee first, then exam, processing, material, tuition.

    Returns the unused remainder after filling this instalment.
    """
    remaining = money(amount)
    applied = money("0")

    unpaid_late = money(inst.late_fee - bucket.paid_late_fee)
    if remaining > 0 and unpaid_late > 0:
        take = min(remaining, unpaid_late)
        bucket.paid_late_fee = money(bucket.paid_late_fee + take)
        remaining = money(remaining - take)
        applied = money(applied + take)

    for base_attr, paid_base_attr, gst_attr, paid_gst_attr in (
        ("exam_fee", "paid_exam_fee", "exam_gst", "paid_exam_gst"),
        ("processing_fee", "paid_processing_fee", "processing_gst", "paid_processing_gst"),
        ("material", "paid_material", "material_gst", "paid_material_gst"),
        ("tuition", "paid_tuition", "tuition_gst", "paid_tuition_gst"),
        ("charge", "paid_charge", "charge_gst", "paid_charge_gst"),
    ):
        if remaining <= 0:
            break
        gap_base = money(getattr(bucket, base_attr) - getattr(bucket, paid_base_attr))
        gap_gst = money(getattr(bucket, gst_attr) - getattr(bucket, paid_gst_attr))
        gap_gross = money(gap_base + gap_gst)
        if gap_gross <= 0:
            continue
        take = min(remaining, gap_gross)
        if take == gap_gross:
            base_take, gst_take = gap_base, gap_gst
        else:
            # Split partial component payments into base + 18% GST so refunds
            # never treat collected GST as refundable principal.
            base_take = min(money(take * Decimal(100) / Decimal(100 + GST_RATE)), gap_base)
            gst_take = money(take - base_take)
            if gst_take > gap_gst:
                gst_take = gap_gst
                base_take = money(take - gst_take)
        setattr(bucket, paid_base_attr, money(getattr(bucket, paid_base_attr) + base_take))
        setattr(bucket, paid_gst_attr, money(getattr(bucket, paid_gst_attr) + gst_take))
        remaining = money(remaining - take)
        applied = money(applied + take)

    inst.paid = money(inst.paid + applied)
    return remaining


def _maybe_trigger_referral(data, enrolment, ledger, statement) -> None:
    """Grant Rs 5,000 credit to referrer once referred student settles instalment 2."""
    if enrolment.plan not in (2, 4):
        return
    if enrolment.id in ledger.referral_credited:
        return
    if len(statement.instalments) < 2 or not _is_settled(statement.instalments[1]):
        return

    student = data.students[enrolment.student_id]
    referrer_id = student.referrer_id
    if not referrer_id or referrer_id == student.id or referrer_id not in data.students:
        return

    ledger.referral_credited.add(enrolment.id)
    apply_referral_credit(data, referrer_id, REFERRAL_CREDIT)


def record_payment(data, enrolment, amount: Decimal, on: date) -> None:
    """Apply a payment on date ``on`` across instalments in sequence order (BR-06).

    Late fees due as of ``on`` are accrued first so the caller's payment is
    checked against the real balance owed on that day. If a suspended enrolment
    clears all instalments >= 30 days overdue, it returns to CONFIRMED.
    """
    payment = money(amount)
    if payment <= 0:
        raise ValueError(f"enrolment {enrolment.id}: payment amount must be positive")
    if enrolment.status in (Status.REJECTED, Status.DROPPED, Status.REFUNDED):
        raise ValueError(
            f"enrolment {enrolment.id}: payment not allowed in status {enrolment.status.value}"
        )

    ledger = get_ledger(data)
    statement = ledger.statements.get(enrolment.id)
    breakdown = ledger.breakdowns.get(enrolment.id)
    if statement is None or breakdown is None:
        raise ValueError(f"no fee statement for enrolment {enrolment.id}")

    if enrolment.batch_id:
        record_original_batch(data, enrolment, enrolment.batch_id)

    for inst in statement.instalments:
        _accrue_if_unsettled(inst, on)

    outstanding = sum(
        (max(money("0"), money(inst.amount + inst.late_fee - inst.paid))
         for inst in statement.instalments),
        Decimal("0.00"),
    )
    if payment > outstanding:
        raise ValueError(
            f"enrolment {enrolment.id}: payment {payment} exceeds outstanding balance {outstanding}"
        )

    remaining = payment
    for inst, bucket in zip(statement.instalments, breakdown.buckets):
        if remaining <= 0:
            break
        remaining = _allocate_to_bucket(inst, bucket, remaining)

    if enrolment.status == Status.SUSPENDED and not _has_suspension_overdue(statement, on):
        enrolment.move_to(Status.CONFIRMED)

    _maybe_trigger_referral(data, enrolment, ledger, statement)

    # A referral credit may have cleared an overdue instalment on the referrer.
    student = data.students[enrolment.student_id]
    if student.referrer_id:
        for ref_enr_id, ref_stmt in ledger.statements.items():
            ref_enr = ledger.enrolments.get(ref_enr_id)
            if (ref_enr is not None
                    and ref_enr.student_id == student.referrer_id
                    and ref_enr.status == Status.SUSPENDED
                    and not _has_suspension_overdue(ref_stmt, on)):
                ref_enr.move_to(Status.CONFIRMED)


def apply_overdue(data, enrolments, on: date) -> None:
    """End-of-day late-fee accrual and suspension check, run after payments (BR-06)."""
    ledger = get_ledger(data)
    for enrolment in enrolments:
        if enrolment.batch_id:
            record_original_batch(data, enrolment, enrolment.batch_id)
        if enrolment.status == Status.MERGE_NOTIFIED:
            ledger.merge_notice_dates.setdefault(enrolment.id, on)
            continue
        if enrolment.status not in (Status.CONFIRMED, Status.SUSPENDED):
            continue

        statement = ledger.statements.get(enrolment.id)
        if statement is None:
            continue

        for inst in statement.instalments:
            _accrue_if_unsettled(inst, on)

        if enrolment.status == Status.CONFIRMED and _has_suspension_overdue(statement, on):
            enrolment.move_to(Status.SUSPENDED)
            data.students[enrolment.student_id].suspension_count += 1
