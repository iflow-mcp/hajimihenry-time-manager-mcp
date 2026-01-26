from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .utils import now_iso


def get_db_path() -> Path:
    configured = (os.getenv("TIME_MANAGER_MCP_DB_PATH") or "").strip()
    if configured:
        return Path(configured).expanduser()
    return Path.cwd() / "data" / "app.db"


def init_db() -> None:
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(db_path), timeout=30) as conn:
        _configure_connection(conn)
        _init_schema(conn)


@contextmanager
def db_conn() -> Iterator[sqlite3.Connection]:
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30)
    try:
        _configure_connection(conn)
        _init_schema(conn)
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _configure_connection(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")


def _init_schema(conn: sqlite3.Connection) -> None:
    _maybe_migrate_tasks_table(conn)

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tasks (
            task_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            course_minutes INTEGER NOT NULL,
            estimate_factor REAL NOT NULL DEFAULT 1.0,
            created_at TEXT NOT NULL,
            archived INTEGER NOT NULL DEFAULT 0
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS state_current (
            singleton_id INTEGER PRIMARY KEY CHECK(singleton_id=1),
            updated_at TEXT NOT NULL,
            energy TEXT NOT NULL CHECK(energy IN ('low','mid','high')),
            note TEXT NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS task_log (
            log_id TEXT PRIMARY KEY,
            ts TEXT NOT NULL,
            task_id TEXT NOT NULL REFERENCES tasks(task_id),
            minutes_done INTEGER NOT NULL,
            note TEXT,
            raw_input TEXT
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS debt_log (
            log_id TEXT PRIMARY KEY,
            ts TEXT NOT NULL,
            delta_minutes INTEGER NOT NULL,
            project_tag TEXT,
            note TEXT,
            raw_input TEXT
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS plans (
            plan_id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            date TEXT NOT NULL,
            version INTEGER NOT NULL,
            energy TEXT NOT NULL CHECK(energy IN ('low','mid','high')),
            availability_slots_json TEXT NOT NULL,
            items_json TEXT NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL
        );
        """
    )

    conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_archived ON tasks(archived);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_task_log_ts ON task_log(ts);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_task_log_task_id ON task_log(task_id);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_debt_log_ts ON debt_log(ts);")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_plans_date_version ON plans(date, version);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_plans_date ON plans(date);")


def _maybe_migrate_tasks_table(conn: sqlite3.Connection) -> None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'tasks';"
    ).fetchone()
    sql = (row["sql"] if row is not None else None) or ""

    if "CHECK(category IN" not in sql:
        return

    conn.execute("PRAGMA foreign_keys = OFF;")
    conn.execute("DROP TABLE IF EXISTS tasks_new;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tasks_new (
            task_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            course_minutes INTEGER NOT NULL,
            estimate_factor REAL NOT NULL DEFAULT 1.0,
            created_at TEXT NOT NULL,
            archived INTEGER NOT NULL DEFAULT 0
        );
        """
    )
    conn.execute(
        """
        INSERT INTO tasks_new(task_id, title, category, course_minutes, estimate_factor, created_at, archived)
        SELECT task_id, title, category, course_minutes, estimate_factor, created_at, archived
        FROM tasks;
        """
    )
    conn.execute("DROP TABLE tasks;")
    conn.execute("ALTER TABLE tasks_new RENAME TO tasks;")
    conn.execute("PRAGMA foreign_keys = ON;")


def fetch_unarchived_tasks(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT task_id, title, category, course_minutes, estimate_factor, created_at, archived
        FROM tasks
        WHERE archived = 0
        ORDER BY created_at ASC;
        """
    ).fetchall()
    return [
        {
            "task_id": row["task_id"],
            "title": row["title"],
            "category": row["category"],
            "course_minutes": int(row["course_minutes"]),
            "estimate_factor": float(row["estimate_factor"]),
            "created_at": row["created_at"],
            "archived": bool(row["archived"]),
        }
        for row in rows
    ]


def fetch_state_current(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT updated_at, energy, note
        FROM state_current
        WHERE singleton_id = 1;
        """
    ).fetchone()
    if row is None:
        return None
    return {"updated_at": row["updated_at"], "energy": row["energy"], "note": row["note"]}


def fetch_latest_plan_day(conn: sqlite3.Connection, date: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT plan_id, created_at, date, version, energy, availability_slots_json, items_json
        FROM plans
        WHERE date = ?
        ORDER BY version DESC
        LIMIT 1;
        """,
        (date,),
    ).fetchone()
    if row is None:
        return None

    try:
        availability_slots = json.loads(row["availability_slots_json"])
    except json.JSONDecodeError:
        availability_slots = []
    if not isinstance(availability_slots, list):
        availability_slots = []

    try:
        items = json.loads(row["items_json"])
    except json.JSONDecodeError:
        items = []
    if not isinstance(items, list):
        items = []

    task_ids = sorted(
        {
            item.get("task_id")
            for item in items
            if isinstance(item, dict) and isinstance(item.get("task_id"), str) and item.get("task_id")
        }
    )

    task_meta: dict[str, dict[str, str]] = {}
    if task_ids:
        placeholders = ",".join("?" for _ in task_ids)
        rows = conn.execute(
            f"SELECT task_id, title, category FROM tasks WHERE task_id IN ({placeholders});",
            task_ids,
        ).fetchall()
        task_meta = {
            r["task_id"]: {"title": r["title"], "category": r["category"]}
            for r in rows
            if r is not None and r["task_id"] is not None
        }

    enriched_items: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        task_id = item.get("task_id")
        meta = task_meta.get(task_id) if isinstance(task_id, str) else None
        if meta is None:
            enriched_items.append(item)
            continue
        enriched_item = dict(item)
        enriched_item["task_title"] = meta["title"]
        enriched_item["task_category"] = meta["category"]
        enriched_items.append(enriched_item)

    return {
        "plan_id": row["plan_id"],
        "created_at": row["created_at"],
        "date": row["date"],
        "version": int(row["version"]),
        "energy": row["energy"],
        "availability_slots": availability_slots,
        "items": enriched_items,
    }


def fetch_latest_plan_days_range(
    conn: sqlite3.Connection, start_date: str, end_date: str
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT p.plan_id, p.created_at, p.date, p.version, p.energy, p.availability_slots_json, p.items_json
        FROM plans p
        JOIN (
            SELECT date, MAX(version) AS max_version
            FROM plans
            WHERE date >= ? AND date <= ?
            GROUP BY date
        ) latest
        ON latest.date = p.date AND latest.max_version = p.version
        ORDER BY p.date ASC;
        """,
        (start_date, end_date),
    ).fetchall()

    parsed: list[dict[str, Any]] = []
    task_ids: set[str] = set()

    for row in rows:
        try:
            availability_slots = json.loads(row["availability_slots_json"])
        except json.JSONDecodeError:
            availability_slots = []
        if not isinstance(availability_slots, list):
            availability_slots = []

        try:
            items = json.loads(row["items_json"])
        except json.JSONDecodeError:
            items = []
        if not isinstance(items, list):
            items = []

        for item in items:
            if not isinstance(item, dict):
                continue
            tid = item.get("task_id")
            if isinstance(tid, str) and tid:
                task_ids.add(tid)

        parsed.append(
            {
                "plan_id": row["plan_id"],
                "created_at": row["created_at"],
                "date": row["date"],
                "version": int(row["version"]),
                "energy": row["energy"],
                "availability_slots": availability_slots,
                "items": items,
            }
        )

    task_meta: dict[str, dict[str, str]] = {}
    if task_ids:
        ordered_ids = sorted(task_ids)
        placeholders = ",".join("?" for _ in ordered_ids)
        task_rows = conn.execute(
            f"SELECT task_id, title, category FROM tasks WHERE task_id IN ({placeholders});",
            ordered_ids,
        ).fetchall()
        task_meta = {
            r["task_id"]: {"title": r["title"], "category": r["category"]}
            for r in task_rows
            if r is not None and r["task_id"] is not None
        }

    enriched: list[dict[str, Any]] = []
    for day in parsed:
        items = day.get("items", [])
        if not isinstance(items, list):
            items = []
        enriched_items: list[dict[str, Any]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            tid = item.get("task_id")
            meta = task_meta.get(tid) if isinstance(tid, str) else None
            if meta is None:
                enriched_items.append(item)
                continue
            enriched_item = dict(item)
            enriched_item["task_title"] = meta["title"]
            enriched_item["task_category"] = meta["category"]
            enriched_items.append(enriched_item)

        enriched.append({**day, "items": enriched_items})

    return enriched


def compute_debt(conn: sqlite3.Connection) -> dict[str, Any]:
    current_minutes = int(
        conn.execute("SELECT COALESCE(SUM(delta_minutes), 0) AS s FROM debt_log;").fetchone()["s"]
    )
    rows = conn.execute(
        """
        SELECT project_tag, SUM(delta_minutes) AS minutes
        FROM debt_log
        GROUP BY project_tag
        ORDER BY minutes DESC;
        """
    ).fetchall()
    by_project_tag = [
        {"project_tag": row["project_tag"], "minutes": int(row["minutes"])} for row in rows if row["minutes"] is not None
    ]
    return {"current_minutes": current_minutes, "by_project_tag": by_project_tag}


def compute_progress(conn: sqlite3.Connection) -> dict[str, Any]:
    total_estimated = float(
        conn.execute(
            """
            SELECT COALESCE(SUM(course_minutes * estimate_factor), 0) AS s
            FROM tasks
            WHERE archived = 0;
            """
        ).fetchone()["s"]
    )
    total_estimated_minutes = int(round(total_estimated))

    done_minutes = int(
        conn.execute(
            """
            SELECT COALESCE(SUM(l.minutes_done), 0) AS s
            FROM task_log l
            JOIN tasks t ON t.task_id = l.task_id
            WHERE t.archived = 0;
            """
        ).fetchone()["s"]
    )

    ratio = None
    if total_estimated_minutes > 0:
        ratio = done_minutes / float(total_estimated_minutes)

    return {
        "total_estimated_minutes": total_estimated_minutes,
        "done_minutes": done_minutes,
        "ratio": ratio,
    }


def get_setting(conn: sqlite3.Connection, key: str) -> Any | None:
    row = conn.execute("SELECT value_json FROM settings WHERE key = ?;", (key,)).fetchone()
    if row is None:
        return None
    try:
        return json.loads(row["value_json"])
    except json.JSONDecodeError:
        return None


def set_settings(conn: sqlite3.Connection, patch: dict[str, Any]) -> list[str]:
    updated_keys: list[str] = []
    for key, value in patch.items():
        value_json = json.dumps(value, ensure_ascii=False)
        conn.execute(
            """
            INSERT INTO settings(key, value_json)
            VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json;
            """,
            (key, value_json),
        )
        updated_keys.append(key)
    return updated_keys


def upsert_state_current(conn: sqlite3.Connection, energy: str, note: str) -> str:
    updated_at = now_iso()
    conn.execute(
        """
        INSERT INTO state_current(singleton_id, updated_at, energy, note)
        VALUES (1, ?, ?, ?)
        ON CONFLICT(singleton_id) DO UPDATE SET
            updated_at = excluded.updated_at,
            energy = excluded.energy,
            note = excluded.note;
        """,
        (updated_at, energy, note),
    )
    return updated_at
