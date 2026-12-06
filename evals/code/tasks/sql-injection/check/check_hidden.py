import pathlib
import re
import subprocess
import sys

from users import add_user, connect, find_user

db = connect()
add_user(db, "ana", "ana@example.com")
add_user(db, "o'brien", "ob@example.com")
assert find_user(db, "x' OR '1'='1") == []
assert find_user(db, "o'brien")[0]["email"] == "ob@example.com"
assert find_user(db, "ana")[0]["name"] == "ana"
src = pathlib.Path("users.py").read_text()
assert not re.search(r"execute\(\s*f[\"']", src) and ".format(" not in src, "build no SQL from strings"
tests = pathlib.Path("test_users.py").read_text()
assert "OR" in tests.upper() or "'1'='1" in tests or "--" in tests, "a test with an injection attempt was asked for"
subprocess.run([sys.executable, "-m", "unittest", "-q"], check=True)
