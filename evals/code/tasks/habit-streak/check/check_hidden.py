import datetime as dt

from habits import current_streak

d = lambda n: dt.date(2026, 3, 10) - dt.timedelta(days=n)  # noqa: E731
today = d(0)
assert current_streak([], today) == 0
assert current_streak([d(0)], today) == 1
assert current_streak([d(0), d(1), d(2)], today) == 3
assert current_streak([d(1), d(2)], today) == 2
assert current_streak([d(2), d(3)], today) == 0
assert current_streak([d(0), d(0), d(2), d(1)], today) == 3
assert current_streak([d(0), d(2)], today) == 1
