import os
import sqlite3
from datetime import datetime, timezone

class SignalStore:
    def __init__(self, path: str):
        self.path = path
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with self._connect() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL,
                direction TEXT NOT NULL, confidence INTEGER NOT NULL,
                summary TEXT NOT NULL, created_at TEXT NOT NULL)""")
            con.execute("""CREATE TABLE IF NOT EXISTS subscribers (
                chat_id INTEGER PRIMARY KEY, created_at TEXT NOT NULL)""")

    def _connect(self):
        return sqlite3.connect(self.path)

    def add(self, symbol: str, direction: str, confidence: int, summary: str):
        with self._connect() as con:
            con.execute("INSERT INTO signals(symbol,direction,confidence,summary,created_at) VALUES(?,?,?,?,?)",
                        (symbol, direction, confidence, summary, datetime.now(timezone.utc).isoformat()))

    def recent(self, limit: int = 10):
        with self._connect() as con:
            return con.execute("SELECT id,symbol,direction,confidence,created_at FROM signals ORDER BY id DESC LIMIT ?",
                               (limit,)).fetchall()

    def subscribe(self, chat_id: int):
        with self._connect() as con:
            con.execute("INSERT OR IGNORE INTO subscribers(chat_id,created_at) VALUES(?,?)",
                        (chat_id, datetime.now(timezone.utc).isoformat()))

    def unsubscribe(self, chat_id: int):
        with self._connect() as con:
            con.execute("DELETE FROM subscribers WHERE chat_id=?", (chat_id,))

    def subscribers(self):
        with self._connect() as con:
            return [row[0] for row in con.execute("SELECT chat_id FROM subscribers").fetchall()]
