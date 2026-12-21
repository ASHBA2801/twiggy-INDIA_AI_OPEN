"""Business logic for Restaurant Owner settlements, cached payment ledger, and EOD sweeps."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status

from app.modules.restaurants.qr import release_order_qr_key

IST = timezone(timedelta(hours=5, minutes=30))
MAX_EARLY_CLAIMS_PER_DAY = 2


def get_ist_business_date(dt: datetime | None = None) -> str:
    now = dt or datetime.now(timezone.utc)
    return now.astimezone(IST).strftime("%Y-%m-%d")


def compute_order_financials(
    conn: sqlite3.Connection, order_row: sqlite3.Row | dict[str, Any]
) -> dict[str, int | float]:
    restaurant = conn.execute(
        "SELECT commission_rate_pct FROM restaurants WHERE id = ?",
        (order_row["restaurant_id"],),
    ).fetchone()
    commission_rate = int(restaurant["commission_rate_pct"]) if restaurant else 12

    item_total = int(order_row["item_total"])
    discount_amount = int(order_row["discount_amount"])
    gross_amount = max(0, item_total - discount_amount)
    commission_amount = round(gross_amount * commission_rate / 100)

    items = json.loads(order_row["items_snapshot_json"])
    food_cost_amount = 0
    for it in items:
        menu_id = it.get("menu_item_id")
        qty = int(it.get("quantity", 1))
        unit_price = int(it.get("unit_price", 0))
        pct_row = conn.execute(
            "SELECT food_cost_pct FROM menu_items WHERE id = ?", (menu_id,)
        ).fetchone()
        food_cost_pct = int(pct_row["food_cost_pct"]) if pct_row else 36
        food_cost_amount += round(unit_price * qty * food_cost_pct / 100)

    net_amount = max(0, gross_amount - commission_amount)
    profit_amount = net_amount - food_cost_amount
    profit_margin_pct = (
        round((profit_amount / gross_amount) * 100, 1) if gross_amount > 0 else 0.0
    )

    return {
        "gross_amount": gross_amount,
        "commission_rate_pct": commission_rate,
        "commission_amount": commission_amount,
        "food_cost_amount": food_cost_amount,
        "net_amount": net_amount,
        "profit_amount": profit_amount,
        "profit_margin_pct": profit_margin_pct,
    }


def ensure_business_day(
    conn: sqlite3.Connection, restaurant_id: str, business_date: str
) -> sqlite3.Row:
    row = conn.execute(
        """
        SELECT * FROM restaurant_business_days
        WHERE restaurant_id = ? AND business_date = ?
        """,
        (restaurant_id, business_date),
    ).fetchone()
    if row is not None:
        return row
    bday_id = f"bday-{uuid4().hex[:10]}"
    conn.execute(
        """
        INSERT INTO restaurant_business_days (id, restaurant_id, business_date, early_claims_used)
        VALUES (?, ?, ?, 0)
        """,
        (bday_id, restaurant_id, business_date),
    )
    return conn.execute(
        "SELECT * FROM restaurant_business_days WHERE id = ?", (bday_id,)
    ).fetchone()


def settle_cached_payments(
    conn: sqlite3.Connection,
    *,
    restaurant_id: str,
    business_date: str,
    trigger_type: str,
    initiated_by_user_id: str | None,
    now_iso: str,
) -> dict[str, Any] | None:
    """Move CACHED payment rows into CREDITED status in a settlement batch."""
    rest = conn.execute(
        "SELECT is_open, credited_balance FROM restaurants WHERE id = ?",
        (restaurant_id,),
    ).fetchone()
    if rest is None:
        raise HTTPException(status_code=404, detail="Restaurant not found.")

    ensure_business_day(conn, restaurant_id, business_date)
    bday = conn.execute(
        """
        SELECT * FROM restaurant_business_days
        WHERE restaurant_id = ? AND business_date = ?
        """,
        (restaurant_id, business_date),
    ).fetchone()

    if trigger_type == "KITCHEN_CLOSED":
        rows = conn.execute(
            """
            SELECT * FROM restaurant_payment_cache
            WHERE restaurant_id = ? AND status = 'CACHED'
            ORDER BY cached_at ASC
            """,
            (restaurant_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT * FROM restaurant_payment_cache
            WHERE restaurant_id = ? AND business_date = ? AND status = 'CACHED'
            ORDER BY cached_at ASC
            """,
            (restaurant_id, business_date),
        ).fetchall()

    claim_number: int | None = None
    if trigger_type == "EARLY_CLAIM":
        if not bool(rest["is_open"]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Kitchen is already closed. Cached payments are settled automatically on close.",
            )
        if int(bday["early_claims_used"]) >= MAX_EARLY_CLAIMS_PER_DAY:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Early credit claim limit reached ({MAX_EARLY_CLAIMS_PER_DAY} of "
                    f"{MAX_EARLY_CLAIMS_PER_DAY} claims used today). Remaining cached credits "
                    "will be settled automatically when the kitchen closes or at end of day."
                ),
            )
        if not rows:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No cached credits are currently available to claim.",
            )
        claim_number = int(bday["early_claims_used"]) + 1
        conn.execute(
            """
            UPDATE restaurant_business_days
            SET early_claims_used = ?
            WHERE restaurant_id = ? AND business_date = ?
            """,
            (claim_number, restaurant_id, business_date),
        )

    if not rows:
        if trigger_type in ("END_OF_DAY", "KITCHEN_CLOSED"):
            col = "auto_credited_at" if trigger_type == "END_OF_DAY" else "closed_at"
            conn.execute(
                f"UPDATE restaurant_business_days SET {col} = ? WHERE restaurant_id = ? AND business_date = ?",
                (now_iso, restaurant_id, business_date),
            )
        return None

    gross_total = sum(int(r["gross_amount"]) for r in rows)
    commission_total = sum(int(r["commission_amount"]) for r in rows)
    net_credited_amount = sum(int(r["net_amount"]) for r in rows)
    order_count = len(rows)
    batch_id = f"settle-{uuid4().hex[:10].upper()}"

    conn.execute(
        """
        INSERT INTO restaurant_settlement_batches (
            id, restaurant_id, business_date, trigger_type, claim_number,
            order_count, gross_total, commission_total, net_credited_amount,
            initiated_by_user_id, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            batch_id,
            restaurant_id,
            business_date,
            trigger_type,
            claim_number,
            order_count,
            gross_total,
            commission_total,
            net_credited_amount,
            initiated_by_user_id,
            now_iso,
        ),
    )

    cache_ids = [r["id"] for r in rows]
    order_ids = [r["order_id"] for r in rows]
    placeholders = ",".join("?" for _ in cache_ids)
    conn.execute(
        f"""
        UPDATE restaurant_payment_cache
        SET status = 'CREDITED', settlement_batch_id = ?, credited_at = ?
        WHERE id IN ({placeholders})
        """,
        [batch_id, now_iso, *cache_ids],
    )
    order_placeholders = ",".join("?" for _ in order_ids)
    conn.execute(
        f"""
        UPDATE orders
        SET settlement_status = 'CREDITED', updated_at = ?
        WHERE id IN ({order_placeholders})
        """,
        [now_iso, *order_ids],
    )
    conn.execute(
        "UPDATE restaurants SET credited_balance = credited_balance + ? WHERE id = ?",
        (net_credited_amount, restaurant_id),
    )

    if trigger_type == "END_OF_DAY":
        conn.execute(
            "UPDATE restaurant_business_days SET auto_credited_at = ? WHERE restaurant_id = ? AND business_date = ?",
            (now_iso, restaurant_id, business_date),
        )
    elif trigger_type == "KITCHEN_CLOSED":
        conn.execute(
            "UPDATE restaurant_business_days SET closed_at = ?, auto_credited_at = ? WHERE restaurant_id = ? AND business_date = ?",
            (now_iso, now_iso, restaurant_id, business_date),
        )

    return {
        "id": batch_id,
        "restaurant_id": restaurant_id,
        "business_date": business_date,
        "trigger_type": trigger_type,
        "claim_number": claim_number,
        "order_count": order_count,
        "gross_total": gross_total,
        "commission_total": commission_total,
        "net_credited_amount": net_credited_amount,
        "created_at": now_iso,
    }


def sweep_due_eod_settlements(
    conn: sqlite3.Connection, restaurant_id: str, current_bdate: str, now_iso: str
) -> list[dict[str, Any]]:
    """Automatically settle any CACHED payment rows from prior IST business dates."""
    past_dates = conn.execute(
        """
        SELECT DISTINCT business_date
        FROM restaurant_payment_cache
        WHERE restaurant_id = ? AND status = 'CACHED' AND business_date < ?
        ORDER BY business_date ASC
        """,
        (restaurant_id, current_bdate),
    ).fetchall()
    batches: list[dict[str, Any]] = []
    for row in past_dates:
        batch = settle_cached_payments(
            conn,
            restaurant_id=restaurant_id,
            business_date=str(row["business_date"]),
            trigger_type="END_OF_DAY",
            initiated_by_user_id=None,
            now_iso=now_iso,
        )
        if batch:
            batches.append(batch)
    return batches


def record_order_delivered(
    conn: sqlite3.Connection, order_id: str, now_iso: str | None = None
) -> str | None:
    """Idempotently finalize delivery: delete QR key, cache payment, auto-credit if closed."""
    ts = now_iso or datetime.now(timezone.utc).isoformat()
    order_row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if order_row is None:
        return None

    released_key = release_order_qr_key(conn, order_id, "DELIVERED", ts)

    conn.execute(
        """
        UPDATE orders
        SET status = 'DELIVERED',
            delivered_at = COALESCE(delivered_at, ?),
            updated_at = ?
        WHERE id = ? AND status != 'CANCELLED'
        """,
        (ts, ts, order_id),
    )
    conn.execute(
        """
        UPDATE delivery_partner_notifications
        SET status = 'PICKED_UP', picked_up_at = COALESCE(picked_up_at, ?)
        WHERE order_id = ? AND status = 'NOTIFIED'
        """,
        (ts, order_id),
    )

    existing_cache = conn.execute(
        "SELECT id FROM restaurant_payment_cache WHERE order_id = ?", (order_id,)
    ).fetchone()
    if existing_cache is None:
        fin = compute_order_financials(conn, order_row)
        bdate = get_ist_business_date(datetime.fromisoformat(ts.replace("Z", "+00:00")))
        ensure_business_day(conn, order_row["restaurant_id"], bdate)
        conn.execute(
            """
            INSERT OR IGNORE INTO restaurant_payment_cache (
                id, restaurant_id, business_date, order_id,
                gross_amount, commission_amount, food_cost_amount, net_amount, profit_amount,
                status, cached_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'CACHED', ?)
            """,
            (
                f"cache-{uuid4().hex[:10]}",
                order_row["restaurant_id"],
                bdate,
                order_id,
                int(fin["gross_amount"]),
                int(fin["commission_amount"]),
                int(fin["food_cost_amount"]),
                int(fin["net_amount"]),
                int(fin["profit_amount"]),
                ts,
            ),
        )
        conn.execute(
            "UPDATE orders SET settlement_status = 'CACHED', updated_at = ? WHERE id = ?",
            (ts, order_id),
        )

        # If the kitchen is already closed when a late delivery completes, auto-credit immediately.
        rest = conn.execute(
            "SELECT is_open FROM restaurants WHERE id = ?", (order_row["restaurant_id"],)
        ).fetchone()
        if rest is not None and not bool(rest["is_open"]):
            settle_cached_payments(
                conn,
                restaurant_id=order_row["restaurant_id"],
                business_date=bdate,
                trigger_type="KITCHEN_CLOSED",
                initiated_by_user_id=None,
                now_iso=ts,
            )

    return released_key
