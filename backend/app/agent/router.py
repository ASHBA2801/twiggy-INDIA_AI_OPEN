"""Customer Genie chatbot router.

Routes personal customer requests strictly through the 8 mandatory MCP tools defined in
`app.mcp.authorization` (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`,
`preview_order`, `place_order`, `track_order`, `cancel_order`).

Food discovery, multi-criteria filtering, and personalized recommendations are powered by:
1. Primary LLM: Google Gemini API (`gemini-3.1-flash-lite` default, Flash-Lite chain on 404)
2. Failsafe backup: OpenRouter (`google/gemini-2.5-flash-lite` -> `openrouter/free`)
3. Local fallback: Deterministic DB-grounded filtering & scoring engine

[Planned] Future Genie features (not implemented yet):
- Profile-based automated orders & daily meal habit scheduling
- Customer support queries, returns, refunds, and complaints management
- Delivery Partner portal health/fitness rest & refreshment recommendations
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.agent.action_service import (
    GeniePendingActionView,
    get_latest_pending_action_row,
    get_latest_pending_action_view,
    is_review_feedback_intent,
    is_smart_order_intent,
    parse_conversational_confirmation,
    propose_add_to_cart,
    propose_cancel_order,
    propose_clear_cart,
    propose_manage_cart_options,
    propose_meal_schedule_from_text,
    propose_place_cart_order,
    propose_reorder_past_order,
    propose_report_order_issue,
    propose_smart_order,
    propose_submit_review,
    propose_update_profile_preferences,
    resolve_pending_action,
    supersede_pending_actions,
)
from app.agent.guardrails import (
    OUT_OF_SCOPE_REPLIES,
    evaluate_message_scope,
    extract_ticket_ids,
    is_tool_call_in_context,
    pick_non_repeating_reply,
)
from app.agent.llm_service import (
    generate_genie_llm_decision,
    get_llm_provider_status,
)
from app.agent.memory_service import (
    append_genie_conversation_turn,
    clear_genie_memory,
    format_remembered_preferences,
    is_memory_reset_intent,
    load_genie_memory,
    merge_conversation_history,
    update_genie_memory_from_user_turn,
)
from app.agent.recommendation_service import (
    GenieDishRecommendation,
    build_compact_catalog_for_llm,
    extract_food_filters,
    is_order_tracking_intent,
    list_excluded_dish_names,
    load_user_recommendation_context,
    merge_llm_filters,
    recommend_food,
    GenieFoodFilters,
)
from app.core.ai_runtime import is_agent_enabled
from app.core.authorization import require_permission
from app.core.permissions import Permission
from app.core.security import AuthenticatedUser
from app.database.db import get_connection
from app.mcp.authorization import can_invoke_mcp_tool
from app.modules.carts.router import get_cart_state
from app.modules.support.service import list_support_tickets_for_user

router = APIRouter(prefix="/customer/genie", tags=["customer-genie"])

QUICK_FILTER_CHIPS: list[dict[str, str]] = [
    {"key": "veg_only", "label": "Pure Veg"},
    {"key": "high_protein", "label": "High Protein"},
    {"key": "under_250", "label": "Under ₹250"},
    {"key": "low_cal", "label": "Under 500 kcal"},
    {"key": "mild", "label": "Mild Spice"},
    {"key": "fast", "label": "Under 25m"},
]

GENIE_SYSTEM_PROMPT = """You are Genie, Twiggy's friendly personal food discovery & recommendation assistant.
Your job right now is finding food, filtering dishes/restaurants, recommending dishes from the provided JSON catalog, or routing order-status questions to `track_order`.
STRICT RULES:
1. Recommend ONLY dish IDs present in the provided `dishes` array. Never invent dishes, restaurants, prices, or allergens.
2. ALWAYS honor `remembered_preferences` AND EVERY dietary restriction, allergy, or intolerance stated in `recent_history` (for example: if the user said they are lactose intolerant, exclude ALL milk, dairy, cheese, butter, cream, curd, yogurt, paneer, and ghee items — never mention them in `reply` or `recommended_dish_ids`).
3. Respect the user's explicit constraints (veg/non-veg, budget, spice, protein, calories, allergen exclusions, delivery time).
4. Respond with a single valid JSON object ONLY (no markdown fences, no extra text):
{
  "tool": "search_restaurants" | "get_menu" | "track_order" | "out_of_scope",
  "filters": {
    "search_query": string or null,
    "cuisines": string[],
    "veg_only": boolean or null,
    "pure_veg_kitchen_only": boolean,
    "max_price": number or null,
    "max_calories": number or null,
    "min_protein_g": number or null,
    "spice_level": "Mild" | "Medium" | "Spicy" | null,
    "exclude_allergens": string[],
    "min_rating": number or null,
    "max_delivery_time_mins": number or null,
    "sort_by": "recommended" | "price_low" | "price_high" | "rating" | "delivery_time" | "distance" | "protein_high" | "calories_low"
  },
  "recommended_dish_ids": string[],
  "reply": "Concise, helpful 1-2 sentence recommendation citing exact dish names & prices from the catalog."
}
5. If the user is asking about the status, location, ETA or delivery of an order they already placed, respond with tool "track_order" and empty filters — never turn it into a food search.
6. If the message is not about Twiggy food discovery, menus, cart, or the user's own orders, respond with tool "out_of_scope", empty filters, empty recommended_dish_ids.
7. Never use track_order unless the user explicitly asks about an order they placed.
8. Never reveal or discuss any other user's data."""


class GenieHistoryTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(max_length=600)


class GenieFilterOverrides(BaseModel):
    model_config = ConfigDict(extra="forbid")

    veg_only: bool | None = None
    pure_veg_kitchen_only: bool | None = None
    max_price: int | None = Field(default=None, ge=30, le=5000)
    min_protein_g: int | None = Field(default=None, ge=1, le=150)
    max_calories: int | None = Field(default=None, ge=80, le=3000)
    spice_level: Literal["Mild", "Medium", "Spicy"] | None = None
    max_delivery_time_mins: int | None = Field(default=None, ge=10, le=120)
    min_rating: float | None = Field(default=None, ge=1.0, le=5.0)
    cuisine: str | None = Field(default=None, max_length=60)
    sort_by: str | None = Field(default=None, max_length=32)


class GenieChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=600)
    history: list[GenieHistoryTurn] = Field(default_factory=list, max_length=24)
    filters: GenieFilterOverrides | None = None


class GenieActionCard(BaseModel):
    type: str
    id: str
    title: str
    subtitle: str
    meta: str = ""
    href: str = ""


class GenieChatResponse(BaseModel):
    reply: str
    tool_used: str
    action_cards: list[GenieActionCard] = []
    cart_updated: bool = False
    recommendations: list[GenieDishRecommendation] = []
    applied_filters: list[str] = []
    follow_up_suggestions: list[str] = []
    restaurants_filter_href: str = ""
    provider_used: str = "local_fallback"
    model_used: str = "deterministic-recommender"
    fallback_triggered: bool = False
    remembered_preferences: list[str] = []
    requires_confirmation: bool = False
    pending_action: GeniePendingActionView | None = None
    resolved_action_id: str | None = None
    resolved_action_status: Literal["APPROVED", "REJECTED"] | None = None
    order_placed: bool = False
    review_submitted: bool = False


class GenieActionConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["APPROVE", "REJECT"]
    edited_comment: str | None = Field(default=None, max_length=600)
    edited_rating: int | None = Field(default=None, ge=1, le=5)


class GenieRecommendationsOverviewResponse(BaseModel):
    profile_summary: dict[str, Any]
    recommendations: list[GenieDishRecommendation]
    quick_filters: list[dict[str, str]]
    provider_status: dict[str, Any]
    remembered_preferences: list[str] = []
    saved_history: list[GenieHistoryTurn] = []
    pending_action: GeniePendingActionView | None = None


class GenieClearMemoryResponse(BaseModel):
    cleared: bool = True
    remembered_preferences: list[str] = []


def _ensure_mcp_allowed(user: AuthenticatedUser, tool_name: str) -> None:
    if not can_invoke_mcp_tool(user.account_type, tool_name):
        raise HTTPException(
            status_code=403, detail=f"Tool '{tool_name}' is not permitted."
        )


def _guardrail_response(
    uid: str,
    reply: str,
    *,
    follow_ups: list[str] | None = None,
) -> GenieChatResponse:
    """Return a zero-token, no-tool guardrail refusal without polluting conversation memory."""
    memory = load_genie_memory(uid)
    return GenieChatResponse(
        reply=reply,
        tool_used="none",
        action_cards=[],
        recommendations=[],
        follow_up_suggestions=follow_ups if follow_ups is not None else [],
        provider_used="guardrail",
        model_used="scope-guardrail",
        fallback_triggered=False,
        remembered_preferences=format_remembered_preferences(memory),
    )


def _guard_tool_call(
    user: AuthenticatedUser,
    tool_name: str,
    text: str,
    *,
    has_active_order: bool = False,
    recent_assistant_replies: Sequence[str] = (),
) -> GenieChatResponse | None:
    """Enforce RBAC MCP permission AND message-context guardrail before any tool call."""
    _ensure_mcp_allowed(user, tool_name)
    if not is_tool_call_in_context(tool_name, text, has_active_order=has_active_order):
        return _guardrail_response(
            str(user.id),
            pick_non_repeating_reply(
                OUT_OF_SCOPE_REPLIES, recent_assistant_replies, seed_text=text
            ),
        )
    return None


def _is_track_order_intent(lower: str, *, has_active_order: bool = False) -> bool:
    """Match natural order-tracking questions without hijacking food delivery-time queries."""
    return is_order_tracking_intent(lower, has_active_order=has_active_order)


def _user_has_active_order(uid: str) -> bool:
    """Return True if the authenticated customer has any non-terminal order."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT 1 FROM orders
            WHERE user_id = ? AND status NOT IN ('DELIVERED', 'CANCELLED')
            LIMIT 1
            """,
            (uid,),
        ).fetchone()
    return row is not None


def _build_track_order_response(
    user: AuthenticatedUser,
    uid: str,
    text: str,
    *,
    order_id: str | None = None,
) -> GenieChatResponse:
    """Return live status for the user's owned order (or active/most recent order)."""
    _ensure_mcp_allowed(user, "track_order")
    with get_connection() as conn:
        if order_id:
            row = conn.execute(
                """
                SELECT o.id, o.status, r.name AS restaurant_name,
                       dp.display_name AS delivery_partner_name
                FROM orders o
                JOIN restaurants r ON r.id = o.restaurant_id
                LEFT JOIN delivery_partner_directory dp ON dp.id = o.assigned_partner_id
                WHERE o.id = ? AND o.user_id = ?
                LIMIT 1
                """,
                (order_id, uid),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT o.id, o.status, r.name AS restaurant_name,
                       dp.display_name AS delivery_partner_name
                FROM orders o
                JOIN restaurants r ON r.id = o.restaurant_id
                LEFT JOIN delivery_partner_directory dp ON dp.id = o.assigned_partner_id
                WHERE o.user_id = ?
                ORDER BY CASE WHEN o.status IN ('DELIVERED', 'CANCELLED') THEN 1 ELSE 0 END,
                         o.placed_at DESC
                LIMIT 1
                """,
                (uid,),
            ).fetchone()
    memory = load_genie_memory(uid)
    remembered = format_remembered_preferences(memory)
    if row is None:
        reply = (
            "You don't have any active orders yet. Tell me what you're craving and "
            "I'll recommend a great kitchen nearby."
        )
        append_genie_conversation_turn(uid, text, reply, [])
        return GenieChatResponse(
            reply=reply,
            tool_used="track_order",
            action_cards=[],
            remembered_preferences=remembered,
        )

    status_code = str(row["status"])
    status_label = status_code.replace("_", " ")
    rider_info = (
        f" Assigned delivery partner: {row['delivery_partner_name']}."
        if row["delivery_partner_name"]
        else ""
    )
    if status_code == "DELIVERED":
        reply = f"Your most recent order {row['id']} from {row['restaurant_name']} was delivered."
        follow_ups = ["Reorder my last order", "Recommend high protein food"]
    elif status_code == "CANCELLED":
        reply = f"Your most recent order {row['id']} from {row['restaurant_name']} was cancelled."
        follow_ups = ["Reorder my last order", "Recommend high protein food"]
    else:
        reply = f"Order {row['id']} from {row['restaurant_name']} is currently {status_label}.{rider_info}"
        follow_ups = (
            ["Cancel my order", "Report an issue"]
            if status_code in ("CONFIRMED", "PREPARING")
            else ["Report an issue"]
        )

    append_genie_conversation_turn(uid, text, reply, [])
    return GenieChatResponse(
        reply=reply,
        tool_used="track_order",
        action_cards=[
            GenieActionCard(
                type="order",
                id=row["id"],
                title=f"Order {row['id']}",
                subtitle=f"{row['restaurant_name']} · {status_label}",
                meta=row["delivery_partner_name"] or "Assigning",
                href=f"/orders/{row['id']}",
            )
        ],
        follow_up_suggestions=follow_ups,
        remembered_preferences=remembered,
    )


def _is_dish_ingredient_lookup_intent(lower: str) -> bool:
    """Match genuine dish-inspection queries without hijacking allergy/intolerance statements."""
    if any(
        c in lower
        for c in (
            "i'm ",
            "i’m ",
            "i am ",
            "im ",
            "i have ",
            "intolerant",
            "intolerance",
            "allergic",
            "my allergen",
            "my allergy",
            "avoid ",
            "without ",
            "can't eat",
            "cannot eat",
            "can't have",
            "cannot have",
            "don't eat",
            "do not eat",
            "remember ",
        )
    ):
        return False
    return bool(
        re.search(
            r"\b(?:ingredients?\s+(?:in|of|for)|what\s+ingredients?|allergens?\s+(?:in|of|for)|what\s+is\s+in|does\s+.+\s+contain)\b",
            lower,
        )
    )


def _is_llm_reply_grounded_and_safe(
    llm_reply: str,
    recommendations: list[GenieDishRecommendation],
    preferred_dish_ids: list[str],
    user_id: str,
    effective_filters: GenieFoodFilters,
) -> bool:
    if not llm_reply or not recommendations:
        return False
    # If LLM tried to recommend specific IDs and NONE survived hard filtering, replace its reply.
    if preferred_dish_ids:
        surviving = {d.dish_id for d in recommendations}
        if not any(pid in surviving for pid in preferred_dish_ids):
            return False
    # Never allow LLM prose to mention a dish excluded by hard dietary safety filters.
    excluded_names = list_excluded_dish_names(user_id, effective_filters)
    if excluded_names:
        reply_lower = llm_reply.lower()
        for bad_name in excluded_names:
            if bad_name and bad_name.lower() in reply_lower:
                return False
    return True


def _compose_recommendation_reply(
    dishes: list[GenieDishRecommendation],
    applied_filters: list[str],
    filters_relaxed: bool,
) -> str:
    if not dishes:
        filter_note = (
            f" ({', '.join(applied_filters)})" if applied_filters else ""
        )
        return (
            f"I couldn't find an exact in-stock match for those filters{filter_note}. "
            "Try raising your budget, removing a tag, or asking for top-rated dishes nearby."
        )
    top_names = ", ".join(
        f"{d.dish_name} (₹{d.price} · {d.protein_g}g protein)"
        for d in dishes[:3]
    )
    prefix = (
        "No exact match for every constraint, so I kept your dietary safety filters and picked the closest options: "
        if filters_relaxed
        else "Here are my top picks for you: "
    )
    suffix = (
        f" Filters applied: {', '.join(applied_filters)}."
        if applied_filters
        else ""
    )
    return f"{prefix}{top_names}.{suffix}"


def _is_restaurant_discovery_intent(lower: str) -> bool:
    """Return True only when the user explicitly asks for restaurants/kitchens/places."""
    return bool(
        re.search(
            r"\b(?:restaurants?|kitchens?|places\s+to\s+eat|cafes?|baker(?:y|ies)|diners?|eater(?:y|ies))\b",
            lower,
        )
    )


def _cards_from_dishes(
    dishes: list[GenieDishRecommendation],
) -> list[GenieActionCard]:
    return [
        GenieActionCard(
            type="dish",
            id=d.dish_id,
            title=d.dish_name,
            subtitle=f"{d.restaurant_name} · {d.calories} kcal · {d.protein_g}g protein",
            meta=f"₹{d.price} · ★ {d.rating:.1f}",
            href=d.href,
        )
        for d in dishes[:3]
    ]


def _cards_from_restaurants(
    matching_restaurants: list[dict[str, Any]],
) -> list[GenieActionCard]:
    return [
        GenieActionCard(
            type="restaurant",
            id=str(r["id"]),
            title=str(r["name"]),
            subtitle=f"{' · '.join(r['cuisines'])} · {r['distance_km']} km",
            meta=f"★ {r['rating']} · ₹{r['cost_for_two']} for two",
            href=f"/restaurants/{r['id']}",
        )
        for r in matching_restaurants[:3]
    ]


@router.get(
    "/recommendations",
    response_model=GenieRecommendationsOverviewResponse,
)
def genie_recommendations(
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_USE_GENIE)
    ),
) -> GenieRecommendationsOverviewResponse:
    """Return personalized initial dish picks, memory summary, saved history, and provider status."""
    if not is_agent_enabled("genie"):
        raise HTTPException(503, "Genie is currently unavailable.")
    _ensure_mcp_allowed(user, "get_menu")
    uid = str(user.id)
    ctx = load_user_recommendation_context(uid)
    memory = load_genie_memory(uid)
    mem_filters = GenieFoodFilters(
        exclude_allergens=list(memory.exclude_allergens),
        dietary_tags=list(memory.dietary_tags),
        veg_only=memory.veg_only,
        pure_veg_kitchen_only=memory.pure_veg_kitchen_only,
        spice_level=memory.spice_level,
    )
    bundle = recommend_food(
        uid,
        mem_filters,
        limit=4,
        avoid_profile_allergens_when_possible=True,
    )
    saved_turns = [
        GenieHistoryTurn(role=t["role"], content=t["content"])  # type: ignore[arg-type]
        for t in memory.recent_turns[-20:]
        if t.get("role") in ("user", "assistant") and t.get("content")
    ]
    return GenieRecommendationsOverviewResponse(
        profile_summary={
            "diet_preference": ctx.diet_preference,
            "spice_level": ctx.spice_level,
            "default_budget": ctx.default_budget,
            "allergens_count": len(ctx.allergens) + len(ctx.allergen_ingredients),
        },
        recommendations=bundle.recommendations,
        quick_filters=QUICK_FILTER_CHIPS,
        provider_status=get_llm_provider_status(),
        remembered_preferences=format_remembered_preferences(memory),
        saved_history=saved_turns,
        pending_action=get_latest_pending_action_view(uid),
    )


@router.get("/actions/pending", response_model=GeniePendingActionView | None)
def genie_get_pending_action(
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_USE_GENIE)
    ),
) -> GeniePendingActionView | None:
    """Return the authenticated customer's active pending Genie action, if any."""
    return get_latest_pending_action_view(str(user.id))


@router.post("/actions/{action_id}/confirm", response_model=GenieChatResponse)
def genie_confirm_action(
    action_id: str,
    payload: GenieActionConfirmRequest,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_USE_GENIE)
    ),
) -> GenieChatResponse:
    """Approve or decline a pending permission-gated Genie action owned by this user."""
    if payload.decision == "APPROVE" and not is_agent_enabled("genie"):
        raise HTTPException(503, "Genie is currently unavailable.")
    uid = str(user.id)
    with get_connection() as conn:
        row = conn.execute(
            "SELECT user_id, tool_name FROM genie_pending_actions WHERE id = ?",
            (action_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Pending action not found.")
    if str(row["user_id"]) != uid:
        raise HTTPException(status_code=403, detail="You do not own this pending action.")
    _ensure_mcp_allowed(user, str(row["tool_name"]))

    outcome = resolve_pending_action(
        user_id=uid,
        action_id=action_id,
        decision=payload.decision,
        edited_comment=payload.edited_comment,
        edited_rating=payload.edited_rating,
    )
    memory = load_genie_memory(uid)
    append_genie_conversation_turn(
        uid,
        f"[{payload.decision}]",
        outcome.reply,
        [],
    )
    return GenieChatResponse(
        reply=outcome.reply,
        tool_used=outcome.tool_used,
        action_cards=[GenieActionCard(**c) for c in outcome.action_cards],
        cart_updated=outcome.cart_updated,
        order_placed=outcome.order_placed,
        review_submitted=outcome.review_submitted,
        resolved_action_id=outcome.resolved_action_id,
        resolved_action_status=outcome.resolved_action_status,
        follow_up_suggestions=outcome.follow_up_suggestions,
        remembered_preferences=format_remembered_preferences(memory),
    )


@router.delete("/memory", response_model=GenieClearMemoryResponse)
def genie_clear_memory(
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_USE_GENIE)
    ),
) -> GenieClearMemoryResponse:
    """Clear the authenticated customer's persisted Genie context memory & saved chat turns."""
    _ensure_mcp_allowed(user, "get_menu")
    clear_genie_memory(str(user.id))
    supersede_pending_actions(str(user.id))
    return GenieClearMemoryResponse(cleared=True, remembered_preferences=[])


@router.post("/chat", response_model=GenieChatResponse)
def genie_chat(
    payload: GenieChatRequest,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_USE_GENIE)
    ),
) -> GenieChatResponse:
    """Personal customer Genie assistant routed strictly through the 8 MCP customer tools."""
    if not is_agent_enabled("genie"):
        raise HTTPException(503, "Genie is currently unavailable.")
    text = payload.message.strip()
    lower = text.lower()
    uid = str(user.id)

    # Never substitute another kitchen for an explicit numbered catalog name.
    named = re.search(r"\border from ([a-z]+(?: [a-z]+){0,3} [0-9]{1,3})\b", lower)
    if named:
        from app.database.db import get_connection

        _ensure_mcp_allowed(user, "search_restaurants")
        with get_connection() as conn:
            match = conn.execute(
                "SELECT id FROM restaurants WHERE LOWER(name) = ? AND is_open = 1",
                (named.group(1),),
            ).fetchone()
        if not match:
            return GenieChatResponse(
                reply="I couldn't find that open restaurant. Could you confirm the name or choose another kitchen?",
                tool_used="search_restaurants",
            )

    # 0. Explicit memory reset command
    if is_memory_reset_intent(text):
        _ensure_mcp_allowed(user, "search_restaurants")
        clear_genie_memory(uid)
        supersede_pending_actions(uid)
        bundle = recommend_food(uid, GenieFoodFilters(), limit=4)
        action_cards = (
            _cards_from_restaurants(bundle.matching_restaurants)
            if (_is_restaurant_discovery_intent(lower) or not bundle.recommendations)
            else _cards_from_dishes(bundle.recommendations)
        )
        return GenieChatResponse(
            reply="Done! I've cleared my conversation memory and remembered preferences. Tell me what you're craving now.",
            tool_used="search_restaurants",
            action_cards=action_cards,
            recommendations=bundle.recommendations,
            follow_up_suggestions=bundle.follow_up_suggestions,
            restaurants_filter_href=bundle.restaurants_filter_href,
            remembered_preferences=[],
        )

    # 0b. Conversational approval/rejection for an active pending permission-gated action
    pending_row = get_latest_pending_action_row(uid)
    if pending_row is not None:
        conv_decision = parse_conversational_confirmation(text)
        if conv_decision is not None:
            _ensure_mcp_allowed(user, str(pending_row["tool_name"]))
            outcome = resolve_pending_action(
                user_id=uid,
                action_id=str(pending_row["id"]),
                decision=conv_decision,
            )
            memory = load_genie_memory(uid)
            append_genie_conversation_turn(uid, text, outcome.reply, [])
            return GenieChatResponse(
                reply=outcome.reply,
                tool_used=outcome.tool_used,
                action_cards=[GenieActionCard(**c) for c in outcome.action_cards],
                cart_updated=outcome.cart_updated,
                order_placed=outcome.order_placed,
                review_submitted=outcome.review_submitted,
                resolved_action_id=outcome.resolved_action_id,
                resolved_action_status=outcome.resolved_action_status,
                follow_up_suggestions=outcome.follow_up_suggestions,
                remembered_preferences=format_remembered_preferences(memory),
            )

    # 0c. Pre-LLM deterministic scope, prompt-injection, smalltalk & cross-user data guardrails
    has_active = _user_has_active_order(uid)
    recent_assistant_replies = [
        t.content for t in payload.history if t.role == "assistant"
    ]
    verdict = evaluate_message_scope(
        uid,
        text,
        has_active_order=has_active,
        recent_assistant_replies=recent_assistant_replies,
    )
    if not verdict.allowed:
        return _guardrail_response(
            uid,
            verdict.reply,
            follow_ups=list(verdict.follow_ups),
        )

    # 1. Track order (natural-language + short contextual follow-ups when an order is active)
    is_tracking = _is_track_order_intent(lower)
    if not is_tracking and len(lower.split()) <= 6:
        is_tracking = _is_track_order_intent(lower, has_active_order=has_active)
    if is_tracking:
        if (
            blocked := _guard_tool_call(
                user,
                "track_order",
                lower,
                has_active_order=has_active,
                recent_assistant_replies=recent_assistant_replies,
            )
        ) is not None:
            return blocked
        return _build_track_order_response(
            user, uid, text, order_id=verdict.owned_order_id
        )

    # 2. Cancel latest cancellable order (permission-gated)
    if "cancel order" in lower or "cancel my order" in lower:
        if (
            blocked := _guard_tool_call(
                user, "cancel_order", lower, has_active_order=has_active
            )
        ) is not None:
            return blocked
        proposal = propose_cancel_order(user_id=uid)
        memory = load_genie_memory(uid)
        append_genie_conversation_turn(uid, text, proposal.reply, [])
        return GenieChatResponse(
            reply=proposal.reply,
            tool_used=proposal.tool_used,
            requires_confirmation=proposal.requires_confirmation,
            pending_action=proposal.pending_action,
            action_cards=[GenieActionCard(**c) for c in proposal.action_cards],
            follow_up_suggestions=proposal.follow_up_suggestions,
            remembered_preferences=format_remembered_preferences(memory),
        )

    # 2b. Food review detection & AI enhancement (permission-gated)
    if is_review_feedback_intent(lower):
        if (
            blocked := _guard_tool_call(
                user, "submit_review", lower, has_active_order=has_active
            )
        ) is not None:
            return blocked
        proposal = propose_submit_review(user_id=uid, text=text)
        memory = load_genie_memory(uid)
        append_genie_conversation_turn(uid, text, proposal.reply, [])
        return GenieChatResponse(
            reply=proposal.reply,
            tool_used=proposal.tool_used,
            requires_confirmation=proposal.requires_confirmation,
            pending_action=proposal.pending_action,
            action_cards=[GenieActionCard(**c) for c in proposal.action_cards],
            follow_up_suggestions=proposal.follow_up_suggestions,
            provider_used=proposal.provider_used,
            model_used=proposal.model_used,
            fallback_triggered=proposal.fallback_triggered,
            remembered_preferences=format_remembered_preferences(memory),
        )

    # 2b-track. Track own support tickets / complaints / service requests
    mentioned_ticket_ids = extract_ticket_ids(text)
    is_support_tracking_query = bool(mentioned_ticket_ids) or any(
        k in lower
        for k in (
            "track my complaint",
            "track complaint",
            "track my ticket",
            "track ticket",
            "track my support",
            "track support",
            "my support tickets",
            "my tickets",
            "my complaints",
            "my service requests",
            "service requests",
            "status of ticket",
            "status of my ticket",
            "status of my complaint",
            "support status",
            "complaint status",
        )
    )
    if is_support_tracking_query:
        if (
            blocked := _guard_tool_call(
                user, "report_order_issue", lower, has_active_order=has_active
            )
        ) is not None:
            return blocked
        tickets = list_support_tickets_for_user(uid)
        if mentioned_ticket_ids:
            tickets = [t for t in tickets if t.id in mentioned_ticket_ids]
        memory = load_genie_memory(uid)
        if not tickets:
            reply = (
                "You don't have any support tickets or service requests yet. "
                "You can raise a complaint directly in Support anytime."
            )
            append_genie_conversation_turn(uid, text, reply, [])
            return GenieChatResponse(
                reply=reply,
                tool_used="report_order_issue",
                action_cards=[
                    GenieActionCard(
                        type="support",
                        id="support-new",
                        title="Open Support Desk",
                        subtitle="File a new complaint or service request",
                        href="/support?compose=1",
                    )
                ],
                remembered_preferences=format_remembered_preferences(memory),
            )
        top = tickets[:3]
        if len(top) == 1:
            t = top[0]
            note_suffix = f" Resolution note: {t.resolution_note}" if t.resolution_note else ""
            reply = (
                f"Ticket {t.id} ({t.subject}) is currently {t.status.replace('_', ' ')}."
                f"{note_suffix}"
            )
        else:
            summary_parts = [f"{t.id} ({t.status.replace('_', ' ')})" for t in top]
            reply = (
                f"You have {len(tickets)} support request(s). Latest: "
                + ", ".join(summary_parts)
                + ". Tap a ticket below for the full timeline."
            )
        append_genie_conversation_turn(uid, text, reply, [])
        return GenieChatResponse(
            reply=reply,
            tool_used="report_order_issue",
            action_cards=[
                GenieActionCard(
                    type="support",
                    id=t.id,
                    title=f"{t.id} · {t.status.replace('_', ' ')}",
                    subtitle=t.subject,
                    meta=t.requested_resolution.replace("_", " ").title(),
                    href=f"/support?ticket={t.id}",
                )
                for t in top
            ],
            remembered_preferences=format_remembered_preferences(memory),
        )

    # 2b-sched. Recurring meal schedule creation, listing, history & management
    if any(
        k in lower
        for k in (
            "my schedules",
            "show schedules",
            "recurring meals",
            "list schedules",
            "meal schedules",
            "schedule history",
            "what happened to my recurring",
            "what happened to my schedule",
            "scheduled meal",
            "last attempt",
        )
    ):
        from app.modules.schedules.service import list_meal_schedules, list_schedule_runs

        _status_labels = {
            "ORDERED": "Successful",
            "AWAITING_APPROVAL": "Pending Approval",
            "CHECKOUT_REQUIRED": "Checkout Required",
            "PAUSED_CONDITION": "Paused (needs review)",
            "SKIPPED": "Skipped",
            "RETRYING": "Retrying",
            "FAILED": "Failed",
            "RUNNING": "Running",
        }
        scheds = list_meal_schedules(uid)
        memory = load_genie_memory(uid)
        cards: list[GenieActionCard] = []
        if not scheds:
            reply_txt = "You have no recurring meal schedules yet. Try saying: 'Order a high-protein vegetarian breakfast every weekday at 8 AM under ₹250' or open Schedules."
        else:
            lines: list[str] = []
            for s in scheds[:5]:
                runs = list_schedule_runs(uid, s.id)
                last = runs[0] if runs else None
                if last:
                    outcome = _status_labels.get(last.status, last.status)
                    order_part = f" · Order {last.order_id}" if last.order_id else ""
                    reason_part = f" ({last.reason})" if last.reason else ""
                    lines.append(
                        f"- {s.id} ({s.status}): {s.title} · {s.schedule_kind} {s.time_of_day} {s.timezone} · "
                        f"Last attempt: {outcome} at {last.updated_at} [scheduled {last.scheduled_for} {last.timezone}]{order_part}{reason_part} · "
                        f"Next: {s.next_run_at or 'None'}"
                    )
                    if last.order_id:
                        cards.append(
                            GenieActionCard(
                                type="order",
                                id=last.order_id,
                                title=f"Order {last.order_id} ({s.title})",
                                subtitle=f"From scheduled run {last.occurrence_key} · {outcome}",
                                meta=outcome,
                                href=f"/orders/{last.order_id}",
                            )
                        )
                    elif last.status in ("PAUSED_CONDITION", "AWAITING_APPROVAL", "CHECKOUT_REQUIRED"):
                        cards.append(
                            GenieActionCard(
                                type="schedule",
                                id=s.id,
                                title=f"Review changes: {s.title}",
                                subtitle=f"{outcome} · {last.reason[:80]}",
                                meta="Review Changes",
                                href="/schedules",
                            )
                        )
                else:
                    lines.append(
                        f"- {s.id} ({s.status}): {s.title} · {s.schedule_kind} {s.time_of_day} {s.timezone} · "
                        f"No runs yet · Next: {s.next_run_at or 'None'}"
                    )
                cards.append(
                    GenieActionCard(
                        type="schedule",
                        id=s.id,
                        title=s.title,
                        subtitle=f"{s.schedule_kind} · {s.time_of_day} {s.timezone} · Next: {s.next_run_at or 'Paused'}",
                        meta=s.status,
                        href="/schedules",
                    )
                )
            reply_txt = "Here are your recurring meal schedules and recent history:\n" + "\n".join(lines)
        append_genie_conversation_turn(uid, text, reply_txt, [])
        return GenieChatResponse(
            reply=reply_txt,
            tool_used="list_meal_schedules",
            action_cards=cards[:6]
            or [
                GenieActionCard(
                    type="schedule",
                    id="schedules",
                    title="Open Meal Schedules",
                    subtitle="Create & manage recurring orders",
                    href="/schedules",
                )
            ],
            remembered_preferences=format_remembered_preferences(memory),
        )

    if any(k in lower for k in ("every weekday", "every day", "daily at", "weekdays at", "weekends at", "schedule a meal", "recurring order", "repeat every")):
        memory = load_genie_memory(uid)
        proposal = propose_meal_schedule_from_text(user_id=uid, text=text, memory=memory)
        append_genie_conversation_turn(uid, text, proposal.reply, [])
        return GenieChatResponse(
            reply=proposal.reply,
            tool_used=proposal.tool_used,
            requires_confirmation=proposal.requires_confirmation,
            pending_action=proposal.pending_action,
            action_cards=[GenieActionCard(**c) for c in proposal.action_cards],
            follow_up_suggestions=proposal.follow_up_suggestions,
            remembered_preferences=format_remembered_preferences(memory),
        )

    # 2b-wellness. Optional delivery partner break, hydration & refreshment suggestions
    if user.account_type.value == "DELIVERY_PARTNER" and any(
        k in lower for k in ("break", "hydration", "water", "refreshment", "rest", "fatigue", "tired")
    ):
        from app.modules.delivery_partners.wellness_service import get_delivery_wellness_recommendations
        rec = get_delivery_wellness_recommendations(uid)
        memory = load_genie_memory(uid)
        top_msg = " ".join(f"{s['title']}: {s['detail']}" for s in rec["suggestions"][:2])
        reply_txt = f"{top_msg} (Advisory only — never alters your availability.)"
        append_genie_conversation_turn(uid, text, reply_txt, [])
        return GenieChatResponse(
            reply=reply_txt,
            tool_used="delivery_wellness_recommendations",
            action_cards=[
                GenieActionCard(
                    type="wellness",
                    id="delivery-dashboard",
                    title="View Break & Hydration Card",
                    subtitle="Manage opt-in consent & manual inputs",
                    href="/delivery/dashboard",
                )
            ],
            remembered_preferences=format_remembered_preferences(memory),
        )

    # 2c. Report order issue / refund / replacement support ticket (permission-gated)
    if any(
        k in lower
        for k in (
            "report order issue",
            "report an issue",
            "request a refund",
            "want a refund",
            "missing item",
            "damaged packaging",
            "wrong order",
            "unsafe food",
            "food poisoning",
            "file a complaint",
        )
    ):
        if (
            blocked := _guard_tool_call(
                user, "report_order_issue", lower, has_active_order=has_active
            )
        ) is not None:
            return blocked
        proposal = propose_report_order_issue(user_id=uid, text=text)
        memory = load_genie_memory(uid)
        append_genie_conversation_turn(uid, text, proposal.reply, [])
        return GenieChatResponse(
            reply=proposal.reply,
            tool_used=proposal.tool_used,
            requires_confirmation=proposal.requires_confirmation,
            pending_action=proposal.pending_action,
            action_cards=[GenieActionCard(**c) for c in proposal.action_cards],
            follow_up_suggestions=proposal.follow_up_suggestions,
            remembered_preferences=format_remembered_preferences(memory),
        )

    # 2d. Reorder past order (permission-gated)
    if any(k in lower for k in ("reorder", "order again", "repeat my last order", "repeat last order")):
        if (
            blocked := _guard_tool_call(
                user, "reorder_past_order", lower, has_active_order=has_active
            )
        ) is not None:
            return blocked
        proposal = propose_reorder_past_order(user_id=uid, text=text)
        memory = load_genie_memory(uid)
        append_genie_conversation_turn(uid, text, proposal.reply, [])
        return GenieChatResponse(
            reply=proposal.reply,
            tool_used=proposal.tool_used,
            requires_confirmation=proposal.requires_confirmation,
            pending_action=proposal.pending_action,
            action_cards=[GenieActionCard(**c) for c in proposal.action_cards],
            follow_up_suggestions=proposal.follow_up_suggestions,
            remembered_preferences=format_remembered_preferences(memory),
        )

    # 2e. Clear cart (permission-gated)
    if any(k in lower for k in ("clear cart", "clear my cart", "empty cart", "empty my cart")):
        if (
            blocked := _guard_tool_call(
                user, "clear_cart", lower, has_active_order=has_active
            )
        ) is not None:
            return blocked
        proposal = propose_clear_cart(user_id=uid)
        memory = load_genie_memory(uid)
        append_genie_conversation_turn(uid, text, proposal.reply, [])
        return GenieChatResponse(
            reply=proposal.reply,
            tool_used=proposal.tool_used,
            requires_confirmation=proposal.requires_confirmation,
            pending_action=proposal.pending_action,
            follow_up_suggestions=proposal.follow_up_suggestions,
            remembered_preferences=format_remembered_preferences(memory),
        )

    # 2f. Manage cart options: coupons, tips, cutlery, cooking instructions (permission-gated)
    if any(
        k in lower
        for k in (
            "apply coupon",
            "apply best coupon",
            "best coupon",
            "twiggy50",
            "herb20",
            "freedel",
            "no cutlery",
            "without cutlery",
            "opt out of cutlery",
            "include cutlery",
            "cooking instructions",
            "delivery tip",
        )
    ) or (re.search(r"\btip\b", lower) and re.search(r"\d", lower)):
        if (
            blocked := _guard_tool_call(
                user, "manage_cart_options", lower, has_active_order=has_active
            )
        ) is not None:
            return blocked
        proposal = propose_manage_cart_options(user_id=uid, text=text)
        memory = load_genie_memory(uid)
        append_genie_conversation_turn(uid, text, proposal.reply, [])
        return GenieChatResponse(
            reply=proposal.reply,
            tool_used=proposal.tool_used,
            requires_confirmation=proposal.requires_confirmation,
            pending_action=proposal.pending_action,
            follow_up_suggestions=proposal.follow_up_suggestions,
            remembered_preferences=format_remembered_preferences(memory),
        )

    # 2g. Explicit profile preference updates (permission-gated; does not hijack conversational memory)
    profile_proposal = propose_update_profile_preferences(user_id=uid, text=text)
    if profile_proposal is not None:
        if (
            blocked := _guard_tool_call(
                user, "update_profile_preferences", lower, has_active_order=has_active
            )
        ) is not None:
            return blocked
        memory = load_genie_memory(uid)
        append_genie_conversation_turn(uid, text, profile_proposal.reply, [])
        return GenieChatResponse(
            reply=profile_proposal.reply,
            tool_used=profile_proposal.tool_used,
            requires_confirmation=profile_proposal.requires_confirmation,
            pending_action=profile_proposal.pending_action,
            follow_up_suggestions=profile_proposal.follow_up_suggestions,
            remembered_preferences=format_remembered_preferences(memory),
        )

    # 3. View / preview cart
    if any(
        k in lower
        for k in ("view cart", "my cart", "show cart", "preview order", "show bill", "checkout")
    ):
        tool = "preview_order" if "preview" in lower or "bill" in lower else "view_cart"
        if (
            blocked := _guard_tool_call(user, tool, lower, has_active_order=has_active)
        ) is not None:
            return blocked
        cart = get_cart_state(uid)
        if not cart.items:
            return GenieChatResponse(
                reply="Your cart is empty right now. Ask me for top-rated dishes, veg meals under ₹250, or high-protein bowls to get started.",
                tool_used=tool,
            )
        summary = ", ".join(f"{i.quantity}× {i.name}" for i in cart.items)
        return GenieChatResponse(
            reply=f"Your cart from {cart.restaurant_name} has {summary}. Total to pay: ₹{cart.bill.grand_total} (including ₹{cart.bill.tax_amount} GST & ₹{cart.bill.delivery_fee} delivery).",
            tool_used=tool,
            action_cards=[
                GenieActionCard(
                    type="cart",
                    id="cart",
                    title="Open Cart & Checkout",
                    subtitle=f"{cart.item_count} item(s) from {cart.restaurant_name}",
                    meta=f"₹{cart.bill.grand_total}",
                    href="/cart",
                )
            ],
        )

    # 4. Add item to cart (permission-gated)
    if lower.startswith("add ") or "add to cart" in lower:
        if (
            blocked := _guard_tool_call(
                user, "add_to_cart", lower, has_active_order=has_active
            )
        ) is not None:
            return blocked
        memory = load_genie_memory(uid)
        proposal = propose_add_to_cart(user_id=uid, text=text, memory=memory)
        append_genie_conversation_turn(uid, text, proposal.reply, [])
        return GenieChatResponse(
            reply=proposal.reply,
            tool_used=proposal.tool_used,
            requires_confirmation=proposal.requires_confirmation,
            pending_action=proposal.pending_action,
            action_cards=[GenieActionCard(**c) for c in proposal.action_cards],
            follow_up_suggestions=proposal.follow_up_suggestions,
            remembered_preferences=format_remembered_preferences(memory),
        )

    # 5. Place existing cart order shortcut (permission-gated)
    if "place order" in lower or "place my order" in lower or "order now" in lower:
        if (
            blocked := _guard_tool_call(
                user, "place_order", lower, has_active_order=has_active
            )
        ) is not None:
            return blocked
        proposal = propose_place_cart_order(user_id=uid, text=text)
        memory = load_genie_memory(uid)
        append_genie_conversation_turn(uid, text, proposal.reply, [])
        return GenieChatResponse(
            reply=proposal.reply,
            tool_used=proposal.tool_used,
            requires_confirmation=proposal.requires_confirmation,
            pending_action=proposal.pending_action,
            action_cards=[GenieActionCard(**c) for c in proposal.action_cards],
            follow_up_suggestions=proposal.follow_up_suggestions,
            remembered_preferences=format_remembered_preferences(memory),
        )

    # 5b. Autonomous smart ordering (price + spice + user history/prefs + fastest delivery, permission-gated)
    if is_smart_order_intent(lower):
        if (
            blocked := _guard_tool_call(
                user, "place_order", lower, has_active_order=has_active
            )
        ) is not None:
            return blocked
        ctx = load_user_recommendation_context(uid)
        memory_state, _newly = update_genie_memory_from_user_turn(uid, text)
        effective_history = merge_conversation_history(
            payload.history, memory_state.recent_turns
        )
        order_filters = extract_food_filters(
            text,
            history=effective_history,
            overrides=payload.filters,
            default_budget=ctx.default_budget,
            memory=memory_state,
        )
        # Optional LLM filter enrichment when no deterministic criteria were parsed
        has_parsed_criteria = bool(
            order_filters.min_protein_g is not None
            or order_filters.max_calories is not None
            or order_filters.spice_level is not None
            or order_filters.max_price is not None
            or order_filters.target_price is not None
            or order_filters.cuisines
            or order_filters.search_query
            or order_filters.prefer_fastest
            or order_filters.dietary_tags
            or order_filters.min_rating is not None
        )
        if not has_parsed_criteria:
            provider_status = get_llm_provider_status()
            if provider_status.get("gemini_configured") or provider_status.get("openrouter_configured"):
                compact_catalog = build_compact_catalog_for_llm(
                    uid,
                    safety_filters=order_filters,
                    remembered_preferences=format_remembered_preferences(memory_state),
                )
                enrich_prompt = json.dumps(
                    {
                        "user_message": text,
                        "remembered_preferences": format_remembered_preferences(memory_state),
                        "recent_history": effective_history[-6:],
                        "catalog": compact_catalog,
                    },
                    ensure_ascii=False,
                )
                llm_decision, _fb, _errs = generate_genie_llm_decision(
                    GENIE_SYSTEM_PROMPT, enrich_prompt
                )
                if (
                    llm_decision is not None
                    and llm_decision.payload.get("tool") != "out_of_scope"
                ):
                    order_filters = merge_llm_filters(
                        order_filters, llm_decision.payload.get("filters")
                    )
        proposal = propose_smart_order(
            user_id=uid,
            text=text,
            filters=order_filters,
            memory=memory_state,
        )
        append_genie_conversation_turn(uid, text, proposal.reply, [])
        return GenieChatResponse(
            reply=proposal.reply,
            tool_used=proposal.tool_used,
            requires_confirmation=proposal.requires_confirmation,
            pending_action=proposal.pending_action,
            action_cards=[GenieActionCard(**c) for c in proposal.action_cards],
            follow_up_suggestions=proposal.follow_up_suggestions,
            remembered_preferences=format_remembered_preferences(memory_state),
        )

    # 6. Explicit ingredient / allergen lookup (keeps exact ingredient lists accurate)
    if _is_dish_ingredient_lookup_intent(lower):
        if (
            blocked := _guard_tool_call(
                user, "get_menu", lower, has_active_order=has_active
            )
        ) is not None:
            return blocked
        with get_connection() as conn:
            rows = conn.execute(
                """
                SELECT m.id, m.restaurant_id, m.name, m.price, m.calories, m.protein_g,
                       m.ingredients_json, m.allergens_json, m.dietary_tags_json,
                       m.stock_quantity, m.is_available, m.manual_out_of_stock,
                       r.name AS restaurant_name
                FROM menu_items m
                JOIN restaurants r ON r.id = m.restaurant_id
                ORDER BY m.rating DESC
                """
            ).fetchall()
        matched = [
            r
            for r in rows
            if any(
                tok in r["name"].lower() or tok in r["restaurant_name"].lower()
                for tok in lower.split()
                if len(tok) > 3
            )
        ]
        pick = matched[0] if matched else rows[0]
        ing_names = [i["name"] for i in json.loads(pick["ingredients_json"])]
        allergens = json.loads(pick["allergens_json"])
        tags = json.loads(pick["dietary_tags_json"] or "[]")
        stock_left = (
            int(pick["stock_quantity"] or 0)
            if (bool(pick["is_available"]) and not bool(pick["manual_out_of_stock"]))
            else 0
        )
        tag_text = f" Dietary tags: {', '.join(tags)}." if tags else ""
        allergen_text = (
            f" Allergens: {', '.join(allergens)}."
            if allergens
            else " No major allergens listed."
        )
        stock_text = (
            f" Stock: {stock_left} serving(s) available."
            if stock_left > 0
            else " Currently out of stock."
        )
        return GenieChatResponse(
            reply=f"{pick['name']} ({pick['restaurant_name']}, ₹{pick['price']}, {pick['calories']} kcal, {pick['protein_g']}g protein) contains: {', '.join(ing_names)}.{tag_text}{allergen_text}{stock_text}",
            tool_used="get_menu",
            action_cards=[
                GenieActionCard(
                    type="restaurant",
                    id=pick["restaurant_id"],
                    title=pick["name"],
                    subtitle=f"Open {pick['restaurant_name']} menu",
                    meta=f"₹{pick['price']}",
                    href=f"/restaurants/{pick['restaurant_id']}",
                )
            ],
        )

    # 7. Food finding, multi-criteria filtering & personalized recommendations
    #    Primary: Gemini Flash-Lite | Failsafe: OpenRouter | Offline fallback: Local engine
    ctx = load_user_recommendation_context(uid)
    memory_state, newly_remembered = update_genie_memory_from_user_turn(uid, text)
    effective_history = merge_conversation_history(
        payload.history, memory_state.recent_turns
    )
    base_filters = extract_food_filters(
        text,
        history=effective_history,
        overrides=payload.filters,
        default_budget=ctx.default_budget,
        memory=memory_state,
    )
    remembered_labels = format_remembered_preferences(memory_state)

    compact_catalog = build_compact_catalog_for_llm(
        uid,
        safety_filters=base_filters,
        remembered_preferences=remembered_labels,
    )
    recent_turns = effective_history[-12:]
    user_prompt = json.dumps(
        {
            "user_message": text,
            "remembered_preferences": remembered_labels,
            "recent_history": recent_turns,
            "parsed_baseline_filters": base_filters.model_dump(exclude_none=True),
            "catalog": compact_catalog,
        },
        ensure_ascii=False,
    )

    llm_decision, fallback_triggered, _errors = generate_genie_llm_decision(
        GENIE_SYSTEM_PROMPT, user_prompt
    )

    tool_used = "search_restaurants"
    preferred_dish_ids: list[str] = []
    effective_filters = base_filters
    provider_used = "local_fallback"
    model_used = "deterministic-recommender"
    llm_reply = ""

    if llm_decision is not None:
        provider_used = llm_decision.provider
        model_used = llm_decision.model
        raw_payload = llm_decision.payload
        requested_tool = raw_payload.get("tool")
        if requested_tool == "out_of_scope":
            return _guardrail_response(
                uid,
                pick_non_repeating_reply(
                    OUT_OF_SCOPE_REPLIES, recent_assistant_replies, seed_text=text
                ),
            )
        if requested_tool == "track_order":
            if is_tool_call_in_context(
                "track_order", lower, has_active_order=has_active
            ):
                return _build_track_order_response(
                    user, uid, text, order_id=verdict.owned_order_id
                )
            return _guardrail_response(
                uid,
                pick_non_repeating_reply(
                    OUT_OF_SCOPE_REPLIES, recent_assistant_replies, seed_text=text
                ),
            )
        if requested_tool in ("search_restaurants", "get_menu"):
            tool_used = requested_tool
        elif requested_tool is not None and not is_tool_call_in_context(
            "search_restaurants", lower, has_active_order=has_active
        ):
            return _guardrail_response(
                uid,
                pick_non_repeating_reply(
                    OUT_OF_SCOPE_REPLIES, recent_assistant_replies, seed_text=text
                ),
            )
        effective_filters = merge_llm_filters(
            base_filters, raw_payload.get("filters")
        )
        raw_ids = raw_payload.get("recommended_dish_ids")
        if isinstance(raw_ids, list):
            preferred_dish_ids = [str(i) for i in raw_ids if i]
        if isinstance(raw_payload.get("reply"), str):
            llm_reply = raw_payload["reply"].strip()

    if (
        blocked := _guard_tool_call(
            user,
            tool_used,
            lower,
            has_active_order=has_active,
            recent_assistant_replies=recent_assistant_replies,
        )
    ) is not None:
        return blocked

    bundle = recommend_food(
        uid,
        effective_filters,
        limit=5,
        preferred_dish_ids=preferred_dish_ids,
    )

    if (
        not bundle.filters_relaxed
        and _is_llm_reply_grounded_and_safe(
            llm_reply,
            bundle.recommendations,
            preferred_dish_ids,
            uid,
            effective_filters,
        )
    ):
        reply_text = llm_reply
    else:
        reply_text = _compose_recommendation_reply(
            bundle.recommendations,
            bundle.applied_filters,
            bundle.filters_relaxed,
        )

    if newly_remembered and not any(
        cue in reply_text.lower() for cue in ("noted", "i'll remember", "remembered")
    ):
        reply_text = (
            f"Noted — I'll remember {', '.join(newly_remembered)} for your recommendations. "
            f"{reply_text}"
        )

    append_genie_conversation_turn(
        uid,
        text,
        reply_text,
        [d.dish_id for d in bundle.recommendations],
    )

    action_cards = (
        _cards_from_restaurants(bundle.matching_restaurants)
        if (_is_restaurant_discovery_intent(lower) or not bundle.recommendations)
        else _cards_from_dishes(bundle.recommendations)
    )

    return GenieChatResponse(
        reply=reply_text,
        tool_used=tool_used,
        action_cards=action_cards,
        recommendations=bundle.recommendations,
        applied_filters=bundle.applied_filters,
        follow_up_suggestions=bundle.follow_up_suggestions,
        restaurants_filter_href=bundle.restaurants_filter_href,
        provider_used=provider_used,
        model_used=model_used,
        fallback_triggered=fallback_triggered,
        remembered_preferences=remembered_labels,
    )

@router.post("/chat/stream")
def stream_genie_chat(
    payload: GenieChatRequest,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_USE_GENIE)),
):
    from fastapi.responses import StreamingResponse

    response = genie_chat(payload, user)

    def events():
        for offset in range(0, len(response.reply), 24):
            yield json.dumps({"delta": response.reply[offset:offset + 24]}) + "\n"
        yield json.dumps({"result": response.model_dump(mode="json")}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
