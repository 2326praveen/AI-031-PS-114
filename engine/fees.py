"""Owner: Praveen. BR-05, BR-11.

Fee calculation (tuition waiver + sibling cap, plan 1 discount, material, exam
series, processing fee for plan 4, 18% GST, instalment schedule), referral
credit ledger, and shared per-``Data`` billing state used by latefee, refunds,
and report_fees without modifying engine/models.py or engine/loader.py.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
import weakref

from .models import FeeStatement, Instalment, Status
from .money import money, percent_of

MATERIAL_FEE = money("12000")
EXAM_FEE = money("8000")
PROCESSING_FEE_PLAN_4 = money("2000")
TRANSFER_FEE = money("2500")
REFERRAL_CREDIT = money("5000")

GST_RATE = 18
PLAN_1_DISCOUNT_PCT = 5
SIBLING_DISCOUNT_PCT = 10
MAX_COMBINED_WAIVER_PCT = 90
MAX_SUSPENSIONS_FOR_PLAN_4 = 2
DOWNGRADE_PENALTY_PCT = 10

PLAN_OFFSETS: dict[int, tuple[int, ...]] = {
    1: (0,),
    2: (0, 60),
    4: (0, 60, 120, 180),
}


@dataclass
class InstalmentBuckets:
    """Exact component breakdown inside one instalment (principal + its GST).

    Separating fixed charges from tuition guarantees that partial payments and
    late fees never leak into the refundable tuition base (A2, A3, BR-08).
    """
    exam_fee: Decimal = Decimal("0.00")
    exam_gst: Decimal = Decimal("0.00")
    processing_fee: Decimal = Decimal("0.00")
    processing_gst: Decimal = Decimal("0.00")
    material: Decimal = Decimal("0.00")
    material_gst: Decimal = Decimal("0.00")
    tuition: Decimal = Decimal("0.00")
    tuition_gst: Decimal = Decimal("0.00")

    paid_late_fee: Decimal = Decimal("0.00")
    paid_exam_fee: Decimal = Decimal("0.00")
    paid_exam_gst: Decimal = Decimal("0.00")
    paid_processing_fee: Decimal = Decimal("0.00")
    paid_processing_gst: Decimal = Decimal("0.00")
    paid_material: Decimal = Decimal("0.00")
    paid_material_gst: Decimal = Decimal("0.00")
    paid_tuition: Decimal = Decimal("0.00")
    paid_tuition_gst: Decimal = Decimal("0.00")
    referral_credit_applied: Decimal = Decimal("0.00")
    # Charges added after billing: transfer fee and downgrade penalty (A3).
    charge: Decimal = Decimal("0.00")
    charge_gst: Decimal = Decimal("0.00")
    paid_charge: Decimal = Decimal("0.00")
    paid_charge_gst: Decimal = Decimal("0.00")


@dataclass
class FeeBreakdown:
    """Full audit breakdown for a FeeStatement."""
    enrolment_id: str
    base_tuition: Decimal
    scholarship_pct: int
    sibling_pct: int
    combined_pct: int
    waiver_amount: Decimal
    pre_plan_tuition_net: Decimal
    plan_discount_pct: int
    plan_discount: Decimal
    tuition_billed: Decimal
    material: Decimal
    exam_fee: Decimal
    processing_fee: Decimal
    tuition_gst: Decimal
    material_gst: Decimal
    exam_gst: Decimal
    processing_gst: Decimal
    transfer_fee: Decimal = Decimal("0.00")
    transfer_gst: Decimal = Decimal("0.00")
    downgrade_penalty: Decimal = Decimal("0.00")
    downgrade_penalty_gst: Decimal = Decimal("0.00")
    credit_due: Decimal = Decimal("0.00")  # overpaid on a downgrade
    referral_credit_applied: Decimal = Decimal("0.00")
    buckets: list[InstalmentBuckets] = field(default_factory=list)


@dataclass
class RefundDetail:
    """Extra audit metadata for a RefundOrder printed by report_fees."""
    enrolment_id: str
    tuition_refund: Decimal
    material_refund: Decimal
    tuition_paid: Decimal
    material_paid: Decimal
    merge_exit: bool = False
    clawback_until: date | None = None
    final_status: str = ""


@dataclass
class _Ledger:
    statements: dict[str, FeeStatement] = field(default_factory=dict)
    breakdowns: dict[str, FeeBreakdown] = field(default_factory=dict)
    original_batches: dict[str, str] = field(default_factory=dict)
    merge_notice_dates: dict[str, date] = field(default_factory=dict)
    referral_credited: set[str] = field(default_factory=set)
    pending_referral_credits: dict[str, Decimal] = field(default_factory=dict)
    refund_details: dict[str, RefundDetail] = field(default_factory=dict)
    enrolments: dict[str, object] = field(default_factory=dict)


_LEDGERS: dict[int, tuple[weakref.ref, _Ledger]] = {}


def get_ledger(data) -> _Ledger:
    """Return the billing ledger attached to ``data`` (created on first use)."""
    key = id(data)
    entry = _LEDGERS.get(key)
    if entry is not None and entry[0]() is data:
        return entry[1]
    ledger = _Ledger()

    def _cleanup(ref, k=key):
        cur = _LEDGERS.get(k)
        if cur is not None and cur[0] is ref:
            _LEDGERS.pop(k, None)

    _LEDGERS[key] = (weakref.ref(data, _cleanup), ledger)
    return ledger


def is_plan_allowed(student, plan: int) -> bool:
    """Return False if ``plan`` is invalid or 4-instalment is locked (BR-06)."""
    if plan not in PLAN_OFFSETS:
        return False
    if plan == 4 and student.suspension_count >= MAX_SUSPENSIONS_FOR_PLAN_4:
        return False
    return True


def _split_tuition(tuition: Decimal, count: int) -> tuple[list[Decimal], list[Decimal]]:
    """Split tuition and its 18% GST equally; last instalment takes remainder (A14)."""
    per_tuition = money(tuition / count)
    tuitions: list[Decimal] = []
    for idx in range(count):
        if idx < count - 1:
            tuitions.append(per_tuition)
        else:
            tuitions.append(money(tuition - per_tuition * (count - 1)))

    total_gst = percent_of(tuition, GST_RATE)
    gsts: list[Decimal] = []
    for idx, part in enumerate(tuitions):
        if idx < count - 1:
            gsts.append(percent_of(part, GST_RATE))
        else:
            gsts.append(money(total_gst - sum(gsts, Decimal("0.00"))))
    return tuitions, gsts


def _sibling_discount_pct(data, student) -> int:
    if (student.sibling_of
            and student.sibling_of != student.id
            and student.sibling_of in data.students):
        return SIBLING_DISCOUNT_PCT
    return 0


def _compute_tuition(base_tuition: Decimal, scholarship_pct: int,
                     sibling_pct: int, plan: int) -> tuple[int, Decimal, Decimal, Decimal, Decimal]:
    """Return (combined_pct, waiver_amt, pre_plan_net, plan_discount, billed)."""
    combined_pct = min(scholarship_pct + sibling_pct, MAX_COMBINED_WAIVER_PCT)
    waiver_amt = percent_of(base_tuition, combined_pct)
    pre_plan_net = money(base_tuition - waiver_amt)
    discount_pct = PLAN_1_DISCOUNT_PCT if plan == 1 else 0
    plan_discount = percent_of(pre_plan_net, discount_pct)
    billed = money(pre_plan_net - plan_discount)
    return combined_pct, waiver_amt, pre_plan_net, plan_discount, billed


def _reduce_bucket_by_credit(bucket: InstalmentBuckets, credit: Decimal) -> Decimal:
    """Apply referral credit against unpaid target fields; return amount used.

    Deducts from unpaid tuition (+ proportional GST) down through material,
    processing, and exam so cash actually paid never exceeds refundable base.
    """
    remaining = money(credit)
    if remaining <= 0:
        return money("0")

    unpaid_tuition_gross = money(
        (bucket.tuition - bucket.paid_tuition)
        + (bucket.tuition_gst - bucket.paid_tuition_gst)
    )
    if unpaid_tuition_gross > 0:
        take = min(remaining, unpaid_tuition_gross)
        if take == unpaid_tuition_gross:
            bucket.tuition = bucket.paid_tuition
            bucket.tuition_gst = bucket.paid_tuition_gst
        else:
            net_cut = money(take * Decimal(100) / Decimal(100 + GST_RATE))
            max_net = money(bucket.tuition - bucket.paid_tuition)
            net_cut = min(net_cut, max_net)
            gst_cut = money(take - net_cut)
            max_gst = money(bucket.tuition_gst - bucket.paid_tuition_gst)
            if gst_cut > max_gst:
                gst_cut = max_gst
                net_cut = money(take - gst_cut)
            bucket.tuition = money(bucket.tuition - net_cut)
            bucket.tuition_gst = money(bucket.tuition_gst - gst_cut)
        remaining = money(remaining - take)

    for base_attr, gst_attr, paid_base_attr, paid_gst_attr in (
        ("material", "material_gst", "paid_material", "paid_material_gst"),
        ("processing_fee", "processing_gst", "paid_processing_fee", "paid_processing_gst"),
        ("exam_fee", "exam_gst", "paid_exam_fee", "paid_exam_gst"),
        ("charge", "charge_gst", "paid_charge", "paid_charge_gst"),
    ):
        if remaining <= 0:
            break
        u_base = money(getattr(bucket, base_attr) - getattr(bucket, paid_base_attr))
        u_gst = money(getattr(bucket, gst_attr) - getattr(bucket, paid_gst_attr))
        u_gross = money(u_base + u_gst)
        if u_gross <= 0:
            continue
        take = min(remaining, u_gross)
        if take == u_gross:
            setattr(bucket, base_attr, getattr(bucket, paid_base_attr))
            setattr(bucket, gst_attr, getattr(bucket, paid_gst_attr))
        else:
            net_cut = money(take * Decimal(100) / Decimal(100 + GST_RATE))
            net_cut = min(net_cut, u_base)
            gst_cut = money(take - net_cut)
            if gst_cut > u_gst:
                gst_cut = u_gst
                net_cut = money(take - gst_cut)
            setattr(bucket, base_attr, money(getattr(bucket, base_attr) - net_cut))
            setattr(bucket, gst_attr, money(getattr(bucket, gst_attr) - gst_cut))
        remaining = money(remaining - take)

    used = money(credit - remaining)
    bucket.referral_credit_applied = money(bucket.referral_credit_applied + used)
    return used


def apply_referral_credit(data, referrer_id: str, amount: Decimal) -> Decimal:
    """Apply ``amount`` credit to the referrer's next due instalment (A13).

    Any leftover stays queued under ``pending_referral_credits[referrer_id]``
    and will be consumed automatically if the referrer enrols later.
    """
    ledger = get_ledger(data)
    remaining = money(amount)
    if remaining <= 0:
        return money("0")

    candidates = []
    for enr_id, stmt in ledger.statements.items():
        enr = ledger.enrolments.get(enr_id)
        if enr is None or enr.student_id != referrer_id:
            continue
        if enr.status in (Status.REJECTED, Status.DROPPED, Status.REFUNDED):
            continue
        bd = ledger.breakdowns[enr_id]
        for inst, bucket in zip(stmt.instalments, bd.buckets):
            if inst.paid < money(inst.amount + inst.late_fee):
                candidates.append((inst.due_date, enr_id, inst.seq, inst, bucket, bd))

    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    total_applied = money("0")
    for _, _, _, inst, bucket, bd in candidates:
        if remaining <= 0:
            break
        unpaid_principal = money(inst.amount - max(money("0"), money(inst.paid - bucket.paid_late_fee)))
        if unpaid_principal <= 0:
            continue
        take = min(remaining, unpaid_principal)
        used = _reduce_bucket_by_credit(bucket, take)
        inst.amount = money(inst.amount - used)
        bd.referral_credit_applied = money(bd.referral_credit_applied + used)
        remaining = money(remaining - used)
        total_applied = money(total_applied + used)

    if remaining > 0:
        prev = ledger.pending_referral_credits.get(referrer_id, money("0"))
        ledger.pending_referral_credits[referrer_id] = money(prev + remaining)
    return total_applied


def build_statement(data, enrolment) -> FeeStatement:
    """Return a FeeStatement for ``enrolment`` and store it in the data ledger.

    Precedence (BR-12): base tuition -> (scholarship waiver + sibling discount,
    capped at 90%) -> plan 1 discount (5%) -> material, exam series, processing
    fee (plan 4) -> 18% GST -> instalment schedule (A2, A14).

    Note: ``FeeStatement.tuition_net`` holds the billed tuition after plan
    discount so statements match invoice totals and refund bases; the
    pre-plan net tuition is retained in ``FeeBreakdown``.
    """
    if enrolment.plan not in PLAN_OFFSETS:
        raise ValueError(f"enrolment {enrolment.id}: invalid plan {enrolment.plan}; must be 1, 2 or 4")

    student = data.students[enrolment.student_id]
    if enrolment.status == Status.REJECTED:
        stmt = FeeStatement(
            enrolment.id, money("0"), money("0"), money("0"), money("0"), money("0"), []
        )
        ledger = get_ledger(data)
        ledger.statements[enrolment.id] = stmt
        ledger.enrolments[enrolment.id] = enrolment
        ledger.breakdowns[enrolment.id] = FeeBreakdown(
            enrolment.id, money("0"), enrolment.waiver_pct, 0, 0, money("0"),
            money("0"), 0, money("0"), money("0"), money("0"), money("0"),
            money("0"), money("0"), money("0"), money("0"), money("0"), []
        )
        return stmt

    if not is_plan_allowed(student, enrolment.plan):
        raise ValueError(
            f"enrolment {enrolment.id}: student {student.id} has {student.suspension_count} "
            f"suspensions and cannot select the 4-instalment plan (BR-06)"
        )

    course = data.courses[enrolment.course]
    base_tuition = money(course.tuition)
    scholarship_pct = enrolment.waiver_pct
    sibling_pct = _sibling_discount_pct(data, student)
    combined_pct, waiver_amt, pre_plan_net, plan_discount, tuition_billed = _compute_tuition(
        base_tuition, scholarship_pct, sibling_pct, enrolment.plan
    )

    material = MATERIAL_FEE
    exam_fee = EXAM_FEE
    processing_fee = PROCESSING_FEE_PLAN_4 if enrolment.plan == 4 else money("0")

    tuition_gst = percent_of(tuition_billed, GST_RATE)
    material_gst = percent_of(material, GST_RATE)
    exam_gst = percent_of(exam_fee, GST_RATE)
    processing_gst = percent_of(processing_fee, GST_RATE)
    total_gst = money(tuition_gst + material_gst + exam_gst + processing_gst)
    total = money(tuition_billed + material + exam_fee + processing_fee + total_gst)

    offsets = PLAN_OFFSETS[enrolment.plan]
    tuition_parts, tuition_gst_parts = _split_tuition(tuition_billed, len(offsets))

    instalments: list[Instalment] = []
    buckets: list[InstalmentBuckets] = []
    for idx, offset in enumerate(offsets):
        b = InstalmentBuckets(
            tuition=tuition_parts[idx],
            tuition_gst=tuition_gst_parts[idx],
        )
        if idx == 0:
            b.material = material
            b.material_gst = material_gst
            b.exam_fee = exam_fee
            b.exam_gst = exam_gst
            b.processing_fee = processing_fee
            b.processing_gst = processing_gst
        inst_amount = money(
            b.tuition + b.tuition_gst
            + b.material + b.material_gst
            + b.exam_fee + b.exam_gst
            + b.processing_fee + b.processing_gst
        )
        instalments.append(Instalment(
            seq=idx + 1,
            due_date=enrolment.enrol_date + timedelta(days=offset),
            amount=inst_amount,
        ))
        buckets.append(b)

    stmt = FeeStatement(
        enrolment_id=enrolment.id,
        tuition_net=tuition_billed,
        material=material,
        exam_fee=exam_fee,
        gst=total_gst,
        total=total,
        instalments=instalments,
    )
    breakdown = FeeBreakdown(
        enrolment_id=enrolment.id,
        base_tuition=base_tuition,
        scholarship_pct=scholarship_pct,
        sibling_pct=sibling_pct,
        combined_pct=combined_pct,
        waiver_amount=waiver_amt,
        pre_plan_tuition_net=pre_plan_net,
        plan_discount_pct=PLAN_1_DISCOUNT_PCT if enrolment.plan == 1 else 0,
        plan_discount=plan_discount,
        tuition_billed=tuition_billed,
        material=material,
        exam_fee=exam_fee,
        processing_fee=processing_fee,
        tuition_gst=tuition_gst,
        material_gst=material_gst,
        exam_gst=exam_gst,
        processing_gst=processing_gst,
        buckets=buckets,
    )

    ledger = get_ledger(data)
    ledger.statements[enrolment.id] = stmt
    ledger.breakdowns[enrolment.id] = breakdown
    ledger.enrolments[enrolment.id] = enrolment
    if enrolment.batch_id and enrolment.id not in ledger.original_batches:
        ledger.original_batches[enrolment.id] = enrolment.batch_id

    pending = ledger.pending_referral_credits.pop(student.id, money("0"))
    if pending > 0:
        apply_referral_credit(data, student.id, pending)
    return stmt


def record_original_batch(data, enrolment, batch_id: str) -> None:
    """Remember the initial batch so transfers/merges never reset the refund clock (A9)."""
    ledger = get_ledger(data)
    if enrolment.id not in ledger.original_batches:
        ledger.original_batches[enrolment.id] = batch_id


def _open_instalment(statement, breakdown, on: date):
    """The next instalment due on or after ``on``, or a new one due that day, so a
    new charge is never born overdue."""
    for inst, bucket in zip(statement.instalments, breakdown.buckets):
        if inst.due_date >= on:
            return inst, bucket
    inst = Instalment(seq=len(statement.instalments) + 1, due_date=on, amount=money("0"))
    bucket = InstalmentBuckets()
    statement.instalments.append(inst)
    breakdown.buckets.append(bucket)
    return inst, bucket


def record_transfer_fee(data, enrolment, on: date, amount: Decimal = TRANSFER_FEE) -> Decimal:
    """Record a non-refundable transfer charge plus 18% GST (BR-09, A3, A4).

    Returns the gross charge (fee + GST). Existing instalment due dates are untouched.
    """
    ledger = get_ledger(data)
    stmt = ledger.statements.get(enrolment.id)
    bd = ledger.breakdowns.get(enrolment.id)
    if stmt is None or bd is None:
        raise ValueError(f"no fee statement for enrolment {enrolment.id}")

    fee = money(amount)
    gst = percent_of(fee, GST_RATE)
    bd.transfer_fee = money(bd.transfer_fee + fee)
    bd.transfer_gst = money(bd.transfer_gst + gst)
    inst, bucket = _open_instalment(stmt, bd, on)
    bucket.charge = money(bucket.charge + fee)
    bucket.charge_gst = money(bucket.charge_gst + gst)
    inst.amount = money(inst.amount + fee + gst)
    stmt.gst = money(stmt.gst + gst)
    stmt.total = money(stmt.total + fee + gst)
    return money(fee + gst)


def apply_course_change(data, enrolment, new_course_code: str, on: date) -> Decimal:
    """Compute and apply the fee delta for a course upgrade or downgrade (BR-10).

    Money already paid above the new fee is recorded as ``credit_due``.

    - Upgrade: net tuition difference + 18% GST is billed on the next open
      instalment (existing waiver percentage and sibling discount carry over).
    - Downgrade: allowed only before batch start; charges 10% of the net tuition
      difference + 18% GST (non-refundable) and reduces remaining tuition.

    Returns the net billed delta (positive for upgrade charge, negative for
    downgrade reduction net of the 10% penalty).
    """
    ledger = get_ledger(data)
    stmt = ledger.statements.get(enrolment.id)
    bd = ledger.breakdowns.get(enrolment.id)
    if stmt is None or bd is None:
        raise ValueError(f"no fee statement for enrolment {enrolment.id}")
    if new_course_code not in data.courses:
        raise ValueError(f"unknown course {new_course_code}")

    new_base = money(data.courses[new_course_code].tuition)
    _, new_waiver_amt, new_pre_plan, new_plan_disc, new_billed = _compute_tuition(
        new_base, bd.scholarship_pct, bd.sibling_pct, enrolment.plan
    )
    diff = money(new_billed - bd.tuition_billed)
    if diff == 0:
        return money("0")

    new_tuition_gst = percent_of(new_billed, GST_RATE)
    if diff > 0:
        diff_gst = money(new_tuition_gst - bd.tuition_gst)
        last_inst, last_bucket = _open_instalment(stmt, bd, on)
        last_bucket.tuition = money(last_bucket.tuition + diff)
        last_bucket.tuition_gst = money(last_bucket.tuition_gst + diff_gst)
        last_inst.amount = money(last_inst.amount + diff + diff_gst)

        bd.base_tuition = new_base
        bd.waiver_amount = new_waiver_amt
        bd.pre_plan_tuition_net = new_pre_plan
        bd.plan_discount = new_plan_disc
        bd.tuition_billed = new_billed
        bd.tuition_gst = new_tuition_gst
        stmt.tuition_net = new_billed
        stmt.gst = money(stmt.gst + diff_gst)
        stmt.total = money(stmt.total + diff + diff_gst)
        return money(diff + diff_gst)

    orig_id = ledger.original_batches.get(enrolment.id, enrolment.batch_id)
    if orig_id and orig_id in data.batches:
        start_date = data.batches[orig_id].start_date
        if on >= start_date:
            raise ValueError(
                f"enrolment {enrolment.id}: downgrade not allowed on or after batch start ({start_date})"
            )

    reduction = money(-diff)
    reduction_gst = money(bd.tuition_gst - new_tuition_gst)
    penalty = percent_of(reduction, DOWNGRADE_PENALTY_PCT)
    penalty_gst = percent_of(penalty, GST_RATE)

    # Remove the tuition reduction from the latest instalments first so earlier
    # already-paid instalments stay undisturbed where possible.
    rem_net = reduction
    rem_gst = reduction_gst
    for inst, bucket in reversed(list(zip(stmt.instalments, bd.buckets))):
        if rem_net <= 0 and rem_gst <= 0:
            break
        avail_net = money(bucket.tuition - bucket.paid_tuition)
        avail_gst = money(bucket.tuition_gst - bucket.paid_tuition_gst)
        cut_net = min(rem_net, avail_net)
        cut_gst = min(rem_gst, avail_gst)
        if cut_net > 0 or cut_gst > 0:
            bucket.tuition = money(bucket.tuition - cut_net)
            bucket.tuition_gst = money(bucket.tuition_gst - cut_gst)
            inst.amount = money(inst.amount - cut_net - cut_gst)
            rem_net = money(rem_net - cut_net)
            rem_gst = money(rem_gst - cut_gst)

    # Whatever could not come off unpaid amounts was already paid: hold it as credit.
    credit = money("0")
    for inst, bucket in reversed(list(zip(stmt.instalments, bd.buckets))):
        cut_net = min(rem_net, bucket.paid_tuition)
        cut_gst = min(rem_gst, bucket.paid_tuition_gst)
        bucket.tuition = money(bucket.tuition - cut_net)
        bucket.paid_tuition = money(bucket.paid_tuition - cut_net)
        bucket.tuition_gst = money(bucket.tuition_gst - cut_gst)
        bucket.paid_tuition_gst = money(bucket.paid_tuition_gst - cut_gst)
        inst.amount = money(inst.amount - cut_net - cut_gst)
        inst.paid = money(inst.paid - cut_net - cut_gst)
        rem_net = money(rem_net - cut_net)
        rem_gst = money(rem_gst - cut_gst)
        credit = money(credit + cut_net + cut_gst)

    # The penalty comes out of that credit first; the rest is billed.
    inst, bucket = _open_instalment(stmt, bd, on)
    bucket.charge = money(bucket.charge + penalty)
    bucket.charge_gst = money(bucket.charge_gst + penalty_gst)
    inst.amount = money(inst.amount + penalty + penalty_gst)
    used = min(credit, money(penalty + penalty_gst))
    used_net = min(penalty, money(used * Decimal(100) / Decimal(100 + GST_RATE)))
    bucket.paid_charge = money(bucket.paid_charge + used_net)
    bucket.paid_charge_gst = money(bucket.paid_charge_gst + used - used_net)
    inst.paid = money(inst.paid + used)
    bd.credit_due = money(bd.credit_due + credit - used)

    bd.base_tuition = new_base
    bd.waiver_amount = new_waiver_amt
    bd.pre_plan_tuition_net = new_pre_plan
    bd.plan_discount = new_plan_disc
    bd.tuition_billed = new_billed
    bd.tuition_gst = money(bd.tuition_gst - reduction_gst)
    bd.downgrade_penalty = money(bd.downgrade_penalty + penalty)
    bd.downgrade_penalty_gst = money(bd.downgrade_penalty_gst + penalty_gst)
    stmt.tuition_net = new_billed
    stmt.gst = money(stmt.gst - reduction_gst + penalty_gst)
    stmt.total = money(stmt.total - reduction - reduction_gst + penalty + penalty_gst)
    return money(penalty + penalty_gst - reduction - reduction_gst)


def total_paid_components(data, enrolment_id: str) -> tuple[Decimal, Decimal]:
    """Return (tuition_paid, material_paid) excluding GST and non-refundable fees."""
    bd = get_ledger(data).breakdowns.get(enrolment_id)
    if bd is None:
        return money("0"), money("0")
    tuition_paid = sum((b.paid_tuition for b in bd.buckets), Decimal("0.00"))
    material_paid = sum((b.paid_material for b in bd.buckets), Decimal("0.00"))
    return money(tuition_paid), money(material_paid)
