from datetime import date, timedelta
from types import SimpleNamespace

from engine.waiver import waiver_for_enrolment

DAY = date(2026, 5, 1)


def result(pct, on=DAY):
    return SimpleNamespace(waiver_pct=pct, result_date=on)


def test_br02_day_15_keeps_waiver_day_16_forfeits():
    assert waiver_for_enrolment([result(50)], DAY + timedelta(15)) == 50
    assert waiver_for_enrolment([result(50)], DAY + timedelta(16)) == 0


def test_br02_better_of_two_attempts():
    attempts = [result(25), result(75, DAY + timedelta(10))]
    assert waiver_for_enrolment(attempts, DAY + timedelta(12)) == 75


def test_br02_tie_uses_later_window():
    attempts = [result(50), result(50, DAY + timedelta(10))]
    assert waiver_for_enrolment(attempts, DAY + timedelta(25)) == 50


def test_br02_unpublished_result_is_ignored():
    assert waiver_for_enrolment([result(90, DAY + timedelta(5))], DAY) == 0


def test_br08_forfeited_waiver_is_zero():
    assert waiver_for_enrolment([result(90)], DAY, DAY + timedelta(365)) == 0
