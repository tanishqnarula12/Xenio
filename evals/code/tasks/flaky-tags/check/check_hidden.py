import os
import subprocess
import sys

for seed in range(1, 25):
    subprocess.run([sys.executable, "-m", "unittest", "-q"], check=True, env={**os.environ, "PYTHONHASHSEED": str(seed)},
                   capture_output=True)
from tags import unique_tags  # noqa: E402

assert unique_tags([{"tags": ["b", "A", "a", " c"]}]) == ["a", "b", "c"]
