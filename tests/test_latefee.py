from datetime import date, timedelta
from decimal import Decimal

import pytest

from engine import fees, latefee
from engine.loader import Data
from engine.models import Batch, Course, Enrolment, Status, Student

DAY = date(2026, 5, 1)


def make_data():
    data = Data()
    data.courses["JEE2"] = Course("JEE2", "JEE 2-year", Decimal("240000.00"))
    data.batches["B1"] = Batch("B1", "JEE2", "C1", "EN", "AM", date(2026, 6, 1), 60, False)
    data.students["S1"] = Student("S1", "Asha")
    data.students["S2"] = Student("S2", "Bala", referrer_id="S1")
    return data


def test_br06_late_fee_grace_daily_and_cap():
    assert latefee.compute_late_fee(DAY, DAY + timedelta(10)) == Decimal("0.00")
    assert latefee.compute_late_fee(DAY, DAY + timedelta(11)) == Decimal("100.00")
    assert latefee.compute_late_fee(DAY, DAY + timedelta(30)) == Decimal("2000.00")
    assert latefee.compute_late_fee(DAY, DAY + timedelta(40)) == Decimal("3000.00")
    assert latefee.compute_late_fee(DAY, DAY + timedelta(60)) == Decimal("3000.00")


def test_br06_payment_on_day_30_clears_dues_without_suspension():
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", DAY, plan=2, waiver_pct=50,
                  batch_id="B1", status=Status.CONFIRMED)
    stmt = fees.build_statement(data, e)
    # Inst 1 = 94400.00; on day 30 overdue, late fee = 2000.00; total due = 96400.00
    day30 = DAY + timedelta(30)
    latefee.record_payment(data, e, Decimal("96400.00"), day30)
    latefee.apply_overdue(data, [e], day30)
    assert stmt.instalments[0].late_fee == Decimal("2000.00")
    assert stmt.instalments[0].paid == Decimal("96400.00")
    assert e.status == Status.CONFIRMED
    assert data.students["S1"].suspension_count == 0


def test_br06_short_payment_on_day_30_suspends():
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", DAY, plan=2, waiver_pct=50,
                  batch_id="B1", status=Status.CONFIRMED)
    fees.build_statement(data, e)
    day30 = DAY + timedelta(30)
    latefee.record_payment(data, e, Decimal("94400.00"), day30)
    latefee.apply_overdue(data, [e], day30)
    assert e.status == Status.SUSPENDED
    assert data.students["S1"].suspension_count == 1


def test_br06_two_suspensions_block_plan4():
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", DAY, plan=2, waiver_pct=50,
                  batch_id="B1", status=Status.CONFIRMED)
    stmt = fees.build_statement(data, e)

    # First suspension on instalment 1 at day 30, then clear it.
    day30 = DAY + timedelta(30)
    latefee.apply_overdue(data, [e], day30)
    latefee.apply_overdue(data, [e], day30 + timedelta(1))  # idempotent while suspended
    assert e.status == Status.SUSPENDED
    assert data.students["S1"].suspension_count == 1
    latefee.record_payment(data, e, stmt.instalments[0].amount + stmt.instalments[0].late_fee, day30 + timedelta(1))
    assert e.status == Status.CONFIRMED

    # Second suspension on instalment 2 (due DAY + 60) at day 90.
    day90 = DAY + timedelta(90)
    latefee.apply_overdue(data, [e], day90)
    assert e.status == Status.SUSPENDED
    assert data.students["S1"].suspension_count == 2

    new_e = Enrolment("E2", "S1", "JEE2", "C1", "EN", "AM", day90, plan=4)
    with pytest.raises(ValueError, match="4-instalment plan"):
        fees.build_statement(data, new_e)


def test_br06_rejects_float_zero_negative_and_overpayment():
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", DAY, plan=1, status=Status.CONFIRMED)
    stmt = fees.build_statement(data, e)
    with pytest.raises(TypeError):
        latefee.record_payment(data, e, 100.0, DAY)
    with pytest.raises(ValueError, match="positive"):
        latefee.record_payment(data, e, Decimal("0"), DAY)
    with pytest.raises(ValueError, match="positive"):
        latefee.record_payment(data, e, Decimal("-10"), DAY)
    with pytest.raises(ValueError, match="exceeds outstanding"):
        latefee.record_payment(data, e, stmt.total + Decimal("1"), DAY)


def test_br11_referral_credit_after_second_instalment():
    data = make_data()
    e_ref = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", DAY, plan=2, waiver_pct=50,
                      batch_id="B1", status=Status.CONFIRMED)
    e_new = Enrolment("E2", "S2", "JEE2", "C1", "EN", "AM", DAY, plan=2, waiver_pct=50,
                      batch_id="B1", status=Status.CONFIRMED)
    s_ref = fees.build_statement(data, e_ref)
    s_new = fees.build_statement(data, e_new)

    # Referrer already paid inst 1; inst 2 = 70800 is next due.
    latefee.record_payment(data, e_ref, s_ref.instalments[0].amount, DAY)
    # Referred pays inst 1 -> no credit yet.
    latefee.record_payment(data, e_new, s_new.instalments[0].amount, DAY)
    assert s_ref.instalments[1].amount == Decimal("70800.00")

    # Referred pays inst 2 -> Rs 5,000 credit reduces referrer's inst 2.
    latefee.record_payment(data, e_new, s_new.instalments[1].amount, DAY + timedelta(60))
    assert s_ref.instalments[1].amount == Decimal("65800.00")
    assert fees.get_ledger(data).breakdowns["E1"].referral_credit_applied == Decimal("5000.00")


def test_br11_referral_credit_not_granted_on_plan1():
    data = make_data()
    e_ref = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", DAY, plan=2, waiver_pct=50,
                      batch_id="B1", status=Status.CONFIRMED)
    e_new = Enrolment("E2", "S2", "JEE2", "C1", "EN", "AM", DAY, plan=1, waiver_pct=50,
                      batch_id="B1", status=Status.CONFIRMED)
    s_ref = fees.build_statement(data, e_ref)
    s_new = fees.build_statement(data, e_new)
    latefee.record_payment(data, e_new, s_new.total, DAY)
    assert s_ref.instalments[0].amount == Decimal("94400.00")
    assert not fees.get_ledger(data).pending_referral_credits


def test_br06_late_fee_cap_is_per_instalment():
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", DAY, plan=2, waiver_pct=50,
                  batch_id="B1", status=Status.CONFIRMED)
    stmt = fees.build_statement(data, e)
    # Day 120: inst 1 is 120 days overdue, inst 2 is 60 days overdue -> both cap at 3000.
    latefee.apply_overdue(data, [e], DAY + timedelta(120))
    assert stmt.instalments[0].late_fee == Decimal("3000.00")
    assert stmt.instalments[1].late_fee == Decimal("3000.00")


def test_br08_partial_payment_settles_fixed_charges_before_tuition():
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", DAY, plan=4, waiver_pct=0,
                  batch_id="B1", status=Status.CONFIRMED)
    fees.build_statement(data, e)
    # Exam (8000+1440=9440) + processing (2000+360=2360) + material (12000+2160=14160) = 25960.
    latefee.record_payment(data, e, Decimal("25960.00"), DAY)
    tuition_paid, material_paid = fees.total_paid_components(data, "E1")
    assert tuition_paid == Decimal("0.00")
    assert material_paid == Decimal("12000.00")


def test_br11_referral_credit_queues_until_referrer_enrols():
    data = make_data()
    e_new = Enrolment("E2", "S2", "JEE2", "C1", "EN", "AM", DAY, plan=2, waiver_pct=50,
                      batch_id="B1", status=Status.CONFIRMED)
    s_new = fees.build_statement(data, e_new)
    latefee.record_payment(data, e_new, s_new.total, DAY)
    assert fees.get_ledger(data).pending_referral_credits["S1"] == Decimal("5000.00")

    e_ref = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", DAY + timedelta(1), plan=2,
                      waiver_pct=50, batch_id="B1", status=Status.CONFIRMED)
    s_ref = fees.build_statement(data, e_ref)
    assert s_ref.instalments[0].amount == Decimal("89400.00")
    assert not fees.get_ledger(data).pending_referral_credits


def test_br11_referral_credit_clears_referrer_suspension():
    data = make_data()
    e_ref = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", DAY, plan=2, waiver_pct=50,
                      batch_id="B1", status=Status.CONFIRMED)
    e_new = Enrolment("E2", "S2", "JEE2", "C1", "EN", "AM", DAY, plan=2, waiver_pct=50,
                      batch_id="B1", status=Status.CONFIRMED)
    s_ref = fees.build_statement(data, e_ref)
    s_new = fees.build_statement(data, e_new)
    day30 = DAY + timedelta(30)
    # Leave exactly 5000 unpaid on referrer's inst 1 (94400 + 2000 late fee = 96400).
    latefee.record_payment(data, e_ref, Decimal("91400.00"), day30)
    latefee.apply_overdue(data, [e_ref], day30)
    assert e_ref.status == Status.SUSPENDED

    # On day 30, e_new's inst 1 also owes Rs 2,000 late fee, so full settlement is total + 2000.
    latefee.record_payment(data, e_new, s_new.total + Decimal("2000.00"), day30)
    assert s_ref.instalments[0].amount == Decimal("89400.00")
    assert e_ref.status == Status.CONFIRMED

