"""Owner: Praveen. Render fee statements and refund orders deterministically."""
from .fees import get_ledger


def render_statements(data, statements) -> str:
    """Format FeeStatements and instalment schedules sorted by enrolment ID."""
    ledger = get_ledger(data)
    lines = ["== FEE STATEMENTS =="]
    ordered = sorted((s for s in statements if s is not None), key=lambda s: s.enrolment_id)
    if not ordered:
        lines.append("(none)")

    for stmt in ordered:
        enr = ledger.enrolments.get(stmt.enrolment_id)
        bd = ledger.breakdowns.get(stmt.enrolment_id)
        if enr is not None and bd is not None:
            header = (
                f"{stmt.enrolment_id} student={enr.student_id} course={enr.course} "
                f"plan={enr.plan} base_tuition={bd.base_tuition} "
                f"waiver={bd.scholarship_pct}% sibling={bd.sibling_pct}% "
                f"applied_waiver={bd.combined_pct}% plan_discount={bd.plan_discount} "
                f"tuition_net={stmt.tuition_net} material={stmt.material} "
                f"exam={stmt.exam_fee} processing={bd.processing_fee}"
            )
            if bd.transfer_fee > 0:
                header += f" transfer_fee={bd.transfer_fee}"
            if bd.downgrade_penalty > 0:
                header += f" downgrade_penalty={bd.downgrade_penalty}"
            header += f" gst={stmt.gst} total={stmt.total} status={enr.status.value}"
            lines.append(header)
            if bd.credit_due > 0:
                lines.append(f"  credit_due_to_student={bd.credit_due}")
            if bd.referral_credit_applied > 0:
                lines.append(f"  referral_credit_applied={bd.referral_credit_applied}")
        else:
            lines.append(
                f"{stmt.enrolment_id} tuition_net={stmt.tuition_net} "
                f"material={stmt.material} exam={stmt.exam_fee} "
                f"gst={stmt.gst} total={stmt.total}"
            )
        for inst in stmt.instalments:
            lines.append(
                f"  inst {inst.seq}: due={inst.due_date} amount={inst.amount} "
                f"paid={inst.paid} late_fee={inst.late_fee}"
            )

    if ledger.pending_referral_credits:
        lines.append("== REFERRAL CREDITS ==")
        for sid in sorted(ledger.pending_referral_credits):
            lines.append(f"{sid} pending_credit={ledger.pending_referral_credits[sid]}")

    return "\n".join(lines)


def render_refunds(data, orders) -> str:
    """Format RefundOrders sorted by request date and enrolment ID."""
    ledger = get_ledger(data)
    lines = ["== REFUND ORDERS =="]
    ordered = sorted((o for o in orders if o is not None),
                     key=lambda o: (o.request_date, o.enrolment_id))
    if not ordered:
        lines.append("(none)")

    for order in ordered:
        detail = ledger.refund_details.get(order.enrolment_id)
        line = (
            f"{order.enrolment_id} date={order.request_date} rate={order.rate}% "
            f"base={order.base} gst={order.gst} amount={order.amount}"
        )
        if detail is not None:
            line += (
                f" tuition_refund={detail.tuition_refund}"
                f" material_refund={detail.material_refund}"
            )
            if detail.merge_exit:
                line += " merge_exit=Y"
            if detail.clawback_until is not None:
                line += f" clawback_until={detail.clawback_until}"
            if detail.final_status:
                line += f" status={detail.final_status}"
        lines.append(line)
    return "\n".join(lines)
