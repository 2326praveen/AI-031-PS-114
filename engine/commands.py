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


def _score_report(results) -> list[str]:
    lines = ["== SCORES =="]
    for r in sorted(results, key=lambda r: (r.test_id, r.student_id)):
        sections = " ".join(f"{k}={v}" for k, v in r.section_scores.items())
        lines.append(f"{r.test_id} {r.student_id} {sections} total={r.total} "
                     f"percentile={r.percentile} cutoff={'PASS' if r.passed_cutoffs else 'FAIL'} "
                     f"waiver={r.waiver_pct}%")
    return lines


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
    days = sorted({ev.on for ev in events})
    previous = None
    for day in days:
        # Walk the quiet days too, so date-triggered rules fire on the right date.
        current = previous + timedelta(days=1) if previous else day
        while current <= day:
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
            attempt(latefee.apply_overdue, data, queue, current)  # after payments
            current += timedelta(days=1)
        previous = day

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
