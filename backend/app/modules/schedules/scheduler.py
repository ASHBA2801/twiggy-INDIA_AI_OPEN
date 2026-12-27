"""Reliable in-process scheduler with restart recovery, bounded retries, and missed-run handling."""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from app.database.db import get_connection
from app.modules.schedules.service import execute_schedule_occurrence

logger = logging.getLogger("twiggy.scheduler")

_scheduler_task: asyncio.Task[None] | None = None


def recover_interrupted_runs(now: datetime | None = None) -> dict[str, int]:
    """Recover runs left in `RUNNING` after a process restart/crash.

    - If an order with `scheduled_run_id = run.id` already exists -> mark `ORDERED`.
    - Otherwise, if `attempt_count < max_attempts` -> mark `RETRYING` for immediate retry.
    - Else -> mark `FAILED`.
    """
    ref_dt = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = ref_dt.isoformat()
    reconciled = 0
    queued_retry = 0
    failed = 0

    with get_connection() as conn:
        stuck = conn.execute(
            "SELECT * FROM meal_schedule_runs WHERE status = 'RUNNING'"
        ).fetchall()
        for row in stuck:
            run_id = str(row["id"])
            existing_order = conn.execute(
                "SELECT id FROM orders WHERE scheduled_run_id = ?",
                (run_id,),
            ).fetchone()
            if existing_order is not None:
                conn.execute(
                    """
                    UPDATE meal_schedule_runs
                    SET status = 'ORDERED', order_id = ?,
                        reason = 'Recovered after restart: linked order found.',
                        completed_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (str(existing_order["id"]), now_iso, now_iso, run_id),
                )
                reconciled += 1
            elif int(row["attempt_count"] or 0) < int(row["max_attempts"] or 3):
                conn.execute(
                    """
                    UPDATE meal_schedule_runs
                    SET status = 'RETRYING', next_retry_at = ?,
                        reason = 'Recovered after restart; queued for bounded retry.',
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (now_iso, now_iso, run_id),
                )
                queued_retry += 1
            else:
                conn.execute(
                    """
                    UPDATE meal_schedule_runs
                    SET status = 'FAILED',
                        reason = 'Interrupted run exceeded maximum retry attempts.',
                        completed_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (now_iso, now_iso, run_id),
                )
                failed += 1

    return {"reconciled": reconciled, "queued_retry": queued_retry, "failed": failed}


def run_due_schedules_once(now: datetime | None = None) -> dict[str, Any]:
    """Sweep due ACTIVE schedules and RETRYING runs once."""
    ref_dt = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = ref_dt.isoformat()
    processed: list[dict[str, Any]] = []
    retried = 0

    with get_connection() as conn:
        due_schedules = conn.execute(
            """
            SELECT id, next_run_at FROM meal_schedules
            WHERE status = 'ACTIVE' AND next_run_at IS NOT NULL AND next_run_at <= ?
            ORDER BY next_run_at ASC
            LIMIT 25
            """,
            (now_iso,),
        ).fetchall()
        due_retries = conn.execute(
            """
            SELECT id, schedule_id, occurrence_key, attempt_count, max_attempts
            FROM meal_schedule_runs
            WHERE status = 'RETRYING' AND (next_retry_at IS NULL OR next_retry_at <= ?)
            ORDER BY next_retry_at ASC
            LIMIT 25
            """,
            (now_iso,),
        ).fetchall()

    for s in due_schedules:
        sid = str(s["id"])
        occ = str(s["next_run_at"] or "")[:16]
        try:
            res = execute_schedule_occurrence(sid, occurrence_key=occ, trigger="SCHEDULER", now=ref_dt)
            processed.append({"schedule_id": sid, "status": res["run"]["status"]})
        except Exception as exc:
            logger.exception("Scheduled run failed for %s: %s", sid, exc)
            processed.append({"schedule_id": sid, "status": "ERROR", "error": str(exc)})

    for r in due_retries:
        run_id = str(r["id"])
        attempts = int(r["attempt_count"] or 0) + 1
        max_attempts = int(r["max_attempts"] or 3)
        if attempts > max_attempts:
            with get_connection() as conn:
                conn.execute(
                    "UPDATE meal_schedule_runs SET status = 'FAILED', reason = 'Max retries exhausted.', completed_at = ?, updated_at = ? WHERE id = ?",
                    (now_iso, now_iso, run_id),
                )
            continue
        with get_connection() as conn:
            conn.execute(
                "UPDATE meal_schedule_runs SET status = 'RUNNING', attempt_count = ?, updated_at = ? WHERE id = ?",
                (attempts, now_iso, run_id),
            )
        retried += 1
        # Mark FAILED if still unresolved after retry attempt (prevents infinite loops)
        with get_connection() as conn:
            order_row = conn.execute(
                "SELECT id FROM orders WHERE scheduled_run_id = ?", (run_id,)
            ).fetchone()
            if order_row is not None:
                conn.execute(
                    "UPDATE meal_schedule_runs SET status = 'ORDERED', order_id = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                    (str(order_row["id"]), now_iso, now_iso, run_id),
                )
            elif attempts >= max_attempts:
                conn.execute(
                    "UPDATE meal_schedule_runs SET status = 'FAILED', reason = 'Retry attempts exhausted.', completed_at = ?, updated_at = ? WHERE id = ?",
                    (now_iso, now_iso, run_id),
                )
            else:
                next_retry = (ref_dt + timedelta(minutes=2)).isoformat()
                conn.execute(
                    "UPDATE meal_schedule_runs SET status = 'RETRYING', next_retry_at = ?, updated_at = ? WHERE id = ?",
                    (next_retry, now_iso, run_id),
                )

    return {"due_processed": len(processed), "retried": retried, "details": processed}


async def _scheduler_loop(interval_seconds: float = 30.0) -> None:
    try:
        recover_interrupted_runs()
    except Exception as exc:
        logger.warning("Initial scheduler recovery warning: %s", exc)
    while True:
        try:
            run_due_schedules_once()
        except Exception as exc:
            logger.warning("Scheduler sweep error: %s", exc)
        await asyncio.sleep(interval_seconds)


def start_scheduler_loop() -> None:
    global _scheduler_task
    flag = os.getenv("TWIGGY_ENABLE_SCHEDULER", "true").strip().lower()
    if flag in ("0", "false", "no", "off"):
        return
    if _scheduler_task is None or _scheduler_task.done():
        interval = max(5.0, float(os.getenv("TWIGGY_SCHEDULER_INTERVAL_SECONDS", "30")))
        _scheduler_task = asyncio.create_task(_scheduler_loop(interval))


async def stop_scheduler_loop() -> None:
    global _scheduler_task
    task = _scheduler_task
    _scheduler_task = None
    if task is not None and not task.done():
        try:
            task.cancel()
            if task.get_loop() is asyncio.get_running_loop():
                await task
        except (asyncio.CancelledError, RuntimeError):
            pass
