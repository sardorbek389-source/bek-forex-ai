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
            con.execute("""CREATE TABLE IF NOT EXISTS signal_subscriptions (
                chat_id INTEGER NOT NULL, symbol TEXT NOT NULL, horizon TEXT NOT NULL,
                created_at TEXT NOT NULL, PRIMARY KEY(chat_id, symbol, horizon))""")
            con.execute("""CREATE TABLE IF NOT EXISTS bot_owner (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                chat_id INTEGER NOT NULL,
                created_at TEXT NOT NULL)""")
            con.execute("""CREATE TABLE IF NOT EXISTS signal_confirmation (
                symbol TEXT PRIMARY KEY, direction TEXT NOT NULL,
                last_candle TEXT NOT NULL, consecutive_count INTEGER NOT NULL)""")
            # Preserve older XAU/USD auto-scan subscriptions during migration.
            con.execute("""INSERT OR IGNORE INTO signal_subscriptions(chat_id,symbol,horizon,created_at)
                SELECT chat_id,'XAU/USD','15m',created_at FROM subscribers""")

    def _connect(self):
        return sqlite3.connect(self.path)

    def claim_owner(self, chat_id: int) -> bool:
        """Atomically bind this private bot instance to its first operator."""
        with self._connect() as con:
            con.execute(
                "INSERT OR IGNORE INTO bot_owner(singleton,chat_id,created_at) VALUES(1,?,?)",
                (chat_id, datetime.now(timezone.utc).isoformat()),
            )
            row = con.execute("SELECT chat_id FROM bot_owner WHERE singleton=1").fetchone()
            return bool(row and int(row[0]) == int(chat_id))

    def is_owner(self, chat_id: int) -> bool:
        with self._connect() as con:
            row = con.execute("SELECT chat_id FROM bot_owner WHERE singleton=1").fetchone()
            return bool(row and int(row[0]) == int(chat_id))

    def add(self, symbol: str, direction: str, confidence: int, summary: str):
        with self._connect() as con:
            con.execute("INSERT INTO signals(symbol,direction,confidence,summary,created_at) VALUES(?,?,?,?,?)",
                        (symbol, direction, confidence, summary, datetime.now(timezone.utc).isoformat()))

    def recent(self, limit: int = 10):
        with self._connect() as con:
            return con.execute("SELECT id,symbol,direction,confidence,created_at FROM signals ORDER BY id DESC LIMIT ?",
                               (limit,)).fetchall()

    def subscribe(self, chat_id: int, symbol: str = "XAU/USD", horizon: str = "15m"):
        with self._connect() as con:
            con.execute("INSERT OR IGNORE INTO signal_subscriptions(chat_id,symbol,horizon,created_at) VALUES(?,?,?,?)",
                        (chat_id, symbol, horizon, datetime.now(timezone.utc).isoformat()))

    def unsubscribe(self, chat_id: int, symbol: str | None = None, horizon: str | None = None):
        with self._connect() as con:
            if symbol is not None and horizon is not None:
                con.execute("DELETE FROM signal_subscriptions WHERE chat_id=? AND symbol=? AND horizon=?",
                            (chat_id, symbol, horizon))
            else:
                con.execute("DELETE FROM signal_subscriptions WHERE chat_id=?", (chat_id,))
                con.execute("DELETE FROM subscribers WHERE chat_id=?", (chat_id,))

    def subscriptions(self):
        with self._connect() as con:
            return con.execute(
                "SELECT chat_id,symbol,horizon FROM signal_subscriptions ORDER BY chat_id,symbol,horizon"
            ).fetchall()

    def subscribers(self):
        return sorted({row[0] for row in self.subscriptions()})

    def confirm_candidate(self, symbol: str, direction: str | None, candle_stamp: str) -> int:
        """Count a direction only once per distinct closed entry-timeframe candle; reset on conflict/WAIT."""
        with self._connect() as con:
            row = con.execute(
                "SELECT direction,last_candle,consecutive_count FROM signal_confirmation WHERE symbol=?",
                (symbol,),
            ).fetchone()
            if direction not in ("BUY", "SELL"):
                con.execute("DELETE FROM signal_confirmation WHERE symbol=?", (symbol,))
                return 0
            if row is None:
                count = 1
                con.execute(
                    "INSERT INTO signal_confirmation(symbol,direction,last_candle,consecutive_count) VALUES(?,?,?,?)",
                    (symbol, direction, candle_stamp, count),
                )
                return count
            old_direction, old_candle, old_count = row
            if old_candle == candle_stamp:
                return int(old_count) if old_direction == direction else 0
            count = int(old_count) + 1 if old_direction == direction else 1
            con.execute(
                "UPDATE signal_confirmation SET direction=?,last_candle=?,consecutive_count=? WHERE symbol=?",
                (direction, candle_stamp, count, symbol),
            )
            return count
