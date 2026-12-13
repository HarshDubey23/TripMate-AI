"""Trip history: approved plans are saved in SQLite so they can be reopened and exported later."""

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

DB_PATH = Path(os.getenv("TRIPS_DB", Path(__file__).resolve().parent.parent / "data" / "trips.db"))


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.execute("""CREATE TABLE IF NOT EXISTS trips (
        id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id TEXT NOT NULL, created_at TEXT NOT NULL,
        destination TEXT, start_date TEXT, days INTEGER, total_inr REAL, plan TEXT NOT NULL)""")
    return con


def save_trip(thread_id: str, plan: dict) -> int:
    brief = plan["brief"]
    with closing(_connect()) as con, con:
        cur = con.execute(
            "INSERT INTO trips (thread_id, created_at, destination, start_date, days, total_inr, plan) VALUES (?,?,?,?,?,?,?)",
            (
                thread_id,
                datetime.now().isoformat(timespec="seconds"),
                brief["destination"],
                brief["start_date"],
                brief["days"],
                plan["budget_report"]["total_inr"],
                json.dumps(plan),
            ),
        )
        return cur.lastrowid


def list_trips(owner: str | None = None) -> list[dict]:
    with closing(_connect()) as con:
        rows = con.execute(
            "SELECT id, created_at, destination, start_date, days, total_inr FROM trips "
            "WHERE ? IS NULL OR instr(thread_id, ? || ':') = 1 ORDER BY id DESC",
            (owner, owner),
        ).fetchall()
    keys = ("id", "created_at", "destination", "start_date", "days", "total_inr")
    return [dict(zip(keys, row)) for row in rows]


def get_trip(trip_id: int, owner: str | None = None) -> dict | None:
    with closing(_connect()) as con:
        row = con.execute(
            "SELECT plan FROM trips WHERE id = ? AND (? IS NULL OR instr(thread_id, ? || ':') = 1)",
            (trip_id, owner, owner),
        ).fetchone()
    return json.loads(row[0]) if row else None
