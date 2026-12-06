"""geo 2.0. Changed in 2.0: distance() returns METRES (it returned kilometres in 1.x); pass unit="km" for kilometres.
bearing() was renamed heading()."""
import math

__version__ = "2.0"


def distance(a, b, unit="m"):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    metres = 2 * 6_371_000 * math.asin(math.sqrt(h))
    return metres / 1000 if unit == "km" else metres


def heading(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    x = math.sin(lon2 - lon1) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(lon2 - lon1)
    return (math.degrees(math.atan2(x, y)) + 360) % 360
