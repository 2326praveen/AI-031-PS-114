"""Owner: Darain. BR-02: which waiver applies to an enrolment."""
from datetime import date

ENROL_WINDOW_DAYS = 15


def waiver_for_enrolment(results: list, enrol_date: date,
                         forfeited_until: date | None = None) -> int:
    """results: this student's ScoreResults (at most two).

    The better waiver wins, the later result date on a tie, and the 15-day window
    is counted from that attempt (A12). Results published after the enrolment
    date are ignored. A clawback (BR-08) gives 0 up to forfeited_until.
    """
    if forfeited_until and enrol_date <= forfeited_until:
        return 0
    published = [r for r in results if r.result_date <= enrol_date]
    if not published:
        return 0
    best = max(published, key=lambda r: (r.waiver_pct, r.result_date))
    if (enrol_date - best.result_date).days > ENROL_WINDOW_DAYS:
        return 0
    return best.waiver_pct
