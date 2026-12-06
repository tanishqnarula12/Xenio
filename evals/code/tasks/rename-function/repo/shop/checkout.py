from shop.cart import calc_total


def receipt(prices):
    return f"Total: {calc_total(prices):.2f}"


def member_receipt(prices):
    return f"Total: {calc_total(prices, discount=0.1):.2f}"
