"""Conversation history and facts about the user, in SQLite."""

import sqlite3
import threading
import time
from pathlib import Path


class Memory:
    def __init__(self, path: Path):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        with self._lock, self._db:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS messages ("
                "id INTEGER PRIMARY KEY, role TEXT NOT NULL,"
                "content TEXT NOT NULL, created REAL NOT NULL)"
            )
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS facts ("
                "id INTEGER PRIMARY KEY, content TEXT NOT NULL, created REAL NOT NULL)"
            )
            if "outside" not in [column[1] for column in self._db.execute("PRAGMA table_info(messages)")]:
                self._db.execute("ALTER TABLE messages ADD COLUMN outside INTEGER NOT NULL DEFAULT 0")

    def add_exchange(self, question: str, answer: str, outside: bool = False) -> None:
        """Store a full exchange, so history never holds an unanswered question.

        outside marks an answer about a picture, which may repeat words that somebody else wrote.
        """
        now = time.time()
        with self._lock, self._db:
            self._db.executemany(
                "INSERT INTO messages (role, content, created, outside) VALUES (?, ?, ?, ?)",
                [("user", question, now, False), ("assistant", answer, now, outside)],
            )

    def recent(self, limit: int = 24) -> list[dict]:
        """Newest messages in chronological order. Even limits keep exchanges whole."""
        with self._lock:
            rows = self._db.execute(
                "SELECT role, content, created, outside FROM messages ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [{"role": r, "content": c, "created": t, "outside": bool(o)} for r, c, t, o in reversed(rows)]

    def clear(self) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM messages")

    # -- Facts about the user. Clearing the conversation keeps them. ---------

    def facts(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT id, content FROM facts ORDER BY id").fetchall()
        return [{"id": i, "content": c} for i, c in rows]

    def add_fact(self, content: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO facts (content, created) VALUES (?, ?)", (content, time.time()))

    def delete_fact(self, fact_id: int) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM facts WHERE id = ?", (fact_id,))
