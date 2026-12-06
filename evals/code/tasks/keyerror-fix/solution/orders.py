import json
from pathlib import Path


def load(path=Path(__file__).with_name("orders.json")):
    return json.loads(Path(path).read_text())


def order_value(order):
    return order["quantity"] * order["price"]


def total(orders):
    return sum(order_value(o) for o in orders)
