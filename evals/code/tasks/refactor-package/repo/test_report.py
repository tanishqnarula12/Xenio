import unittest

from report import generate


class T(unittest.TestCase):
    def test_report(self):
        text = generate("name,score\nana,90\nben,70\ncy,\n")
        self.assertEqual(text, "Students: 3\nMean score: 80.0\nBest: ana")

    def test_empty(self):
        self.assertEqual(generate("name,score\n"), "Students: 0\nMean score: 0.0\nBest: -")


if __name__ == "__main__":
    unittest.main()
