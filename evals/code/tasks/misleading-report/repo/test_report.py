import unittest

from report import render

LEDGER = ["# date;label;amount", "2026-01-03;salary;2,000.00", "2026-01-09;rent;(800.00)", "2026-01-20;refund;45.50",
          "2026-02-01;salary;2,000.00"]


class T(unittest.TestCase):
    def test_january(self):
        self.assertEqual(render(LEDGER, "2026-01"), "2026-01: 1,245.50")


if __name__ == "__main__":
    unittest.main()
