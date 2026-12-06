def compute_total(prices, discount=0.0):
    """Sum of prices after a fractional discount."""
    return round(sum(prices) * (1 - discount), 2)
