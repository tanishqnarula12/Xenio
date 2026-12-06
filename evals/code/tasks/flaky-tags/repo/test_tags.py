import unittest

from tags import unique_tags


class T(unittest.TestCase):
    def test_tags(self):
        posts = [{"tags": ["Python", "web "]}, {"tags": ["ai", "python"]}, {"tags": []}, {}]
        self.assertEqual(unique_tags(posts), ["ai", "python", "web"])


if __name__ == "__main__":
    unittest.main()
