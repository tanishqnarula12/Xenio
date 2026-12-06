import json
from pathlib import Path

from todo.model import Todo


def save(todos, path):
    Path(path).write_text(json.dumps([{"title": t.title, "done": t.done} for t in todos]))


def load(path):
    return [Todo(d["title"], d.get("done", False)) for d in json.loads(Path(path).read_text())]


def list_todos(todos):
    return list(todos)
