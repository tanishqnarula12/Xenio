import unittest

from pager import paginate


class T(unittest.TestCase):
    def test_second_page(self):
        self.assertEqual(paginate(list(range(10)), 2, 3), [3, 4, 5])


if __name__ == "__main__":
    unittest.main()
