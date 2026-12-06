from parse import parse_rows


def monthly_total(lines, month):
    return round(sum(r["amount"] for r in parse_rows(lines) if r["date"].startswith(month)), 2)


def render(lines, month):
    return f"{month}: {monthly_total(lines, month):,.2f}"
