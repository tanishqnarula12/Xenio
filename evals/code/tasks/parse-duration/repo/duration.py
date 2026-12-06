def parse_duration(text):
    """Seconds in a duration written like "1h30m", "90s", "2h 5s", "1.5h" or "45" (a bare number is minutes).

    - Units: h, m, s (case-insensitive); each unit at most once, in the order h, m, s.
    - Spaces around and between the parts are allowed; nothing else is.
    - Decimals are allowed in any part ("1.5h" is 5400). The result is an int, rounded to the nearest second.
    - "" , "h", "1x", "5m1h" (wrong order), "1h1h" (repeated) and negative values raise ValueError.
    """
    raise NotImplementedError
