from lib import geo


def leg_km(a, b):
    return round(geo.distance(a, b, unit="km"), 1)


def trip_km(points):
    return round(sum(leg_km(a, b) for a, b in zip(points, points[1:])), 1)
