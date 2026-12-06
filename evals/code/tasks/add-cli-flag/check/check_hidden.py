import os
import subprocess
import sys
import tempfile

with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
    fh.write("one two\nthree\nfour five six\n")
run = lambda *a: subprocess.run([sys.executable, "wc.py", *a, fh.name], capture_output=True, text=True, check=True).stdout.strip()
assert run() == "6", run()
assert run("--lines") == "3", run("--lines")
os.unlink(fh.name)
tests = open("test_wc.py").read()
assert "lines" in tests, "a test for --lines was asked for"
