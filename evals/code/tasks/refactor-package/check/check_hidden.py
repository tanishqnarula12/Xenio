import ast
import pathlib
import subprocess
import sys

assert not pathlib.Path("report.py").exists(), "report.py should become the report/ package"
for mod in ("load", "stats", "render"):
    src = pathlib.Path(f"report/{mod}.py").read_text()
    assert any(isinstance(n, ast.FunctionDef) for n in ast.parse(src).body), f"report/{mod}.py has no function"
from report import generate  # noqa: E402

assert generate("name,score\nzed,10\namy,20\n") == "Students: 2\nMean score: 15.0\nBest: amy"
subprocess.run([sys.executable, "-m", "unittest", "-q"], check=True)
