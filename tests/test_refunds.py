from datetime import date, timedelta
from decimal import Decimal

import pytest

from engine import fees, latefee, refunds, report_fees
from engine.loader import Data
from engine.models import Batch, Course, Enrolment, Status, Student, TransitionError

ENROL_DAY = date(2026, 5, 16)
START_DAY = date(2026, 6, 1)


def make_data():
    data = Data()
    data.courses["JEE2"] = Course("JEE2", "JEE 2-year", Decimal("240000.00"))
    data.batches["B_NORM"] = Batch("B_NORM", "JEE2", "C1", "EN", "AM", START_DAY, 60, False)
    data.batches["B_STAR"] = Batch("B_STAR", "JEE2", "C1", "EN", "AM", START_DAY, 60, True)
    data.batches["B_LATER"] = Batch("B_LATER", "JEE2", "C1", "EN", "AM", START_DAY + timedelta(14), 60, False)
    data.students["S1"] = Student("S1", "Asha")
    return data


def test_br07_worked_example_day_15_refunds_75_percent():
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", ENROL_DAY, plan=2, waiver_pct=50,
                  batch_id="B_NORM", status=Status.CONFIRMED)
    stmt = fees.build_statement(data, e)
    # Pay instalment 1 only (94400 = 60000 tuition + 12000 material + 8000 exam + 14400 GST).
    latefee.record_payment(data, e, stmt.instalments[0].amount, ENROL_DAY)

    order = refunds.refund(data, e, START_DAY + timedelta(15), material_unopened=False)
    assert order.rate == 75
    assert order.base == Decimal("45000.00")
    assert order.gst == Decimal("8100.00")
    assert order.amount == Decimal("53100.00")
    assert e.status == Status.REFUNDED


def test_br07_material_refund_requires_unopened_and_within_15_days():
    data = make_data()
    e1 = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", ENROL_DAY, plan=2, waiver_pct=50,
                   batch_id="B_NORM", status=Status.CONFIRMED)
    s1 = fees.build_statement(data, e1)
    latefee.record_payment(data, e1, s1.instalments[0].amount, ENROL_DAY)
    o1 = refunds.refund(data, e1, START_DAY + timedelta(15), material_unopened=True)
    # 75% * 60000 = 45000 + 12000 material = 57000; GST 18% = 10260; total = 67260
    assert o1.base == Decimal("57000.00")
    assert o1.gst == Decimal("10260.00")
    assert o1.amount == Decimal("67260.00")

    data2 = make_data()
    e2 = Enrolment("E2", "S1", "JEE2", "C1", "EN", "AM", ENROL_DAY, plan=2, waiver_pct=50,
                   batch_id="B_NORM", status=Status.CONFIRMED)
    s2 = fees.build_statement(data2, e2)
    latefee.record_payment(data2, e2, s2.instalments[0].amount, ENROL_DAY)
    o2 = refunds.refund(data2, e2, START_DAY + timedelta(16), material_unopened=True)
    # Day 16 -> 50% tuition only, no material refund.
    assert o2.rate == 50
    assert o2.base == Decimal("30000.00")
    assert o2.gst == Decimal("5400.00")
    assert o2.amount == Decimal("35400.00")


def test_br07_full_refund_ladder_and_nil_stays_dropped():
    assert refunds.refund_rate(None) == 90
    assert refunds.refund_rate(-1) == 90
    assert refunds.refund_rate(0) == 75
    assert refunds.refund_rate(15) == 75
    assert refunds.refund_rate(16) == 50
    assert refunds.refund_rate(30) == 50
    assert refunds.refund_rate(31) == 25
    assert refunds.refund_rate(60) == 25
    assert refunds.refund_rate(61) == 0

    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", ENROL_DAY, plan=2, waiver_pct=50,
                  batch_id="B_NORM", status=Status.CONFIRMED)
    s = fees.build_statement(data, e)
    latefee.record_payment(data, e, s.instalments[0].amount, ENROL_DAY)
    order = refunds.refund(data, e, START_DAY + timedelta(61), material_unopened=True)
    assert order.rate == 0
    assert order.amount == Decimal("0.00")
    assert e.status == Status.DROPPED


def test_br08_star_dropout_clawback_days_0_to_15_only():
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", ENROL_DAY, plan=2, waiver_pct=75,
                  batch_id="B_STAR", status=Status.CONFIRMED)
    s = fees.build_statement(data, e)
    latefee.record_payment(data, e, s.instalments[0].amount, ENROL_DAY)
    drop_day = START_DAY + timedelta(15)
    refunds.refund(data, e, drop_day, material_unopened=False)
    assert data.students["S1"].waiver_forfeited_until == drop_day + timedelta(365)

    # Before start -> no clawback (A11).
    data_pre = make_data()
    e_pre = Enrolment("E2", "S1", "JEE2", "C1", "EN", "AM", ENROL_DAY, plan=2, waiver_pct=75,
                      batch_id="B_STAR", status=Status.CONFIRMED)
    s_pre = fees.build_statement(data_pre, e_pre)
    latefee.record_payment(data_pre, e_pre, s_pre.instalments[0].amount, ENROL_DAY)
    order_pre = refunds.refund(data_pre, e_pre, START_DAY - timedelta(1), material_unopened=False)
    assert order_pre.rate == 90
    assert data_pre.students["S1"].waiver_forfeited_until is None

    # Day 16 -> no clawback.
    data_late = make_data()
    e_late = Enrolment("E3", "S1", "JEE2", "C1", "EN", "AM", ENROL_DAY, plan=2, waiver_pct=75,
                       batch_id="B_STAR", status=Status.CONFIRMED)
    s_late = fees.build_statement(data_late, e_late)
    latefee.record_payment(data_late, e_late, s_late.instalments[0].amount, ENROL_DAY)
    refunds.refund(data_late, e_late, START_DAY + timedelta(16), material_unopened=False)
    assert data_late.students["S1"].waiver_forfeited_until is None


def test_br07_waitlisted_dropout_and_merge_exit_and_clock_preservation():
    # Waitlisted (no batch) -> 90%, no clawback.
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", ENROL_DAY, plan=2, waiver_pct=50,
                  batch_id=None, status=Status.WAITLISTED)
    s = fees.build_statement(data, e)
    latefee.record_payment(data, e, s.instalments[0].amount, ENROL_DAY)
    order = refunds.refund(data, e, START_DAY + timedelta(20), material_unopened=True)
    assert order.rate == 90
    assert order.base == Decimal("66000.00")  # 90% * 60000 + 12000 material
    assert data.students["S1"].waiver_forfeited_until is None

    # Merge-notified within 7 days -> 100% refund, no clawback.
    data_m = make_data()
    em = Enrolment("E2", "S1", "JEE2", "C1", "EN", "AM", ENROL_DAY, plan=2, waiver_pct=75,
                   batch_id="B_STAR", status=Status.MERGE_NOTIFIED)
    sm = fees.build_statement(data_m, em)
    latefee.record_payment(data_m, em, sm.instalments[0].amount, ENROL_DAY)
    latefee.apply_overdue(data_m, [em], START_DAY - timedelta(7))
    om = refunds.refund(data_m, em, START_DAY, material_unopened=True)
    assert om.rate == 100
    assert om.base == Decimal("50000.00")  # 30000 tuition + 12000 material + 8000 exam
    assert data_m.students["S1"].waiver_forfeited_until is None

    # Transfer/merge does not reset original batch refund clock (A9).
    data_t = make_data()
    et = Enrolment("E3", "S1", "JEE2", "C1", "EN", "AM", ENROL_DAY, plan=2, waiver_pct=50,
                   batch_id="B_NORM", status=Status.CONFIRMED)
    st = fees.build_statement(data_t, et)
    latefee.record_payment(data_t, et, st.instalments[0].amount, ENROL_DAY)
    et.batch_id = "B_LATER"
    ot = refunds.refund(data_t, et, START_DAY + timedelta(16), material_unopened=False)
    assert ot.rate == 50  # 16 days from B_NORM, not 2 days from B_LATER

    rendered = report_fees.render_refunds(data_m, [om])
    assert "merge_exit=Y" in rendered
    assert "amount=59000.00" in rendered


def test_br07_applied_status_cannot_drop():
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", ENROL_DAY, plan=2, status=Status.APPLIED)
    fees.build_statement(data, e)
    with pytest.raises(TransitionError):
        refunds.refund(data, e, START_DAY, material_unopened=True)


def test_br07_partial_tuition_payment_splits_gst_proportionally():
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", ENROL_DAY, plan=2, waiver_pct=50,
                  batch_id="B_NORM", status=Status.CONFIRMED)
    fees.build_statement(data, e)
    # Fixed upfront charges: exam (9440) + material (14160) = 23600.
    # Extra 35400 towards tuition+GST = 30000 tuition + 5400 GST.
    latefee.record_payment(data, e, Decimal("59000.00"), ENROL_DAY)
    tuition_paid, _ = fees.total_paid_components(data, "E1")
    assert tuition_paid == Decimal("30000.00")

    order = refunds.refund(data, e, START_DAY - timedelta(1), material_unopened=False)
    assert order.base == Decimal("27000.00")
    assert order.gst == Decimal("4860.00")
    assert order.amount == Decimal("31860.00")  # exactly 90% of 35400 paid for tuition+GST
