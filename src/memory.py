"""Conversation history, facts about the user, reminders and routines, in SQLite."""

import json
import sqlite3
import threading
import time
from pathlib import Path


class Memory:
    def __init__(self, path: Path):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        # Deleted words are overwritten, not only marked as free.
        self._db.execute("PRAGMA secure_delete = ON")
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
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS reminders ("
                "id INTEGER PRIMARY KEY, content TEXT NOT NULL, at REAL NOT NULL, repeat TEXT NOT NULL)"
            )
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS routines ("
                "id INTEGER PRIMARY KEY, phrase TEXT NOT NULL UNIQUE, actions TEXT NOT NULL, question TEXT NOT NULL)"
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

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]

    def drop_older(self, days: int) -> None:
        """Delete messages older than this. Zero keeps all of them."""
        if days:
            with self._lock, self._db:
                self._db.execute("DELETE FROM messages WHERE created < ?", (time.time() - days * 86400,))

    def erase(self) -> None:
        """Delete everything DEUS ever wrote down."""
        with self._lock:
            with self._db:
                for table in ("messages", "facts", "reminders", "routines"):
                    self._db.execute(f"DELETE FROM {table}")
            self._db.execute("VACUUM")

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

    # -- Reminders and routines ----------------------------------------------

    def _change(self, statement: str, values: tuple) -> None:
        with self._lock, self._db:
            self._db.execute(statement, values)

    def reminders(self) -> list[dict]:
        """The next one first."""
        with self._lock:
            rows = self._db.execute("SELECT id, content, at, repeat FROM reminders ORDER BY at, id").fetchall()
        return [{"id": i, "text": c, "at": a, "repeat": r} for i, c, a, r in rows]

    def add_reminder(self, text: str, at: float, repeat: str) -> None:
        self._change("INSERT INTO reminders (content, at, repeat) VALUES (?, ?, ?)", (text, at, repeat))

    def move_reminder(self, reminder_id: int, at: float) -> None:
        self._change("UPDATE reminders SET at = ? WHERE id = ?", (at, reminder_id))

    def delete_reminder(self, reminder_id: int) -> None:
        self._change("DELETE FROM reminders WHERE id = ?", (reminder_id,))

    def routines(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT id, phrase, actions, question FROM routines ORDER BY id").fetchall()
        return [{"id": i, "phrase": p, "actions": json.loads(a), "question": q} for i, p, a, q in rows]

    def save_routine(self, phrase: str, actions: list[dict], question: str) -> None:
        self._change("INSERT INTO routines (phrase, actions, question) VALUES (?, ?, ?) ON CONFLICT(phrase) "
                     "DO UPDATE SET actions = excluded.actions, question = excluded.question",
                     (phrase, json.dumps(actions, ensure_ascii=False), question))

    def delete_routine(self, routine_id: int) -> None:
        self._change("DELETE FROM routines WHERE id = ?", (routine_id,))
