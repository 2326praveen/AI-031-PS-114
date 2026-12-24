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


def test_br08_clawback_applies_before_a_later_enrolment_gets_a_seat(monkeypatch):
    seen = {}

    def allocate(data, todays):
        for e in todays:
            seen[e.id] = e.waiver_pct
            e.batch_id = "B1"
            e.move_to(Status.CONFIRMED)

    monkeypatch.setattr(commands.allocator, "allocate", allocate)
    monkeypatch.setattr(commands.allocator, "check_viability", lambda data, q, on: [])
    data = load(SAMPLE)
    data.enrolments.append(Enrolment("E3", "S1", "NEET1", "C1", "EN", "AM", date(2026, 6, 10), 1))
    data.events[:] = [Event(date(2026, 6, 5), "DROPOUT", "E1", ("OPENED",), 2)]
    commands.run(data)
    assert seen["E1"] == 90 and seen["E3"] == 0


def test_br06_two_suspensions_block_the_4_instalment_plan():
    data = load(SAMPLE)
    data.students["S2"].suspension_count = 2
    text = commands.run(data)
    assert "enrolment E2: 4-instalment plan lost" in text
    assert data.enrolments[1].status == Status.REJECTED


def test_br04_viability_checked_before_the_first_event(monkeypatch):
    seen = []
    monkeypatch.setattr(commands.allocator, "allocate", lambda data, q: None)
    monkeypatch.setattr(commands.allocator, "check_viability",
                        lambda data, q, on: seen.append(on) or [])
    data = load(SAMPLE)
    data.events[:] = [Event(date(2026, 6, 16), "PAYMENT", "E1", ("1",), 2)]
    commands.run(data)
    assert date(2026, 5, 25) in seen  # 7 days before batch B1 starts
