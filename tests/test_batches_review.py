"""Regressions found while reviewing the batches module."""
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from engine import allocator, commands, fees, latefee, refunds, transfer
from engine.loader import load
from engine.models import Enrolment, Event, Status

SAMPLE = Path(__file__).parent.parent / "sample_data"
NOTICE = date(2026, 5, 25)  # 7 days before B1 starts


def make(eid="EX", waiver=0, batch="B2", status=Status.CONFIRMED, data=None):
    data = data or load(SAMPLE)
    e = Enrolment(eid, "S3", "JEE2", "C1", "EN", "AM", date(2026, 5, 16), 2,
                  waiver_pct=waiver, batch_id=batch, status=status)
    data.enrolments.append(e)
    fees.build_statement(data, e)
    return data, e


def empty():
    data = load(SAMPLE)
    data.enrolments.clear()
    return data


def test_br03_dropout_promotes_the_waitlist_in_the_same_run():
    data = load(SAMPLE)
    data.batches["B1"] = replace(data.batches["B1"], capacity=1)
    data.batches["B2"] = replace(data.batches["B2"], capacity=1)
    data.enrolments.append(Enrolment("E3", "S3", "JEE2", "C1", "EN", "AM", date(2026, 5, 18), 1))
    data.events[:] = [Event(date(2026, 5, 20), "DROPOUT", "E2", ("OPENED",), 2)]
    commands.run(data)
    assert data.enrolments[-1].status != Status.WAITLISTED


def test_br04_merged_student_is_confirmed_again_after_7_days():
    data = empty()
    # keep B2's own viability check out of the window
    data.batches["B2"] = replace(data.batches["B2"], start_date=date(2026, 7, 8))
    _, e = make(batch="B1", data=data)
    allocator.check_viability(data, data.enrolments, NOTICE)
    allocator.check_viability(data, data.enrolments, NOTICE + timedelta(7))
    assert e.status == Status.MERGE_NOTIFIED
    allocator.check_viability(data, data.enrolments, NOTICE + timedelta(8))
    assert e.status == Status.CONFIRMED


def test_br04_merged_batch_takes_no_new_students_and_second_merge_does_not_crash():
    data = empty()
    _, e = make(batch="B1", data=data)
    allocator.check_viability(data, data.enrolments, NOTICE)
    allocator.check_viability(data, data.enrolments, date(2026, 6, 1))  # B2
    assert e.batch_id == "B2" and "B1" in data.closed_batches
    _, late = make("LATE", batch=None, status=Status.APPLIED, data=data)
    allocator.allocate(data, [late])
    assert late.status == Status.WAITLISTED


def test_br04_merge_never_puts_a_low_waiver_student_in_a_star_batch():
    data = empty()
    _, e = make(batch="B2", data=data)
    allocator.check_viability(data, data.enrolments, date(2026, 6, 1))
    assert e.batch_id == "B2"


def test_br04_suspended_student_moved_by_merge_can_still_exit_in_full():
    data = empty()
    _, e = make(batch="B1", status=Status.SUSPENDED, data=data)
    allocator.check_viability(data, data.enrolments, NOTICE)
    assert e.batch_id == "B2" and e.status == Status.SUSPENDED
    assert refunds.refund(data, e, NOTICE + timedelta(3), False).rate == 100


def test_br09_transfer_keeps_a_suspension():
    data, e = make(waiver=75, status=Status.SUSPENDED)
    transfer.transfer(data, e, "B1", date(2026, 5, 20))
    assert e.status == Status.SUSPENDED


def test_br09_low_waiver_cannot_transfer_into_star_batch():
    data, e = make()
    with pytest.raises(ValueError, match="STAR"):
        transfer.transfer(data, e, "B1", date(2026, 5, 20))


def test_br10_course_change_moves_to_a_batch_of_the_new_course():
    data, e = make()
    data.batches["N1"] = replace(data.batches["B2"], id="N1", course="NEET1")
    transfer.change_course(data, e, "NEET1", date(2026, 5, 20))
    assert e.batch_id == "N1" and e.course == "NEET1"


def test_br10_course_change_without_a_seat_bills_nothing():
    data, e = make()
    total = fees.get_ledger(data).statements[e.id].total
    with pytest.raises(ValueError, match="no seat"):
        transfer.change_course(data, e, "NEET1", date(2026, 5, 20))
    assert fees.get_ledger(data).statements[e.id].total == total and e.course == "JEE2"


def test_br04_merge_notices_are_printed():
    assert "== BATCH VIABILITY ==" in commands.run(load(SAMPLE))
