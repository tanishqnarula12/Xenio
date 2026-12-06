import unittest

from shop.cart import compute_total
from shop.checkout import member_receipt, receipt


class T(unittest.TestCase):
    def test_total(self):
        self.assertEqual(compute_total([1.5, 2.5]), 4.0)

    def test_receipts(self):
        self.assertEqual(receipt([10]), "Total: 10.00")
        self.assertEqual(member_receipt([10]), "Total: 9.00")


if __name__ == "__main__":
    unittest.main()
