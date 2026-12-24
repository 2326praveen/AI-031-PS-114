from datetime import date, timedelta
from decimal import Decimal

import pytest

from engine import fees, report_fees
from engine.loader import Data
from engine.models import Batch, Course, Enrolment, Status, Student

DAY = date(2026, 5, 16)


def make_data():
    data = Data()
    data.courses["JEE2"] = Course("JEE2", "JEE 2-year", Decimal("240000.00"))
    data.courses["NEET1"] = Course("NEET1", "NEET 1-year", Decimal("150000.00"))
    data.courses["FOUND"] = Course("FOUND", "FOUNDATION", Decimal("90000.00"))
    data.courses["ODD"] = Course("ODD", "Odd Fee", Decimal("100.01"))
    data.batches["B1"] = Batch("B1", "JEE2", "C1", "EN", "AM", date(2026, 6, 1), 60, False)
    data.batches["B2"] = Batch("B2", "NEET1", "C1", "EN", "AM", date(2026, 6, 1), 60, False)
    data.students["S1"] = Student("S1", "Asha")
    data.students["S2"] = Student("S2", "Bala", sibling_of="S1")
    data.students["S3"] = Student("S3", "Chitra", referrer_id="S1")
    return data


def test_br05_plan1_discount_and_gst():
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", DAY, plan=1, waiver_pct=0)
    stmt = fees.build_statement(data, e)
    # 240000 * 0.95 = 228000; + 12000 material + 8000 exam = 248000; GST 18% = 44640
    assert stmt.tuition_net == Decimal("228000.00")
    assert stmt.material == Decimal("12000.00")
    assert stmt.exam_fee == Decimal("8000.00")
    assert stmt.gst == Decimal("44640.00")
    assert stmt.total == Decimal("292640.00")
    assert len(stmt.instalments) == 1
    assert stmt.instalments[0].due_date == DAY
    assert stmt.instalments[0].amount == stmt.total


def test_br05_plan2_worked_example_schedule():
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", DAY, plan=2, waiver_pct=50)
    stmt = fees.build_statement(data, e)
    assert stmt.tuition_net == Decimal("120000.00")
    assert stmt.gst == Decimal("25200.00")
    assert stmt.total == Decimal("165200.00")
    assert [i.due_date for i in stmt.instalments] == [DAY, DAY + timedelta(60)]
    # Inst 1: 60000 + 12000 + 8000 = 80000 + 18% GST = 94400
    assert stmt.instalments[0].amount == Decimal("94400.00")
    # Inst 2: 60000 + 18% GST = 70800
    assert stmt.instalments[1].amount == Decimal("70800.00")
    assert sum(i.amount for i in stmt.instalments) == stmt.total


def test_br05_plan4_processing_fee_and_due_dates():
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", DAY, plan=4, waiver_pct=0)
    stmt = fees.build_statement(data, e)
    # 240000 + 12000 + 8000 + 2000 processing = 262000; GST = 47160; total = 309160
    assert stmt.gst == Decimal("47160.00")
    assert stmt.total == Decimal("309160.00")
    assert [i.due_date for i in stmt.instalments] == [
        DAY, DAY + timedelta(60), DAY + timedelta(120), DAY + timedelta(180)
    ]
    assert stmt.instalments[0].amount == Decimal("96760.00")
    assert [i.amount for i in stmt.instalments[1:]] == [Decimal("70800.00")] * 3
    assert sum(i.amount for i in stmt.instalments) == stmt.total


def test_br05_last_instalment_absorbs_rounding_remainder():
    data = make_data()
    e = Enrolment("E1", "S1", "ODD", "C1", "EN", "AM", DAY, plan=4, waiver_pct=0)
    stmt = fees.build_statement(data, e)
    bd = fees.get_ledger(data).breakdowns["E1"]
    assert [b.tuition for b in bd.buckets] == [
        Decimal("25.00"), Decimal("25.00"), Decimal("25.00"), Decimal("25.01")
    ]
    assert sum(i.amount for i in stmt.instalments) == stmt.total


def test_br05_invalid_plan_rejected():
    data = make_data()
    e = Enrolment("E1", "S1", "FOUND", "C1", "EN", "AM", DAY, plan=3)
    with pytest.raises(ValueError, match="invalid plan"):
        fees.build_statement(data, e)


def test_br11_waiver_90_plus_sibling_10_capped_at_90():
    data = make_data()
    e = Enrolment("E2", "S2", "JEE2", "C1", "EN", "AM", DAY, plan=2, waiver_pct=90)
    stmt = fees.build_statement(data, e)
    bd = fees.get_ledger(data).breakdowns["E2"]
    assert bd.scholarship_pct == 90
    assert bd.sibling_pct == 10
    assert bd.combined_pct == 90
    assert stmt.tuition_net == Decimal("24000.00")


def test_br11_waiver_50_plus_sibling_10_stacks_to_60_before_plan1_discount():
    data = make_data()
    e = Enrolment("E2", "S2", "JEE2", "C1", "EN", "AM", DAY, plan=1, waiver_pct=50)
    stmt = fees.build_statement(data, e)
    bd = fees.get_ledger(data).breakdowns["E2"]
    assert bd.combined_pct == 60
    assert bd.pre_plan_tuition_net == Decimal("96000.00")
    assert bd.plan_discount == Decimal("4800.00")
    assert stmt.tuition_net == Decimal("91200.00")


def test_br05_rejected_enrolment_gets_zero_statement():
    data = make_data()
    e = Enrolment("E1", "S1", "JEE2", "C1", "EN", "AM", DAY, plan=2, status=Status.REJECTED)
    stmt = fees.build_statement(data, e)
    assert stmt.total == Decimal("0.00")
    assert stmt.instalments == []


def test_br09_br10_transfer_and_course_change_helpers():
    data = make_data()
    e_up = Enrolment("E1", "S1", "NEET1", "C1", "EN", "AM", DAY, plan=2, waiver_pct=50, batch_id="B2")
    stmt_up = fees.build_statement(data, e_up)
    transfer_gross = fees.record_transfer_fee(data, e_up, date(2026, 5, 10))
    assert transfer_gross == Decimal("2950.00")
    # NEET1 50% waiver = 75000 + 12000 material + 8000 exam = 95000 * 1.18 = 112100
    assert stmt_up.total == Decimal("112100.00") + Decimal("2950.00")

    upgrade_gross = fees.apply_course_change(data, e_up, "JEE2", DAY)
    # Net tuition diff: 120000 - 75000 = 45000; + 18% GST = 53100
    assert upgrade_gross == Decimal("53100.00")
    assert stmt_up.tuition_net == Decimal("120000.00")

    e_down = Enrolment("E2", "S1", "JEE2", "C1", "EN", "AM", DAY, plan=2, waiver_pct=50, batch_id="B1")
    fees.build_statement(data, e_down)
    with pytest.raises(ValueError, match="downgrade not allowed"):
        fees.apply_course_change(data, e_down, "NEET1", date(2026, 6, 1))
    delta = fees.apply_course_change(data, e_down, "NEET1", date(2026, 5, 31))
    # Reduction 45000 + 8100 GST = 53100; penalty 10% = 4500 + 810 GST = 5310
    assert delta == Decimal("-47790.00")


def test_br05_render_statements_is_deterministic():
    data = make_data()
    s1 = fees.build_statement(data, Enrolment("E1", "S1", "FOUND", "C1", "EN", "AM", DAY, plan=2))
    s2 = fees.build_statement(data, Enrolment("E2", "S2", "NEET1", "C1", "EN", "AM", DAY, plan=1, waiver_pct=90))
    rendered = report_fees.render_statements(data, [s2, s1])
    assert rendered.index("E1 ") < rendered.index("E2 ")
    assert "applied_waiver=90%" in rendered
    assert "inst 2:" in rendered
