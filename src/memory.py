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

    def add_exchange(self, question: str, answer: str) -> None:
        """Store a full exchange, so history never holds an unanswered question."""
        now = time.time()
        with self._lock, self._db:
            self._db.executemany(
                "INSERT INTO messages (role, content, created) VALUES (?, ?, ?)",
                [("user", question, now), ("assistant", answer, now)],
            )

    def recent(self, limit: int = 24) -> list[dict]:
        """Newest messages in chronological order. Even limits keep exchanges whole."""
        with self._lock:
            rows = self._db.execute(
                "SELECT role, content, created FROM messages ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [{"role": r, "content": c, "created": t} for r, c, t in reversed(rows)]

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
