"""Service layer for personalized recurring meal schedules and safe execution."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException, status

from app.core.permissions import AccountType, Permission, has_permission
from app.database.db import get_connection
from app.modules.carts.router import CartBillResponse, compute_bill
from app.modules.customers.allergens import get_user_allergen_profile, match_dish_allergens, normalize_string_list
from app.modules.orders.router import place_order_from_snapshot
from app.modules.restaurants.inventory_service import compute_effective_availability, compute_sellable_stock
from app.modules.schedules.schemas import (
    ELIGIBLE_UNATTENDED_METHODS,
    INTERACTIVE_PAYMENT_METHODS,
    MealScheduleCreateRequest,
    MealSchedulePreviewRequest,
    MealSchedulePreviewResponse,
    MealScheduleResponse,
    MealScheduleRunResponse,
    MealScheduleUpdateRequest,
    ScheduleChangeItem,
    SchedulePreviewDish,
    ScheduleRunApproveRequest,
    ScheduleRunReviewResponse,
)

_IST = timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata")


def get_tz(tz_name: str | None) -> tzinfo:
    name = (tz_name or "Asia/Kolkata").strip()
    if name in ("IST", "Asia/Kolkata", "Asia/Calcutta"):
        try:
            return ZoneInfo("Asia/Kolkata")
        except ZoneInfoNotFoundError:
            return _IST
    if name.upper() == "UTC":
        return timezone.utc
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return _IST


def _parse_time_of_day(value: str) -> tuple[int, int]:
    m = re.match(r"^(\d{2}):(\d{2})$", (value or "").strip())
    if not m:
        raise HTTPException(status_code=422, detail="time_of_day must be in HH:MM (24-hour) format.")
    hour, minute = int(m.group(1)), int(m.group(2))
    if hour > 23 or minute > 59:
        raise HTTPException(status_code=422, detail="time_of_day hour must be 00-23 and minute 00-59.")
    return hour, minute


def _allowed_weekdays(schedule_kind: str, days_of_week: list[int]) -> set[int]:
    if schedule_kind == "WEEKDAYS":
        return {0, 1, 2, 3, 4}
    if schedule_kind == "WEEKENDS":
        return {5, 6}
    if schedule_kind == "WEEKLY":
        valid = {int(d) for d in days_of_week if 0 <= int(d) <= 6}
        return valid if valid else {0}
    return {0, 1, 2, 3, 4, 5, 6}


def compute_next_occurrence(
    *,
    schedule_kind: str,
    days_of_week: list[int],
    time_of_day: str,
    tz_name: str,
    time_semantics: str,
    estimated_delivery_mins: int = 25,
    after_dt: datetime | None = None,
) -> tuple[datetime, datetime]:
    """Return `(run_at_utc, target_time_utc)` for the next valid occurrence.

    When `time_semantics == 'DELIVERY'`, `run_at` is shifted earlier by
    `estimated_delivery_mins` so the meal targets arrival near `time_of_day`.
    """
    tz = get_tz(tz_name)
    hour, minute = _parse_time_of_day(time_of_day)
    base_utc = (after_dt or datetime.now(timezone.utc)).astimezone(timezone.utc)
    local_now = base_utc.astimezone(tz)
    allowed_days = _allowed_weekdays(schedule_kind, days_of_week)
    lead_mins = max(0, int(estimated_delivery_mins)) if time_semantics == "DELIVERY" else 0

    for offset in range(0, 15):
        candidate_date = local_now.date() + timedelta(days=offset)
        if candidate_date.weekday() not in allowed_days:
            continue
        target_local = datetime(
            candidate_date.year,
            candidate_date.month,
            candidate_date.day,
            hour,
            minute,
            0,
            tzinfo=tz,
        )
        run_local = target_local - timedelta(minutes=lead_mins)
        run_utc = run_local.astimezone(timezone.utc)
        if run_utc > base_utc:
            return run_utc, target_local.astimezone(timezone.utc)

    # Fallback: tomorrow at requested time
    tomorrow = local_now.date() + timedelta(days=1)
    target_local = datetime(tomorrow.year, tomorrow.month, tomorrow.day, hour, minute, 0, tzinfo=tz)
    run_local = target_local - timedelta(minutes=lead_mins)
    return run_local.astimezone(timezone.utc), target_local.astimezone(timezone.utc)


def _format_address_summary(addr_row: Any) -> str:
    return f"{addr_row['label']} · {addr_row['line1']}, {addr_row['area']}, {addr_row['city']} {addr_row['pincode']}"


def _is_ingredient_data_complete(raw_ingredients_json: Any) -> bool:
    try:
        items = json.loads(raw_ingredients_json or "[]")
        return isinstance(items, list) and len(items) > 0
    except (ValueError, TypeError):
        return False


def _payment_requires_interaction(payment_method: str) -> bool:
    pm = (payment_method or "").strip().upper()
    return pm in INTERACTIVE_PAYMENT_METHODS or pm not in ELIGIBLE_UNATTENDED_METHODS


def _evaluate_schedule_cart_and_safety(
    conn: Any,
    *,
    user_id: str,
    restaurant_id: str,
    items_input: list[dict[str, Any]],
    address_id: str,
    dietary_constraints: dict[str, Any],
    permitted_substitutions: list[str],
    spending_limit_rupees: int,
    execution_mode: str,
    payment_method: str,
    expires_at: str | None,
    coupon_code: str | None = None,
    allow_substitution: bool = False,
) -> dict[str, Any]:
    addr = conn.execute(
        "SELECT * FROM customer_addresses WHERE id = ? AND user_id = ?",
        (address_id, user_id),
    ).fetchone()
    if addr is None:
        raise HTTPException(status_code=404, detail="Selected delivery address not found.")

    rest = conn.execute(
        "SELECT * FROM restaurants WHERE id = ?",
        (restaurant_id,),
    ).fetchone()
    if rest is None:
        raise HTTPException(status_code=404, detail="Restaurant not found.")

    user_allergens, user_custom_ingredients = get_user_allergen_profile(conn, user_id)
    extra_excluded = normalize_string_list(dietary_constraints.get("exclude_allergens") or [])
    combined_allergens = normalize_string_list(user_allergens + extra_excluded)
    veg_only = bool(dietary_constraints.get("veg_only"))

    preview_dishes: list[SchedulePreviewDish] = []
    snapshot_items: list[dict[str, Any]] = []
    substitutions_used: list[str] = []
    safety_warnings: list[str] = []
    blocking_issues: list[str] = []
    item_total = 0

    for entry in items_input:
        requested_id = str(entry["menu_item_id"])
        qty = int(entry["quantity"])
        note = str(entry.get("allergen_note") or "").strip()[:300]

        dish = conn.execute(
            "SELECT * FROM menu_items WHERE id = ? AND restaurant_id = ?",
            (requested_id, restaurant_id),
        ).fetchone()
        if dish is None:
            blocking_issues.append(f"Dish '{requested_id}' is no longer on {rest['name']}'s menu.")
            continue

        effective_avail = compute_effective_availability(dish["stock_quantity"], dish["manual_out_of_stock"]) and bool(dish["is_available"])
        sellable = compute_sellable_stock(dish)
        if not effective_avail or sellable < qty:
            substituted = None
            if allow_substitution and permitted_substitutions:
                for sub_id in permitted_substitutions:
                    cand = conn.execute(
                        "SELECT * FROM menu_items WHERE id = ? AND restaurant_id = ?",
                        (str(sub_id), restaurant_id),
                    ).fetchone()
                    if cand is None:
                        continue
                    if not (compute_effective_availability(cand["stock_quantity"], cand["manual_out_of_stock"]) and bool(cand["is_available"])) or compute_sellable_stock(cand) < qty:
                        continue
                    cand_allergens = json.loads(cand["allergens_json"] or "[]")
                    cand_ings = json.loads(cand["ingredients_json"] or "[]")
                    cand_matches = match_dish_allergens(
                        ingredients=cand_ings,
                        dish_allergens=cand_allergens,
                        profile_allergens=combined_allergens,
                        profile_allergen_ingredients=user_custom_ingredients,
                    )
                    if cand_matches:
                        continue
                    if veg_only and not bool(cand["is_veg"]):
                        continue
                    if not _is_ingredient_data_complete(cand["ingredients_json"]):
                        continue
                    substituted = cand
                    break
            if substituted is not None:
                substitutions_used.append(f"{dish['name']} → {substituted['name']}")
                dish = substituted
                effective_avail = True
                sellable = compute_sellable_stock(dish)
            else:
                blocking_issues.append(
                    f"{dish['name']} is unavailable or has insufficient stock ({sellable} left, need {qty})."
                )

        ings_raw = dish["ingredients_json"]
        ing_complete = _is_ingredient_data_complete(ings_raw)
        dish_ings = json.loads(ings_raw or "[]") if ing_complete else []
        dish_allergens = json.loads(dish["allergens_json"] or "[]")
        matched = match_dish_allergens(
            ingredients=dish_ings,
            dish_allergens=dish_allergens,
            profile_allergens=combined_allergens,
            profile_allergen_ingredients=user_custom_ingredients,
        )
        dish_warnings: list[str] = []
        if not ing_complete:
            msg = f"{dish['name']}: ingredient data is incomplete — cannot be guaranteed allergy-safe."
            dish_warnings.append(msg)
            safety_warnings.append(msg)
            if execution_mode == "UNATTENDED_AUTO" and (combined_allergens or user_custom_ingredients):
                blocking_issues.append(
                    f"{dish['name']} has missing ingredient data and cannot run unattended for a customer with allergen restrictions."
                )
        if matched:
            msg = f"{dish['name']}: conflicts with allergen profile ({', '.join(matched)})."
            dish_warnings.append(msg)
            safety_warnings.append(msg)
            blocking_issues.append(msg)
        if veg_only and not bool(dish["is_veg"]):
            blocking_issues.append(f"{dish['name']} is non-vegetarian and conflicts with your veg-only constraint.")

        price = int(dish["price"])
        line_total = price * qty
        item_total += line_total
        preview_dishes.append(
            SchedulePreviewDish(
                menu_item_id=str(dish["id"]),
                name=str(dish["name"]),
                quantity=qty,
                unit_price=price,
                line_total=line_total,
                is_veg=bool(dish["is_veg"]),
                protein_g=int(dish["protein_g"] or 0),
                calories=int(dish["calories"] or 0),
                is_available=effective_avail and sellable >= qty,
                ingredient_data_complete=ing_complete,
                matched_allergens=matched,
                safety_warnings=dish_warnings,
            )
        )
        snapshot_items.append(
            {
                "menu_item_id": str(dish["id"]),
                "name": str(dish["name"]),
                "category": str(dish["category"] or "Mains"),
                "price": price,
                "unit_price": price,
                "quantity": qty,
                "line_total": line_total,
                "is_veg": bool(dish["is_veg"]),
                "calories": int(dish["calories"] or 0),
                "protein_g": int(dish["protein_g"] or 0),
                "image_url": str(dish["image_url"] or ""),
                "dish_allergens": dish_allergens,
                "matched_allergens": matched,
                "has_allergen_warning": bool(matched),
                "allergen_note": note,
                "available_stock": sellable,
                "is_available": effective_avail,
            }
        )

    bill, _eff_coupon, _coupon_err = compute_bill(item_total, coupon_code, 0)
    if not bool(rest["is_open"]):
        blocking_issues.append(f"{rest['name']} is currently closed.")
    if bill.grand_total > int(spending_limit_rupees):
        blocking_issues.append(
            f"Current total ₹{bill.grand_total} exceeds your spending limit of ₹{spending_limit_rupees}."
        )

    requires_interaction = _payment_requires_interaction(payment_method)
    if execution_mode == "UNATTENDED_AUTO":
        if not expires_at:
            blocking_issues.append("Unattended auto-ordering requires an explicit expiry date (expires_at).")
        if requires_interaction:
            blocking_issues.append(
                f"Payment method '{payment_method}' requires interactive checkout and cannot run unattended. Use UPI_AUTOPAY_SIMULATED, SIMULATED_AUTOPAY, COD, or CART_APPROVAL."
            )

    if expires_at:
        try:
            exp_dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if exp_dt <= datetime.now(timezone.utc):
                blocking_issues.append("Schedule expiry timestamp must be in the future.")
        except ValueError:
            blocking_issues.append("Invalid expires_at timestamp format (use ISO-8601).")

    return {
        "restaurant_name": str(rest["name"]),
        "restaurant_is_open": bool(rest["is_open"]),
        "estimated_delivery_mins": int(rest["delivery_time_mins"] or 25),
        "address_summary": _format_address_summary(addr),
        "preview_dishes": preview_dishes,
        "snapshot_items": snapshot_items,
        "substitutions_used": substitutions_used,
        "bill": bill,
        "safety_warnings": safety_warnings,
        "blocking_issues": blocking_issues,
        "payment_requires_interaction": requires_interaction,
    }


def preview_meal_schedule(user_id: str, payload: MealSchedulePreviewRequest) -> MealSchedulePreviewResponse:
    with get_connection() as conn:
        eval_res = _evaluate_schedule_cart_and_safety(
            conn,
            user_id=user_id,
            restaurant_id=payload.restaurant_id,
            items_input=[i.model_dump() for i in payload.items],
            address_id=payload.address_id,
            dietary_constraints=payload.dietary_constraints.model_dump(),
            permitted_substitutions=payload.permitted_substitutions,
            spending_limit_rupees=payload.spending_limit_rupees,
            execution_mode=payload.execution_mode,
            payment_method=payload.payment_method,
            expires_at=payload.expires_at,
            coupon_code=payload.coupon_code,
            allow_substitution=False,
        )
    run_utc, target_utc = compute_next_occurrence(
        schedule_kind=payload.schedule_kind,
        days_of_week=payload.days_of_week,
        time_of_day=payload.time_of_day,
        tz_name=payload.timezone,
        time_semantics=payload.time_semantics,
        estimated_delivery_mins=eval_res["estimated_delivery_mins"],
    )
    pm = payload.payment_method.strip().upper()
    return MealSchedulePreviewResponse(
        title=payload.title.strip(),
        restaurant_id=payload.restaurant_id,
        restaurant_name=eval_res["restaurant_name"],
        restaurant_is_open=eval_res["restaurant_is_open"],
        items=eval_res["preview_dishes"],
        substitutions=list(payload.permitted_substitutions),
        address_id=payload.address_id,
        address_summary=eval_res["address_summary"],
        schedule_kind=payload.schedule_kind,
        days_of_week=list(payload.days_of_week),
        time_of_day=payload.time_of_day,
        time_semantics=payload.time_semantics,
        timezone=payload.timezone,
        estimated_delivery_mins=eval_res["estimated_delivery_mins"],
        next_run_at=run_utc.isoformat(),
        next_target_time=target_utc.isoformat(),
        execution_mode=payload.execution_mode,
        spending_limit_rupees=payload.spending_limit_rupees,
        expires_at=payload.expires_at,
        payment_method=pm,
        payment_requires_interaction=eval_res["payment_requires_interaction"],
        is_simulated_payment=(pm != "RAZORPAY_TEST"),
        bill=eval_res["bill"].model_dump(),
        safety_warnings=eval_res["safety_warnings"],
        blocking_issues=eval_res["blocking_issues"],
        can_activate=len(eval_res["blocking_issues"]) == 0,
        requires_explicit_confirmation=True,
    )


def _row_to_schedule_response(conn: Any, row: Any) -> MealScheduleResponse:
    last_run_row = conn.execute(
        """
        SELECT * FROM meal_schedule_runs
        WHERE schedule_id = ?
        ORDER BY created_at DESC, id DESC
        LIMIT 1
        """,
        (str(row["id"]),),
    ).fetchone()
    last_run = (
        _row_to_run_response(last_run_row, tz_name=str(row["timezone"])).model_dump()
        if last_run_row
        else None
    )
    rest_row = conn.execute("SELECT name FROM restaurants WHERE id = ?", (str(row["restaurant_id"]),)).fetchone()
    addr_row = conn.execute("SELECT * FROM customer_addresses WHERE id = ?", (str(row["address_id"]),)).fetchone()
    return MealScheduleResponse(
        id=str(row["id"]),
        user_id=str(row["user_id"]),
        title=str(row["title"]),
        status=str(row["status"]),  # type: ignore[arg-type]
        restaurant_id=str(row["restaurant_id"]),
        restaurant_name=str(rest_row["name"]) if rest_row else "",
        items=json.loads(row["items_json"] or "[]"),
        address_id=str(row["address_id"]),
        address_summary=_format_address_summary(addr_row) if addr_row else "",
        schedule_kind=str(row["schedule_kind"]),  # type: ignore[arg-type]
        days_of_week=json.loads(row["days_of_week_json"] or "[]"),
        time_of_day=str(row["time_of_day"]),
        time_semantics=str(row["time_semantics"]),  # type: ignore[arg-type]
        timezone=str(row["timezone"]),
        next_run_at=str(row["next_run_at"]) if row["next_run_at"] else None,
        skip_next_occurrence=bool(row["skip_next_occurrence"]),
        execution_mode=str(row["execution_mode"]),  # type: ignore[arg-type]
        spending_limit_rupees=int(row["spending_limit_rupees"]),
        permitted_substitutions=json.loads(row["permitted_substitutions_json"] or "[]"),
        expires_at=str(row["expires_at"]) if row["expires_at"] else None,
        payment_method=str(row["payment_method"]),
        dietary_constraints=json.loads(row["dietary_constraints_json"] or "{}"),
        confirmed_at=str(row["confirmed_at"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        last_run=last_run,
    )


def _row_to_run_response(row: Any, tz_name: str = "Asia/Kolkata") -> MealScheduleRunResponse:
    return MealScheduleRunResponse(
        id=str(row["id"]),
        schedule_id=str(row["schedule_id"]),
        occurrence_key=str(row["occurrence_key"]),
        scheduled_for=str(row["scheduled_for"]),
        timezone=tz_name or "Asia/Kolkata",
        status=str(row["status"]),  # type: ignore[arg-type]
        attempt_count=int(row["attempt_count"] or 0),
        max_attempts=int(row["max_attempts"] or 3),
        next_retry_at=str(row["next_retry_at"]) if row["next_retry_at"] else None,
        order_id=str(row["order_id"]) if row["order_id"] else None,
        pending_action_id=str(row["pending_action_id"]) if row["pending_action_id"] else None,
        reason=str(row["reason"] or ""),
        snapshot=json.loads(row["snapshot_json"] or "{}"),
        started_at=str(row["started_at"]),
        completed_at=str(row["completed_at"]) if row["completed_at"] else None,
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _get_owned_schedule_row(conn: Any, user_id: str, schedule_id: str) -> Any:
    row = conn.execute("SELECT * FROM meal_schedules WHERE id = ?", (schedule_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Meal schedule not found.")
    if str(row["user_id"]) != user_id:
        raise HTTPException(status_code=403, detail="You do not have permission to access this schedule.")
    return row


def create_meal_schedule(user_id: str, payload: MealScheduleCreateRequest) -> MealScheduleResponse:
    if not payload.confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (confirmed=true) is required to activate a meal schedule.",
        )
    preview = preview_meal_schedule(user_id, payload)
    if not preview.can_activate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="; ".join(preview.blocking_issues),
        )
    now = datetime.now(timezone.utc).isoformat()
    sid = f"SCH-{uuid4().hex[:8].upper()}"
    pm = payload.payment_method.strip().upper()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO meal_schedules (
                id, user_id, title, status, restaurant_id, items_json, address_id,
                schedule_kind, days_of_week_json, time_of_day, time_semantics, timezone,
                next_run_at, skip_next_occurrence, execution_mode, spending_limit_rupees,
                permitted_substitutions_json, expires_at, payment_method,
                dietary_constraints_json, confirmed_at, created_at, updated_at
            ) VALUES (?, ?, ?, 'ACTIVE', ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sid,
                user_id,
                payload.title.strip(),
                payload.restaurant_id,
                json.dumps([i.model_dump() for i in payload.items]),
                payload.address_id,
                payload.schedule_kind,
                json.dumps(list(payload.days_of_week)),
                payload.time_of_day,
                payload.time_semantics,
                payload.timezone,
                preview.next_run_at,
                payload.execution_mode,
                int(payload.spending_limit_rupees),
                json.dumps(list(payload.permitted_substitutions)),
                payload.expires_at,
                pm,
                json.dumps(payload.dietary_constraints.model_dump()),
                now,
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM meal_schedules WHERE id = ?", (sid,)).fetchone()
        return _row_to_schedule_response(conn, row)


def list_meal_schedules(user_id: str) -> list[MealScheduleResponse]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM meal_schedules WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
        return [_row_to_schedule_response(conn, r) for r in rows]


def get_meal_schedule(user_id: str, schedule_id: str) -> MealScheduleResponse:
    with get_connection() as conn:
        row = _get_owned_schedule_row(conn, user_id, schedule_id)
        return _row_to_schedule_response(conn, row)


def update_meal_schedule(user_id: str, schedule_id: str, payload: MealScheduleUpdateRequest) -> MealScheduleResponse:
    with get_connection() as conn:
        row = _get_owned_schedule_row(conn, user_id, schedule_id)
        if str(row["status"]) == "CANCELLED":
            raise HTTPException(status_code=409, detail="Cancelled schedules cannot be edited.")

        title = (payload.title or str(row["title"])).strip()
        items = (
            [i.model_dump() for i in payload.items]
            if payload.items is not None
            else json.loads(row["items_json"] or "[]")
        )
        address_id = payload.address_id or str(row["address_id"])
        schedule_kind = payload.schedule_kind or str(row["schedule_kind"])
        days_of_week = (
            list(payload.days_of_week)
            if payload.days_of_week is not None
            else json.loads(row["days_of_week_json"] or "[]")
        )
        time_of_day = payload.time_of_day or str(row["time_of_day"])
        time_semantics = payload.time_semantics or str(row["time_semantics"])
        tz_name = payload.timezone or str(row["timezone"])
        execution_mode = payload.execution_mode or str(row["execution_mode"])
        spending_limit = (
            int(payload.spending_limit_rupees)
            if payload.spending_limit_rupees is not None
            else int(row["spending_limit_rupees"])
        )
        substitutions = (
            list(payload.permitted_substitutions)
            if payload.permitted_substitutions is not None
            else json.loads(row["permitted_substitutions_json"] or "[]")
        )
        expires_at = payload.expires_at if payload.expires_at is not None else row["expires_at"]
        payment_method = (payload.payment_method or str(row["payment_method"])).strip().upper()
        dietary = (
            payload.dietary_constraints.model_dump()
            if payload.dietary_constraints is not None
            else json.loads(row["dietary_constraints_json"] or "{}")
        )

        # Validate updated schedule against live rules
        eval_res = _evaluate_schedule_cart_and_safety(
            conn,
            user_id=user_id,
            restaurant_id=str(row["restaurant_id"]),
            items_input=items,
            address_id=address_id,
            dietary_constraints=dietary,
            permitted_substitutions=substitutions,
            spending_limit_rupees=spending_limit,
            execution_mode=execution_mode,
            payment_method=payment_method,
            expires_at=str(expires_at) if expires_at else None,
        )
        if eval_res["blocking_issues"]:
            raise HTTPException(status_code=409, detail="; ".join(eval_res["blocking_issues"]))

        run_utc, _ = compute_next_occurrence(
            schedule_kind=schedule_kind,
            days_of_week=days_of_week,
            time_of_day=time_of_day,
            tz_name=tz_name,
            time_semantics=time_semantics,
            estimated_delivery_mins=eval_res["estimated_delivery_mins"],
        )
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE meal_schedules
            SET title = ?, items_json = ?, address_id = ?, schedule_kind = ?,
                days_of_week_json = ?, time_of_day = ?, time_semantics = ?, timezone = ?,
                next_run_at = ?, execution_mode = ?, spending_limit_rupees = ?,
                permitted_substitutions_json = ?, expires_at = ?, payment_method = ?,
                dietary_constraints_json = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                title,
                json.dumps(items),
                address_id,
                schedule_kind,
                json.dumps(days_of_week),
                time_of_day,
                time_semantics,
                tz_name,
                run_utc.isoformat(),
                execution_mode,
                spending_limit,
                json.dumps(substitutions),
                expires_at,
                payment_method,
                json.dumps(dietary),
                now,
                schedule_id,
                user_id,
            ),
        )
        updated = conn.execute("SELECT * FROM meal_schedules WHERE id = ?", (schedule_id,)).fetchone()
        return _row_to_schedule_response(conn, updated)


def set_schedule_status(user_id: str, schedule_id: str, next_status: str) -> MealScheduleResponse:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        row = _get_owned_schedule_row(conn, user_id, schedule_id)
        cur_status = str(row["status"])
        if cur_status == "CANCELLED" and next_status != "CANCELLED":
            raise HTTPException(status_code=409, detail="Cancelled schedules cannot be resumed.")
        next_run_at = row["next_run_at"]
        if next_status == "ACTIVE":
            rest = conn.execute("SELECT delivery_time_mins FROM restaurants WHERE id = ?", (str(row["restaurant_id"]),)).fetchone()
            est = int(rest["delivery_time_mins"]) if rest else 25
            run_utc, _ = compute_next_occurrence(
                schedule_kind=str(row["schedule_kind"]),
                days_of_week=json.loads(row["days_of_week_json"] or "[]"),
                time_of_day=str(row["time_of_day"]),
                tz_name=str(row["timezone"]),
                time_semantics=str(row["time_semantics"]),
                estimated_delivery_mins=est,
            )
            next_run_at = run_utc.isoformat()
        conn.execute(
            "UPDATE meal_schedules SET status = ?, next_run_at = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (next_status, next_run_at, now, schedule_id, user_id),
        )
        updated = conn.execute("SELECT * FROM meal_schedules WHERE id = ?", (schedule_id,)).fetchone()
        return _row_to_schedule_response(conn, updated)


def skip_next_schedule_occurrence(user_id: str, schedule_id: str) -> MealScheduleResponse:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        row = _get_owned_schedule_row(conn, user_id, schedule_id)
        if str(row["status"]) != "ACTIVE":
            raise HTTPException(status_code=409, detail="Only ACTIVE schedules can skip an occurrence.")
        conn.execute(
            "UPDATE meal_schedules SET skip_next_occurrence = 1, updated_at = ? WHERE id = ? AND user_id = ?",
            (now, schedule_id, user_id),
        )
        updated = conn.execute("SELECT * FROM meal_schedules WHERE id = ?", (schedule_id,)).fetchone()
        return _row_to_schedule_response(conn, updated)


def list_schedule_runs(user_id: str, schedule_id: str) -> list[MealScheduleRunResponse]:
    with get_connection() as conn:
        sched = _get_owned_schedule_row(conn, user_id, schedule_id)
        tz_name = str(sched["timezone"] or "Asia/Kolkata")
        rows = conn.execute(
            "SELECT * FROM meal_schedule_runs WHERE schedule_id = ? ORDER BY created_at DESC, id DESC LIMIT 50",
            (schedule_id,),
        ).fetchall()
        return [_row_to_run_response(r, tz_name=tz_name) for r in rows]


def _build_revision_token(
    *,
    schedule_id: str,
    run_id: str,
    run_status: str,
    restaurant_is_open: bool,
    revised_dishes: list[SchedulePreviewDish],
    grand_total: int,
    spending_limit_rupees: int,
    combined_allergens: list[str],
    blocking_issues: list[str],
) -> str:
    canonical = {
        "schedule_id": schedule_id,
        "run_id": run_id,
        "run_status": run_status,
        "restaurant_is_open": restaurant_is_open,
        "items": [
            {
                "menu_item_id": d.menu_item_id,
                "quantity": d.quantity,
                "unit_price": d.unit_price,
                "is_available": d.is_available,
                "matched_allergens": sorted(d.matched_allergens),
            }
            for d in revised_dishes
        ],
        "grand_total": grand_total,
        "spending_limit_rupees": spending_limit_rupees,
        "combined_allergens": sorted(combined_allergens),
        "blocking_issues": list(blocking_issues),
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _compute_schedule_changes(
    *,
    original_items: list[dict[str, Any]],
    eval_res: dict[str, Any],
    spending_limit_rupees: int,
    prev_snapshot: dict[str, Any],
) -> list[ScheduleChangeItem]:
    changes: list[ScheduleChangeItem] = []
    if not eval_res["restaurant_is_open"]:
        changes.append(
            ScheduleChangeItem(
                code="RESTAURANT_CLOSED",
                severity="BLOCKING",
                message=f"{eval_res['restaurant_name']} is currently closed.",
            )
        )
    for sub_note in eval_res["substitutions_used"]:
        changes.append(
            ScheduleChangeItem(
                code="SUBSTITUTION",
                severity="INFO",
                message=f"Proposed permitted substitution: {sub_note}",
            )
        )
    prev_items_by_id = {
        str(i.get("menu_item_id")): i for i in (prev_snapshot.get("items") or []) if isinstance(i, dict)
    }
    for dish in eval_res["preview_dishes"]:
        prev = prev_items_by_id.get(dish.menu_item_id)
        if prev and int(prev.get("unit_price", prev.get("price", dish.unit_price))) != dish.unit_price:
            old_p = int(prev.get("unit_price", prev.get("price", dish.unit_price)))
            changes.append(
                ScheduleChangeItem(
                    code="PRICE_CHANGED",
                    severity="WARNING",
                    message=f"{dish.name} price changed from ₹{old_p} to ₹{dish.unit_price}.",
                )
            )
        if not dish.is_available:
            changes.append(
                ScheduleChangeItem(
                    code="OUT_OF_STOCK",
                    severity="BLOCKING",
                    message=f"{dish.name} is unavailable or out of stock for quantity {dish.quantity}.",
                )
            )
        if dish.matched_allergens:
            changes.append(
                ScheduleChangeItem(
                    code="ALLERGEN_CONFLICT",
                    severity="BLOCKING",
                    message=f"{dish.name} conflicts with your allergens: {', '.join(dish.matched_allergens)}.",
                )
            )
        if not dish.ingredient_data_complete:
            changes.append(
                ScheduleChangeItem(
                    code="INCOMPLETE_INGREDIENTS",
                    severity="WARNING",
                    message=f"{dish.name} has incomplete ingredient data and cannot be guaranteed allergy-safe.",
                )
            )
    if eval_res["bill"].grand_total > int(spending_limit_rupees):
        changes.append(
            ScheduleChangeItem(
                code="SPENDING_LIMIT_EXCEEDED",
                severity="BLOCKING",
                message=(
                    f"Revised total ₹{eval_res['bill'].grand_total} exceeds your "
                    f"authorized spending limit of ₹{spending_limit_rupees}."
                ),
            )
        )
    existing_msgs = {c.message for c in changes}
    for issue in eval_res["blocking_issues"]:
        if issue not in existing_msgs:
            changes.append(ScheduleChangeItem(code="BLOCKING_ISSUE", severity="BLOCKING", message=issue))
    return changes


def review_schedule_run(
    user_id: str,
    schedule_id: str,
    run_id: str,
    *,
    override_items: list[dict[str, Any]] | None = None,
) -> ScheduleRunReviewResponse:
    """Re-evaluate a scheduled run against live menu prices, stock, allergens & limit."""
    with get_connection() as conn:
        sched = _get_owned_schedule_row(conn, user_id, schedule_id)
        run = conn.execute(
            "SELECT * FROM meal_schedule_runs WHERE id = ? AND schedule_id = ?",
            (run_id, schedule_id),
        ).fetchone()
        if run is None:
            raise HTTPException(status_code=404, detail="Schedule run not found.")

        orig_items = json.loads(sched["items_json"] or "[]")
        eval_items = override_items if override_items is not None else orig_items
        dietary = json.loads(sched["dietary_constraints_json"] or "{}")
        subs = json.loads(sched["permitted_substitutions_json"] or "[]")
        spending_limit = int(sched["spending_limit_rupees"])
        user_allergens, user_custom_ings = get_user_allergen_profile(conn, user_id)
        combined_allergens = normalize_string_list(
            user_allergens + normalize_string_list(dietary.get("exclude_allergens") or [])
        )
        prev_snapshot = json.loads(run["snapshot_json"] or "{}")
        eval_res = _evaluate_schedule_cart_and_safety(
            conn,
            user_id=user_id,
            restaurant_id=str(sched["restaurant_id"]),
            items_input=eval_items,
            address_id=str(sched["address_id"]),
            dietary_constraints=dietary,
            permitted_substitutions=subs,
            spending_limit_rupees=spending_limit,
            execution_mode=str(sched["execution_mode"]),
            payment_method=str(sched["payment_method"]),
            expires_at=str(sched["expires_at"]) if sched["expires_at"] else None,
            allow_substitution=(override_items is None),
        )
        # Re-check incomplete ingredients if customer has allergens (even in CART_APPROVAL)
        safety_warnings = list(eval_res["safety_warnings"])
        blocking = list(eval_res["blocking_issues"])
        if (combined_allergens or user_custom_ings) and any(
            not d.ingredient_data_complete for d in eval_res["preview_dishes"]
        ):
            safety_warnings.append(
                "One or more items have incomplete ingredient records; verify before approving."
            )

        changes = _compute_schedule_changes(
            original_items=orig_items,
            eval_res=eval_res,
            spending_limit_rupees=spending_limit,
            prev_snapshot=prev_snapshot,
        )
        exceeds_limit = eval_res["bill"].grand_total > spending_limit
        run_status = str(run["status"])
        actionable_status = run_status in ("AWAITING_APPROVAL", "PAUSED_CONDITION", "CHECKOUT_REQUIRED")
        can_approve = actionable_status and len(blocking) == 0 and not exceeds_limit and not run["order_id"]

        rev_token = _build_revision_token(
            schedule_id=schedule_id,
            run_id=run_id,
            run_status=run_status,
            restaurant_is_open=eval_res["restaurant_is_open"],
            revised_dishes=eval_res["preview_dishes"],
            grand_total=eval_res["bill"].grand_total,
            spending_limit_rupees=spending_limit,
            combined_allergens=combined_allergens,
            blocking_issues=blocking,
        )
        return ScheduleRunReviewResponse(
            run_id=run_id,
            schedule_id=schedule_id,
            occurrence_key=str(run["occurrence_key"]),
            scheduled_for=str(run["scheduled_for"]),
            timezone=str(sched["timezone"] or "Asia/Kolkata"),
            status=run_status,  # type: ignore[arg-type]
            reason=str(run["reason"] or ""),
            restaurant_id=str(sched["restaurant_id"]),
            restaurant_name=eval_res["restaurant_name"],
            restaurant_is_open=eval_res["restaurant_is_open"],
            changes=changes,
            original_items=orig_items,
            revised_items=eval_res["preview_dishes"],
            bill=eval_res["bill"].model_dump(),
            spending_limit_rupees=spending_limit,
            exceeds_spending_limit=exceeds_limit,
            can_approve_one_time=can_approve,
            blocking_issues=blocking,
            safety_warnings=safety_warnings,
            revision_token=rev_token,
        )


def approve_schedule_run_revision(
    user_id: str,
    schedule_id: str,
    run_id: str,
    payload: ScheduleRunApproveRequest,
) -> dict[str, Any]:
    """Approve an eligible one-time revision without altering future schedule settings.

    Revalidates ownership, live permissions, allergen/dietary safety, spending limit,
    and revision freshness token. Uses atomic conditional UPDATE so concurrent retries
    and repeated approvals produce at most one order per occurrence.
    """
    override_items = [i.model_dump() for i in payload.items] if payload.items is not None else None
    now_iso = datetime.now(timezone.utc).isoformat()

    with get_connection() as conn:
        user_row = conn.execute(
            "SELECT id, account_type, is_active FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if user_row is None or not bool(user_row["is_active"]):
            raise HTTPException(status_code=403, detail="Account is inactive.")
        try:
            if not has_permission(AccountType(str(user_row["account_type"])), Permission.CUSTOMER_PLACE_ORDER):
                raise HTTPException(status_code=403, detail="Not authorized to place orders.")
        except ValueError:
            raise HTTPException(status_code=403, detail="Invalid account role.")

        sched = _get_owned_schedule_row(conn, user_id, schedule_id)
        tz_name = str(sched["timezone"] or "Asia/Kolkata")
        run = conn.execute(
            "SELECT * FROM meal_schedule_runs WHERE id = ? AND schedule_id = ?",
            (run_id, schedule_id),
        ).fetchone()
        if run is None:
            raise HTTPException(status_code=404, detail="Schedule run not found.")

        # Idempotent replay if order already created for this occurrence
        if run["order_id"]:
            return {
                "run": _row_to_run_response(run, tz_name=tz_name).model_dump(),
                "duplicate_prevented": True,
                "order_id": str(run["order_id"]),
            }

        prev_status = str(run["status"])
        if prev_status == "SKIPPED":
            raise HTTPException(status_code=409, detail="This occurrence was already skipped.")
        if prev_status == "ORDERED":
            return {
                "run": _row_to_run_response(run, tz_name=tz_name).model_dump(),
                "duplicate_prevented": True,
                "order_id": str(run["order_id"] or ""),
            }
        if prev_status not in ("AWAITING_APPROVAL", "PAUSED_CONDITION", "CHECKOUT_REQUIRED"):
            raise HTTPException(
                status_code=409,
                detail=f"This occurrence is currently {prev_status} and cannot be approved right now.",
            )

        # Re-evaluate live menu, allergens, dietary constraints, and spending limit
        orig_items = json.loads(sched["items_json"] or "[]")
        eval_items = override_items if override_items is not None else orig_items
        dietary = json.loads(sched["dietary_constraints_json"] or "{}")
        subs = json.loads(sched["permitted_substitutions_json"] or "[]")
        spending_limit = int(sched["spending_limit_rupees"])
        user_allergens, _ = get_user_allergen_profile(conn, user_id)
        combined_allergens = normalize_string_list(
            user_allergens + normalize_string_list(dietary.get("exclude_allergens") or [])
        )
        eval_res = _evaluate_schedule_cart_and_safety(
            conn,
            user_id=user_id,
            restaurant_id=str(sched["restaurant_id"]),
            items_input=eval_items,
            address_id=str(sched["address_id"]),
            dietary_constraints=dietary,
            permitted_substitutions=subs,
            spending_limit_rupees=spending_limit,
            execution_mode=str(sched["execution_mode"]),
            payment_method=str(sched["payment_method"]),
            expires_at=str(sched["expires_at"]) if sched["expires_at"] else None,
            allow_substitution=(override_items is None),
        )
        blocking = list(eval_res["blocking_issues"])
        live_token = _build_revision_token(
            schedule_id=schedule_id,
            run_id=run_id,
            run_status=prev_status,
            restaurant_is_open=eval_res["restaurant_is_open"],
            revised_dishes=eval_res["preview_dishes"],
            grand_total=eval_res["bill"].grand_total,
            spending_limit_rupees=spending_limit,
            combined_allergens=combined_allergens,
            blocking_issues=blocking,
        )
        if payload.revision_token != live_token:
            raise HTTPException(
                status_code=409,
                detail="Menu prices, stock, or safety conditions changed since you opened review. Please review the latest changes.",
            )
        if blocking:
            raise HTTPException(status_code=409, detail="; ".join(blocking))
        if eval_res["bill"].grand_total > spending_limit:
            raise HTTPException(
                status_code=409,
                detail=f"Revised total ₹{eval_res['bill'].grand_total} exceeds your spending limit of ₹{spending_limit}.",
            )

        # Atomic claim so concurrent approvals produce at most one order
        cur = conn.execute(
            """
            UPDATE meal_schedule_runs
            SET status = 'RUNNING', attempt_count = attempt_count + 1, updated_at = ?
            WHERE id = ? AND schedule_id = ?
              AND status IN ('AWAITING_APPROVAL', 'PAUSED_CONDITION', 'CHECKOUT_REQUIRED')
              AND order_id IS NULL
            """,
            (now_iso, run_id, schedule_id),
        )
        if cur.rowcount == 0:
            latest = conn.execute(
                "SELECT * FROM meal_schedule_runs WHERE id = ? AND schedule_id = ?",
                (run_id, schedule_id),
            ).fetchone()
            if latest and latest["order_id"]:
                return {
                    "run": _row_to_run_response(latest, tz_name=tz_name).model_dump(),
                    "duplicate_prevented": True,
                    "order_id": str(latest["order_id"]),
                }
            raise HTTPException(status_code=409, detail="This occurrence is already being processed or resolved.")

        restaurant_id = str(sched["restaurant_id"])
        address_id = str(sched["address_id"])
        payment_method = str(sched["payment_method"]).strip().upper()
        pending_action_id = str(run["pending_action_id"] or "")
        snap_items = eval_res["snapshot_items"]
        bill = eval_res["bill"]
        snapshot = {
            "restaurant_id": restaurant_id,
            "restaurant_name": eval_res["restaurant_name"],
            "original_items": orig_items,
            "items": snap_items,
            "substitutions_used": eval_res["substitutions_used"],
            "bill": bill.model_dump(),
            "safety_warnings": eval_res["safety_warnings"],
            "approved_one_time": True,
        }

    try:
        order = place_order_from_snapshot(
            user_id=user_id,
            restaurant_id=restaurant_id,
            address_id=address_id,
            items_snapshot=snap_items,
            bill=bill,
            payment_method=payment_method,
            scheduled_run_id=run_id,
            is_simulated_payment=True,
            clear_cart_mode="NONE",
        )
    except Exception as exc:
        err_msg = getattr(exc, "detail", str(exc))
        with get_connection() as conn:
            # Recover cleanly if another concurrent worker somehow inserted an order
            existing_order = conn.execute(
                "SELECT id FROM orders WHERE scheduled_run_id = ?", (run_id,)
            ).fetchone()
            if existing_order is not None:
                conn.execute(
                    "UPDATE meal_schedule_runs SET status = 'ORDERED', order_id = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                    (str(existing_order["id"]), now_iso, now_iso, run_id),
                )
                latest = conn.execute("SELECT * FROM meal_schedule_runs WHERE id = ?", (run_id,)).fetchone()
                return {
                    "run": _row_to_run_response(latest, tz_name=tz_name).model_dump(),
                    "duplicate_prevented": True,
                    "order_id": str(existing_order["id"]),
                }
            conn.execute(
                "UPDATE meal_schedule_runs SET status = ?, reason = ?, updated_at = ? WHERE id = ?",
                (prev_status, f"Approval failed: {err_msg}"[:300], now_iso, run_id),
            )
        raise

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE meal_schedule_runs
            SET status = 'ORDERED', order_id = ?,
                reason = ?, snapshot_json = ?, completed_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                order.id,
                f"One-time approved order {order.id} placed ({payment_method}, simulated). Future schedule unchanged.",
                json.dumps(snapshot),
                now_iso,
                now_iso,
                run_id,
            ),
        )
        if pending_action_id:
            conn.execute(
                """
                UPDATE genie_pending_actions
                SET status = 'APPROVED', resolved_at = ?
                WHERE id = ? AND status = 'PENDING'
                """,
                (now_iso, pending_action_id),
            )
        updated = conn.execute("SELECT * FROM meal_schedule_runs WHERE id = ?", (run_id,)).fetchone()
        return {
            "run": _row_to_run_response(updated, tz_name=tz_name).model_dump(),
            "order": order.model_dump(),
            "order_id": order.id,
            "duplicate_prevented": False,
        }


def skip_schedule_run(user_id: str, schedule_id: str, run_id: str) -> MealScheduleRunResponse:
    """Explicitly skip a single scheduled occurrence without modifying future schedule rules."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        sched = _get_owned_schedule_row(conn, user_id, schedule_id)
        tz_name = str(sched["timezone"] or "Asia/Kolkata")
        run = conn.execute(
            "SELECT * FROM meal_schedule_runs WHERE id = ? AND schedule_id = ?",
            (run_id, schedule_id),
        ).fetchone()
        if run is None:
            raise HTTPException(status_code=404, detail="Schedule run not found.")
        if run["order_id"] or str(run["status"]) == "ORDERED":
            raise HTTPException(status_code=409, detail="Cannot skip an occurrence that already placed an order.")
        if str(run["status"]) == "SKIPPED":
            return _row_to_run_response(run, tz_name=tz_name)
        conn.execute(
            """
            UPDATE meal_schedule_runs
            SET status = 'SKIPPED', reason = 'Skipped by customer after review.',
                completed_at = ?, updated_at = ?
            WHERE id = ? AND schedule_id = ? AND order_id IS NULL
            """,
            (now_iso, now_iso, run_id, schedule_id),
        )
        pending_action_id = str(run["pending_action_id"] or "")
        if pending_action_id:
            conn.execute(
                """
                UPDATE genie_pending_actions
                SET status = 'REJECTED', resolved_at = ?
                WHERE id = ? AND status = 'PENDING'
                """,
                (now_iso, pending_action_id),
            )
        updated = conn.execute("SELECT * FROM meal_schedule_runs WHERE id = ?", (run_id,)).fetchone()
        return _row_to_run_response(updated, tz_name=tz_name)


def _advance_schedule_after_run(conn: Any, row: Any, ref_dt: datetime) -> None:
    if str(row["schedule_kind"]) == "ONE_TIME":
        conn.execute(
            "UPDATE meal_schedules SET status = 'EXPIRED', next_run_at = NULL, updated_at = ? WHERE id = ?",
            (ref_dt.isoformat(), str(row["id"])),
        )
        return
    rest = conn.execute("SELECT delivery_time_mins FROM restaurants WHERE id = ?", (str(row["restaurant_id"]),)).fetchone()
    est = int(rest["delivery_time_mins"]) if rest else 25
    next_utc, _ = compute_next_occurrence(
        schedule_kind=str(row["schedule_kind"]),
        days_of_week=json.loads(row["days_of_week_json"] or "[]"),
        time_of_day=str(row["time_of_day"]),
        tz_name=str(row["timezone"]),
        time_semantics=str(row["time_semantics"]),
        estimated_delivery_mins=est,
        after_dt=ref_dt,
    )
    conn.execute(
        "UPDATE meal_schedules SET next_run_at = ?, updated_at = ? WHERE id = ?",
        (next_utc.isoformat(), ref_dt.isoformat(), str(row["id"])),
    )


def execute_schedule_occurrence(
    schedule_id: str,
    *,
    occurrence_key: str | None = None,
    trigger: str = "SCHEDULER",
    now: datetime | None = None,
    ignore_skip: bool = False,
) -> dict[str, Any]:
    """Execute one occurrence of a meal schedule with strict duplicate & safety guards."""
    ref_dt = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = ref_dt.isoformat()

    with get_connection() as conn:
        sched = conn.execute("SELECT * FROM meal_schedules WHERE id = ?", (schedule_id,)).fetchone()
        if sched is None:
            raise HTTPException(status_code=404, detail="Meal schedule not found.")

        occ_key = (occurrence_key or "").strip() or (
            str(sched["next_run_at"] or "")[:16]
            or ref_dt.strftime("%Y-%m-%dT%H:%M")
        )
        scheduled_for = str(sched["next_run_at"] or now_iso)
        run_id = f"SRUN-{uuid4().hex[:10].upper()}"
        user_id = str(sched["user_id"])

        # Atomically claim (schedule_id, occurrence_key) — enforces at-most-once execution
        try:
            conn.execute(
                """
                INSERT INTO meal_schedule_runs (
                    id, schedule_id, user_id, occurrence_key, scheduled_for,
                    status, attempt_count, max_attempts, started_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'RUNNING', 1, 3, ?, ?, ?)
                """,
                (run_id, schedule_id, user_id, occ_key, scheduled_for, now_iso, now_iso, now_iso),
            )
            duplicate_prevented = False
        except Exception as exc:
            msg = str(exc).lower()
            if "unique" not in msg and "duplicate" not in msg:
                raise
            # PostgreSQL aborts the current transaction block on UniqueViolation;
            # rollback before reading the winning row.
            conn.rollback()
            existing_run = conn.execute(
                "SELECT * FROM meal_schedule_runs WHERE schedule_id = ? AND occurrence_key = ?",
                (schedule_id, occ_key),
            ).fetchone()
            return {
                "run": _row_to_run_response(existing_run, tz_name=str(sched["timezone"] or "Asia/Kolkata")).model_dump(),
                "duplicate_prevented": True,
                "trigger": trigger,
            }

        # Check live user account & permissions
        user_row = conn.execute(
            "SELECT id, account_type, is_active FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if user_row is None or not bool(user_row["is_active"]):
            reason = "Account is inactive or revoked; scheduled occurrence paused."
            conn.execute(
                "UPDATE meal_schedule_runs SET status = 'PAUSED_CONDITION', reason = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                (reason, now_iso, now_iso, run_id),
            )
            conn.execute("UPDATE meal_schedules SET status = 'PAUSED', updated_at = ? WHERE id = ?", (now_iso, schedule_id))
            updated = conn.execute("SELECT * FROM meal_schedule_runs WHERE id = ?", (run_id,)).fetchone()
            return {"run": _row_to_run_response(updated).model_dump(), "duplicate_prevented": False, "trigger": trigger}

        try:
            acct_type = AccountType(str(user_row["account_type"]))
            allowed_to_order = has_permission(acct_type, Permission.CUSTOMER_PLACE_ORDER)
        except ValueError:
            allowed_to_order = False
        if not allowed_to_order:
            reason = "User no longer has CUSTOMER_PLACE_ORDER permission; schedule paused."
            conn.execute(
                "UPDATE meal_schedule_runs SET status = 'PAUSED_CONDITION', reason = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                (reason, now_iso, now_iso, run_id),
            )
            conn.execute("UPDATE meal_schedules SET status = 'PAUSED', updated_at = ? WHERE id = ?", (now_iso, schedule_id))
            updated = conn.execute("SELECT * FROM meal_schedule_runs WHERE id = ?", (run_id,)).fetchone()
            return {"run": _row_to_run_response(updated).model_dump(), "duplicate_prevented": False, "trigger": trigger}

        # Expiry & status checks
        sched_status = str(sched["status"])
        if sched_status != "ACTIVE":
            reason = f"Schedule status is {sched_status}; occurrence skipped."
            conn.execute(
                "UPDATE meal_schedule_runs SET status = 'SKIPPED', reason = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                (reason, now_iso, now_iso, run_id),
            )
            updated = conn.execute("SELECT * FROM meal_schedule_runs WHERE id = ?", (run_id,)).fetchone()
            return {"run": _row_to_run_response(updated).model_dump(), "duplicate_prevented": False, "trigger": trigger}

        expires_at = sched["expires_at"]
        if expires_at:
            try:
                exp_dt = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                if exp_dt <= ref_dt:
                    reason = "Schedule has expired; occurrence skipped."
                    conn.execute(
                        "UPDATE meal_schedule_runs SET status = 'PAUSED_CONDITION', reason = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                        (reason, now_iso, now_iso, run_id),
                    )
                    conn.execute("UPDATE meal_schedules SET status = 'EXPIRED', next_run_at = NULL, updated_at = ? WHERE id = ?", (now_iso, schedule_id))
                    updated = conn.execute("SELECT * FROM meal_schedule_runs WHERE id = ?", (run_id,)).fetchone()
                    return {"run": _row_to_run_response(updated).model_dump(), "duplicate_prevented": False, "trigger": trigger}
            except ValueError:
                pass

        # Skip next occurrence flag
        if bool(sched["skip_next_occurrence"]) and not ignore_skip:
            reason = "Occurrence skipped by customer request."
            conn.execute(
                "UPDATE meal_schedule_runs SET status = 'SKIPPED', reason = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                (reason, now_iso, now_iso, run_id),
            )
            conn.execute("UPDATE meal_schedules SET skip_next_occurrence = 0, updated_at = ? WHERE id = ?", (now_iso, schedule_id))
            _advance_schedule_after_run(conn, sched, ref_dt)
            updated = conn.execute("SELECT * FROM meal_schedule_runs WHERE id = ?", (run_id,)).fetchone()
            return {"run": _row_to_run_response(updated).model_dump(), "duplicate_prevented": False, "trigger": trigger}

        # Re-evaluate price, stock, availability, address, allergens & payment eligibility
        items = json.loads(sched["items_json"] or "[]")
        dietary = json.loads(sched["dietary_constraints_json"] or "{}")
        subs = json.loads(sched["permitted_substitutions_json"] or "[]")
        execution_mode = str(sched["execution_mode"])
        payment_method = str(sched["payment_method"]).strip().upper()
        eval_res = _evaluate_schedule_cart_and_safety(
            conn,
            user_id=user_id,
            restaurant_id=str(sched["restaurant_id"]),
            items_input=items,
            address_id=str(sched["address_id"]),
            dietary_constraints=dietary,
            permitted_substitutions=subs,
            spending_limit_rupees=int(sched["spending_limit_rupees"]),
            execution_mode=execution_mode,
            payment_method=payment_method,
            expires_at=str(expires_at) if expires_at else None,
            allow_substitution=True,
        )
        snapshot = {
            "restaurant_id": str(sched["restaurant_id"]),
            "restaurant_name": eval_res["restaurant_name"],
            "original_items": items,
            "items": eval_res["snapshot_items"],
            "substitutions_used": eval_res["substitutions_used"],
            "bill": eval_res["bill"].model_dump(),
            "safety_warnings": eval_res["safety_warnings"],
            "blocking_issues": eval_res["blocking_issues"],
            "changes": [
                c.model_dump()
                for c in _compute_schedule_changes(
                    original_items=items,
                    eval_res=eval_res,
                    spending_limit_rupees=int(sched["spending_limit_rupees"]),
                    prev_snapshot={},
                )
            ],
            "trigger": trigger,
        }

        if eval_res["blocking_issues"]:
            reason = "; ".join(eval_res["blocking_issues"])
            conn.execute(
                """
                UPDATE meal_schedule_runs
                SET status = 'PAUSED_CONDITION', reason = ?, snapshot_json = ?, completed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (reason, json.dumps(snapshot), now_iso, now_iso, run_id),
            )
            _advance_schedule_after_run(conn, sched, ref_dt)
            updated = conn.execute("SELECT * FROM meal_schedule_runs WHERE id = ?", (run_id,)).fetchone()
            return {"run": _row_to_run_response(updated).model_dump(), "duplicate_prevented": False, "trigger": trigger}

        # Default safe mode: prepare pending approval (preserving unrelated cart items)
        if execution_mode == "CART_APPROVAL":
            action_id = f"GPA-{uuid4().hex[:10].upper()}"
            exp_iso = (ref_dt + timedelta(hours=4)).isoformat()
            payload_obj = {
                "schedule_id": schedule_id,
                "run_id": run_id,
                "restaurant_id": str(sched["restaurant_id"]),
                "address_id": str(sched["address_id"]),
                "items": eval_res["snapshot_items"],
                "bill": eval_res["bill"].model_dump(),
                "payment_method": payment_method,
            }
            preview_obj = {
                "approve_label": "Approve & Place Order",
                "reject_label": "Skip This Meal",
                "details": [
                    {"label": "Schedule", "value": str(sched["title"])},
                    {"label": "Restaurant", "value": eval_res["restaurant_name"]},
                    {"label": "Total", "value": f"₹{eval_res['bill'].grand_total}", "highlight": True},
                    {"label": "Payment", "value": f"{payment_method} (Simulated)"},
                ],
                "selection_reasons": eval_res["substitutions_used"] + ["Prepared from your recurring meal schedule"],
                "editable_review": None,
            }
            conn.execute(
                """
                INSERT INTO genie_pending_actions (
                    id, user_id, action_type, tool_name, title, summary,
                    payload_json, payload_hash, preview_json, status, created_at, expires_at
                ) VALUES (?, ?, 'place_scheduled_order', 'place_order', ?, ?, ?, '', ?, 'PENDING', ?, ?)
                """,
                (
                    action_id,
                    user_id,
                    f"Approve scheduled meal: {sched['title']}",
                    f"{eval_res['restaurant_name']} · ₹{eval_res['bill'].grand_total}",
                    json.dumps(payload_obj),
                    json.dumps(preview_obj),
                    now_iso,
                    exp_iso,
                ),
            )
            conn.execute(
                """
                UPDATE meal_schedule_runs
                SET status = 'AWAITING_APPROVAL', pending_action_id = ?, reason = ?,
                    snapshot_json = ?, completed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    action_id,
                    "Prepared for explicit approval before ordering. Unrelated cart contents preserved.",
                    json.dumps(snapshot),
                    now_iso,
                    now_iso,
                    run_id,
                ),
            )
            _advance_schedule_after_run(conn, sched, ref_dt)
            updated = conn.execute("SELECT * FROM meal_schedule_runs WHERE id = ?", (run_id,)).fetchone()
            return {"run": _row_to_run_response(updated).model_dump(), "duplicate_prevented": False, "trigger": trigger}

        # Interactive payment cannot execute unattended
        if _payment_requires_interaction(payment_method):
            reason = f"Payment method {payment_method} requires interactive checkout."
            conn.execute(
                """
                UPDATE meal_schedule_runs
                SET status = 'CHECKOUT_REQUIRED', reason = ?, snapshot_json = ?, completed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (reason, json.dumps(snapshot), now_iso, now_iso, run_id),
            )
            _advance_schedule_after_run(conn, sched, ref_dt)
            updated = conn.execute("SELECT * FROM meal_schedule_runs WHERE id = ?", (run_id,)).fetchone()
            return {"run": _row_to_run_response(updated).model_dump(), "duplicate_prevented": False, "trigger": trigger}

        # Extract values before calling place_order_from_snapshot in its own transaction
        restaurant_id = str(sched["restaurant_id"])
        address_id = str(sched["address_id"])
        snap_items = eval_res["snapshot_items"]
        bill = eval_res["bill"]

    # Unattended auto-order using shared snapshot checkout (preserving unrelated cart!)
    try:
        order = place_order_from_snapshot(
            user_id=user_id,
            restaurant_id=restaurant_id,
            address_id=address_id,
            items_snapshot=snap_items,
            bill=bill,
            payment_method=payment_method,
            scheduled_run_id=run_id,
            is_simulated_payment=True,
            clear_cart_mode="NONE",
        )
    except Exception as exc:
        err_msg = getattr(exc, "detail", str(exc))
        with get_connection() as conn:
            retry_at = (ref_dt + timedelta(minutes=2)).isoformat()
            conn.execute(
                """
                UPDATE meal_schedule_runs
                SET status = 'RETRYING', next_retry_at = ?, reason = ?, snapshot_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (retry_at, f"Transient error: {err_msg}"[:300], json.dumps(snapshot), now_iso, run_id),
            )
            updated = conn.execute("SELECT * FROM meal_schedule_runs WHERE id = ?", (run_id,)).fetchone()
            return {"run": _row_to_run_response(updated).model_dump(), "duplicate_prevented": False, "trigger": trigger}

    with get_connection() as conn:
        sched_fresh = conn.execute("SELECT * FROM meal_schedules WHERE id = ?", (schedule_id,)).fetchone()
        conn.execute(
            """
            UPDATE meal_schedule_runs
            SET status = 'ORDERED', order_id = ?, reason = ?, snapshot_json = ?, completed_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                order.id,
                f"Order {order.id} placed automatically ({payment_method}, simulated). Unrelated cart preserved.",
                json.dumps(snapshot),
                now_iso,
                now_iso,
                run_id,
            ),
        )
        if sched_fresh is not None:
            _advance_schedule_after_run(conn, sched_fresh, ref_dt)
        updated = conn.execute("SELECT * FROM meal_schedule_runs WHERE id = ?", (run_id,)).fetchone()
        return {
            "run": _row_to_run_response(updated).model_dump(),
            "order": order.model_dump(),
            "duplicate_prevented": duplicate_prevented,
            "trigger": trigger,
        }
