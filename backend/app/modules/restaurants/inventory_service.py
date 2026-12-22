"""Inventory & two-stage stock lifecycle service for Twiggy menus.

Stock states per dish (`menu_items`):
- `stock_quantity`: sellable servings currently available for new customer orders.
- `reserved_quantity`: servings committed to placed orders awaiting delivery partner pickup.
- `opening_stock_quantity`: opening stock recorded when the kitchen opened for the day.
- `picked_up_count`: servings physically handed over to delivery partners.
- `manual_out_of_stock`: manual override by owner/handler preserving `stock_quantity`.

Lifecycle:
1. Morning store opening -> owner/handler submits `record_morning_opening_stock`.
2. Restock anytime -> owner/handler calls `adjust_menu_item_stock`.
3. Order placed -> `reserve_stock_on_order_placed` deducts from `stock_quantity`
   and increments `reserved_quantity` (`orders.stock_state = 'RESERVED'`).
4. Order cancelled before pickup -> `release_stock_on_order_cancelled` restores
   `stock_quantity` and decrements `reserved_quantity` (`orders.stock_state = 'RELEASED'`).
5. Delivery partner pickup -> `finalize_stock_on_partner_pickup` decrements
   `reserved_quantity`, increments `picked_up_count`, and marks `orders.stock_state = 'PICKED_UP'`.
6. Manual Out-of-Stock -> `set_manual_dish_availability` hides dish without erasing shelf stock.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException, status

from app.core.cache import invalidate_restaurant_cache
from app.modules.restaurants.portal_service import ensure_business_day


def compute_effective_availability(stock_quantity: int, manual_out_of_stock: int | bool) -> bool:
    return int(stock_quantity) > 0 and not bool(manual_out_of_stock)


def compute_sellable_stock(row: Any) -> int:
    if not bool(row["is_available"]) or bool(row["manual_out_of_stock"]):
        return 0
    return max(0, int(row["stock_quantity"]))


def reserve_stock_on_order_placed(conn: Any, items: list[dict[str, Any]], now_iso: str) -> None:
    """Atomically validate sellable stock and move ordered servings into `reserved_quantity`."""
    validated: list[tuple[str, int, Any]] = []
    for it in items:
        menu_item_id = str(it.get("menu_item_id", ""))
        qty = int(it.get("quantity", 0))
        if qty <= 0:
            continue
        row = conn.execute(
            """
            SELECT id, restaurant_id, name, stock_quantity, reserved_quantity, manual_out_of_stock, is_available
            FROM menu_items WHERE id = ?
            """,
            (menu_item_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Menu item '{it.get('name', menu_item_id)}' not found.",
            )
        sellable = compute_sellable_stock(row)
        if sellable <= 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"'{row['name']}' is out of stock.",
            )
        if qty > sellable:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Insufficient stock for '{row['name']}': requested {qty}, only {sellable} left.",
            )
        validated.append((menu_item_id, qty, row))

    touched_restaurants: set[str] = set()
    for menu_item_id, qty, row in validated:
        touched_restaurants.add(str(row["restaurant_id"]))
        new_stock = int(row["stock_quantity"]) - qty
        new_reserved = int(row["reserved_quantity"]) + qty
        new_avail = 1 if compute_effective_availability(new_stock, row["manual_out_of_stock"]) else 0
        conn.execute(
            """
            UPDATE menu_items
            SET stock_quantity = ?, reserved_quantity = ?, is_available = ?
            WHERE id = ?
            """,
            (new_stock, new_reserved, new_avail, menu_item_id),
        )
    for rid in touched_restaurants:
        invalidate_restaurant_cache(rid)


def finalize_stock_on_partner_pickup(conn: Any, order_id: str, now_iso: str) -> None:
    """Finalize stock reduction when delivery partner picks up an order (idempotent)."""
    row = conn.execute(
        "SELECT id, items_snapshot_json, stock_state FROM orders WHERE id = ?",
        (order_id,),
    ).fetchone()
    if row is None:
        return
    stock_state = str(row["stock_state"] or "NONE")
    if stock_state in ("PICKED_UP", "RELEASED"):
        return

    items = json.loads(row["items_snapshot_json"])
    if stock_state == "RESERVED":
        for it in items:
            menu_item_id = str(it.get("menu_item_id", ""))
            qty = int(it.get("quantity", 1))
            conn.execute(
                """
                UPDATE menu_items
                SET reserved_quantity = CASE WHEN reserved_quantity >= ? THEN reserved_quantity - ? ELSE 0 END,
                    picked_up_count = picked_up_count + ?
                WHERE id = ?
                """,
                (qty, qty, qty, menu_item_id),
            )
    else:
        # Legacy pre-seeded order with stock_state == 'NONE'
        for it in items:
            menu_item_id = str(it.get("menu_item_id", ""))
            qty = int(it.get("quantity", 1))
            m = conn.execute(
                "SELECT stock_quantity, manual_out_of_stock FROM menu_items WHERE id = ?",
                (menu_item_id,),
            ).fetchone()
            if m is not None:
                new_stock = max(0, int(m["stock_quantity"]) - qty)
                new_avail = 1 if compute_effective_availability(new_stock, m["manual_out_of_stock"]) else 0
                conn.execute(
                    """
                    UPDATE menu_items
                    SET stock_quantity = ?, picked_up_count = picked_up_count + ?, is_available = ?
                    WHERE id = ?
                    """,
                    (new_stock, qty, new_avail, menu_item_id),
                )

    conn.execute("UPDATE orders SET stock_state = 'PICKED_UP' WHERE id = ?", (order_id,))


def release_stock_on_order_cancelled(conn: Any, order_id: str, now_iso: str) -> None:
    """Restore reserved stock back to `stock_quantity` when an order is cancelled before pickup."""
    row = conn.execute(
        "SELECT id, items_snapshot_json, stock_state FROM orders WHERE id = ?",
        (order_id,),
    ).fetchone()
    if row is None or str(row["stock_state"] or "NONE") != "RESERVED":
        return

    items = json.loads(row["items_snapshot_json"])
    for it in items:
        menu_item_id = str(it.get("menu_item_id", ""))
        qty = int(it.get("quantity", 1))
        m = conn.execute(
            "SELECT stock_quantity, reserved_quantity, manual_out_of_stock FROM menu_items WHERE id = ?",
            (menu_item_id,),
        ).fetchone()
        if m is not None:
            new_stock = int(m["stock_quantity"]) + qty
            new_reserved = max(0, int(m["reserved_quantity"]) - qty)
            new_avail = 1 if compute_effective_availability(new_stock, m["manual_out_of_stock"]) else 0
            conn.execute(
                """
                UPDATE menu_items
                SET stock_quantity = ?, reserved_quantity = ?, is_available = ?
                WHERE id = ?
                """,
                (new_stock, new_reserved, new_avail, menu_item_id),
            )

    conn.execute("UPDATE orders SET stock_state = 'RELEASED' WHERE id = ?", (order_id,))
    rest_row = conn.execute(
        "SELECT restaurant_id FROM orders WHERE id = ?", (order_id,)
    ).fetchone()
    if rest_row is not None:
        invalidate_restaurant_cache(str(rest_row["restaurant_id"]))


def record_morning_opening_stock(
    conn: Any,
    restaurant_id: str,
    user_id: str,
    business_date: str,
    entries: list[dict[str, Any]],
    open_kitchen: bool,
    can_open_kitchen: bool,
    now_iso: str,
) -> dict[str, Any]:
    """Record opening stock counts for the store's morning session."""
    for entry in entries:
        mid = str(entry["menu_item_id"])
        row = conn.execute(
            "SELECT id FROM menu_items WHERE id = ? AND restaurant_id = ?",
            (mid, restaurant_id),
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Menu item '{mid}' not found for this restaurant.",
            )

    for entry in entries:
        mid = str(entry["menu_item_id"])
        qty = max(0, int(entry["stock_quantity"]))
        manual_oos = 1 if entry.get("manual_out_of_stock", False) else 0
        avail = 1 if compute_effective_availability(qty, manual_oos) else 0
        conn.execute(
            """
            UPDATE menu_items
            SET stock_quantity = ?,
                opening_stock_quantity = ?,
                manual_out_of_stock = ?,
                is_available = ?,
                last_stocked_at = ?
            WHERE id = ? AND restaurant_id = ?
            """,
            (qty, qty, manual_oos, avail, now_iso, mid, restaurant_id),
        )

    ensure_business_day(conn, restaurant_id, business_date)
    conn.execute(
        """
        UPDATE restaurant_business_days
        SET opening_stock_recorded_at = ?, opening_stock_by_user_id = ?
        WHERE restaurant_id = ? AND business_date = ?
        """,
        (now_iso, user_id, restaurant_id, business_date),
    )

    if open_kitchen and can_open_kitchen:
        conn.execute(
            "UPDATE restaurants SET is_open = 1 WHERE id = ?",
            (restaurant_id,),
        )

    rest = conn.execute(
        "SELECT is_open FROM restaurants WHERE id = ?", (restaurant_id,)
    ).fetchone()
    invalidate_restaurant_cache(restaurant_id)
    return {
        "business_date": business_date,
        "is_open": bool(rest["is_open"]) if rest else False,
        "updated_count": len(entries),
        "morning_stock_recorded": True,
        "morning_stock_recorded_at": now_iso,
    }


def adjust_menu_item_stock(
    conn: Any,
    restaurant_id: str,
    menu_item_id: str,
    mode: str,
    quantity: int,
    clear_manual_out_of_stock: bool,
    now_iso: str,
) -> None:
    """Add to or set a dish's stock quantity anytime."""
    row = conn.execute(
        "SELECT stock_quantity, opening_stock_quantity, manual_out_of_stock FROM menu_items WHERE id = ? AND restaurant_id = ?",
        (menu_item_id, restaurant_id),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Menu item not found.",
        )

    if mode == "ADD":
        if int(quantity) < 1:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Quantity to add must be at least 1.",
            )
        new_stock = int(row["stock_quantity"]) + int(quantity)
        new_opening = max(int(row["opening_stock_quantity"]), new_stock)
    else:
        new_stock = max(0, int(quantity))
        new_opening = max(int(row["opening_stock_quantity"]), new_stock)

    new_manual = 0 if clear_manual_out_of_stock else int(row["manual_out_of_stock"])
    new_avail = 1 if compute_effective_availability(new_stock, new_manual) else 0
    conn.execute(
        """
        UPDATE menu_items
        SET stock_quantity = ?,
            opening_stock_quantity = ?,
            manual_out_of_stock = ?,
            is_available = ?,
            last_stocked_at = ?
        WHERE id = ? AND restaurant_id = ?
        """,
        (new_stock, new_opening, new_manual, new_avail, now_iso, menu_item_id, restaurant_id),
    )
    invalidate_restaurant_cache(restaurant_id)


def set_manual_dish_availability(
    conn: Any,
    restaurant_id: str,
    menu_item_id: str,
    is_available: bool,
    restock_quantity: int | None,
    now_iso: str,
) -> None:
    """Toggle manual out-of-stock override without erasing shelf stock."""
    row = conn.execute(
        "SELECT stock_quantity, opening_stock_quantity FROM menu_items WHERE id = ? AND restaurant_id = ?",
        (menu_item_id, restaurant_id),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Menu item not found.",
        )

    cur_stock = int(row["stock_quantity"])
    if not is_available:
        conn.execute(
            """
            UPDATE menu_items
            SET manual_out_of_stock = 1, is_available = 0
            WHERE id = ? AND restaurant_id = ?
            """,
            (menu_item_id, restaurant_id),
        )
        invalidate_restaurant_cache(restaurant_id)
        return

    if restock_quantity is not None and int(restock_quantity) > 0:
        cur_stock += int(restock_quantity)
    if cur_stock <= 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot mark dish In Stock while stock quantity is 0. Add stock quantity first.",
        )
    new_opening = max(int(row["opening_stock_quantity"]), cur_stock)
    conn.execute(
        """
        UPDATE menu_items
        SET stock_quantity = ?,
            opening_stock_quantity = ?,
            manual_out_of_stock = 0,
            is_available = 1,
            last_stocked_at = ?
        WHERE id = ? AND restaurant_id = ?
        """,
        (cur_stock, new_opening, now_iso, menu_item_id, restaurant_id),
    )
    invalidate_restaurant_cache(restaurant_id)
