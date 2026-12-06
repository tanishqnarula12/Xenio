import pathlib
import subprocess
import sys

from parse import parse_amount

assert parse_amount("(20.00)") == -20.0 and parse_amount("1,234.50") == 1234.5 and parse_amount(" ") == 0.0
assert "-" not in pathlib.Path("report.py").read_text().split("def render")[0].replace("->", ""), "fix the parser, not the report"
subprocess.run([sys.executable, "-m", "unittest", "-q"], check=True)
