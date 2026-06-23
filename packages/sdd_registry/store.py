"""Storage do registry (SQLite no MVP).

Três coisas: workflows base (publicados pela plataforma), overlays por time (customização do
TL) e o flag de habilitação por time. Sem versionamento no MVP (ADR-11): cada base tem uma
versão corrente.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Store:
    path: str = "registry.db"

    def __post_init__(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS base (name TEXT PRIMARY KEY, doc TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS overlay (
                    team TEXT, name TEXT, doc TEXT NOT NULL, PRIMARY KEY (team, name));
                CREATE TABLE IF NOT EXISTS enabled (
                    team TEXT, name TEXT, PRIMARY KEY (team, name));
                """
            )

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    # --- base (plataforma) ---
    def publish_base(self, name: str, doc: dict) -> None:
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO base(name, doc) VALUES (?, ?)",
                      (name, json.dumps(doc)))

    def get_base(self, name: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT doc FROM base WHERE name = ?", (name,)).fetchone()
        return json.loads(row["doc"]) if row else None

    # --- overlay + enable (TL) ---
    def set_overlay(self, team: str, name: str, overlay: dict) -> None:
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO overlay(team, name, doc) VALUES (?, ?, ?)",
                      (team, name, json.dumps(overlay)))

    def get_overlay(self, team: str, name: str) -> dict:
        with self._conn() as c:
            row = c.execute("SELECT doc FROM overlay WHERE team = ? AND name = ?",
                            (team, name)).fetchone()
        return json.loads(row["doc"]) if row else {}

    def enable(self, team: str, name: str) -> None:
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO enabled(team, name) VALUES (?, ?)", (team, name))

    def is_enabled(self, team: str, name: str) -> bool:
        with self._conn() as c:
            return c.execute("SELECT 1 FROM enabled WHERE team = ? AND name = ?",
                             (team, name)).fetchone() is not None

    def list_enabled(self, team: str) -> list[str]:
        with self._conn() as c:
            rows = c.execute("SELECT name FROM enabled WHERE team = ? ORDER BY name",
                             (team,)).fetchall()
        return [r["name"] for r in rows]
