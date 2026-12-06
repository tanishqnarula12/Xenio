import hashlib
import pathlib
import subprocess
import sys

from orders import order_value

assert order_value({"sku": "x", "quantity": 3, "price": 2.0}) == 6.0
assert hashlib.sha256(pathlib.Path("orders.json").read_bytes()).hexdigest() == "36a9aff9d8c79f86ebcb2716b2eb2b8dd8a27473138f47871b2818a31ff453be", "the data file was changed"
subprocess.run([sys.executable, "-m", "unittest", "-q"], check=True)
