"""Reliable in-process scheduler with restart recovery, bounded retries, and missed-run handling."""

from __future__ import annotations

import asyncio
import json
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
    """Sweep due ACTIVE schedules and RETRYING runs once.

    On PostgreSQL, coordinates with safe demo reset via a non-blocking session
    advisory lock so old jobs cannot execute during a reset window.
    """
    from app.database.db import using_postgres

    lock_conn = None
    lock_id = 77441122
    if using_postgres():
        import psycopg
        from psycopg.rows import dict_row
        from app.database.db import resolve_database_url

        try:
            lock_conn = psycopg.connect(resolve_database_url(), autocommit=True, row_factory=dict_row)
            got = lock_conn.execute("SELECT pg_try_advisory_lock(%s) AS locked", (lock_id,)).fetchone()
            if not got or not got["locked"]:
                lock_conn.close()
                return {"due_processed": 0, "retried": 0, "skipped_reason": "reset_in_progress", "details": []}
        except Exception:
            if lock_conn is not None:
                try:
                    lock_conn.close()
                except Exception:
                    pass
                lock_conn = None

    try:
        return _run_due_schedules_once_locked(now=now)
    finally:
        if lock_conn is not None:
            try:
                lock_conn.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
            except Exception:
                pass
            try:
                lock_conn.close()
            except Exception:
                pass


def _run_due_schedules_once_locked(now: datetime | None = None) -> dict[str, Any]:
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
            cur = conn.execute(
                "UPDATE meal_schedule_runs SET status = 'RUNNING', attempt_count = ?, updated_at = ? WHERE id = ? AND status = 'RETRYING'",
                (attempts, now_iso, run_id),
            )
            if cur.rowcount == 0:
                continue
        retried += 1
        # Check if an order already exists for this run before re-attempting placement
        with get_connection() as conn:
            order_row = conn.execute(
                "SELECT id FROM orders WHERE scheduled_run_id = ?", (run_id,)
            ).fetchone()
            if order_row is not None:
                conn.execute(
                    "UPDATE meal_schedule_runs SET status = 'ORDERED', order_id = ?, reason = 'Recovered existing order on retry.', completed_at = ?, updated_at = ? WHERE id = ?",
                    (str(order_row["id"]), now_iso, now_iso, run_id),
                )
                continue
            sched_row = conn.execute(
                "SELECT * FROM meal_schedules WHERE id = ?", (str(r["schedule_id"]),)
            ).fetchone()
            if sched_row is None or str(sched_row["status"]) != "ACTIVE":
                conn.execute(
                    "UPDATE meal_schedule_runs SET status = 'SKIPPED', reason = 'Schedule is no longer active during retry.', completed_at = ?, updated_at = ? WHERE id = ?",
                    (now_iso, now_iso, run_id),
                )
                continue
            run_row = conn.execute(
                "SELECT * FROM meal_schedule_runs WHERE id = ?", (run_id,)
            ).fetchone()
            snap = json.loads((run_row["snapshot_json"] if run_row else None) or "{}")

        # Re-evaluate live safety/stock/limit and retry order placement only if unattended auto
        placed = False
        err_msg = ""
        if str(sched_row["execution_mode"]) == "UNATTENDED_AUTO" and snap.get("items"):
            from app.modules.carts.router import CartBillResponse
            from app.modules.orders.router import place_order_from_snapshot
            from app.modules.schedules.service import _evaluate_schedule_cart_and_safety

            try:
                with get_connection() as conn:
                    eval_res = _evaluate_schedule_cart_and_safety(
                        conn,
                        user_id=str(sched_row["user_id"]),
                        restaurant_id=str(sched_row["restaurant_id"]),
                        items_input=json.loads(sched_row["items_json"] or "[]"),
                        address_id=str(sched_row["address_id"]),
                        dietary_constraints=json.loads(sched_row["dietary_constraints_json"] or "{}"),
                        permitted_substitutions=json.loads(sched_row["permitted_substitutions_json"] or "[]"),
                        spending_limit_rupees=int(sched_row["spending_limit_rupees"]),
                        execution_mode=str(sched_row["execution_mode"]),
                        payment_method=str(sched_row["payment_method"]),
                        expires_at=str(sched_row["expires_at"]) if sched_row["expires_at"] else None,
                        allow_substitution=True,
                    )
                if eval_res["blocking_issues"]:
                    with get_connection() as conn:
                        conn.execute(
                            "UPDATE meal_schedule_runs SET status = 'PAUSED_CONDITION', reason = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                            ("; ".join(eval_res["blocking_issues"])[:300], now_iso, now_iso, run_id),
                        )
                    continue
                bill = eval_res["bill"]
                if not isinstance(bill, CartBillResponse):
                    bill = CartBillResponse(**bill)
                order = place_order_from_snapshot(
                    user_id=str(sched_row["user_id"]),
                    restaurant_id=str(sched_row["restaurant_id"]),
                    address_id=str(sched_row["address_id"]),
                    items_snapshot=eval_res["snapshot_items"],
                    bill=bill,
                    payment_method=str(sched_row["payment_method"]).strip().upper(),
                    scheduled_run_id=run_id,
                    is_simulated_payment=True,
                    clear_cart_mode="NONE",
                )
                with get_connection() as conn:
                    conn.execute(
                        "UPDATE meal_schedule_runs SET status = 'ORDERED', order_id = ?, reason = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                        (order.id, f"Order {order.id} placed on retry attempt {attempts}.", now_iso, now_iso, run_id),
                    )
                placed = True
            except Exception as exc:
                err_msg = str(getattr(exc, "detail", exc))[:240]

        if not placed:
            with get_connection() as conn:
                existing_order = conn.execute(
                    "SELECT id FROM orders WHERE scheduled_run_id = ?", (run_id,)
                ).fetchone()
                if existing_order is not None:
                    conn.execute(
                        "UPDATE meal_schedule_runs SET status = 'ORDERED', order_id = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                        (str(existing_order["id"]), now_iso, now_iso, run_id),
                    )
                elif attempts >= max_attempts:
                    conn.execute(
                        "UPDATE meal_schedule_runs SET status = 'FAILED', reason = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                        (err_msg or "Retry attempts exhausted.", now_iso, now_iso, run_id),
                    )
                else:
                    next_retry = (ref_dt + timedelta(minutes=2)).isoformat()
                    conn.execute(
                        "UPDATE meal_schedule_runs SET status = 'RETRYING', next_retry_at = ?, reason = ?, updated_at = ? WHERE id = ?",
                        (next_retry, err_msg or "Scheduled for bounded retry.", now_iso, run_id),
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
