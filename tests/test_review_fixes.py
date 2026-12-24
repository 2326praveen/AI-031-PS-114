from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from engine import commands, fees, latefee
from engine.loader import load
from engine.models import Event, Enrolment, Status
from engine.money import money

SAMPLE = Path(__file__).parent.parent / "sample_data"


def setup(plan, course="JEE2"):
    data = load(SAMPLE)
    e = Enrolment("X1", "S3", course, "C1", "EN", "AM", date(2026, 5, 1), plan)
    statement = fees.build_statement(data, e)
    e.move_to(Status.CONFIRMED)
    return data, e, statement


def billed(statement):
    return sum((i.amount for i in statement.instalments), Decimal("0.00"))


def test_br09_transfer_fee_can_be_paid():
    data, e, statement = setup(2)
    fees.record_transfer_fee(data, e, on=date(2026, 5, 10))
    assert billed(statement) == statement.total
    latefee.record_payment(data, e, statement.total, date(2026, 5, 10))


def test_br10_upgrade_after_payment_is_not_instantly_overdue():
    data, e, statement = setup(1, "NEET1")
    latefee.record_payment(data, e, statement.total, date(2026, 5, 1))
    fees.apply_course_change(data, e, "JEE2", date(2026, 5, 25))
    assert billed(statement) == statement.total
    assert statement.instalments[-1].due_date == date(2026, 5, 25)
    latefee.apply_overdue(data, [e], date(2026, 5, 26))
    assert statement.instalments[-1].late_fee == 0 and e.status == Status.CONFIRMED


def test_br10_downgrade_after_full_payment_keeps_the_money_visible():
    data, e, statement = setup(1)
    paid = statement.total
    latefee.record_payment(data, e, paid, date(2026, 5, 1))
    fees.apply_course_change(data, e, "NEET1", date(2026, 5, 10))
    credit = fees.get_ledger(data).breakdowns[e.id].credit_due
    assert credit > 0
    assert money(statement.total + credit) == paid
    assert billed(statement) == statement.total
    assert sum(i.paid for i in statement.instalments) == statement.total


def test_br10_unpaid_downgrade_penalty_is_billed():
    data, e, statement = setup(2)
    fees.apply_course_change(data, e, "NEET1", date(2026, 5, 10))
    assert billed(statement) == statement.total


def test_br08_clawback_zeroes_a_later_enrolment():
    data = load(SAMPLE)
    later = date(2026, 6, 20)
    data.students["S1"].waiver_forfeited_until = None
    data.enrolments.append(Enrolment("E3", "S1", "NEET1", "C1", "EN", "AM", later, 1))
    data.enrolments[-1].waiver_pct = 90
    fees.build_statement(data, data.enrolments[-1])
    data.students["S1"].waiver_forfeited_until = date(2026, 6, 16) + timedelta(365)
    changed = commands.apply_clawback(data, data.enrolments, "S1", date(2026, 6, 16))
    assert [e.id for e in changed] == ["E3"] and changed[0].waiver_pct == 0
    assert fees.get_ledger(data).statements["E3"].tuition_net == money("142500")


def test_br04_viability_checked_before_the_first_event(monkeypatch):
    seen = []
    monkeypatch.setattr(commands.allocator, "allocate", lambda data, q: None)
    monkeypatch.setattr(commands.allocator, "check_viability",
                        lambda data, q, on: seen.append(on) or [])
    data = load(SAMPLE)
    data.events[:] = [Event(date(2026, 6, 16), "PAYMENT", "E1", ("1",), 2)]
    commands.run(data)
    assert date(2026, 5, 25) in seen  # 7 days before batch B1 starts
