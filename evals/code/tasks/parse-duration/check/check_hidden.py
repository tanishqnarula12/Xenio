from duration import parse_duration

ok = {"1h30m": 5400, "90s": 90, "2h 5s": 7205, "1.5h": 5400, "45": 2700, "1H2M3S": 3723, " 10m ": 600,
      "2m 30s": 150}
for text, want in ok.items():
    assert parse_duration(text) == want, (text, parse_duration(text), want)
for bad in ["", "h", "1x", "5m1h", "1h1h", "-5m", "1h,2m", "abc"]:
    try:
        parse_duration(bad)
        raise SystemExit(f"{bad!r} should raise ValueError")
    except ValueError:
        pass
