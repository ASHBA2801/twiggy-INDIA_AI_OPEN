"""Optional break, hydration, and nearby refreshment recommendations for Delivery Partners.

Privacy & safety invariants:
- Strictly advisory; never makes medical diagnoses or automatically alters availability_status.
- Health/fitness metrics require explicit opt-in consent (`health_data_opt_in=1`).
- Manual input fallback is always available when wearable/device access is unavailable.
- Suppresses distracting prompts during active navigation (`PICKED_UP` / `ON_THE_WAY`).
- Never shares personal health or wellness preferences with restaurants, customers, or dispatch.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.database.db import get_connection
from app.modules.restaurants.portal_service import get_ist_business_date

ADVISORY_DISCLAIMER = (
    "Advisory wellness reminder only — not medical advice or a diagnosis. "
    "No wearable is required. Twiggy never automatically changes your availability or "
    "shares personal health inputs with restaurants, customers, or dispatch."
)

DATA_COLLECTION_NOTICE = (
    "When you opt in, Twiggy stores only the optional self-reported fields you choose to enter "
    "(fatigue level, hydration, steps, last break time) and your break/dietary preferences "
    "solely to personalize advisory rest and refreshment suggestions. You can revoke consent "
    "and permanently delete this data anytime."
)


class WellnessPreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    health_data_opt_in: bool | None = None
    preferred_break_interval_mins: int | None = Field(default=None, ge=30, le=300)
    dietary_preference: Literal["ANY", "VEG", "VEGAN", "LIGHT"] | None = None
    hydration_goal_ml: int | None = Field(default=None, ge=500, le=6000)
    manual_fatigue_level: Literal["LOW", "MODERATE", "HIGH"] | None = None
    manual_steps_today: int | None = Field(default=None, ge=0, le=100000)
    manual_hydration_ml: int | None = Field(default=None, ge=0, le=10000)
    manual_last_break_at: str | None = Field(default=None, max_length=64)


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _get_partner_row(conn: Any, user_id: str) -> Any:
    row = conn.execute(
        "SELECT * FROM delivery_partner_directory WHERE user_id = ? AND is_active = 1",
        (str(user_id),),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=403, detail="Active delivery partner profile not found.")
    return row


def _serialize_prefs(row: Any | None, partner_id: str, user_id: str) -> dict[str, Any]:
    if row is None:
        return {
            "partner_id": partner_id,
            "health_data_opt_in": False,
            "consent_granted_at": None,
            "consent_revoked_at": None,
            "preferred_break_interval_mins": 120,
            "dietary_preference": "ANY",
            "hydration_goal_ml": 2500,
            "manual_fatigue_level": None,
            "manual_steps_today": None,
            "manual_hydration_ml": None,
            "manual_last_break_at": None,
            "wearable_integration_available": False,
            "manual_fallback_enabled": True,
            "data_collection_notice": DATA_COLLECTION_NOTICE,
            "updated_at": None,
        }
    opted_in = bool(row["health_data_opt_in"])
    return {
        "partner_id": str(row["partner_id"]),
        "health_data_opt_in": opted_in,
        "consent_granted_at": str(row["consent_granted_at"]) if row["consent_granted_at"] else None,
        "consent_revoked_at": str(row["consent_revoked_at"]) if row["consent_revoked_at"] else None,
        "preferred_break_interval_mins": int(row["preferred_break_interval_mins"] or 120),
        "dietary_preference": str(row["dietary_preference"] or "ANY"),
        "hydration_goal_ml": int(row["hydration_goal_ml"] or 2500),
        # Only expose optional health fields while consent is active
        "manual_fatigue_level": row["manual_fatigue_level"] if opted_in else None,
        "manual_steps_today": row["manual_steps_today"] if opted_in else None,
        "manual_hydration_ml": row["manual_hydration_ml"] if opted_in else None,
        "manual_last_break_at": row["manual_last_break_at"] if opted_in else None,
        "wearable_integration_available": False,
        "manual_fallback_enabled": True,
        "data_collection_notice": DATA_COLLECTION_NOTICE,
        "updated_at": str(row["updated_at"]),
    }


def get_wellness_preferences(user_id: str) -> dict[str, Any]:
    with get_connection() as conn:
        partner = _get_partner_row(conn, user_id)
        prefs = conn.execute(
            "SELECT * FROM delivery_partner_wellness_prefs WHERE partner_id = ?",
            (str(partner["id"]),),
        ).fetchone()
        return _serialize_prefs(prefs, str(partner["id"]), str(user_id))


def update_wellness_preferences(user_id: str, payload: WellnessPreferencesUpdate) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        partner = _get_partner_row(conn, user_id)
        pid = str(partner["id"])
        existing = conn.execute(
            "SELECT * FROM delivery_partner_wellness_prefs WHERE partner_id = ?",
            (pid,),
        ).fetchone()

        cur_opt_in = bool(existing["health_data_opt_in"]) if existing else False
        new_opt_in = payload.health_data_opt_in if payload.health_data_opt_in is not None else cur_opt_in

        consent_granted = existing["consent_granted_at"] if existing else None
        consent_revoked = existing["consent_revoked_at"] if existing else None
        if new_opt_in and not cur_opt_in:
            consent_granted = now_iso
        if not new_opt_in and cur_opt_in:
            consent_revoked = now_iso

        # Reject saving optional health metrics unless consent is enabled
        health_fields_supplied = any(
            v is not None
            for v in (
                payload.manual_fatigue_level,
                payload.manual_steps_today,
                payload.manual_hydration_ml,
                payload.manual_last_break_at,
            )
        )
        if health_fields_supplied and not new_opt_in:
            raise HTTPException(
                status_code=403,
                detail="Explicit health data opt-in is required before storing self-reported health metrics.",
            )

        break_interval = (
            int(payload.preferred_break_interval_mins)
            if payload.preferred_break_interval_mins is not None
            else (int(existing["preferred_break_interval_mins"]) if existing else 120)
        )
        diet = (
            payload.dietary_preference
            if payload.dietary_preference is not None
            else (str(existing["dietary_preference"]) if existing else "ANY")
        )
        hyd_goal = (
            int(payload.hydration_goal_ml)
            if payload.hydration_goal_ml is not None
            else (int(existing["hydration_goal_ml"]) if existing else 2500)
        )

        # If consent is off, clear stored health metrics immediately (data minimization)
        if new_opt_in:
            fatigue = payload.manual_fatigue_level if payload.manual_fatigue_level is not None else (existing["manual_fatigue_level"] if existing else None)
            steps = payload.manual_steps_today if payload.manual_steps_today is not None else (existing["manual_steps_today"] if existing else None)
            hydration = payload.manual_hydration_ml if payload.manual_hydration_ml is not None else (existing["manual_hydration_ml"] if existing else None)
            last_break = payload.manual_last_break_at if payload.manual_last_break_at is not None else (existing["manual_last_break_at"] if existing else None)
        else:
            fatigue = None
            steps = None
            hydration = None
            last_break = None

        if existing is None:
            conn.execute(
                """
                INSERT INTO delivery_partner_wellness_prefs (
                    partner_id, user_id, health_data_opt_in, consent_granted_at, consent_revoked_at,
                    preferred_break_interval_mins, dietary_preference, hydration_goal_ml,
                    manual_fatigue_level, manual_steps_today, manual_hydration_ml, manual_last_break_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pid, str(user_id), 1 if new_opt_in else 0, consent_granted, consent_revoked,
                    break_interval, diet, hyd_goal,
                    fatigue, steps, hydration, last_break, now_iso,
                ),
            )
        else:
            conn.execute(
                """
                UPDATE delivery_partner_wellness_prefs
                SET health_data_opt_in = ?, consent_granted_at = ?, consent_revoked_at = ?,
                    preferred_break_interval_mins = ?, dietary_preference = ?, hydration_goal_ml = ?,
                    manual_fatigue_level = ?, manual_steps_today = ?, manual_hydration_ml = ?,
                    manual_last_break_at = ?, updated_at = ?
                WHERE partner_id = ?
                """,
                (
                    1 if new_opt_in else 0, consent_granted, consent_revoked,
                    break_interval, diet, hyd_goal,
                    fatigue, steps, hydration, last_break, now_iso, pid,
                ),
            )
        updated = conn.execute(
            "SELECT * FROM delivery_partner_wellness_prefs WHERE partner_id = ?", (pid,)
        ).fetchone()
        return _serialize_prefs(updated, pid, str(user_id))


def delete_wellness_health_data(user_id: str) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        partner = _get_partner_row(conn, user_id)
        pid = str(partner["id"])
        existing = conn.execute(
            "SELECT * FROM delivery_partner_wellness_prefs WHERE partner_id = ?", (pid,)
        ).fetchone()
        if existing is not None:
            conn.execute(
                """
                UPDATE delivery_partner_wellness_prefs
                SET health_data_opt_in = 0, consent_revoked_at = ?,
                    manual_fatigue_level = NULL, manual_steps_today = NULL,
                    manual_hydration_ml = NULL, manual_last_break_at = NULL,
                    updated_at = ?
                WHERE partner_id = ?
                """,
                (now_iso, now_iso, pid),
            )
        updated = conn.execute(
            "SELECT * FROM delivery_partner_wellness_prefs WHERE partner_id = ?", (pid,)
        ).fetchone()
        return {
            "deleted": True,
            "preferences": _serialize_prefs(updated, pid, str(user_id)),
        }


def get_delivery_wellness_recommendations(user_id: str) -> dict[str, Any]:
    now_dt = datetime.now(timezone.utc)
    today_prefix = get_ist_business_date(now_dt)

    with get_connection() as conn:
        partner = _get_partner_row(conn, user_id)
        pid = str(partner["id"])
        cur_lat = float(partner["current_lat"] or 12.9716)
        cur_lng = float(partner["current_lng"] or 77.6412)
        availability = str(partner["availability_status"] or "AVAILABLE")

        prefs_row = conn.execute(
            "SELECT * FROM delivery_partner_wellness_prefs WHERE partner_id = ?", (pid,)
        ).fetchone()
        prefs = _serialize_prefs(prefs_row, pid, str(user_id))
        opted_in = prefs["health_data_opt_in"]

        # Shift & workload context (never includes private health data on external endpoints)
        delivered_today_row = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM orders
            WHERE assigned_partner_id = ? AND status = 'DELIVERED'
              AND (delivered_at LIKE ? OR updated_at LIKE ?)
            """,
            (pid, f"{today_prefix}%", f"{today_prefix}%"),
        ).fetchone()
        completed_today = int(delivered_today_row["cnt"] or 0) if delivered_today_row else 0

        active_orders = conn.execute(
            """
            SELECT id, status FROM orders
            WHERE assigned_partner_id = ? AND status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY', 'PICKED_UP', 'ON_THE_WAY')
            """,
            (pid,),
        ).fetchall()
        active_nav_orders = [r for r in active_orders if str(r["status"]) in ("PICKED_UP", "ON_THE_WAY")]
        active_navigation_quiet_mode = len(active_nav_orders) > 0

        first_log = conn.execute(
            "SELECT MIN(recorded_at) AS first_ts FROM delivery_location_logs WHERE partner_id = ? AND recorded_at LIKE ?",
            (pid, f"{today_prefix}%"),
        ).fetchone()
        shift_mins = 0
        if first_log and first_log["first_ts"]:
            try:
                fdt = datetime.fromisoformat(str(first_log["first_ts"]).replace("Z", "+00:00"))
                if fdt.tzinfo is None:
                    fdt = fdt.replace(tzinfo=timezone.utc)
                shift_mins = max(0, int((now_dt - fdt).total_seconds() // 60))
            except ValueError:
                shift_mins = completed_today * 25
        else:
            shift_mins = completed_today * 25

        # Nearby open refreshment stops from catalog
        rest_rows = conn.execute(
            "SELECT id, name, locality, lat, lng, is_pure_veg, cuisine_tags_json FROM restaurants WHERE is_open = 1 LIMIT 10"
        ).fetchall()
        nearby_stops: list[dict[str, Any]] = []
        for r in rest_rows:
            dist = round(_haversine_km(cur_lat, cur_lng, float(r["lat"]), float(r["lng"])), 2)
            nearby_stops.append(
                {
                    "id": str(r["id"]),
                    "name": str(r["name"]),
                    "locality": str(r["locality"]),
                    "distance_km": dist,
                    "is_pure_veg": bool(r["is_pure_veg"]),
                    "suggestion": "Quick water refill & light tiffin stop between deliveries.",
                }
            )
        nearby_stops.sort(key=lambda x: x["distance_km"])

    suggestions: list[dict[str, str]] = []
    if active_navigation_quiet_mode:
        suggestions.append(
            {
                "type": "QUIET_MODE",
                "title": "Active navigation quiet mode",
                "detail": "Prompts are minimized while you are actively riding. Check refreshment options after completing your drop.",
            }
        )
    else:
        break_interval = int(prefs["preferred_break_interval_mins"])
        if shift_mins >= break_interval or completed_today >= 5:
            suggestions.append(
                {
                    "type": "BREAK",
                    "title": "Consider a 10–15 minute rest break",
                    "detail": f"Estimated shift load: {shift_mins} mins and {completed_today} completed deliveries today. Pause only when convenient — your availability stays under your control.",
                }
            )
        else:
            suggestions.append(
                {
                    "type": "BREAK",
                    "title": "Pace looks balanced",
                    "detail": f"You are at {shift_mins} mins estimated active time ({completed_today} deliveries today). Next suggested break around {break_interval} mins.",
                }
            )

        if opted_in and prefs["manual_hydration_ml"] is not None:
            remaining_ml = max(0, int(prefs["hydration_goal_ml"]) - int(prefs["manual_hydration_ml"]))
            suggestions.append(
                {
                    "type": "HYDRATION",
                    "title": f"Hydration check ({prefs['manual_hydration_ml']} / {prefs['hydration_goal_ml']} ml)",
                    "detail": (
                        f"About {remaining_ml} ml remaining toward your self-set daily goal. Sip water at your next safe stop."
                        if remaining_ml > 0
                        else "You reached your self-set daily hydration goal."
                    ),
                }
            )
        else:
            suggestions.append(
                {
                    "type": "HYDRATION",
                    "title": "Hydration reminder",
                    "detail": "Keep water handy between pickups. Opt in below only if you want personalized tracking from manual inputs.",
                }
            )

        if opted_in and prefs["manual_fatigue_level"] == "HIGH":
            suggestions.append(
                {
                    "type": "REFRESHMENT",
                    "title": "Self-reported high fatigue — take a breather",
                    "detail": "Consider grabbing shade, water, and a light snack before accepting your next stop.",
                }
            )
        elif nearby_stops:
            top = nearby_stops[0]
            suggestions.append(
                {
                    "type": "REFRESHMENT",
                    "title": f"Nearby stop: {top['name']} ({top['distance_km']} km)",
                    "detail": top["suggestion"],
                }
            )

    return {
        "advisory_only": True,
        "disclaimer": ADVISORY_DISCLAIMER,
        "availability_status": availability,
        "availability_auto_changed": False,
        "active_navigation_quiet_mode": active_navigation_quiet_mode,
        "wearable_integration_available": False,
        "manual_fallback_active": True,
        "consent_enabled": opted_in,
        "context": {
            "shift_duration_mins": shift_mins,
            "completed_deliveries_today": completed_today,
            "active_orders_count": len(active_orders),
        },
        "suggestions": suggestions,
        "nearby_refreshment_stops": nearby_stops[:3] if not active_navigation_quiet_mode else [],
        "preferences": prefs,
    }
