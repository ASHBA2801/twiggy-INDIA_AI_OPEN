"""Permission-gated action engine for Twiggy's Genie customer assistant.

Every state-mutating customer action is proposed first as a server-stored
`genie_pending_actions` record (`status = 'PENDING'`) and executed ONLY after
explicit user approval (via `POST /api/customer/genie/actions/{id}/confirm` or an
unambiguous short conversational reply like "Yes, go ahead").

Supported actions (all scoped strictly to the signed-in customer's own account):
- `place_smart_order`: autonomous price + spice + safety + preferences + history +
  fastest-delivery restaurant selection & order placement proposal
- `place_cart_order`: place order for existing cart
- `add_to_cart`: add dish (supports pronoun resolution & quantities)
- `manage_cart_options`: apply coupon, tip, cooking instructions, or cutlery opt-out
- `clear_cart`: clear personal cart
- `reorder_past_order`: reload items from a past order (preserving allergen notes)
- `cancel_order`: cancel own `CONFIRMED` / `PREPARING` order
- `submit_review`: detect food feedback, AI-enhance review text, infer star rating,
  preview editable review, and post to `restaurant_reviews` updating dish & restaurant ratings
- `report_order_issue`: file a persisted support ticket in `order_support_tickets`
- `update_profile_preferences`: update favourites, default budget, diet, or profile allergens
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from uuid import uuid4

from fastapi import HTTPException, status
from pydantic import BaseModel, Field

from app.agent.llm_service import generate_genie_llm_decision
from app.agent.memory_service import GenieMemoryState, extract_allergen_exclusions_from_text
from app.agent.recommendation_service import (
    GenieFoodFilters,
    _load_candidates,
    _matches_filters,
    load_user_recommendation_context,
)
from app.database.db import get_connection
from app.modules.carts.router import COUPONS, compute_bill, get_cart_state, set_cart_item_for_user
from app.modules.customers.allergens import match_dish_allergens, normalize_string_list
from app.modules.delivery_partners.assignment_service import rebalance_ready_orders_waitlist
from app.modules.delivery_partners.location_hub import location_hub
from app.modules.delivery_partners.maps_service import estimate_route
from app.modules.orders.router import place_order_for_user, place_order_from_snapshot
from app.modules.carts.router import CartBillResponse
from app.modules.restaurants.inventory_service import release_stock_on_order_cancelled
from app.modules.restaurants.qr import release_order_qr_key
from app.modules.support.service import create_support_ticket_for_user

PENDING_ACTION_TTL_MINUTES = 30

GENIE_REVIEW_SYSTEM_PROMPT = """You are Twiggy Genie's food review editor.
A customer wrote brief raw feedback about food they actually ordered.
Rewrite it into a clear, fair, well-structured, constructive food review (1-3 sentences, plain prose, no quotes around it) that mentions the dish and restaurant accurately, preserves the customer's exact sentiment and factual complaints/praise, and never invents facts the customer did not state.
Return ONLY a single valid JSON object (no markdown fences):
{
  "rating": 1 | 2 | 3 | 4 | 5,
  "enhanced_comment": "Polished review text"
}"""


class GeniePendingActionDetail(BaseModel):
    label: str
    value: str
    highlight: bool = False


class GenieEditableReviewPreview(BaseModel):
    rating: int = Field(ge=1, le=5)
    original_comment: str
    enhanced_comment: str
    dish_highlight: str
    restaurant_name: str


class GeniePendingActionView(BaseModel):
    action_id: str
    action_type: str
    tool_name: str
    title: str
    summary: str
    status: Literal["PENDING", "APPROVED", "REJECTED", "EXPIRED", "SUPERSEDED"] = "PENDING"
    approve_label: str = "Approve"
    reject_label: str = "Decline"
    details: list[GeniePendingActionDetail] = Field(default_factory=list)
    selection_reasons: list[str] = Field(default_factory=list)
    editable_review: GenieEditableReviewPreview | None = None
    expires_at: str


class ActionProposalOutcome(BaseModel):
    reply: str
    tool_used: str
    requires_confirmation: bool = False
    pending_action: GeniePendingActionView | None = None
    action_cards: list[dict[str, str]] = Field(default_factory=list)
    follow_up_suggestions: list[str] = Field(default_factory=list)
    provider_used: str = "local_fallback"
    model_used: str = "deterministic-action-agent"
    fallback_triggered: bool = False


class ActionExecutionOutcome(BaseModel):
    reply: str
    tool_used: str
    resolved_action_id: str
    resolved_action_status: Literal["APPROVED", "REJECTED"]
    cart_updated: bool = False
    order_placed: bool = False
    review_submitted: bool = False
    action_cards: list[dict[str, str]] = Field(default_factory=list)
    follow_up_suggestions: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Pending Action DB Lifecycle
# ---------------------------------------------------------------------------

def supersede_pending_actions(user_id: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE genie_pending_actions
            SET status = 'SUPERSEDED', resolved_at = ?
            WHERE user_id = ? AND status = 'PENDING'
            """,
            (now, user_id),
        )


def create_pending_action(
    *,
    user_id: str,
    action_type: str,
    tool_name: str,
    title: str,
    summary: str,
    payload: dict[str, Any],
    details: list[GeniePendingActionDetail],
    selection_reasons: list[str] | None = None,
    approve_label: str = "Approve & Proceed",
    reject_label: str = "Decline",
    editable_review: GenieEditableReviewPreview | None = None,
) -> GeniePendingActionView:
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    expires_iso = (now_dt + timedelta(minutes=PENDING_ACTION_TTL_MINUTES)).isoformat()
    action_id = f"GPA-{uuid4().hex[:10].upper()}"

    preview_dict: dict[str, Any] = {
        "approve_label": approve_label,
        "reject_label": reject_label,
        "details": [d.model_dump() for d in details],
        "selection_reasons": list(selection_reasons or []),
        "editable_review": editable_review.model_dump() if editable_review else None,
    }
    payload_serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    payload_hash = hashlib.sha256(
        f"{user_id}|{action_type}|{tool_name}|{payload_serialized}".encode("utf-8")
    ).hexdigest()

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE genie_pending_actions
            SET status = 'SUPERSEDED', resolved_at = ?
            WHERE user_id = ? AND status = 'PENDING'
            """,
            (now_iso, user_id),
        )
        conn.execute(
            """
            INSERT INTO genie_pending_actions (
                id, user_id, action_type, tool_name, title, summary,
                payload_json, payload_hash, preview_json, status, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?)
            """,
            (
                action_id,
                user_id,
                action_type,
                tool_name,
                title,
                summary,
                payload_serialized,
                payload_hash,
                json.dumps(preview_dict),
                now_iso,
                expires_iso,
            ),
        )

    return GeniePendingActionView(
        action_id=action_id,
        action_type=action_type,
        tool_name=tool_name,
        title=title,
        summary=summary,
        status="PENDING",
        approve_label=approve_label,
        reject_label=reject_label,
        details=details,
        selection_reasons=list(selection_reasons or []),
        editable_review=editable_review,
        expires_at=expires_iso,
    )


def _row_to_pending_view(row: Any) -> GeniePendingActionView:
    preview = json.loads(row["preview_json"] or "{}")
    editable_raw = preview.get("editable_review")
    return GeniePendingActionView(
        action_id=str(row["id"]),
        action_type=str(row["action_type"]),
        tool_name=str(row["tool_name"]),
        title=str(row["title"]),
        summary=str(row["summary"]),
        status=str(row["status"]),  # type: ignore[arg-type]
        approve_label=str(preview.get("approve_label") or "Approve"),
        reject_label=str(preview.get("reject_label") or "Decline"),
        details=[
            GeniePendingActionDetail(**d)
            for d in preview.get("details", [])
            if isinstance(d, dict)
        ],
        selection_reasons=[str(r) for r in preview.get("selection_reasons", [])],
        editable_review=(
            GenieEditableReviewPreview(**editable_raw)
            if isinstance(editable_raw, dict)
            else None
        ),
        expires_at=str(row["expires_at"]),
    )


def get_latest_pending_action_row(user_id: str) -> Any | None:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT * FROM genie_pending_actions
            WHERE user_id = ? AND status = 'PENDING'
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        if row is None:
            return None
        if str(row["expires_at"]) <= now_iso:
            conn.execute(
                "UPDATE genie_pending_actions SET status = 'EXPIRED', resolved_at = ? WHERE id = ?",
                (now_iso, str(row["id"])),
            )
            return None
        return row


def get_latest_pending_action_view(user_id: str) -> GeniePendingActionView | None:
    row = get_latest_pending_action_row(user_id)
    if row is None:
        return None
    return _row_to_pending_view(row)


def parse_conversational_confirmation(
    message: str,
) -> Literal["APPROVE", "REJECT"] | None:
    """Detect unambiguous short replies confirming or declining a pending action."""
    lower = (message or "").lower().strip()
    cleaned = re.sub(r"[.!?,]+", " ", lower)
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return None
    words = cleaned.split()
    if len(words) > 6:
        return None
    if cleaned in ("cancel order", "cancel my order"):
        return None

    approve_exact = {
        "yes",
        "y",
        "yep",
        "yeah",
        "yes please",
        "yes go ahead",
        "yes proceed",
        "yes confirm",
        "yes approve",
        "yes do it",
        "yes order it",
        "yes post it",
        "yes submit",
        "approve",
        "approved",
        "confirm",
        "confirmed",
        "go ahead",
        "proceed",
        "do it",
        "please proceed",
        "sure",
        "sure go ahead",
        "ok",
        "okay",
        "ok proceed",
        "ok go ahead",
        "place it",
        "post it",
        "looks good",
        "sounds good",
    }
    reject_exact = {
        "no",
        "n",
        "nope",
        "no thanks",
        "no thank you",
        "decline",
        "reject",
        "dont",
        "don't",
        "do not",
        "dont proceed",
        "don't proceed",
        "abort",
        "skip",
        "never mind",
        "nevermind",
        "cancel",
        "cancel it",
        "cancel that",
        "no cancel",
        "stop",
    }
    if cleaned in approve_exact:
        return "APPROVE"
    if cleaned in reject_exact:
        return "REJECT"
    return None


# ---------------------------------------------------------------------------
# Intent Helpers
# ---------------------------------------------------------------------------

def _extract_quantity(lower: str) -> int:
    m = re.search(r"\b(\d{1,2})\s*(?:x|×|plates?|pcs?|pieces?|bowls?|orders?|servings?)?\b", lower)
    if m:
        val = int(m.group(1))
        # Avoid mistaking prices (Rs 300) or minutes (25 min) for quantities
        after = lower[m.end() : m.end() + 10]
        before = lower[max(0, m.start() - 6) : m.start()]
        if (
            re.search(r"(?:rs\.?|₹|inr)\s*$", before)
            or re.search(r"^\s*(?:min|mins|minute|minutes|kcal|cal|calories|rs|inr|rupees|g\b|gm|grams|star|stars|%)", after)
        ):
            return 1
        if 1 <= val <= 10:
            return val
    word_map = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
    for word, num in word_map.items():
        if re.search(rf"\b{word}\b", lower):
            return num
    return 1


def _extract_payment_method(lower: str) -> Literal["UPI", "CARD", "COD"]:
    if re.search(r"\b(?:cod|cash on delivery|cash)\b", lower):
        return "COD"
    if re.search(r"\b(?:card|credit card|debit card)\b", lower):
        return "CARD"
    return "UPI"


def _extract_coupon_code(message: str) -> str | None:
    upper = message.upper()
    for code in COUPONS:
        if re.search(rf"\b{re.escape(code)}\b", upper):
            return code
    return None


def _get_default_address(user_id: str) -> Any | None:
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT * FROM customer_addresses
            WHERE user_id = ?
            ORDER BY is_default DESC, created_at ASC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()


def _format_address_line(addr: Any) -> str:
    return f"{addr['label']} — {addr['line1']}, {addr['area']}"


def _get_user_full_name(user_id: str) -> str:
    with get_connection() as conn:
        row = conn.execute("SELECT full_name, email FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        return "Twiggy Customer"
    return str(row["full_name"] or row["email"] or "Twiggy Customer").strip()


def _resolve_best_order_for_feedback(user_id: str, text: str) -> Any | None:
    """Resolve the customer's own non-cancelled order best matching the feedback text."""
    lower = text.lower()
    with get_connection() as conn:
        orders = conn.execute(
            """
            SELECT o.*, r.name AS restaurant_name, r.locality AS restaurant_locality
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            WHERE o.user_id = ? AND o.status != 'CANCELLED'
            ORDER BY o.placed_at DESC
            LIMIT 15
            """,
            (user_id,),
        ).fetchall()
    if not orders:
        return None

    # Explicit order ID match
    id_match = re.search(r"\b(TWG-[A-Z0-9-]+)\b", text.upper())
    if id_match:
        target_id = id_match.group(1)
        for o in orders:
            if str(o["id"]).upper() == target_id:
                return o

    # Dish or restaurant name match
    tokens = {t for t in re.findall(r"[a-z]+", lower) if len(t) > 3}
    stop = {
        "food", "ordered", "order", "last", "very", "this", "that", "from", "with",
        "taste", "tastes", "tasted", "spoilt", "spoiled", "rotten", "stale", "cold",
        "good", "great", "amazing", "review", "please", "refund", "issue", "complaint",
        "delivery", "missing", "item", "items", "damaged", "packaging", "late",
    }
    meaningful = tokens - stop
    if meaningful:
        best_order = None
        best_score = 0
        for o in orders:
            items = json.loads(o["items_snapshot_json"] or "[]")
            blob = f"{o['restaurant_name']} " + " ".join(
                str(i.get("name", "")) for i in items
            )
            blob_lower = blob.lower()
            score = sum(1 for tok in meaningful if tok in blob_lower)
            if score > best_score:
                best_score = score
                best_order = o
        if best_order is not None and best_score > 0:
            return best_order

    return orders[0]


def _pick_feedback_dish(order_row: Any, text: str) -> dict[str, Any]:
    items = json.loads(order_row["items_snapshot_json"] or "[]")
    if not items:
        return {"menu_item_id": None, "name": "Ordered meal"}
    lower = text.lower()
    for it in items:
        name = str(it.get("name") or "")
        if name and any(tok in lower for tok in name.lower().split() if len(tok) > 3):
            return it
    return items[0]


# ---------------------------------------------------------------------------
# 1. Autonomous Smart Order Proposal (`place_smart_order`)
# ---------------------------------------------------------------------------

def is_smart_order_intent(lower: str) -> bool:
    if any(
        p in lower
        for p in (
            "cancel order",
            "cancel my order",
            "track order",
            "track my order",
            "where is my order",
            "order status",
            "reorder",
            "order again",
            "repeat my",
            "place order",
            "place my order",
            "order now",
            "preview order",
            "report order issue",
            "report an issue",
            "refund",
            "review",
            "spoilt",
            "spoiled",
            "tastes bad",
            "taste bad",
            "stale",
            "rotten",
            "last order",
            "my order was",
            "food i ordered",
            "meal i ordered",
        )
    ):
        return False
    return bool(
        re.search(
            r"\b(?:order\s+me|order\s+for\s+me|get\s+me|buy\s+me|place\s+an?\s+order\s+for|i\s+want\s+to\s+order|order\s+(?:a|an|some|any|anything|spicy|mild|veg|vegetarian|non[\s-]?veg|healthy|high[\s-]?protein|\d))\b",
            lower,
        )
        or (
            lower.startswith("order ")
            and not lower.startswith("order summary")
            and not lower.startswith("order history")
        )
    )


def _match_specific_dish_in_order(
    candidates: list[dict[str, Any]],
    lower: str,
    filters: GenieFoodFilters,
) -> dict[str, Any] | None:
    has_explicit_macro_or_attr = bool(
        filters.min_protein_g is not None
        or filters.max_calories is not None
        or filters.spice_level is not None
        or filters.max_price is not None
        or filters.target_price is not None
    )
    cleaned = re.sub(
        r"\b(order|me|for|please|some|a|an|buy|get|fast|quickly|asap|with|upi|cod|card|from|"
        r"high|low|protein|calorie|calories|spicy|mild|medium|veg|vegetarian|vegan|healthy|"
        r"anything|something|food|meal|dish|under|about|around|rich)\b",
        " ",
        lower,
    )
    cleaned = re.sub(r"\b\d+\b", " ", cleaned)
    tokens = [t for t in cleaned.split() if len(t) > 2]
    # Exact substring match first
    for c in candidates:
        if c["dish_name"].lower() in lower:
            if not has_explicit_macro_or_attr or _matches_filters(c, filters):
                return c
    if len(tokens) >= 2:
        for c in candidates:
            name_low = c["dish_name"].lower()
            if all(tok in name_low for tok in tokens[:4]):
                if not has_explicit_macro_or_attr or _matches_filters(c, filters):
                    return c
    return None


def propose_smart_order(
    *,
    user_id: str,
    text: str,
    filters: GenieFoodFilters,
    memory: GenieMemoryState,
) -> ActionProposalOutcome:
    lower = text.lower()
    addr = _get_default_address(user_id)
    if addr is None:
        return ActionProposalOutcome(
            reply="Please add a delivery address in your Profile before I prepare an order for you.",
            tool_used="place_order",
            action_cards=[
                {
                    "type": "profile",
                    "id": "addr",
                    "title": "Add Delivery Address",
                    "subtitle": "Required to place an order",
                    "href": "/profile",
                }
            ],
        )

    ctx = load_user_recommendation_context(user_id)
    all_candidates = _load_candidates(ctx)
    if not all_candidates:
        return ActionProposalOutcome(
            reply="No kitchens are open with in-stock dishes right now. Please check back shortly.",
            tool_used="place_order",
        )

    # Apply profile allergens as default safety pool when possible
    safe_candidates = [
        c for c in all_candidates if not c["has_allergen_warning"]
    ]
    pool = safe_candidates if safe_candidates else all_candidates

    # Hard safety exclusions from explicit request or persistent memory
    hard_safety = GenieFoodFilters(
        veg_only=filters.veg_only,
        pure_veg_kitchen_only=filters.pure_veg_kitchen_only,
        exclude_allergens=list(filters.exclude_allergens),
        dietary_tags=list(filters.dietary_tags),
    )
    pool = [c for c in pool if _matches_filters(c, hard_safety)]
    if not pool:
        return ActionProposalOutcome(
            reply="I couldn't find any open, in-stock dishes matching your dietary and allergen safety rules.",
            tool_used="place_order",
        )

    payment_method = _extract_payment_method(lower)
    coupon_code = _extract_coupon_code(text)
    requested_qty = _extract_quantity(lower)

    # Check if customer asked for a specific dish by name
    specific = _match_specific_dish_in_order(pool, lower, filters)
    if specific is not None:
        qty = min(requested_qty, max(1, int(specific["available_stock"])))
        selected_rest_id = specific["restaurant_id"]
        selected_items = [
            {
                "menu_item_id": specific["dish_id"],
                "name": specific["dish_name"],
                "price": int(specific["price"]),
                "quantity": qty,
                "is_veg": bool(specific["is_veg"]),
                "spice_level": specific["spice_level"],
                "protein_g": int(specific["protein_g"]),
                "calories": int(specific["calories"]),
            }
        ]
        rest_lat, rest_lng = _get_restaurant_coords(selected_rest_id)
        route_est = estimate_route(
            rest_lat,
            rest_lng,
            float(addr["lat"]),
            float(addr["lng"]),
        )
        eta_mins = max(int(specific["delivery_time_mins"]), route_est.duration_mins + 12)
        item_total = int(specific["price"]) * qty
        bill, applied_code, _ = compute_bill(item_total, coupon_code, 0)
        reasons = [
            f"Matched requested dish ({specific['dish_name']})",
            f"{eta_mins} mins ETA · {specific['distance_km']} km away",
        ]
        rest_name = specific["restaurant_name"]
        rest_locality = specific["restaurant_locality"]
    else:
        # Filter candidates using explicit criteria; never discard min_protein_g / max_calories into list(pool)
        eff = filters.model_copy(deep=True)
        search_filters = eff.model_copy(deep=True)
        matched = [c for c in pool if _matches_filters(c, search_filters)]
        relaxed_notes: list[str] = []

        if not matched and search_filters.bestseller_only:
            search_filters.bestseller_only = False
            matched = [c for c in pool if _matches_filters(c, search_filters)]

        if not matched and search_filters.search_query is not None:
            search_filters.search_query = None
            matched = [c for c in pool if _matches_filters(c, search_filters)]
            if matched:
                relaxed_notes.append("Broadened dish keyword to honor your requested criteria")

        if not matched and search_filters.cuisines and (
            search_filters.min_protein_g is not None or search_filters.max_calories is not None
        ):
            search_filters.cuisines = []
            matched = [c for c in pool if _matches_filters(c, search_filters)]
            if matched:
                relaxed_notes.append("Checked all cuisines to meet your nutrition goal")

        if not matched and search_filters.max_delivery_time_mins is not None:
            search_filters.max_delivery_time_mins = None
            matched = [c for c in pool if _matches_filters(c, search_filters)]
            if matched:
                relaxed_notes.append("Expanded delivery window to pick the fastest available kitchen")

        if not matched and search_filters.spice_level == "Spicy":
            search_filters.spice_level = "Medium"
            matched = [c for c in pool if _matches_filters(c, search_filters)]
            if matched:
                relaxed_notes.append("Picked medium-spicy match (no fiery dish met every constraint)")

        if not matched and search_filters.max_price is not None:
            search_filters.max_price = int(search_filters.max_price * 1.35)
            matched = [c for c in pool if _matches_filters(c, search_filters)]
            if matched:
                relaxed_notes.append(f"Widened budget slightly to ₹{search_filters.max_price}")

        if not matched and search_filters.min_protein_g is not None:
            max_avail_protein = max(int(c["protein_g"]) for c in pool)
            relaxed_prot = max(18, max_avail_protein - 6)
            if max_avail_protein < 18:
                relaxed_prot = max(1, max_avail_protein - 4)
            search_filters.min_protein_g = relaxed_prot
            matched = [c for c in pool if _matches_filters(c, search_filters)]
            if matched:
                relaxed_notes.append(f"Picked highest available protein options ({relaxed_prot}g+)")

        if not matched and search_filters.max_calories is not None:
            min_avail_cal = min(int(c["calories"]) for c in pool)
            search_filters.max_calories = min_avail_cal + 80
            matched = [c for c in pool if _matches_filters(c, search_filters)]
            if matched:
                relaxed_notes.append(f"Picked lowest calorie options (≤{search_filters.max_calories} kcal)")

        if not matched and search_filters.spice_level is not None:
            search_filters.spice_level = None
            matched = [c for c in pool if _matches_filters(c, search_filters)]
            if matched:
                relaxed_notes.append("Relaxed spice filter while keeping safety rules")

        if not matched:
            if filters.min_protein_g is not None:
                sorted_prot = sorted(pool, key=lambda c: -int(c["protein_g"]))
                matched = sorted_prot[: max(1, min(6, len(sorted_prot)))]
                relaxed_notes.append("Picked top protein dishes available safely")
            elif filters.max_calories is not None:
                sorted_cal = sorted(pool, key=lambda c: int(c["calories"]))
                matched = sorted_cal[: max(1, min(6, len(sorted_cal)))]
                relaxed_notes.append("Picked lowest calorie dishes available safely")
            else:
                matched = list(pool)

        # Fetch restaurant coordinates once for accurate route ETA
        rest_ids = {c["restaurant_id"] for c in matched}
        rest_coords_map = _get_restaurant_coords_map(rest_ids)

        # Build scored baskets per matched candidate (single dish or 2x when closer to target_price)
        best_choice: dict[str, Any] | None = None
        target_budget = filters.target_price
        hard_max = filters.max_price
        prefer_fastest = bool(filters.prefer_fastest or filters.max_delivery_time_mins is not None)
        has_explicit_criteria = bool(
            filters.min_protein_g is not None
            or filters.max_calories is not None
            or filters.spice_level is not None
            or filters.target_price is not None
            or filters.max_price is not None
            or filters.cuisines
            or filters.search_query
            or filters.prefer_fastest
            or filters.dietary_tags
            or filters.min_rating is not None
        )

        for c in matched:
            rid = c["restaurant_id"]
            r_lat, r_lng = rest_coords_map.get(rid, (float(addr["lat"]), float(addr["lng"])))
            route_est = estimate_route(r_lat, r_lng, float(addr["lat"]), float(addr["lng"]))
            eta_mins = int(c["delivery_time_mins"])
            dist_km = float(route_est.distance_km or c["distance_km"])

            qty_options = [1]
            if target_budget is not None and c["price"] > 0 and c["price"] <= int(target_budget * 0.62) and c["available_stock"] >= 2:
                qty_options.append(2)

            for qty in qty_options:
                subtotal = int(c["price"]) * qty
                if hard_max is not None and qty > 1 and subtotal > hard_max:
                    continue

                score = 0.0
                reasons: list[str] = []

                # 1. Explicit Nutrition / Macro Criteria (primary weight)
                if filters.min_protein_g is not None or filters.sort_by == "protein_high":
                    prot_target = filters.min_protein_g or 18
                    if int(c["protein_g"]) >= prot_target:
                        score += 45.0 + float(c["protein_g"]) * 1.6
                    else:
                        score -= 50.0
                    reasons.append(f"High protein ({int(c['protein_g'])}g)")

                if filters.max_calories is not None or filters.sort_by == "calories_low":
                    score += 38.0 + max(0.0, (600 - int(c["calories"])) * 0.08)
                    reasons.append(f"{int(c['calories'])} kcal (within limit)")

                # 2. Cuisine / Search Query / Dietary Tags / Rating
                if filters.cuisines:
                    cuis_blob = " ".join(c["cuisines"]).lower()
                    if any(req.lower() in cuis_blob for req in filters.cuisines):
                        score += 35.0
                        reasons.append(f"{filters.cuisines[0]} cuisine")
                if filters.search_query:
                    score += 35.0
                    reasons.append(f'Matches "{filters.search_query}"')
                if filters.dietary_tags:
                    score += 30.0
                if filters.min_rating is not None and float(c["rating"]) >= filters.min_rating:
                    score += 25.0
                    reasons.append(f"Rated {float(c['rating']):.1f}★")

                # 3. Spice match
                spice_up = str(c["spice_level"]).upper()
                if filters.spice_level == "Spicy" and spice_up in ("HOT", "SPICY"):
                    score += 36.0
                    reasons.append("Spicy match")
                elif filters.spice_level and spice_up == filters.spice_level.upper():
                    score += 30.0
                    reasons.append(f"{filters.spice_level} spice match")
                elif not has_explicit_criteria and spice_up == ctx.spice_level.upper():
                    score += 8.0
                    reasons.append(f"Matches your {ctx.spice_level.lower()} spice preference")
                elif spice_up == ctx.spice_level.upper():
                    score += 4.0

                # 4. Budget closeness
                if target_budget is not None:
                    diff = abs(subtotal - target_budget)
                    score += max(0.0, 28.0 - (diff * 0.14))
                    reasons.append(f"₹{subtotal} near your ~₹{target_budget} budget")
                elif hard_max is not None:
                    if subtotal <= hard_max:
                        score += 20.0
                        reasons.append(f"Within ₹{hard_max} budget")
                    else:
                        score -= min(25.0, (subtotal - hard_max) * 0.25)

                # 5. Fastest deliverable restaurant priority (dominant when user asks for fast)
                if prefer_fastest:
                    score += (60 - eta_mins) * 3.0 - dist_km * 2.0
                    reasons.append(f"Fastest delivery (~{eta_mins} mins)")
                else:
                    score += max(0.0, (45 - eta_mins) * 0.6)

                # 6. User order history & favourite preferences (tie-breaker when explicit criteria present)
                hist_rest_cnt = ctx.restaurant_order_counts.get(rid, 0)
                hist_dish_cnt = ctx.dish_order_counts.get(c["dish_id"], 0)
                if hist_rest_cnt > 0:
                    score += (
                        min(10.0, 4.0 + hist_rest_cnt * 1.5)
                        if has_explicit_criteria
                        else min(24.0, 12.0 + hist_rest_cnt * 4.0)
                    )
                    reasons.append(
                        f"Ordered {hist_rest_cnt}× before from {c['restaurant_name']}"
                    )
                if hist_dish_cnt > 0:
                    score += (
                        min(5.0, 2.0 + hist_dish_cnt)
                        if has_explicit_criteria
                        else min(12.0, 6.0 + hist_dish_cnt * 2.0)
                    )
                if rid in ctx.favourite_restaurant_ids:
                    score += 7.0 if has_explicit_criteria else 18.0
                    reasons.append("Favourite restaurant")
                cuisine_hist = sum(ctx.cuisine_counts.get(tag, 0) for tag in c["cuisines"])
                if cuisine_hist > 0:
                    score += (
                        min(3.0, float(cuisine_hist))
                        if has_explicit_criteria
                        else min(10.0, cuisine_hist * 2.5)
                    )
                    if hist_rest_cnt == 0:
                        reasons.append("Matches your cuisine history")

                # 7. Diet preference & rating quality
                pref = ctx.diet_preference.lower()
                if pref in ("veg", "vegetarian"):
                    score += 14.0 if c["is_veg"] else -35.0
                elif pref == "vegan" and any(t.lower() == "vegan" for t in c["dietary_tags"]):
                    score += 16.0
                elif "protein" in pref and c["protein_g"] >= 18:
                    score += 10.0

                score += float(c["rating"]) * 3.0 + (4.0 if c["is_bestseller"] else 0.0)
                if c["has_allergen_warning"]:
                    score -= 60.0

                if best_choice is None or score > best_choice["score"]:
                    best_choice = {
                        "score": score,
                        "candidate": c,
                        "qty": qty,
                        "subtotal": subtotal,
                        "eta_mins": eta_mins,
                        "dist_km": dist_km,
                        "reasons": reasons[:4] + relaxed_notes[:1],
                    }

        assert best_choice is not None
        picked = best_choice["candidate"]
        qty = best_choice["qty"]
        selected_rest_id = picked["restaurant_id"]
        rest_name = picked["restaurant_name"]
        rest_locality = picked["restaurant_locality"]
        eta_mins = best_choice["eta_mins"]
        item_total = best_choice["subtotal"]
        selected_items = [
            {
                "menu_item_id": picked["dish_id"],
                "name": picked["dish_name"],
                "price": int(picked["price"]),
                "quantity": qty,
                "is_veg": bool(picked["is_veg"]),
                "spice_level": picked["spice_level"],
                "protein_g": int(picked["protein_g"]),
                "calories": int(picked["calories"]),
            }
        ]
        bill, applied_code, _ = compute_bill(item_total, coupon_code, 0)
        reasons = best_choice["reasons"]

    total_protein = sum(int(it.get("protein_g") or 0) * int(it["quantity"]) for it in selected_items)
    total_calories = sum(int(it.get("calories") or 0) * int(it["quantity"]) for it in selected_items)
    item_summary = ", ".join(f"{it['quantity']}× {it['name']} (₹{it['price'] * it['quantity']})" for it in selected_items)
    details = [
        GeniePendingActionDetail(label="Restaurant", value=f"{rest_name} ({rest_locality})", highlight=True),
        GeniePendingActionDetail(label="Items", value=item_summary),
        GeniePendingActionDetail(
            label="Nutrition",
            value=f"{total_protein}g protein · {total_calories} kcal",
            highlight=bool(filters.min_protein_g is not None or filters.max_calories is not None),
        ),
        GeniePendingActionDetail(
            label="Estimated Delivery",
            value=f"{eta_mins} mins" + (" · Fastest match" if (filters.prefer_fastest or filters.max_delivery_time_mins) else ""),
            highlight=bool(filters.prefer_fastest or filters.max_delivery_time_mins),
        ),
        GeniePendingActionDetail(
            label="Total Payable",
            value=f"₹{bill.grand_total} (Items ₹{bill.item_total} + GST ₹{bill.tax_amount} + Delivery ₹{bill.delivery_fee})",
            highlight=True,
        ),
        GeniePendingActionDetail(label="Delivery Address", value=_format_address_line(addr)),
        GeniePendingActionDetail(label="Payment Method", value=payment_method),
    ]
    if applied_code:
        details.append(GeniePendingActionDetail(label="Coupon Applied", value=f"{applied_code} (−₹{bill.discount_amount})"))

    pending = create_pending_action(
        user_id=user_id,
        action_type="place_smart_order",
        tool_name="place_order",
        title="Confirm Smart Order",
        summary=f"Order {item_summary} from {rest_name} (~{eta_mins} mins) for ₹{bill.grand_total}?",
        payload={
            "restaurant_id": selected_rest_id,
            "restaurant_name": rest_name,
            "items": selected_items,
            "address_id": str(addr["id"]),
            "payment_method": payment_method,
            "coupon_code": applied_code,
            "eta_mins": eta_mins,
            "estimated_total": bill.grand_total,
        },
        details=details,
        selection_reasons=reasons,
        approve_label=f"Approve & Order ₹{bill.grand_total}",
        reject_label="Decline",
    )

    protein_note = f", {total_protein}g protein" if filters.min_protein_g is not None else ""
    reply = (
        f"I picked {item_summary} from {rest_name} (~{eta_mins} mins delivery{protein_note}, total ₹{bill.grand_total}) "
        f"based on your criteria, preferences, and order history. "
        "Please approve below (or reply \"Yes\") before I place this order."
    )
    return ActionProposalOutcome(
        reply=reply,
        tool_used="place_order",
        requires_confirmation=True,
        pending_action=pending,
        follow_up_suggestions=["Yes, go ahead", "No, cancel"],
    )


def _get_restaurant_coords(restaurant_id: str) -> tuple[float, float]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT lat, lng FROM restaurants WHERE id = ?", (restaurant_id,)
        ).fetchone()
    if row is None:
        return (12.9716, 77.6412)
    return (float(row["lat"]), float(row["lng"]))


def _get_restaurant_coords_map(restaurant_ids: set[str]) -> dict[str, tuple[float, float]]:
    if not restaurant_ids:
        return {}
    placeholders = ",".join("?" for _ in restaurant_ids)
    with get_connection() as conn:
        rows = conn.execute(
            f"SELECT id, lat, lng FROM restaurants WHERE id IN ({placeholders})",
            tuple(restaurant_ids),
        ).fetchall()
    return {str(r["id"]): (float(r["lat"]), float(r["lng"])) for r in rows}


def all_candidates_by_id(candidates: list[dict[str, Any]], dish_id: str) -> dict[str, Any]:
    for c in candidates:
        if c["dish_id"] == dish_id:
            return c
    return {}


# ---------------------------------------------------------------------------
# 2. Food Review Detection & AI Enhancement (`submit_review`)
# ---------------------------------------------------------------------------

def is_review_feedback_intent(lower: str) -> bool:
    if any(p in lower for p in ("report order issue", "report an issue", "file a complaint", "request a refund", "want a refund")):
        return False
    if is_smart_order_intent(lower):
        return False
    review_phrases = (
        "spoilt",
        "spoiled",
        "rotten",
        "stale",
        "inedible",
        "tastes bad",
        "taste bad",
        "tasted bad",
        "tasted awful",
        "tastes awful",
        "tastes terrible",
        "bad food",
        "bad taste",
        "food was bad",
        "food was cold",
        "food was stale",
        "food was oily",
        "food was salty",
        "too salty",
        "too oily",
        "too spicy",
        "undercooked",
        "overcooked",
        "burnt",
        "cold food",
        "leave a review",
        "write a review",
        "add a review",
        "post a review",
        "submit a review",
        "rate my order",
        "review my order",
        "food review",
        "give it ",
    )
    if any(p in lower for p in review_phrases):
        return True
    if re.search(r"\b(?:ordered|my order|last order|order was)\b", lower) and re.search(
        r"\b(?:delicious|amazing|awesome|loved|tasty|fresh|crispy|worst|horrible|bad|awful|terrible|cold|salty|soggy|late|excellent|fantastic|yummy|bland)\b",
        lower,
    ):
        return True
    return False


def _infer_review_rating(lower: str) -> int:
    explicit = re.search(r"\b([1-5])\s*(?:/\s*5|stars?|out of 5)\b", lower)
    if explicit:
        return int(explicit.group(1))
    if any(k in lower for k in ("spoilt", "spoiled", "rotten", "inedible", "worst", "disgusting", "food poisoning", "awful", "horrible", "terrible")):
        return 1
    if any(k in lower for k in ("tastes bad", "taste bad", "tasted bad", "bad taste", "stale", "undercooked", "burnt", "soggy", "cold", "too salty", "too oily", "disappointed", "poor")):
        return 2
    if any(k in lower for k in ("average", "okay", "ok ok", "decent", "mediocre", "nothing special")):
        return 3
    if any(k in lower for k in ("amazing", "excellent", "fantastic", "loved", "best", "outstanding", "perfect", "10/10")):
        return 5
    if any(k in lower for k in ("good", "tasty", "delicious", "fresh", "yummy", "nice", "crispy", "great")):
        return 4
    return 3


def _deterministic_enhance_review(
    *, raw_text: str, rating: int, dish_name: str, restaurant_name: str
) -> str:
    lower = raw_text.lower()
    if rating == 1:
        issues: list[str] = []
        if "spoilt" in lower or "spoiled" in lower or "rotten" in lower:
            issues.append("appeared spoilt upon arrival")
        if "bad" in lower or "awful" in lower or "horrible" in lower or "terrible" in lower:
            issues.append("did not taste fresh or acceptable")
        if "cold" in lower:
            issues.append("arrived cold")
        issue_text = " and ".join(issues) if issues else "had serious quality issues"
        return (
            f"Very disappointed with {dish_name} from {restaurant_name}. "
            f"The food {issue_text} and was not up to edible quality standards. "
            "Please review kitchen freshness checks and packaging before dispatch."
        )
    if rating == 2:
        facets: list[str] = []
        if "cold" in lower:
            facets.append("arrived cold")
        if "salty" in lower:
            facets.append("was overly salty")
        if "oily" in lower:
            facets.append("felt too oily")
        if "stale" in lower:
            facets.append("did not taste freshly prepared")
        if "soggy" in lower:
            facets.append("lost its crispness")
        if "bad" in lower:
            facets.append("had a disappointing taste")
        facet_text = ", ".join(facets) if facets else "fell short of expectations on taste and quality"
        return (
            f"The {dish_name} I ordered from {restaurant_name} {facet_text}. "
            "Hoping the kitchen improves seasoning, freshness, and temperature consistency on future orders."
        )
    if rating == 3:
        return (
            f"My {dish_name} from {restaurant_name} was decent overall, though there is room for improvement in flavour and presentation."
        )
    if rating == 4:
        return (
            f"Enjoyed the {dish_name} from {restaurant_name}. Good flavour and satisfying preparation — would happily order again."
        )
    return (
        f"Excellent {dish_name} from {restaurant_name}! Fresh, flavourful, and very well prepared. Highly recommended."
    )


def enhance_food_review(
    *, raw_text: str, dish_name: str, restaurant_name: str
) -> tuple[int, str, str, str, bool]:
    """Return `(rating, enhanced_comment, provider_used, model_used, fallback_triggered)`."""
    inferred_rating = _infer_review_rating(raw_text.lower())
    user_prompt = json.dumps(
        {
            "dish_name": dish_name,
            "restaurant_name": restaurant_name,
            "inferred_rating_hint": inferred_rating,
            "raw_customer_feedback": raw_text,
        },
        ensure_ascii=False,
    )
    decision, fallback_triggered, _errors = generate_genie_llm_decision(
        GENIE_REVIEW_SYSTEM_PROMPT, user_prompt
    )
    if decision is not None:
        raw_comment = decision.payload.get("enhanced_comment")
        raw_rating = decision.payload.get("rating")
        if isinstance(raw_comment, str) and len(raw_comment.strip()) >= 12:
            final_rating = inferred_rating
            if isinstance(raw_rating, int) and 1 <= raw_rating <= 5:
                final_rating = raw_rating
            return (
                final_rating,
                raw_comment.strip()[:600],
                decision.provider,
                decision.model,
                fallback_triggered,
            )

    enhanced = _deterministic_enhance_review(
        raw_text=raw_text,
        rating=inferred_rating,
        dish_name=dish_name,
        restaurant_name=restaurant_name,
    )
    return (
        inferred_rating,
        enhanced,
        "local_fallback",
        "deterministic-review-enhancer",
        True,
    )


def propose_submit_review(*, user_id: str, text: str) -> ActionProposalOutcome:
    order = _resolve_best_order_for_feedback(user_id, text)
    if order is None:
        return ActionProposalOutcome(
            reply="I couldn't find any past orders on your account to attach a food review to. Once you place an order, I can polish and post your review.",
            tool_used="submit_review",
        )
    dish = _pick_feedback_dish(order, text)
    dish_name = str(dish.get("name") or "Ordered meal")
    menu_item_id = str(dish["menu_item_id"]) if dish.get("menu_item_id") else None
    rest_id = str(order["restaurant_id"])
    rest_name = str(order["restaurant_name"])

    rating, enhanced_comment, provider_used, model_used, fallback_triggered = (
        enhance_food_review(
            raw_text=text, dish_name=dish_name, restaurant_name=rest_name
        )
    )
    editable = GenieEditableReviewPreview(
        rating=rating,
        original_comment=text,
        enhanced_comment=enhanced_comment,
        dish_highlight=dish_name,
        restaurant_name=rest_name,
    )
    details = [
        GeniePendingActionDetail(label="Order", value=f"{order['id']} · {rest_name}"),
        GeniePendingActionDetail(label="Dish", value=dish_name, highlight=True),
        GeniePendingActionDetail(label="Rating", value=f"{rating} / 5 stars", highlight=rating <= 2),
    ]
    pending = create_pending_action(
        user_id=user_id,
        action_type="submit_review",
        tool_name="submit_review",
        title="Approve Enhanced Food Review",
        summary=f"Post this {rating}-star review for {dish_name} at {rest_name}?",
        payload={
            "order_id": str(order["id"]),
            "restaurant_id": rest_id,
            "restaurant_name": rest_name,
            "menu_item_id": menu_item_id,
            "dish_highlight": dish_name,
            "rating": rating,
            "comment": enhanced_comment,
            "raw_comment": text,
        },
        details=details,
        editable_review=editable,
        approve_label="Approve & Post Review",
        reject_label="Discard",
    )
    return ActionProposalOutcome(
        reply=(
            f"I'm sorry you had this experience with {dish_name} from {rest_name}. "
            if rating <= 2
            else f"Thanks for sharing feedback on {dish_name} from {rest_name}! "
        )
        + "I enhanced your feedback into a clear food review. Please review/edit it and approve before I post it.",
        tool_used="submit_review",
        requires_confirmation=True,
        pending_action=pending,
        follow_up_suggestions=["Yes, post review", "No, discard"],
        provider_used=provider_used,
        model_used=model_used,
        fallback_triggered=fallback_triggered,
    )


# ---------------------------------------------------------------------------
# 3. Remaining Permission-Gated Platform Actions
# ---------------------------------------------------------------------------

def propose_place_cart_order(*, user_id: str, text: str) -> ActionProposalOutcome:
    cart = get_cart_state(user_id)
    if not cart.items or not cart.restaurant_id:
        return ActionProposalOutcome(
            reply="Your cart is empty, so I can't place an order yet. Ask me to recommend or smart-order something tasty!",
            tool_used="place_order",
        )
    addr = _get_default_address(user_id)
    if addr is None:
        return ActionProposalOutcome(
            reply="Please add a delivery address in Profile or Cart before placing an order.",
            tool_used="place_order",
            action_cards=[
                {
                    "type": "profile",
                    "id": "addr",
                    "title": "Add Delivery Address",
                    "subtitle": "Open Profile",
                    "href": "/profile",
                }
            ],
        )
    payment_method = _extract_payment_method(text.lower())
    item_summary = ", ".join(f"{i.quantity}× {i.name}" for i in cart.items)
    pending = create_pending_action(
        user_id=user_id,
        action_type="place_cart_order",
        tool_name="place_order",
        title="Confirm Cart Order",
        summary=f"Place order from {cart.restaurant_name} for ₹{cart.bill.grand_total}?",
        payload={
            "address_id": str(addr["id"]),
            "payment_method": payment_method,
            "restaurant_name": cart.restaurant_name or "",
        },
        details=[
            GeniePendingActionDetail(label="Restaurant", value=cart.restaurant_name or ""),
            GeniePendingActionDetail(label="Items", value=item_summary),
            GeniePendingActionDetail(label="Total Payable", value=f"₹{cart.bill.grand_total}", highlight=True),
            GeniePendingActionDetail(label="Delivery Address", value=_format_address_line(addr)),
            GeniePendingActionDetail(label="Payment Method", value=payment_method),
        ],
        approve_label=f"Approve & Place Order ₹{cart.bill.grand_total}",
        reject_label="Decline",
    )
    return ActionProposalOutcome(
        reply=f"Ready to place your cart order ({item_summary} from {cart.restaurant_name}, total ₹{cart.bill.grand_total}). Please approve to confirm.",
        tool_used="place_order",
        requires_confirmation=True,
        pending_action=pending,
        follow_up_suggestions=["Yes, go ahead", "No, cancel"],
    )


def propose_add_to_cart(
    *, user_id: str, text: str, memory: GenieMemoryState
) -> ActionProposalOutcome:
    lower = text.lower()
    cleaned = re.sub(r"\b(add|to|my|cart|please|some|a|an)\b", " ", lower).strip()
    qty = _extract_quantity(lower)

    with get_connection() as conn:
        items = conn.execute(
            """
            SELECT m.id, m.restaurant_id, m.name, m.price, m.ingredients_json, m.allergens_json,
                   m.stock_quantity, r.name AS restaurant_name
            FROM menu_items m
            JOIN restaurants r ON r.id = m.restaurant_id
            WHERE m.is_available = 1 AND m.stock_quantity > 0 AND m.manual_out_of_stock = 0 AND r.is_open = 1
            """
        ).fetchall()

    best = None
    if memory.last_recommended_dish_ids and re.search(r"\b(?:first|1st|that|it|this|top)\b", lower):
        target_id = memory.last_recommended_dish_ids[0]
        best = next((it for it in items if str(it["id"]) == target_id), None)
    if best is None:
        for it in items:
            if str(it["name"]).lower() in lower or (
                cleaned
                and all(tok in str(it["name"]).lower() for tok in cleaned.split() if len(tok) > 2)
            ):
                best = it
                break
    if best is None:
        for it in items:
            if any(tok in str(it["name"]).lower() for tok in cleaned.split() if len(tok) > 3):
                best = it
                break
    if best is None:
        return ActionProposalOutcome(
            reply="I couldn't find an exact in-stock dish match for that. Try 'Add crispy ghee podi dosa' or 'Add burrata margherita'.",
            tool_used="add_to_cart",
        )

    cart = get_cart_state(user_id)
    will_replace = bool(cart.restaurant_id and cart.items and cart.restaurant_id != best["restaurant_id"])
    matched_warnings = (
        match_dish_allergens(
            json.loads(best["ingredients_json"] or "[]"),
            json.loads(best["allergens_json"] or "[]"),
            [],
            memory.exclude_allergens,
        )
        if memory.exclude_allergens
        else []
    )
    qty = min(qty, max(1, int(best["stock_quantity"] or 1)))
    details = [
        GeniePendingActionDetail(label="Dish", value=f"{qty}× {best['name']}", highlight=True),
        GeniePendingActionDetail(label="Restaurant", value=str(best["restaurant_name"])),
        GeniePendingActionDetail(label="Item Price", value=f"₹{int(best['price']) * qty}"),
    ]
    if will_replace:
        details.append(
            GeniePendingActionDetail(
                label="Cart Notice",
                value=f"Replaces existing cart from {cart.restaurant_name}",
                highlight=True,
            )
        )
    if matched_warnings:
        details.append(
            GeniePendingActionDetail(
                label="Allergen Warning",
                value=", ".join(matched_warnings),
                highlight=True,
            )
        )
    pending = create_pending_action(
        user_id=user_id,
        action_type="add_to_cart",
        tool_name="add_to_cart",
        title="Confirm Add to Cart",
        summary=f"Add {qty}× {best['name']} (₹{int(best['price']) * qty}) from {best['restaurant_name']}?",
        payload={
            "menu_item_id": str(best["id"]),
            "name": str(best["name"]),
            "quantity": qty,
            "replace_restaurant": will_replace,
            "allergen_warnings": matched_warnings,
        },
        details=details,
        approve_label="Approve & Add to Cart",
        reject_label="Decline",
    )
    warning_note = (
        f" Note: matches your avoided allergen(s): {', '.join(matched_warnings)}."
        if matched_warnings
        else ""
    )
    return ActionProposalOutcome(
        reply=f"I'm ready to add {qty}× {best['name']} (₹{int(best['price']) * qty}) from {best['restaurant_name']} to your cart.{warning_note} Please approve to proceed.",
        tool_used="add_to_cart",
        requires_confirmation=True,
        pending_action=pending,
        follow_up_suggestions=["Yes, add it", "No, cancel"],
    )


def propose_manage_cart_options(*, user_id: str, text: str) -> ActionProposalOutcome:
    lower = text.lower()
    cart = get_cart_state(user_id)
    if not cart.items:
        return ActionProposalOutcome(
            reply="Your cart is empty right now. Add a dish first before applying coupons, tips, or cooking instructions.",
            tool_used="manage_cart_options",
        )

    updates: dict[str, Any] = {}
    details: list[GeniePendingActionDetail] = []
    if "coupon" in lower or _extract_coupon_code(text):
        explicit_code = _extract_coupon_code(text)
        best_code = None
        best_discount = -1
        if explicit_code:
            bill_try, applied, err = compute_bill(cart.bill.item_total, explicit_code, cart.tip_amount)
            if not applied:
                return ActionProposalOutcome(
                    reply=err or f"Coupon {explicit_code} can't be applied to your current cart.",
                    tool_used="manage_cart_options",
                )
            best_code = applied
            best_discount = bill_try.discount_amount
        else:
            for code in COUPONS:
                bill_try, applied, _ = compute_bill(cart.bill.item_total, code, cart.tip_amount)
                if applied and bill_try.discount_amount > best_discount:
                    best_code = applied
                    best_discount = bill_try.discount_amount
        if not best_code:
            return ActionProposalOutcome(
                reply="None of the available coupons qualify for your current cart subtotal yet (minimum ₹149).",
                tool_used="manage_cart_options",
            )
        new_bill, _, _ = compute_bill(cart.bill.item_total, best_code, cart.tip_amount)
        updates["coupon_code"] = best_code
        details.append(GeniePendingActionDetail(label="Coupon", value=f"{best_code} (saves ₹{best_discount})", highlight=True))
        details.append(GeniePendingActionDetail(label="New Total", value=f"₹{cart.bill.grand_total} → ₹{new_bill.grand_total}", highlight=True))

    tip_match = re.search(r"(?:tip|add)\s*(?:of\s*)?(?:₹|rs\.?|inr)?\s*(\d{1,3})\s*(?:tip)?", lower)
    if "tip" in lower and tip_match:
        tip_amt = min(500, max(0, int(tip_match.group(1))))
        updates["tip_amount"] = tip_amt
        details.append(GeniePendingActionDetail(label="Delivery Tip", value=f"₹{tip_amt}", highlight=True))

    if "no cutlery" in lower or "without cutlery" in lower or "opt out of cutlery" in lower:
        updates["opt_out_cutlery"] = True
        details.append(GeniePendingActionDetail(label="Cutlery", value="Opt out of cutlery"))
    elif "include cutlery" in lower or "need cutlery" in lower:
        updates["opt_out_cutlery"] = False
        details.append(GeniePendingActionDetail(label="Cutlery", value="Include cutlery"))

    instr_match = re.search(r"(?:cooking\s+instructions?|instructions?|note)\s*[:\-]\s*(.+)$", text, flags=re.IGNORECASE)
    if instr_match:
        note = instr_match.group(1).strip()[:250]
        updates["cooking_instructions"] = note
        details.append(GeniePendingActionDetail(label="Kitchen Note", value=note))

    if not updates:
        return ActionProposalOutcome(
            reply="Tell me which coupon (TWIGGY50, HERB20, FREEDEL), tip amount, cutlery preference, or cooking note to apply.",
            tool_used="manage_cart_options",
        )

    pending = create_pending_action(
        user_id=user_id,
        action_type="manage_cart_options",
        tool_name="manage_cart_options",
        title="Confirm Cart Update",
        summary="Apply these updates to your cart?",
        payload=updates,
        details=details,
        approve_label="Approve Cart Update",
        reject_label="Decline",
    )
    return ActionProposalOutcome(
        reply="I've prepared your cart update. Please approve below to apply it.",
        tool_used="manage_cart_options",
        requires_confirmation=True,
        pending_action=pending,
        follow_up_suggestions=["Yes, apply it", "No, cancel"],
    )


def propose_clear_cart(*, user_id: str) -> ActionProposalOutcome:
    cart = get_cart_state(user_id)
    if not cart.items:
        return ActionProposalOutcome(
            reply="Your cart is already empty.",
            tool_used="clear_cart",
        )
    summary = ", ".join(f"{i.quantity}× {i.name}" for i in cart.items)
    pending = create_pending_action(
        user_id=user_id,
        action_type="clear_cart",
        tool_name="clear_cart",
        title="Confirm Clear Cart",
        summary=f"Remove all {cart.item_count} item(s) from {cart.restaurant_name}?",
        payload={"item_count": cart.item_count},
        details=[
            GeniePendingActionDetail(label="Restaurant", value=cart.restaurant_name or ""),
            GeniePendingActionDetail(label="Items to remove", value=summary),
            GeniePendingActionDetail(label="Current Total", value=f"₹{cart.bill.grand_total}"),
        ],
        approve_label="Approve & Clear Cart",
        reject_label="Keep Cart",
    )
    return ActionProposalOutcome(
        reply=f"Are you sure you want me to clear your cart ({summary})? Please approve below.",
        tool_used="clear_cart",
        requires_confirmation=True,
        pending_action=pending,
        follow_up_suggestions=["Yes, clear cart", "No, keep it"],
    )


def propose_reorder_past_order(*, user_id: str, text: str) -> ActionProposalOutcome:
    order = _resolve_best_order_for_feedback(user_id, text)
    if order is None:
        return ActionProposalOutcome(
            reply="You don't have any past orders to reorder yet.",
            tool_used="reorder_past_order",
        )
    items = json.loads(order["items_snapshot_json"] or "[]")
    if not items:
        return ActionProposalOutcome(
            reply="That past order has no items available to reorder.",
            tool_used="reorder_past_order",
        )
    summary = ", ".join(f"{i.get('quantity', 1)}× {i.get('name', 'Item')}" for i in items)
    pending = create_pending_action(
        user_id=user_id,
        action_type="reorder_past_order",
        tool_name="reorder_past_order",
        title="Confirm Reorder",
        summary=f"Load past order {order['id']} from {order['restaurant_name']} into your cart?",
        payload={
            "order_id": str(order["id"]),
            "restaurant_name": str(order["restaurant_name"]),
            "items": [
                {
                    "menu_item_id": str(i["menu_item_id"]),
                    "quantity": int(i.get("quantity") or 1),
                    "allergen_note": str(i.get("allergen_note") or ""),
                    "name": str(i.get("name") or ""),
                }
                for i in items
                if i.get("menu_item_id")
            ],
        },
        details=[
            GeniePendingActionDetail(label="Past Order", value=str(order["id"])),
            GeniePendingActionDetail(label="Restaurant", value=str(order["restaurant_name"])),
            GeniePendingActionDetail(label="Items", value=summary, highlight=True),
            GeniePendingActionDetail(label="Previous Total", value=f"₹{order['grand_total']}"),
        ],
        approve_label="Approve & Load Cart",
        reject_label="Decline",
    )
    return ActionProposalOutcome(
        reply=f"Ready to reorder {summary} from {order['restaurant_name']} into your cart (replaces any current cart items). Please approve below.",
        tool_used="reorder_past_order",
        requires_confirmation=True,
        pending_action=pending,
        follow_up_suggestions=["Yes, reorder", "No, cancel"],
    )


def propose_cancel_order(*, user_id: str) -> ActionProposalOutcome:
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT o.id, o.status, o.grand_total, r.name AS restaurant_name
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            WHERE o.user_id = ? AND o.status IN ('CONFIRMED', 'PREPARING')
            ORDER BY o.placed_at DESC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
    if row is None:
        return ActionProposalOutcome(
            reply="You don't have any cancellable orders right now. Orders can only be cancelled before pickup.",
            tool_used="cancel_order",
        )
    pending = create_pending_action(
        user_id=user_id,
        action_type="cancel_order",
        tool_name="cancel_order",
        title="Confirm Order Cancellation",
        summary=f"Cancel order {row['id']} from {row['restaurant_name']} (₹{row['grand_total']})?",
        payload={"order_id": str(row["id"]), "restaurant_name": str(row["restaurant_name"])},
        details=[
            GeniePendingActionDetail(label="Order ID", value=str(row["id"]), highlight=True),
            GeniePendingActionDetail(label="Restaurant", value=str(row["restaurant_name"])),
            GeniePendingActionDetail(label="Current Status", value=str(row["status"]).replace("_", " ")),
            GeniePendingActionDetail(label="Order Total", value=f"₹{row['grand_total']}"),
        ],
        approve_label="Approve Cancellation",
        reject_label="Keep Order",
    )
    return ActionProposalOutcome(
        reply=f"Please confirm if you'd like me to cancel order {row['id']} from {row['restaurant_name']} (₹{row['grand_total']}).",
        tool_used="cancel_order",
        requires_confirmation=True,
        pending_action=pending,
        follow_up_suggestions=["Yes, cancel order", "No, keep order"],
    )


def propose_report_order_issue(*, user_id: str, text: str) -> ActionProposalOutcome:
    order = _resolve_best_order_for_feedback(user_id, text)
    if order is None:
        return ActionProposalOutcome(
            reply="I couldn't find any orders on your account to report an issue for.",
            tool_used="report_order_issue",
        )
    lower = text.lower()
    if any(k in lower for k in ("unsafe", "poison", "contaminated", "insect", "hair in food", "foreign object", "sick after")):
        category = "UNSAFE_FOOD"
        resolution = "REFUND"
    elif "missing" in lower:
        category = "MISSING_ITEM"
        resolution = "REFUND"
    elif "damaged" in lower or "spill" in lower or "leak" in lower or "packaging" in lower:
        category = "DAMAGED_PACKAGING"
        resolution = "REFUND"
    elif "wrong" in lower:
        category = "WRONG_ORDER"
        resolution = "REPLACEMENT"
    elif "late" in lower or "delay" in lower:
        category = "LATE_DELIVERY"
        resolution = "QUALITY_AUDIT"
    elif any(k in lower for k in ("spoilt", "spoiled", "bad", "rotten", "stale", "quality", "refund")):
        category = "FOOD_QUALITY"
        resolution = "REFUND"
    else:
        category = "OTHER"
        resolution = "QUALITY_AUDIT"

    if "replace" in lower or "replacement" in lower:
        resolution = "REPLACEMENT"
    elif "refund" in lower:
        resolution = "REFUND"

    description = (
        f"Customer reported {category.replace('_', ' ').lower()} issue for order {order['id']} "
        f"from {order['restaurant_name']}: {text.strip()[:350]}"
    )
    from app.modules.refunds.service import evaluate_order_resolution_eligibility
    eligibility = evaluate_order_resolution_eligibility(
        str(order["id"]),
        owner_user_id=user_id,
        issue_category=category,
    )
    details = [
        GeniePendingActionDetail(label="Order ID", value=f"{order['id']} · {order['restaurant_name']}"),
        GeniePendingActionDetail(label="Category", value=category.replace("_", " ").title(), highlight=True),
        GeniePendingActionDetail(label="Resolution", value=resolution.replace("_", " ").title(), highlight=True),
        GeniePendingActionDetail(
            label="Proposed refund",
            value=f"₹{eligibility.proposed_refund_amount_paise / 100:.2f} → {eligibility.proposed_destination}"
            if eligibility.proposed_refund_amount_paise > 0
            else "Reviewed by support agent",
        ),
        GeniePendingActionDetail(
            label="CRM handoff",
            value="Escalates to human CRM agent" + (" (Priority)" if category == "UNSAFE_FOOD" else ""),
        ),
        GeniePendingActionDetail(label="Summary", value=description[:180]),
    ]
    pending = create_pending_action(
        user_id=user_id,
        action_type="report_order_issue",
        tool_name="report_order_issue",
        title="Confirm Support Ticket & Escalation",
        summary=f"File a {category.replace('_', ' ').lower()} ticket requesting {resolution.replace('_', ' ').lower()}?",
        payload={
            "order_id": str(order["id"]),
            "restaurant_id": str(order["restaurant_id"]),
            "restaurant_name": str(order["restaurant_name"]),
            "issue_category": category,
            "requested_resolution": resolution,
            "description": description,
            "raw_message": text,
            "evidence": {"source": "genie_chat", "reported_text": text.strip()[:400]},
        },
        details=details,
        approve_label="Approve & Submit Ticket",
        reject_label="Decline",
    )
    return ActionProposalOutcome(
        reply=f"I've drafted a support ticket for order {order['id']} ({category.replace('_', ' ').lower()}, requesting {resolution.replace('_', ' ').lower()}). Please approve to submit it.",
        tool_used="report_order_issue",
        requires_confirmation=True,
        pending_action=pending,
        follow_up_suggestions=["Yes, submit ticket", "No, cancel"],
    )


def propose_update_profile_preferences(
    *, user_id: str, text: str
) -> ActionProposalOutcome | None:
    """Match EXPLICIT account profile mutation commands (not conversational memory statements)."""
    lower = text.lower()
    updates: dict[str, Any] = {}
    details: list[GeniePendingActionDetail] = []

    # 1. Add/remove favourite restaurant
    if any(k in lower for k in ("favourite", "favorite")):
        with get_connection() as conn:
            rests = conn.execute("SELECT id, name FROM restaurants").fetchall()
        matched_rest = next(
            (r for r in rests if str(r["name"]).lower() in lower),
            None,
        )
        if matched_rest is None:
            for r in rests:
                if any(tok in lower for tok in str(r["name"]).lower().split() if len(tok) > 4):
                    matched_rest = r
                    break
        if matched_rest is not None:
            updates["toggle_favourite_restaurant_id"] = str(matched_rest["id"])
            updates["favourite_restaurant_name"] = str(matched_rest["name"])
            details.append(
                GeniePendingActionDetail(
                    label="Favourite Restaurant",
                    value=f"Toggle {matched_rest['name']}",
                    highlight=True,
                )
            )

    # 2. Explicit profile budget update
    budget_match = re.search(
        r"(?:update|set|change)\s+(?:my\s+)?(?:profile\s+|default\s+)?budget\s+(?:to\s+)?(?:₹|rs\.?|inr)?\s*(\d{3,4})",
        lower,
    )
    if budget_match:
        val = max(100, min(5000, int(budget_match.group(1))))
        updates["default_budget"] = val
        details.append(GeniePendingActionDetail(label="Default Budget", value=f"₹{val}", highlight=True))

    # 3. Explicit save allergen to account profile
    if re.search(r"\b(?:save|add)\b", lower) and re.search(r"\bprofile\b", lower) and re.search(r"\ballerg", lower):
        added, _ = extract_allergen_exclusions_from_text(text)
        if not added:
            m = re.search(r"(?:save|add)\s+([a-z\s]+?)\s+to\s+(?:my\s+)?profile", lower)
            if m:
                added = [m.group(1).strip()]
        if added:
            updates["add_allergen_ingredients"] = normalize_string_list([a.title() for a in added])
            details.append(
                GeniePendingActionDetail(
                    label="Profile Allergens",
                    value=f"Add {', '.join(updates['add_allergen_ingredients'])}",
                    highlight=True,
                )
            )

    if not updates:
        return None

    pending = create_pending_action(
        user_id=user_id,
        action_type="update_profile_preferences",
        tool_name="update_profile_preferences",
        title="Confirm Profile Update",
        summary="Save these changes to your customer profile?",
        payload=updates,
        details=details,
        approve_label="Approve Profile Update",
        reject_label="Decline",
    )
    return ActionProposalOutcome(
        reply="I'm ready to update your profile settings. Please approve below to save these changes.",
        tool_used="update_profile_preferences",
        requires_confirmation=True,
        pending_action=pending,
        follow_up_suggestions=["Yes, save it", "No, cancel"],
    )


# ---------------------------------------------------------------------------
# Action Execution & Rejection Resolver
# ---------------------------------------------------------------------------

def resolve_pending_action(
    *,
    user_id: str,
    action_id: str,
    decision: Literal["APPROVE", "REJECT"],
    edited_comment: str | None = None,
    edited_rating: int | None = None,
) -> ActionExecutionOutcome:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM genie_pending_actions WHERE id = ?", (action_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Pending action not found.")
    if str(row["user_id"]) != user_id:
        raise HTTPException(status_code=403, detail="You do not own this pending action.")
    if str(row["status"]) != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This action has already been {str(row['status']).lower()}.",
        )
    if str(row["expires_at"]) <= now_iso:
        with get_connection() as conn:
            conn.execute(
                "UPDATE genie_pending_actions SET status = 'EXPIRED', resolved_at = ? WHERE id = ?",
                (now_iso, action_id),
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This pending action has expired. Please ask Genie again.",
        )

    action_type = str(row["action_type"])
    tool_name = str(row["tool_name"])
    raw_payload_json = str(row["payload_json"] or "{}")
    payload = json.loads(raw_payload_json)

    # Verify binding hash when present so tampered payloads are rejected
    stored_hash = str(row["payload_hash"] or "") if "payload_hash" in row.keys() else ""
    if stored_hash:
        expected_hash = hashlib.sha256(
            f"{user_id}|{action_type}|{tool_name}|{raw_payload_json}".encode("utf-8")
        ).hexdigest()
        if stored_hash != expected_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Confirmation payload integrity check failed. Please ask Genie to re-propose this action.",
            )

    # Re-verify live account activity and MCP tool authorization at confirmation time
    from app.core.permissions import AccountType
    from app.mcp.authorization import can_invoke_mcp_tool
    with get_connection() as conn:
        u_row = conn.execute(
            "SELECT account_type, is_active FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    if u_row is None or not bool(u_row["is_active"]):
        raise HTTPException(status_code=403, detail="Account is inactive or revoked.")
    if not can_invoke_mcp_tool(AccountType(str(u_row["account_type"])), tool_name):
        raise HTTPException(
            status_code=403,
            detail=f"You are no longer authorized to execute '{tool_name}'.",
        )

    # Atomically claim the PENDING action to defeat concurrent replay attacks
    with get_connection() as conn:
        next_status = "REJECTED" if decision == "REJECT" else "APPROVED"
        claim = conn.execute(
            """
            UPDATE genie_pending_actions
            SET status = ?, resolved_at = ?
            WHERE id = ? AND user_id = ? AND status = 'PENDING'
            """,
            (next_status, now_iso, action_id, user_id),
        )
        if claim.rowcount == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This action has already been resolved or replayed.",
            )

    if decision == "REJECT":
        with get_connection() as conn:
            conn.execute(
                "UPDATE genie_pending_actions SET result_json = ? WHERE id = ?",
                (json.dumps({"rejected": True}), action_id),
            )
            if action_type == "place_scheduled_order" and payload.get("run_id"):
                conn.execute(
                    "UPDATE meal_schedule_runs SET status = 'SKIPPED', reason = 'Declined by customer.', updated_at = ? WHERE id = ?",
                    (now_iso, str(payload["run_id"])),
                )
        return ActionExecutionOutcome(
            reply=f"No problem — I cancelled that pending action ({row['title']}). Nothing was changed.",
            tool_used=tool_name,
            resolved_action_id=action_id,
            resolved_action_status="REJECTED",
        )

    # Execute approved action (revert status to PENDING on unexpected failure so user isn't locked out)
    cart_updated = False
    order_placed = False
    review_submitted = False
    action_cards: list[dict[str, str]] = []
    follow_ups: list[str] = []
    result_meta: dict[str, Any] = {}
    reply = "Done!"

    try:
        if action_type == "place_smart_order":
            items = payload["items"]
            for idx, it in enumerate(items):
                set_cart_item_for_user(
                    user_id,
                    str(it["menu_item_id"]),
                    int(it["quantity"]),
                    replace_restaurant=(idx == 0),
                )
            if payload.get("coupon_code"):
                with get_connection() as conn:
                    conn.execute(
                        "UPDATE carts SET coupon_code = ?, updated_at = ? WHERE user_id = ?",
                        (payload["coupon_code"], now_iso, user_id),
                    )
            order = place_order_for_user(
                user_id,
                str(payload["address_id"]),
                str(payload.get("payment_method") or "UPI"),
            )
            cart_updated = True
            order_placed = True
            result_meta = {"order_id": order.id, "grand_total": order.bill.grand_total}
            rider_txt = (
                f" Assigned delivery partner: {order.delivery_partner_name}."
                if order.delivery_partner_name
                else ""
            )
            reply = f"Order {order.id} placed from {order.restaurant_name} (₹{order.bill.grand_total})!{rider_txt}"
            action_cards = [
                {
                    "type": "order",
                    "id": order.id,
                    "title": f"Track Order {order.id}",
                    "subtitle": f"{order.restaurant_name} · Live Map",
                    "meta": f"₹{order.bill.grand_total}",
                    "href": f"/orders/{order.id}",
                }
            ]

        elif action_type == "place_cart_order":
            order = place_order_for_user(
                user_id,
                str(payload["address_id"]),
                str(payload.get("payment_method") or "UPI"),
            )
            cart_updated = True
            order_placed = True
            result_meta = {"order_id": order.id, "grand_total": order.bill.grand_total}
            reply = f"Done! Order {order.id} placed from {order.restaurant_name} (₹{order.bill.grand_total})."
            action_cards = [
                {
                    "type": "order",
                    "id": order.id,
                    "title": f"Track Order {order.id}",
                    "subtitle": f"{order.restaurant_name} · Live Map",
                    "meta": order.delivery_partner_name or "",
                    "href": f"/orders/{order.id}",
                }
            ]

        elif action_type == "add_to_cart":
            cart = set_cart_item_for_user(
                user_id,
                str(payload["menu_item_id"]),
                int(payload["quantity"]),
                replace_restaurant=bool(payload.get("replace_restaurant")),
            )
            cart_updated = True
            result_meta = {"cart_total": cart.bill.grand_total}
            reply = f"Added {payload['quantity']}× {payload['name']} to your cart. Current total: ₹{cart.bill.grand_total}."
            action_cards = [
                {
                    "type": "cart",
                    "id": str(payload["menu_item_id"]),
                    "title": str(payload["name"]),
                    "subtitle": "Added to your cart",
                    "meta": f"₹{cart.bill.grand_total}",
                    "href": "/cart",
                }
            ]

        elif action_type == "manage_cart_options":
            with get_connection() as conn:
                cart_row = conn.execute("SELECT * FROM carts WHERE user_id = ?", (user_id,)).fetchone()
                if cart_row is not None:
                    coupon = payload.get("coupon_code", cart_row["coupon_code"])
                    tip = int(payload.get("tip_amount", cart_row["tip_amount"]))
                    cutlery = (
                        (1 if payload["opt_out_cutlery"] else 0)
                        if "opt_out_cutlery" in payload
                        else int(cart_row["opt_out_cutlery"])
                    )
                    instructions = payload.get("cooking_instructions", cart_row["cooking_instructions"])
                    conn.execute(
                        """
                        UPDATE carts
                        SET coupon_code = ?, tip_amount = ?, opt_out_cutlery = ?, cooking_instructions = ?, updated_at = ?
                        WHERE user_id = ?
                        """,
                        (coupon, tip, cutlery, instructions, now_iso, user_id),
                    )
            cart = get_cart_state(user_id)
            cart_updated = True
            result_meta = {"cart_total": cart.bill.grand_total}
            reply = f"Your cart has been updated. New total: ₹{cart.bill.grand_total}."
            action_cards = [
                {
                    "type": "cart",
                    "id": "cart",
                    "title": "Open Cart & Checkout",
                    "subtitle": f"{cart.item_count} item(s)",
                    "meta": f"₹{cart.bill.grand_total}",
                    "href": "/cart",
                }
            ]

        elif action_type == "clear_cart":
            with get_connection() as conn:
                conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
                conn.execute(
                    "UPDATE carts SET restaurant_id = NULL, coupon_code = NULL, tip_amount = 0, cooking_instructions = '', updated_at = ? WHERE user_id = ?",
                    (now_iso, user_id),
                )
            cart_updated = True
            reply = "Your cart has been cleared."

        elif action_type == "reorder_past_order":
            items = payload.get("items", [])
            loaded_count = 0
            for idx, it in enumerate(items):
                set_cart_item_for_user(
                    user_id,
                    str(it["menu_item_id"]),
                    int(it.get("quantity") or 1),
                    replace_restaurant=(idx == 0),
                    allergen_note=str(it.get("allergen_note") or "") or None,
                )
                loaded_count += 1
            cart = get_cart_state(user_id)
            cart_updated = True
            reply = f"Reordered {loaded_count} item(s) from {payload.get('restaurant_name', '')} into your cart (total ₹{cart.bill.grand_total})."
            action_cards = [
                {
                    "type": "cart",
                    "id": "cart",
                    "title": "Open Cart & Checkout",
                    "subtitle": f"{cart.item_count} item(s) loaded",
                    "meta": f"₹{cart.bill.grand_total}",
                    "href": "/cart",
                }
            ]

        elif action_type == "cancel_order":
            order_id = str(payload["order_id"])
            with get_connection() as conn:
                ord_row = conn.execute(
                    "SELECT status FROM orders WHERE id = ? AND user_id = ?", (order_id, user_id)
                ).fetchone()
                if ord_row is None or str(ord_row["status"]) not in ("CONFIRMED", "PREPARING"):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="This order can no longer be cancelled.",
                    )
                conn.execute(
                    "UPDATE orders SET status = 'CANCELLED', dispatch_status = 'CANCELLED', assigned_partner_id = NULL, updated_at = ? WHERE id = ?",
                    (now_iso, order_id),
                )
                conn.execute(
                    "UPDATE delivery_partner_notifications SET status = 'CANCELLED' WHERE order_id = ?",
                    (order_id,),
                )
                release_stock_on_order_cancelled(conn, order_id, now_iso)
                release_order_qr_key(conn, order_id, "CANCELLED", now_iso)
                rebalance_ready_orders_waitlist(conn, now_iso)
                location_hub.notify_order(order_id)
            result_meta = {"order_id": order_id, "status": "CANCELLED"}
            reply = f"Order {order_id} has been cancelled and reserved stock has been released."
            action_cards = [
                {
                    "type": "order",
                    "id": order_id,
                    "title": f"Cancelled · {order_id}",
                    "subtitle": "View order details",
                    "href": f"/orders/{order_id}",
                }
            ]

        elif action_type == "submit_review":
            final_comment = (
                edited_comment.strip()[:600]
                if (edited_comment and edited_comment.strip())
                else str(payload["comment"])
            )
            final_rating = (
                int(edited_rating)
                if (edited_rating is not None and 1 <= int(edited_rating) <= 5)
                else int(payload["rating"])
            )
            review_id = f"rev-{uuid4().hex[:10]}"
            rest_id = str(payload["restaurant_id"])
            menu_item_id = payload.get("menu_item_id")
            customer_name = _get_user_full_name(user_id)
            with get_connection() as conn:
                conn.execute(
                    """
                    INSERT INTO restaurant_reviews (
                        id, restaurant_id, order_id, user_id, menu_item_id,
                        customer_name, rating, dish_highlight, comment, raw_comment, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        review_id,
                        rest_id,
                        str(payload["order_id"]),
                        user_id,
                        str(menu_item_id) if menu_item_id else None,
                        customer_name,
                        final_rating,
                        str(payload["dish_highlight"]),
                        final_comment,
                        str(payload.get("raw_comment") or ""),
                        now_iso,
                    ),
                )
                # Update weighted average rating on restaurant & dish
                rest_row = conn.execute(
                    "SELECT rating, rating_count FROM restaurants WHERE id = ?", (rest_id,)
                ).fetchone()
                if rest_row is not None:
                    rc = max(0, int(rest_row["rating_count"] or 0))
                    new_r = round(((float(rest_row["rating"] or 4.0) * rc) + final_rating) / (rc + 1), 2)
                    conn.execute(
                        "UPDATE restaurants SET rating = ?, rating_count = ? WHERE id = ?",
                        (new_r, rc + 1, rest_id),
                    )
                if menu_item_id:
                    mi_row = conn.execute(
                        "SELECT rating, rating_count FROM menu_items WHERE id = ?", (str(menu_item_id),)
                    ).fetchone()
                    if mi_row is not None:
                        mc = max(0, int(mi_row["rating_count"] or 0))
                        new_m = round(((float(mi_row["rating"] or 4.0) * mc) + final_rating) / (mc + 1), 2)
                        conn.execute(
                            "UPDATE menu_items SET rating = ?, rating_count = ? WHERE id = ?",
                            (new_m, mc + 1, str(menu_item_id)),
                        )
            review_submitted = True
            from app.core.cache import invalidate_restaurant_cache

            invalidate_restaurant_cache(rest_id)
            result_meta = {"review_id": review_id, "rating": final_rating}
            reply = (
                f"Your {final_rating}-star review for {payload['dish_highlight']} at {payload['restaurant_name']} has been posted."
            )
            action_cards = [
                {
                    "type": "restaurant",
                    "id": rest_id,
                    "title": f"View Review on {payload['restaurant_name']}",
                    "subtitle": f"{final_rating}★ · {payload['dish_highlight']}",
                    "href": f"/restaurants/{rest_id}#reviews",
                }
            ]
            if final_rating <= 2:
                follow_ups = ["Report order issue for refund support"]

        elif action_type == "place_scheduled_order":
            run_id = str(payload.get("run_id") or "")
            order = place_order_from_snapshot(
                user_id=user_id,
                restaurant_id=str(payload["restaurant_id"]),
                address_id=str(payload["address_id"]),
                items_snapshot=list(payload["items"]),
                bill=CartBillResponse(**payload["bill"]),
                payment_method=str(payload.get("payment_method") or "UPI_AUTOPAY_SIMULATED"),
                scheduled_run_id=run_id or None,
                is_simulated_payment=True,
                clear_cart_mode="NONE",
            )
            if run_id:
                with get_connection() as conn:
                    conn.execute(
                        "UPDATE meal_schedule_runs SET status = 'ORDERED', order_id = ?, reason = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                        (order.id, f"Customer approved and placed order {order.id}.", now_iso, now_iso, run_id),
                    )
            order_placed = True
            result_meta = {"order_id": order.id, "grand_total": order.bill.grand_total}
            reply = f"Scheduled order {order.id} placed from {order.restaurant_name} (₹{order.bill.grand_total})! Your unrelated cart items were kept safe."
            action_cards = [
                {
                    "type": "order",
                    "id": order.id,
                    "title": f"Track Order {order.id}",
                    "subtitle": f"{order.restaurant_name} · ₹{order.bill.grand_total}",
                    "meta": order.status,
                    "href": f"/orders/{order.id}",
                }
            ]

        elif action_type == "create_meal_schedule":
            from app.modules.schedules.schemas import MealScheduleCreateRequest, ScheduleDietaryConstraints, ScheduleItemInput
            from app.modules.schedules.service import create_meal_schedule
            req = MealScheduleCreateRequest(
                title=str(payload.get("title") or "Recurring Meal"),
                restaurant_id=str(payload["restaurant_id"]),
                items=[ScheduleItemInput(**i) for i in payload["items"]],
                address_id=str(payload["address_id"]),
                schedule_kind=payload.get("schedule_kind", "WEEKDAYS"),
                days_of_week=list(payload.get("days_of_week") or []),
                time_of_day=str(payload.get("time_of_day") or "08:00"),
                time_semantics=payload.get("time_semantics", "DELIVERY"),
                timezone=str(payload.get("timezone") or "Asia/Kolkata"),
                execution_mode=payload.get("execution_mode", "CART_APPROVAL"),
                spending_limit_rupees=int(payload.get("spending_limit_rupees") or 250),
                permitted_substitutions=list(payload.get("permitted_substitutions") or []),
                expires_at=payload.get("expires_at"),
                payment_method=str(payload.get("payment_method") or "UPI_AUTOPAY_SIMULATED"),
                dietary_constraints=ScheduleDietaryConstraints(**(payload.get("dietary_constraints") or {})),
                confirmed=True,
            )
            sched = create_meal_schedule(user_id, req)
            result_meta = {"schedule_id": sched.id, "next_run_at": sched.next_run_at}
            reply = (
                f"Recurring meal schedule {sched.id} ('{sched.title}') is now ACTIVE. "
                f"Mode: {sched.execution_mode.replace('_', ' ').title()}. Next run: {sched.next_run_at}."
            )
            action_cards = [
                {
                    "type": "schedule",
                    "id": sched.id,
                    "title": f"Manage {sched.title}",
                    "subtitle": f"{sched.schedule_kind} · {sched.time_of_day} ({sched.time_semantics}) · ₹{sched.spending_limit_rupees} cap",
                    "meta": sched.status,
                    "href": "/schedules",
                }
            ]

        elif action_type == "report_order_issue":
            ticket = create_support_ticket_for_user(
                user_id,
                order_id=str(payload["order_id"]),
                issue_category=str(payload["issue_category"]),
                requested_resolution=str(payload["requested_resolution"]),
                description=str(payload["description"]),
                raw_message=str(payload.get("raw_message") or ""),
                idempotency_key=f"genie-act-{action_id}",
                evidence=payload.get("evidence") or {"source": "genie_chat", "action_id": action_id},
                conversation_summary=str(payload.get("description") or ""),
                escalate_to_crm=True,
            )
            ticket_id = ticket.id
            result_meta = {"ticket_id": ticket_id, "status": ticket.status, "conversation_id": ticket.conversation_id}
            esc_txt = f" and escalated to CRM support ({ticket.conversation_id})" if ticket.conversation_id else ""
            reply = (
                f"Support ticket {ticket_id} has been created for order {payload['order_id']}{esc_txt}. "
                "You can track its progress anytime in Support."
            )
            action_cards = [
                {
                    "type": "support",
                    "id": ticket_id,
                    "title": f"Track Ticket {ticket_id}",
                    "subtitle": f"Order {payload['order_id']} · {payload['requested_resolution'].replace('_', ' ').title()}",
                    "meta": ticket.status,
                    "href": f"/support?ticket={ticket_id}",
                }
            ]

        elif action_type == "update_profile_preferences":
            with get_connection() as conn:
                prof = conn.execute(
                    "SELECT * FROM customer_profiles WHERE user_id = ?", (user_id,)
                ).fetchone()
                if prof is not None:
                    favs = list(json.loads(prof["favourite_restaurant_ids_json"] or "[]"))
                    budget = int(prof["default_budget"] or 450)
                    allergen_ings = list(json.loads(prof["allergen_ingredients_json"] or "[]"))
                    if payload.get("toggle_favourite_restaurant_id"):
                        rid = str(payload["toggle_favourite_restaurant_id"])
                        if rid in favs:
                            favs = [x for x in favs if x != rid]
                        else:
                            favs.append(rid)
                    if payload.get("default_budget"):
                        budget = int(payload["default_budget"])
                    if payload.get("add_allergen_ingredients"):
                        allergen_ings = normalize_string_list(
                            allergen_ings + list(payload["add_allergen_ingredients"])
                        )
                    conn.execute(
                        """
                        UPDATE customer_profiles
                        SET favourite_restaurant_ids_json = ?, default_budget = ?,
                            allergen_ingredients_json = ?, updated_at = ?
                        WHERE user_id = ?
                        """,
                        (json.dumps(favs), budget, json.dumps(allergen_ings), now_iso, user_id),
                    )
            from app.core.cache import invalidate_user_cache

            invalidate_user_cache(user_id)
            reply = "Your customer profile preferences have been updated."
            action_cards = [
                {
                    "type": "profile",
                    "id": "profile",
                    "title": "View Profile",
                    "subtitle": "Preferences saved",
                    "href": "/profile",
                }
            ]

    except Exception:
        with get_connection() as conn:
            conn.execute(
                "UPDATE genie_pending_actions SET status = 'PENDING', resolved_at = NULL WHERE id = ? AND user_id = ?",
                (action_id, user_id),
            )
        raise

    with get_connection() as conn:
        conn.execute(
            "UPDATE genie_pending_actions SET status = 'APPROVED', resolved_at = ?, result_json = ? WHERE id = ?",
            (now_iso, json.dumps(result_meta), action_id),
        )

    return ActionExecutionOutcome(
        reply=reply,
        tool_used=tool_name,
        resolved_action_id=action_id,
        resolved_action_status="APPROVED",
        cart_updated=cart_updated,
        order_placed=order_placed,
        review_submitted=review_submitted,
        action_cards=action_cards,
        follow_up_suggestions=follow_ups,
    )


def propose_meal_schedule_from_text(
    *,
    user_id: str,
    text: str,
    memory: GenieMemoryState,
) -> ActionProposalOutcome:
    """Parse a natural-language recurring meal request and create a confirmation-gated preview."""
    from app.modules.schedules.schemas import MealSchedulePreviewRequest, ScheduleDietaryConstraints, ScheduleItemInput
    from app.modules.schedules.service import preview_meal_schedule

    lower = text.lower()
    if "weekend" in lower:
        kind = "WEEKENDS"
    elif "weekday" in lower or "mon-fri" in lower or "monday to friday" in lower:
        kind = "WEEKDAYS"
    elif "every day" in lower or "daily" in lower:
        kind = "DAILY"
    else:
        kind = "WEEKDAYS"

    time_of_day = "08:00"
    m_time = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", lower)
    if m_time:
        hr = int(m_time.group(1))
        mn = int(m_time.group(2) or "0")
        ap = m_time.group(3)
        if ap == "pm" and hr < 12:
            hr += 12
        if ap == "am" and hr == 12:
            hr = 0
        time_of_day = f"{hr:02d}:{mn:02d}"

    # Clarify whether time means placement or delivery
    time_semantics = "PLACEMENT" if any(w in lower for w in ("place at", "order at", "submit at")) else "DELIVERY"

    budget = 250
    m_bud = re.search(r"(?:under|below|max|₹|rs\.?)\s*(\d{2,4})", lower)
    if m_bud:
        budget = max(50, int(m_bud.group(1)))

    veg_only = bool(memory.veg_only or any(w in lower for w in ("veg", "vegetarian", "pure veg")))
    high_protein = any(w in lower for w in ("protein", "high-protein", "high protein"))

    with get_connection() as conn:
        addr = conn.execute(
            "SELECT id FROM customer_addresses WHERE user_id = ? ORDER BY is_default DESC, created_at ASC LIMIT 1",
            (user_id,),
        ).fetchone()
    if addr is None:
        return ActionProposalOutcome(
            reply="Please add a delivery address in your Profile before activating a recurring meal schedule.",
            tool_used="create_meal_schedule",
            action_cards=[{"type": "profile", "id": "addr", "title": "Add Delivery Address", "subtitle": "Required for schedules", "href": "/profile"}],
        )

    filters = GenieFoodFilters(
        veg_only=veg_only if veg_only else None,
        min_protein_g=16 if high_protein else None,
        max_price=budget,
        exclude_allergens=list(memory.exclude_allergens),
    )
    ctx = load_user_recommendation_context(user_id)
    candidates = [c for c in _load_candidates(ctx) if _matches_filters(c, filters) and c.get("available_stock", 0) > 0]
    # Exclude dishes with incomplete ingredients or known allergen conflicts from automated schedules
    safe_candidates = [
        c for c in candidates
        if bool(c.get("ingredients")) and not c.get("has_allergen_warning")
    ]
    if not safe_candidates:
        # Relax price cap slightly only for preview explanation if dish price fits separately from fees
        relaxed = GenieFoodFilters(
            veg_only=veg_only if veg_only else None,
            min_protein_g=16 if high_protein else None,
            exclude_allergens=list(memory.exclude_allergens),
        )
        safe_candidates = [
            c for c in _load_candidates(ctx)
            if _matches_filters(c, relaxed) and bool(c.get("ingredients")) and not c.get("has_allergen_warning") and c.get("available_stock", 0) > 0
        ]
    if not safe_candidates:
        return ActionProposalOutcome(
            reply=(
                "I couldn't find an in-stock dish with complete ingredient data that satisfies all your "
                "dietary/allergen rules for an automated schedule. Please check the menu or adjust your constraints."
            ),
            tool_used="create_meal_schedule",
            action_cards=[{"type": "schedule", "id": "new", "title": "Open Meal Schedules", "subtitle": "Customize schedule manually", "href": "/schedules"}],
        )

    safe_candidates.sort(key=lambda c: (-int(c.get("protein_g") or 0) if high_protein else 0, int(c.get("price") or 9999)))
    chosen = safe_candidates[0]
    title = f"{'High-Protein ' if high_protein else ''}{chosen['dish_name']} ({kind.title()})"
    preview_req = MealSchedulePreviewRequest(
        title=title[:120],
        restaurant_id=str(chosen["restaurant_id"]),
        items=[ScheduleItemInput(menu_item_id=str(chosen["dish_id"]), quantity=1)],
        address_id=str(addr["id"]),
        schedule_kind=kind,  # type: ignore[arg-type]
        time_of_day=time_of_day,
        time_semantics=time_semantics,  # type: ignore[arg-type]
        timezone="Asia/Kolkata",
        execution_mode="CART_APPROVAL",
        spending_limit_rupees=max(budget, 150),
        payment_method="UPI_AUTOPAY_SIMULATED",
        dietary_constraints=ScheduleDietaryConstraints(
            veg_only=veg_only,
            exclude_allergens=list(memory.exclude_allergens),
            min_protein_g=16 if high_protein else None,
        ),
    )
    preview = preview_meal_schedule(user_id, preview_req)

    details = [
        GeniePendingActionDetail(label="Restaurant", value=preview.restaurant_name),
        GeniePendingActionDetail(label="Dish", value=f"1× {chosen['dish_name']} (₹{chosen['price']}, {chosen['protein_g']}g protein)"),
        GeniePendingActionDetail(label="Schedule", value=f"{kind.title()} · {time_of_day} ({time_semantics.title()} time, Asia/Kolkata)"),
        GeniePendingActionDetail(label="Next run", value=preview.next_run_at),
        GeniePendingActionDetail(label="Total (with fees/tax)", value=f"₹{preview.bill['grand_total']} (limit ₹{preview.spending_limit_rupees})", highlight=True),
        GeniePendingActionDetail(label="Default mode", value="Prepare cart & ask approval (safe default)"),
        GeniePendingActionDetail(label="Payment", value=f"{preview.payment_method} (Simulated)"),
    ]
    if preview.safety_warnings:
        details.append(GeniePendingActionDetail(label="Safety warning", value="; ".join(preview.safety_warnings)))
    if preview.blocking_issues:
        details.append(GeniePendingActionDetail(label="Needs attention", value="; ".join(preview.blocking_issues)))

    if not preview.can_activate:
        return ActionProposalOutcome(
            reply=(
                f"I prepared a preview for {chosen['dish_name']} at {preview.restaurant_name}, but it cannot be activated as-is: "
                f"{'; '.join(preview.blocking_issues)}. Total with fees/tax is ₹{preview.bill['grand_total']}."
            ),
            tool_used="create_meal_schedule",
            action_cards=[{"type": "schedule", "id": "new", "title": "Adjust & Activate in Schedules", "subtitle": f"Total ₹{preview.bill['grand_total']} · {kind.title()} {time_of_day}", "href": "/schedules"}],
            follow_up_suggestions=["Show my meal schedules"],
        )

    pending = create_pending_action(
        user_id=user_id,
        action_type="create_meal_schedule",
        tool_name="place_order",
        title=f"Activate Schedule: {title[:60]}",
        summary=f"{chosen['dish_name']} · {kind.title()} {time_of_day} ({time_semantics.title()}) · ₹{preview.bill['grand_total']}",
        payload={
            "title": preview.title,
            "restaurant_id": preview.restaurant_id,
            "items": [{"menu_item_id": str(chosen["dish_id"]), "quantity": 1, "allergen_note": ""}],
            "address_id": preview.address_id,
            "schedule_kind": preview.schedule_kind,
            "days_of_week": preview.days_of_week,
            "time_of_day": preview.time_of_day,
            "time_semantics": preview.time_semantics,
            "timezone": preview.timezone,
            "execution_mode": preview.execution_mode,
            "spending_limit_rupees": preview.spending_limit_rupees,
            "permitted_substitutions": [],
            "expires_at": None,
            "payment_method": preview.payment_method,
            "dietary_constraints": preview_req.dietary_constraints.model_dump(),
        },
        details=details,
        selection_reasons=[
            f"Matches {'veg-only, ' if veg_only else ''}{'high-protein, ' if high_protein else ''}complete ingredient data",
            f"Time clarified as {time_semantics.title()} time in Asia/Kolkata",
        ],
        approve_label="Confirm & Activate Schedule",
        reject_label="Cancel",
    )
    return ActionProposalOutcome(
        reply=(
            f"I drafted a recurring schedule for 1× {chosen['dish_name']} from {preview.restaurant_name} "
            f"({kind.title()} at {time_of_day} {time_semantics.lower()} time, Asia/Kolkata). "
            f"Estimated total is ₹{preview.bill['grand_total']}. Review the preview and confirm to activate."
        ),
        tool_used="create_meal_schedule",
        requires_confirmation=True,
        pending_action=pending,
        action_cards=[{"type": "schedule", "id": "preview", "title": "View All Schedules", "subtitle": "Manage recurring meals", "href": "/schedules"}],
        follow_up_suggestions=["Show my meal schedules"],
    )
