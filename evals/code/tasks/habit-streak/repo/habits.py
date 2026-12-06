import datetime as dt


def current_streak(done_days, today):
    """How many consecutive days the habit has been kept, counting back from today.

    done_days: an iterable of datetime.date (in any order, duplicates possible).
    today: datetime.date.
    If the habit was done today, the streak counts today. If it was not done today but was done yesterday, the streak
    still counts (it is not broken until a whole day is missed) and counts back from yesterday. Otherwise it is 0.
    """
    raise NotImplementedError
