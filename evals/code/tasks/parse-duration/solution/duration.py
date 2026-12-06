import re

_FULL = re.compile(r"\s*(?:(\d+(?:\.\d+)?)\s*h)?\s*(?:(\d+(?:\.\d+)?)\s*m)?\s*(?:(\d+(?:\.\d+)?)\s*s)?\s*", re.IGNORECASE)


def parse_duration(text):
    s = text.strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", s):
        return round(float(s) * 60)
    m = _FULL.fullmatch(text)
    if not s or not m or not any(m.groups()):
        raise ValueError(f"not a duration: {text!r}")
    h, mi, se = (float(g) if g else 0.0 for g in m.groups())
    return round(h * 3600 + mi * 60 + se)
