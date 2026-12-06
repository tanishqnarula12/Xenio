import json
import subprocess
import sys
import tempfile
from pathlib import Path

from todo.model import Todo
from todo.store import list_todos, load, save

assert Todo("x").priority == "normal"
try:
    Todo("x", priority="urgent")
    raise SystemExit("an unknown priority must raise ValueError")
except ValueError:
    pass
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "t.json"
    save([Todo("a", priority="high")], p)
    assert load(p)[0].priority == "high"
    p.write_text(json.dumps([{"title": "old", "done": False}]))
    assert load(p)[0].priority == "normal"
ts = [Todo("l1", priority="low"), Todo("n1"), Todo("h1", priority="high"), Todo("l2", priority="low"), Todo("h2", priority="high")]
assert [t.title for t in list_todos(ts, sort_by_priority=True)] == ["h1", "h2", "n1", "l1", "l2"]
assert [t.title for t in list_todos(ts)] == ["l1", "n1", "h1", "l2", "h2"]
subprocess.run([sys.executable, "-m", "unittest", "-q"], check=True)
