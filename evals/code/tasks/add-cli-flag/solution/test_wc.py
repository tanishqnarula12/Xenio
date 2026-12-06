import unittest

from wc import count_lines, count_words


class T(unittest.TestCase):
    def test_words(self):
        self.assertEqual(count_words("a b\nc"), 3)

    def test_lines(self):
        self.assertEqual(count_lines("a b\nc\n"), 2)


if __name__ == "__main__":
    unittest.main()
