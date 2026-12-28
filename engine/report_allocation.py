"""Owner: Devananda. Allocation lists."""


def render(data, enrolments) -> str:
    """Render confirmed and waitlisted enrolments deterministically."""
    lines = ["== ALLOCATION LISTS =="]

    for batch in sorted(data.batches.values(), key=lambda b: b.id):
        confirmed = sorted(
            (
                e for e in enrolments
                if e.batch_id == batch.id
                and e.status.value in ("CONFIRMED", "MERGE_NOTIFIED", "SUSPENDED")
            ),
            key=lambda e: (e.student_id, e.id),
        )
        lines.append(
            f"BATCH {batch.id} course={batch.course} centre={batch.centre} "
            f"medium={batch.medium} timing={batch.timing} start={batch.start_date} "
            f"capacity={batch.capacity} star={'Y' if batch.is_star else 'N'} "
            f"confirmed={len(confirmed)}"
        )
        for enrolment in confirmed:
            lines.append(
                f"  {enrolment.status.value} {enrolment.id} "
                f"student={enrolment.student_id} waiver={enrolment.waiver_pct}%"
            )

    waitlisted = sorted(
        (e for e in enrolments if e.status.value == "WAITLISTED"),
        key=lambda e: (e.enrol_date, e.student_id, e.id),
    )
    lines.append("== WAITLIST ==")
    if not waitlisted:
        lines.append("(none)")
    else:
        for enrolment in waitlisted:
            lines.append(
                f"WAITLISTED {enrolment.id} student={enrolment.student_id} "
                f"course={enrolment.course} centre={enrolment.centre} "
                f"medium={enrolment.medium} timing={enrolment.timing} "
                f"waiver={enrolment.waiver_pct}%"
            )

    return "\n".join(lines)
