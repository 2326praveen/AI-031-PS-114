"""Owner: Praveen. Fee statements and refund orders."""


def render_statements(data, statements) -> str:
    raise NotImplementedError("report_fees.render_statements")


def render_refunds(data, orders) -> str:
    raise NotImplementedError("report_fees.render_refunds")
