from datetime import date

from engine import scoring
from engine.models import TestAttempt

KEY = [("PHY", "A")] * 10


def test_br01_marking_plus4_minus1_zero():
    assert scoring.mark_sections(["A", "B", ""], KEY[:3]) == {"PHY": 3}


def test_br01_section_exactly_30_percent_passes():
    assert scoring.passes_cutoffs({"PHY": 12}, KEY)  # 12 of 40
    assert not scoring.passes_cutoffs({"PHY": 11}, KEY)


def test_br01_percentile_exactly_95_gets_75():
    assert scoring.waiver_band(190, 200, True) == 75


def test_br01_band_edges():
    assert scoring.waiver_band(198, 200, True) == 90
    assert scoring.waiver_band(197, 200, True) == 75
    assert scoring.waiver_band(180, 200, True) == 50
    assert scoring.waiver_band(160, 200, True) == 25
    assert scoring.waiver_band(159, 200, True) == 0


def test_br01_failed_cutoff_caps_at_25():
    assert scoring.waiver_band(200, 200, False) == 25
    assert scoring.waiver_band(100, 200, False) == 0


def test_br01_ties_share_a_percentile_and_cohorts_are_separate():
    key = {"T1": [("P", "A")], "T2": [("P", "A")]}
    day = date(2026, 5, 1)
    attempts = [TestAttempt("T1", "S1", day, ("A",)), TestAttempt("T1", "S2", day, ("A",)),
                TestAttempt("T1", "S3", day, ("B",)), TestAttempt("T2", "S4", day, ("B",))]
    by_id = {r.student_id: r for r in scoring.score_all(key, attempts)}
    assert by_id["S1"].at_or_below == by_id["S2"].at_or_below == 3
    assert by_id["S3"].total == -1 and by_id["S3"].at_or_below == 1
    assert by_id["S4"].cohort_size == 1
