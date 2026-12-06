import tempfile
import unittest
from pathlib import Path

from todo.model import Todo
from todo.store import list_todos, load, save


class T(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            save([Todo("a"), Todo("b", True)], Path(d) / "t.json")
            self.assertEqual(load(Path(d) / "t.json"), [Todo("a"), Todo("b", True)])

    def test_list(self):
        self.assertEqual(list_todos([Todo("a")]), [Todo("a")])


if __name__ == "__main__":
    unittest.main()
