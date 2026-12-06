import datetime as dt


def current_streak(done_days, today):
    days = set(done_days)
    day = today if today in days else today - dt.timedelta(days=1)
    n = 0
    while day in days:
        n += 1
        day -= dt.timedelta(days=1)
    return n
