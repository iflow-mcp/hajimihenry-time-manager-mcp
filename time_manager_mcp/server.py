from __future__ import annotations

import json
import logging
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP

from . import db
from .models import DebtLogInput, PlanDay, TaskInput, TaskLogInput
from .utils import compute_default_week_range, ensure_yyyy_mm_dd, now_iso


logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("time_manager_mcp")


mcp = FastMCP(name="time_manager_mcp", json_response=True)


@mcp.tool()
def tasks_upsert(tasks: list[TaskInput]) -> dict[str, Any]:
    inserted = 0
    updated = 0
    task_ids: list[str] = []

    with db.db_conn() as conn:
        for task in tasks:
            task_id = (task.task_id or "").strip() or str(uuid.uuid4())
            task_ids.append(task_id)

            exists = (
                conn.execute("SELECT 1 FROM tasks WHERE task_id = ?;", (task_id,)).fetchone() is not None
            )
            if exists:
                conn.execute(
                    """
                    UPDATE tasks
                    SET title = ?, category = ?, course_minutes = ?, estimate_factor = ?, archived = ?
                    WHERE task_id = ?;
                    """,
                    (
                        task.title,
                        task.category,
                        int(task.course_minutes),
                        float(task.estimate_factor),
                        1 if task.archived else 0,
                        task_id,
                    ),
                )
                updated += 1
            else:
                conn.execute(
                    """
                    INSERT INTO tasks(task_id, title, category, course_minutes, estimate_factor, created_at, archived)
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        task_id,
                        task.title,
                        task.category,
                        int(task.course_minutes),
                        float(task.estimate_factor),
                        now_iso(),
                        1 if task.archived else 0,
                    ),
                )
                inserted += 1

    return {"inserted": inserted, "updated": updated, "task_ids": task_ids}


@mcp.tool()
def state_set_current(energy: Literal["low", "mid", "high"], note: str) -> dict[str, Any]:
    with db.db_conn() as conn:
        updated_at = db.upsert_state_current(conn, energy=energy, note=note)
    return {"updated_at": updated_at}


@mcp.tool()
def tasklog_append(entries: list[TaskLogInput]) -> dict[str, Any]:
    log_ids: list[str] = []

    with db.db_conn() as conn:
        for entry in entries:
            log_id = str(uuid.uuid4())
            ts = entry.ts or now_iso()
            conn.execute(
                """
                INSERT INTO task_log(log_id, ts, task_id, minutes_done, note, raw_input)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    log_id,
                    ts,
                    entry.task_id,
                    int(entry.minutes_done),
                    entry.note,
                    entry.raw_input,
                ),
            )
            log_ids.append(log_id)

    return {"inserted": len(log_ids), "log_ids": log_ids}


@mcp.tool()
def debtlog_append(entries: list[DebtLogInput]) -> dict[str, Any]:
    log_ids: list[str] = []

    with db.db_conn() as conn:
        for entry in entries:
            log_id = str(uuid.uuid4())
            ts = entry.ts or now_iso()
            conn.execute(
                """
                INSERT INTO debt_log(log_id, ts, delta_minutes, project_tag, note, raw_input)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    log_id,
                    ts,
                    int(entry.delta_minutes),
                    entry.project_tag,
                    entry.note,
                    entry.raw_input,
                ),
            )
            log_ids.append(log_id)

    return {"inserted": len(log_ids), "log_ids": log_ids}


@mcp.tool()
def plan_save_day(plan: PlanDay) -> dict[str, Any]:
    plan_id = str(uuid.uuid4())
    created_at = now_iso()

    availability_slots_json = json.dumps(
        [slot.model_dump(exclude_none=True) for slot in plan.availability_slots], ensure_ascii=False
    )
    items_json = json.dumps([item.model_dump(exclude_none=True) for item in plan.items], ensure_ascii=False)

    with db.db_conn() as conn:
        row = conn.execute("SELECT MAX(version) AS v FROM plans WHERE date = ?;", (plan.date,)).fetchone()
        current_max = row["v"] if row is not None else None
        version = int(current_max) + 1 if current_max is not None else 1

        conn.execute(
            """
            INSERT INTO plans(plan_id, created_at, date, version, energy, availability_slots_json, items_json)
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                plan_id,
                created_at,
                plan.date,
                version,
                plan.energy,
                availability_slots_json,
                items_json,
            ),
        )

    return {"plan_id": plan_id, "date": plan.date, "version": version}


@mcp.tool()
def settings_set(patch: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(patch, dict):
        raise ValueError("patch must be an object/dict")

    if "project_end_date" in patch and patch["project_end_date"] is not None:
        value = patch["project_end_date"]
        if not isinstance(value, str):
            raise ValueError("project_end_date must be a string or null")
        ensure_yyyy_mm_dd(value)

    with db.db_conn() as conn:
        updated_keys = db.set_settings(conn, patch)

    return {"updated_keys": updated_keys}


@mcp.tool()
def context_get_snapshot(date: str | None = None) -> dict[str, Any]:
    base_date: date
    if date is None:
        base_date = datetime.now(timezone.utc).date()
    else:
        base_date = ensure_yyyy_mm_dd(date)

    with db.db_conn() as conn:
        tasks = db.fetch_unarchived_tasks(conn)
        state_current = db.fetch_state_current(conn)
        debt = db.compute_debt(conn)
        progress = db.compute_progress(conn)
        plan_day = db.fetch_latest_plan_day(conn, base_date.isoformat())

        project_end_date = db.get_setting(conn, "project_end_date")
        if isinstance(project_end_date, str):
            end_date = ensure_yyyy_mm_dd(project_end_date)
            days_remaining = (end_date - base_date).days
            project_end_date_out: str | None = project_end_date
        else:
            project_end_date_out = None
            days_remaining = None

    return {
        "tasks": tasks,
        "state_current": state_current,
        "debt": debt,
        "progress": progress,
        "plan_day": plan_day,
        "time": {"project_end_date": project_end_date_out, "days_remaining": days_remaining},
    }


@mcp.tool()
def dashboard_get_metrics(week_start: str | None = None, week_end: str | None = None) -> dict[str, Any]:
    today = datetime.now(timezone.utc).date()

    if week_start is None and week_end is None:
        start_date, end_date = compute_default_week_range(today)
    elif week_start is not None and week_end is None:
        start_date = ensure_yyyy_mm_dd(week_start)
        end_date = start_date + timedelta(days=6)
    elif week_start is None and week_end is not None:
        end_date = ensure_yyyy_mm_dd(week_end)
        start_date = end_date - timedelta(days=6)
    else:
        start_date = ensure_yyyy_mm_dd(week_start or "")
        end_date = ensure_yyyy_mm_dd(week_end or "")

    if start_date > end_date:
        raise ValueError("week_start must be <= week_end")

    start_s = start_date.isoformat()
    end_s = end_date.isoformat()

    with db.db_conn() as conn:
        total_progress = db.compute_progress(conn)

        week_done_minutes = int(
            conn.execute(
                """
                SELECT COALESCE(SUM(minutes_done), 0) AS s
                FROM task_log
                WHERE substr(ts, 1, 10) >= ? AND substr(ts, 1, 10) <= ?;
                """,
                (start_s, end_s),
            ).fetchone()["s"]
        )

        plan_rows = conn.execute(
            """
            SELECT p.date, p.items_json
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
            (start_s, end_s),
        ).fetchall()

        week_planned_minutes: int | None
        if len(plan_rows) == 0:
            week_planned_minutes = None
        else:
            total_planned = 0
            for row in plan_rows:
                try:
                    items = json.loads(row["items_json"])
                except json.JSONDecodeError:
                    items = []
                for item in items if isinstance(items, list) else []:
                    minutes = item.get("minutes")
                    if isinstance(minutes, int):
                        total_planned += minutes
                    elif isinstance(minutes, float):
                        total_planned += int(round(minutes))
            week_planned_minutes = int(total_planned)

        weekly_ratio = None
        if week_planned_minutes is not None and week_planned_minutes > 0:
            weekly_ratio = week_done_minutes / float(week_planned_minutes)

        debt = db.compute_debt(conn)
        last_state = db.fetch_state_current(conn)

    return {
        "total_progress": total_progress,
        "weekly_progress": {
            "week_done_minutes": week_done_minutes,
            "week_planned_minutes": week_planned_minutes,
            "ratio": weekly_ratio,
        },
        "debt_current": debt["current_minutes"],
        "last_state": last_state,
    }


@mcp.tool()
def plans_get_week(week_start: str | None = None, week_end: str | None = None) -> dict[str, Any]:
    today = datetime.now(timezone.utc).date()

    if week_start is None and week_end is None:
        start_date, end_date = compute_default_week_range(today)
    elif week_start is not None and week_end is None:
        start_date = ensure_yyyy_mm_dd(week_start)
        end_date = start_date + timedelta(days=6)
    elif week_start is None and week_end is not None:
        end_date = ensure_yyyy_mm_dd(week_end)
        start_date = end_date - timedelta(days=6)
    else:
        start_date = ensure_yyyy_mm_dd(week_start or "")
        end_date = ensure_yyyy_mm_dd(week_end or "")

    if start_date > end_date:
        raise ValueError("week_start must be <= week_end")

    start_s = start_date.isoformat()
    end_s = end_date.isoformat()

    with db.db_conn() as conn:
        plan_days = db.fetch_latest_plan_days_range(conn, start_s, end_s)

    planned_minutes_total = 0
    for day in plan_days:
        items = day.get("items")
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            minutes = item.get("minutes")
            if isinstance(minutes, int):
                planned_minutes_total += minutes
            elif isinstance(minutes, float):
                planned_minutes_total += int(round(minutes))

    present_dates = {d.get("date") for d in plan_days if isinstance(d.get("date"), str)}
    missing_dates: list[str] = []
    cur = start_date
    while cur <= end_date:
        s = cur.isoformat()
        if s not in present_dates:
            missing_dates.append(s)
        cur += timedelta(days=1)

    return {
        "week_start": start_s,
        "week_end": end_s,
        "days": plan_days,
        "planned_minutes_total": planned_minutes_total,
        "days_with_plans": len(plan_days),
        "missing_dates": missing_dates,
    }
