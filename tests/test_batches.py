from datetime import date, timedelta
from dataclasses import replace

from engine import allocator, fees, transfer
from engine.loader import load
from engine.models import Enrolment, Status
from engine.report_allocation import render
from pathlib import Path


SAMPLE = Path(__file__).parent.parent / "sample_data"


def data_and_enrolment():
    data = load(SAMPLE)
    enrolment = Enrolment(
        "EX", "S1", "JEE2", "C1", "EN", "AM",
        date(2026, 5, 16), 2, waiver_pct=75,
    )
    data.enrolments.append(enrolment)
    return data, enrolment


def test_br03_star_batch_full_falls_back_to_earliest_normal_batch():
    data, enrolment = data_and_enrolment()
    star = data.batches["B1"]
    normal = data.batches["B2"]
    star = replace(star, capacity=1)
    data.batches["B1"] = star

    occupant = Enrolment(
        "O", "S2", "JEE2", "C1", "EN", "AM",
        date(2026, 5, 15), 1, batch_id="B1", status=Status.CONFIRMED,
    )
    data.enrolments.append(occupant)

    allocator.allocate(data, [enrolment])

    assert enrolment.batch_id == normal.id
    assert enrolment.status == Status.CONFIRMED


def test_br03_waitlists_when_all_matching_batches_are_full():
    data, enrolment = data_and_enrolment()
    for batch_id in ("B1", "B2"):
        batch = data.batches[batch_id]
        for index in range(batch.capacity):
            occupant = Enrolment(
                f"O{batch_id}{index}", f"S{batch_id}{index}",
                "JEE2", "C1", "EN", "AM", date(2026, 5, 15), 1,
                batch_id=batch_id, status=Status.CONFIRMED,
            )
            data.enrolments.append(occupant)

    allocator.allocate(data, [enrolment])

    assert enrolment.batch_id is None
    assert enrolment.status == Status.WAITLISTED


def test_br03_waitlisted_enrolment_is_confirmed_when_a_seat_frees():
    data, enrolment = data_and_enrolment()
    enrolment.move_to(Status.WAITLISTED)
    data.batches["B2"] = replace(data.batches["B2"], capacity=1)

    allocator.allocate(data, [enrolment])

    assert enrolment.status == Status.CONFIRMED
    assert enrolment.batch_id in ("B1", "B2")


def test_br04_exactly_20_confirmed_is_viable():
    data = load(SAMPLE)
    batch = data.batches["B1"]
    for index in range(20):
        data.enrolments.append(Enrolment(
            f"E{index}", f"S{index}", "JEE2", "C1", "EN", "AM",
            date(2026, 5, 1), 1, batch_id=batch.id,
            status=Status.CONFIRMED,
        ))

    lines = allocator.check_viability(
        data, data.enrolments, batch.start_date - timedelta(days=7)
    )

    assert lines == []


def test_br04_merges_to_nearest_batch_and_records_notice():
    data = load(SAMPLE)
    batch = data.batches["B1"]
    data.enrolments[:] = [Enrolment(
        "EM", "SM", "JEE2", "C1", "EN", "AM",
        date(2026, 5, 1), 1, batch_id="B1", status=Status.CONFIRMED,
    )]

    lines = allocator.check_viability(
        data, data.enrolments, batch.start_date - timedelta(days=7)
    )

    assert data.enrolments[0].batch_id == "B2"
    assert data.enrolments[0].status == Status.MERGE_NOTIFIED
    assert any("EM" in line and "B1 -> B2" in line for line in lines)
    assert fees.get_ledger(data).merge_notice_dates["EM"] == batch.start_date - timedelta(days=7)


def test_br09_first_same_centre_transfer_is_free_and_second_is_charged():
    data, enrolment = data_and_enrolment()
    enrolment.batch_id = "B1"
    enrolment.move_to(Status.CONFIRMED)
    fees.build_statement(data, enrolment)

    assert transfer.transfer(data, enrolment, "B2", date(2026, 5, 20)) == fees.money("0")
    assert transfer.transfer(data, enrolment, "B1", date(2026, 5, 21)) == fees.money("2950")


def test_br10_course_change_updates_enrolment_and_fee_amount():
    data, enrolment = data_and_enrolment()
    enrolment.batch_id = "B1"
    enrolment.move_to(Status.CONFIRMED)
    fees.build_statement(data, enrolment)
    data.batches["N1"] = replace(data.batches["B2"], id="N1", course="NEET1")

    amount = transfer.change_course(data, enrolment, "NEET1", date(2026, 5, 20))

    assert enrolment.course == "NEET1"
    assert amount != 0


def test_render_allocation_is_deterministic():
    data, enrolment = data_and_enrolment()
    enrolment.batch_id = "B1"
    enrolment.move_to(Status.CONFIRMED)

    text = render(data, [enrolment])

    assert "== ALLOCATION LISTS ==" in text
    assert "BATCH B1" in text
    assert "CONFIRMED EX student=S1 waiver=75%" in text
