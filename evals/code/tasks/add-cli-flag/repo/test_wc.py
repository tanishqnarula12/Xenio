import unittest

from wc import count_words


class T(unittest.TestCase):
    def test_words(self):
        self.assertEqual(count_words("a b\nc"), 3)


if __name__ == "__main__":
    unittest.main()
