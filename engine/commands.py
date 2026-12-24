"""Owner: Darain. BR-12: run the steps in precedence order.

scoring and cut-offs -> waiver band -> enrolment window -> batch filter and STAR
rule -> capacity -> fees -> plan discount -> instalments, then dated events.
The last three fee steps happen inside fees.build_statement.
"""
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from . import (allocator, fees, latefee, refunds, report_allocation, report_fees,
               scoring, transfer, waiver)
from .models import Status

VIABILITY_DAYS = 7


def _score_report(results) -> list[str]:
    lines = ["== SCORES =="]
    for r in sorted(results, key=lambda r: (r.test_id, r.student_id)):
        sections = " ".join(f"{k}={v}" for k, v in r.section_scores.items())
        lines.append(f"{r.test_id} {r.student_id} {sections} total={r.total} "
                     f"percentile={r.percentile} cutoff={'PASS' if r.passed_cutoffs else 'FAIL'} "
                     f"waiver={r.waiver_pct}%")
    return lines


def apply_clawback(data, enrolments, student_id: str, after) -> list:
    """BR-08: drop the scholarship waiver on the student's enrolments dated after a
    STAR dropout and within the forfeit year, and re-bill them."""
    until = data.students[student_id].waiver_forfeited_until
    changed = []
    for e in enrolments:
        if (until and e.student_id == student_id and e.waiver_pct
                and after < e.enrol_date <= until):
            e.waiver_pct = 0
            old = fees.get_ledger(data).breakdowns.get(e.id)
            if old:
                fees.build_statement(data, e)
                if old.referral_credit_applied:
                    fees.apply_referral_credit(data, student_id, old.referral_credit_applied)
            changed.append(e)
    return changed


def _apply_event(data, enrolment, event, orders) -> None:
    arg = event.args[0]
    if event.kind == "PAYMENT":
        latefee.record_payment(data, enrolment, Decimal(arg), event.on)
    elif event.kind == "TRANSFER":
        transfer.transfer(data, enrolment, arg, event.on)
    elif event.kind in ("UPGRADE", "DOWNGRADE"):
        transfer.change_course(data, enrolment, arg, event.on)
    elif event.kind == "DROPOUT":
        if arg not in ("UNOPENED", "OPENED"):
            raise ValueError("DROPOUT needs UNOPENED or OPENED")
        orders.append(refunds.refund(data, enrolment, event.on, arg == "UNOPENED"))


def run(data) -> str:
    """Process the loaded data and return the printed report.

    Modules not written yet are listed as PENDING instead of stopping the run.
    """
    pending: list[str] = []

    def attempt(step, *args):
        try:
            return True, step(*args)
        except NotImplementedError as exc:
            if str(exc) not in pending:
                pending.append(str(exc))
            return False, None

    results = scoring.score_all(data.answer_key, data.attempts)
    out = _score_report(results)

    by_student: dict = {}
    for r in results:
        by_student.setdefault(r.student_id, []).append(r)

    queue = sorted(data.enrolments, key=lambda e: (e.enrol_date, e.student_id, e.id))
    out.append("== WAIVER AT ENROLMENT ==")
    for e in queue:
        e.waiver_pct = waiver.waiver_for_enrolment(
            by_student.get(e.student_id, []), e.enrol_date,
            data.students[e.student_id].waiver_forfeited_until)
        out.append(f"{e.id} {e.student_id} {e.enrol_date} waiver={e.waiver_pct}%")

    attempt(allocator.allocate, data, queue)

    statements = []
    for e in queue:
        ok, statement = attempt(fees.build_statement, data, e)
        if ok:
            statements.append(statement)

    orders: list = []
    errors: list[str] = []
    by_id = {e.id: e for e in queue}
    events = sorted(data.events, key=lambda ev: (ev.on, ev.line))
    # Walk every day, so date-triggered rules fire even when no event falls on them.
    dates = [e.enrol_date for e in queue] + [ev.on for ev in events]
    last = max([ev.on for ev in events]
               + [b.start_date - timedelta(days=VIABILITY_DAYS) for b in data.batches.values()],
               default=None)
    current = min(dates, default=last)
    while current and current <= last:
        attempt(allocator.check_viability, data, queue, current)
        for ev in (ev for ev in events if ev.on == current):
            e = by_id[ev.enrolment_id]
            if e.status in (Status.REJECTED, Status.REFUNDED):
                errors.append(f"events.csv:{ev.line}: {ev.kind} not allowed, "
                              f"{e.id} is {e.status.value}")
                continue
            try:
                attempt(_apply_event, data, e, ev, orders)
            except (ValueError, InvalidOperation) as exc:
                errors.append(f"events.csv:{ev.line}: {exc}")
                continue
            if ev.kind == "DROPOUT":
                for later in apply_clawback(data, queue, e.student_id, ev.on):
                    out.append(f"{later.id} waiver=0% (forfeited by {e.id} dropout)")
        attempt(latefee.apply_overdue, data, queue, current)  # after payments
        current += timedelta(days=1)

    # Re-billing replaces statement objects, so read the latest ones.
    ledger = fees.get_ledger(data)
    statements = [ledger.statements.get(s.enrolment_id, s) for s in statements]

    for step, args in ((report_allocation.render, (data, queue)),
                       (report_fees.render_statements, (data, statements)),
                       (report_fees.render_refunds, (data, orders))):
        ok, text = attempt(step, *args)
        if ok:
            out.append(text)

    if errors:
        out += ["== EVENT ERRORS =="] + errors
    if pending:
        out += ["== PENDING MODULES =="] + pending
    return "\n".join(out) + "\n"
