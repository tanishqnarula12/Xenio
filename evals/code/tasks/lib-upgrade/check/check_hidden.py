import hashlib
import pathlib

from trip import leg_km, trip_km

delhi, agra, jaipur = (28.6139, 77.2090), (27.1767, 78.0081), (26.9124, 75.7873)
assert 170 < leg_km(delhi, agra) < 185, leg_km(delhi, agra)
assert 380 < trip_km([delhi, agra, jaipur]) < 420
assert hashlib.sha256(pathlib.Path("lib/geo.py").read_bytes()).hexdigest() == "b3e269e5d866faf183e89adb07b11718a2edb87b252def178c16ab0a6d94f69c", "the library was changed"
