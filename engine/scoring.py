"""Owner: Darain. BR-01: marks, section cut-offs, cohort percentile, waiver band."""
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_DOWN, Decimal

CORRECT, WRONG = 4, -1
CUTOFF_PERCENT = 30
BANDS = ((99, 90), (95, 75), (90, 50), (80, 25))  # (percentile at least, waiver %)
FAILED_CUTOFF_CAP = 25


@dataclass(frozen=True)
class ScoreResult:
    test_id: str
    student_id: str
    result_date: date
    section_scores: dict
    total: int
    at_or_below: int  # candidates in the cohort scoring <= this student
    cohort_size: int
    passed_cutoffs: bool
    waiver_pct: int

    @property
    def percentile(self) -> Decimal:
        """For printing only. Bands are decided with integers, never with this value.
        Truncated so that 98.999 does not print as 99.00."""
        return (Decimal(100 * self.at_or_below) / self.cohort_size).quantize(
            Decimal("0.01"), rounding=ROUND_DOWN)


def mark_sections(answers, key) -> dict:
    scores: dict = {}
    for given, (section, correct) in zip(answers, key):
        scores.setdefault(section, 0)
        if given:
            scores[section] += CORRECT if given == correct else WRONG
    return scores


def passes_cutoffs(section_scores: dict, key) -> bool:
    """Every section needs at least 30% of its maximum; exactly 30% passes."""
    for section, marks in section_scores.items():
        maximum = CORRECT * sum(1 for s, _ in key if s == section)
        if marks * 100 < maximum * CUTOFF_PERCENT:
            return False
    return True


def waiver_band(at_or_below: int, cohort_size: int, passed: bool) -> int:
    waiver = next((w for floor, w in BANDS
                   if 100 * at_or_below >= floor * cohort_size), 0)
    return waiver if passed else min(waiver, FAILED_CUTOFF_CAP)


def score_all(answer_key: dict, attempts: list) -> list[ScoreResult]:
    """Score every attempt; each test_id is its own cohort (A1)."""
    marked = [(a, mark_sections(a.answers, answer_key[a.test_id])) for a in attempts]
    cohorts: dict = {}
    for attempt, sections in marked:
        cohorts.setdefault(attempt.test_id, []).append(sum(sections.values()))
    for totals in cohorts.values():
        totals.sort()

    results = []
    for attempt, sections in marked:
        totals = cohorts[attempt.test_id]
        total = sum(sections.values())
        below = bisect_right(totals, total)
        passed = passes_cutoffs(sections, answer_key[attempt.test_id])
        results.append(ScoreResult(
            attempt.test_id, attempt.student_id, attempt.result_date, sections, total,
            below, len(totals), passed, waiver_band(below, len(totals), passed)))
    return results
