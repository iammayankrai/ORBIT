"""Keeps the model arena's leaderboard on disk, so ratings and vote counts
survive a restart instead of starting again at 1000.

A small SQLite file: one row per contestant, plus the total vote count.
Open battles are deliberately not stored - they live for an hour at most
and a restart simply ends them.

The arena holds the live numbers in memory and writes a contestant's whole
row after each change, so this suits the one-process deployment the rest
of the app assumes; several processes sharing the file would overwrite
each other's counts.

A storage problem never breaks a vote: the arena carries on in memory.
Standard library only, and no dependency on the rest of the app.
"""

from __future__ import annotations

import contextlib
import logging
import os
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Iterator

logger = logging.getLogger("orbit.arena")

# Column -> type. The names match the fields of arena.Contestant.
STATS: dict[str, type] = {
    "rating": float,
    "battles": int,
    "wins": int,
    "losses": int,
    "ties": int,
    "both_bad": int,
    "answers": int,
    "grounded": int,
    "latency_ms": float,
    "errors": int,
}

_COLUMNS = ", ".join(STATS)
_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS contestants (id TEXT PRIMARY KEY, "
    + ", ".join(f"{name} {'REAL' if kind is float else 'INTEGER'} NOT NULL" for name, kind in STATS.items())
    + ")",
    "CREATE TABLE IF NOT EXISTS totals (name TEXT PRIMARY KEY, value INTEGER NOT NULL)",
)


class ArenaStore:
    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)
        self.enabled = True
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as db:
                for statement in _SCHEMA:
                    db.execute(statement)
        except (OSError, sqlite3.Error):
            logger.warning("Arena ratings will not be saved: %s is not usable.", self.path, exc_info=True)
            self.enabled = False

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        # A connection per operation: cheap at this volume, safe from any thread.
        db = sqlite3.connect(self.path, timeout=30)
        try:
            with db:  # one transaction: committed on success, rolled back on error
                yield db
        finally:
            db.close()

    def load(self) -> tuple[dict[str, dict[str, Any]], int]:
        """({contestant id: its saved stats}, total votes). Empty when
        nothing was saved or the file can't be read."""
        if not self.enabled:
            return {}, 0
        try:
            with self._connect() as db:
                rows = db.execute(f"SELECT id, {_COLUMNS} FROM contestants").fetchall()
                votes = db.execute("SELECT value FROM totals WHERE name = 'votes'").fetchone()
        except sqlite3.Error:
            logger.warning("Saved arena ratings could not be read; starting fresh.", exc_info=True)
            return {}, 0
        saved = {row[0]: {name: kind(value) for (name, kind), value in zip(STATS.items(), row[1:])} for row in rows}
        return saved, int(votes[0]) if votes else 0

    def save(self, contestants: Iterable[Any], votes: int) -> bool:
        """Writes these contestants' current stats and the vote total.
        False if it couldn't - never raises."""
        if not self.enabled:
            return False
        rows = [(c.id, *(kind(getattr(c, name)) for name, kind in STATS.items())) for c in contestants]
        try:
            with self._connect() as db:
                db.executemany(f"INSERT OR REPLACE INTO contestants (id, {_COLUMNS}) VALUES ({', '.join('?' * (len(STATS) + 1))})", rows)
                db.execute("INSERT OR REPLACE INTO totals (name, value) VALUES ('votes', ?)", (int(votes),))
            return True
        except sqlite3.Error:
            logger.warning("Arena ratings could not be saved.", exc_info=True)
            return False
