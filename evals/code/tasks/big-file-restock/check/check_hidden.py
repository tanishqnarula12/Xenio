from inventory import needs_restock, restock_list, rule_05

items = [{"sku": "a", "stock": 5, "reorder_level": 5}, {"sku": "b", "stock": 6, "reorder_level": 5},
         {"sku": "c", "stock": 0, "reorder_level": 1}]
assert restock_list(items) == ["a", "c"]
assert not needs_restock({"stock": 2, "reorder_level": 1})
assert rule_05(10) == 63  # the other helpers are untouched
