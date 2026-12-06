import json
from pathlib import Path

from todo.model import PRIORITIES, Todo


def save(todos, path):
    Path(path).write_text(json.dumps([{"title": t.title, "done": t.done, "priority": t.priority} for t in todos]))


def load(path):
    return [Todo(d["title"], d.get("done", False), d.get("priority", "normal")) for d in json.loads(Path(path).read_text())]


def list_todos(todos, sort_by_priority=False):
    todos = list(todos)
    return sorted(todos, key=lambda t: PRIORITIES.index(t.priority)) if sort_by_priority else todos
