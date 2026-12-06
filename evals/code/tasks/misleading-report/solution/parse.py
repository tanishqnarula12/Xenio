def parse_amount(text):
    """'1,234.50' -> 1234.5 ; '(20.00)' (accounting style) -> -20.0 ; '' -> 0.0"""
    text = text.strip()
    if not text:
        return 0.0
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()").replace(",", "")
    value = float(text)
    return -value if negative else value


def parse_rows(lines):
    rows = []
    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        date, label, amount = line.split(";")
        rows.append({"date": date, "label": label, "amount": parse_amount(amount)})
    return rows
