import pathlib
import subprocess
import sys

left = [str(p) for p in pathlib.Path(".").rglob("*.py") if "calc_total" in p.read_text() and "check_hidden" not in p.name]
assert not left, f"calc_total still in {left}"
from shop.cart import compute_total  # noqa: E402
from shop.checkout import member_receipt  # noqa: E402

assert compute_total([1.5, 2.5]) == 4.0 and member_receipt([10]) == "Total: 9.00"
subprocess.run([sys.executable, "-m", "unittest", "-q"], check=True)
