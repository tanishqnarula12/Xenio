from pager import page_count, paginate

assert paginate(list(range(10)), 1, 3) == [0, 1, 2]
assert paginate(list(range(10)), 4, 3) == [9]
assert paginate(list(range(10)), 5, 3) == []
assert page_count(list(range(10)), 3) == 4
try:
    paginate([1], 0, 1)
    raise SystemExit("page 0 must raise")
except ValueError:
    pass
