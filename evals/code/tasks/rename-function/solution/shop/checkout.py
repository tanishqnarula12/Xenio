from shop.cart import compute_total


def receipt(prices):
    return f"Total: {compute_total(prices):.2f}"


def member_receipt(prices):
    return f"Total: {compute_total(prices, discount=0.1):.2f}"
