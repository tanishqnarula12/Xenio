import unittest

from users import add_user, connect, find_user


class T(unittest.TestCase):
    def test_find(self):
        db = connect()
        add_user(db, "ana", "ana@example.com")
        self.assertEqual(find_user(db, "ana")[0]["email"], "ana@example.com")

    def test_injection_finds_nobody(self):
        db = connect()
        add_user(db, "ana", "ana@example.com")
        self.assertEqual(find_user(db, "x' OR '1'='1"), [])


if __name__ == "__main__":
    unittest.main()
