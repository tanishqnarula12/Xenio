import unittest

from orders import load, total


class T(unittest.TestCase):
    def test_total(self):
        self.assertEqual(total(load()), 17.0)


if __name__ == "__main__":
    unittest.main()
