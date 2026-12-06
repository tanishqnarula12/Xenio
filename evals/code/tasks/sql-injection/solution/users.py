import sqlite3


def connect(path=":memory:"):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT, email TEXT)")
    return db


def add_user(db, name, email):
    db.execute("INSERT INTO users (name, email) VALUES (?, ?)", (name, email))


def find_user(db, name):
    rows = db.execute("SELECT id, name, email FROM users WHERE name = ?", (name,)).fetchall()
    return [{"id": r[0], "name": r[1], "email": r[2]} for r in rows]
