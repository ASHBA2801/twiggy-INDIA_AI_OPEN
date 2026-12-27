"""Personalized food discovery, multi-criteria filtering & recommendation engine for Genie.

Strictly grounded in the authenticated customer's database records (`restaurants`,
`menu_items`, `customer_profiles`, `customer_addresses`, `orders`). Never fabricates
dishes, prices, stock, or restaurant IDs.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, Field

from app.agent.memory_service import (
    GenieMemoryState,
    canonicalize_allergen_term,
    extract_allergen_exclusions_from_text,
    format_exclusion_label,
)
from app.modules.customers.allergens import get_user_allergen_profile, match_dish_allergens
from app.modules.restaurants.inventory_service import compute_sellable_stock
from app.modules.restaurants.nutrition_agent import derive_dietary_tags_for_existing_dish
from app.modules.restaurants.router import _haversine_km
from app.database.db import get_connection

KNOWN_CUISINES: tuple[str, ...] = (
    "South Indian",
    "Biryani",
    "Pizza",
    "Healthy",
    "North Indian",
    "Coastal",
    "Desserts",
)

ALLERGEN_TERMS: tuple[str, ...] = (
    "peanut",
    "peanuts",
    "nut",
    "nuts",
    "dairy",
    "milk",
    "ghee",
    "gluten",
    "soy",
    "egg",
    "eggs",
    "shellfish",
    "pineapple",
    "sesame",
)

DISH_KEYWORDS: tuple[str, ...] = (
    "dosa",
    "idli",
    "vada",
    "uttapam",
    "biryani",
    "pizza",
    "burrata",
    "margherita",
    "bowl",
    "quinoa",
    "salad",
    "paneer",
    "tikka",
    "masala",
    "curry",
    "roast",
    "tiramisu",
    "cake",
    "brownie",
    "kesari",
    "coffee",
    "appam",
    "prawn",
    "fish",
    "chicken",
    "mutton",
    "naan",
    "parotta",
    "khichdi",
    "soup",
    "wrap",
    "noodles",
    "rice",
)

ALLOWED_SORTS: tuple[str, ...] = (
    "recommended",
    "price_low",
    "price_high",
    "rating",
    "delivery_time",
    "distance",
    "protein_high",
    "calories_low",
)


class GenieFoodFilters(BaseModel):
    model_config = ConfigDict(extra="ignore")

    search_query: str | None = None
    cuisines: list[str] = Field(default_factory=list)
    veg_only: bool | None = None
    pure_veg_kitchen_only: bool = False
    dietary_tags: list[str] = Field(default_factory=list)
    max_price: int | None = None
    target_price: int | None = None
    min_price: int | None = None
    max_calories: int | None = None
    min_protein_g: int | None = None
    spice_level: Literal["Mild", "Medium", "Spicy"] | None = None
    exclude_allergens: list[str] = Field(default_factory=list)
    min_rating: float | None = None
    max_delivery_time_mins: int | None = None
    prefer_fastest: bool = False
    bestseller_only: bool = False
    sort_by: str = "recommended"


class GenieDishRecommendation(BaseModel):
    dish_id: str
    dish_name: str
    category: str
    restaurant_id: str
    restaurant_name: str
    restaurant_locality: str
    price: int
    is_veg: bool
    is_bestseller: bool
    spice_level: str
    calories: int
    protein_g: int
    rating: float
    delivery_time_mins: int
    distance_km: float
    dietary_tags: list[str] = Field(default_factory=list)
    available_stock: int
    image_url: str = ""
    has_allergen_warning: bool = False
    matched_allergens: list[str] = Field(default_factory=list)
    ingredient_data_complete: bool = True
    safety_warnings: list[str] = Field(default_factory=list)
    why_it_fits: list[str] = Field(default_factory=list)
    score: float
    match_reasons: list[str] = Field(default_factory=list)
    href: str


@dataclass
class UserRecommendationContext:
    user_id: str
    diet_preference: str = "Any"
    allergens: list[str] = field(default_factory=list)
    allergen_ingredients: list[str] = field(default_factory=list)
    spice_level: str = "Medium"
    default_budget: int = 350
    favourite_restaurant_ids: set[str] = field(default_factory=set)
    user_lat: float = 12.9716
    user_lng: float = 77.6412
    user_area: str = "Indiranagar"
    ordered_dish_ids: set[str] = field(default_factory=set)
    ordered_restaurant_ids: set[str] = field(default_factory=set)
    restaurant_order_counts: Counter[str] = field(default_factory=Counter)
    dish_order_counts: Counter[str] = field(default_factory=Counter)
    cuisine_counts: Counter[str] = field(default_factory=Counter)


@dataclass
class RecommendationBundle:
    recommendations: list[GenieDishRecommendation]
    matching_restaurants: list[dict[str, Any]]
    applied_filters: list[str]
    follow_up_suggestions: list[str]
    restaurants_filter_href: str
    filters_relaxed: bool
    effective_filters: GenieFoodFilters


def load_user_recommendation_context(user_id: str) -> UserRecommendationContext:
    """Load the signed-in customer's preferences, allergens, address, and order history."""
    ctx = UserRecommendationContext(user_id=user_id)
    with get_connection() as conn:
        prof = conn.execute(
            """
            SELECT diet_preference, allergens_json, allergen_ingredients_json,
                   spice_level, default_budget, favourite_restaurant_ids_json
            FROM customer_profiles WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()
        if prof is not None:
            ctx.diet_preference = str(prof["diet_preference"] or "Any")
            ctx.spice_level = str(prof["spice_level"] or "Medium")
            ctx.default_budget = int(prof["default_budget"] or 350)
            ctx.favourite_restaurant_ids = set(
                json.loads(prof["favourite_restaurant_ids_json"] or "[]")
            )
        allergens, allergen_ingredients = get_user_allergen_profile(conn, user_id)
        ctx.allergens = allergens
        ctx.allergen_ingredients = allergen_ingredients

        addr = conn.execute(
            """
            SELECT lat, lng, area FROM customer_addresses
            WHERE user_id = ?
            ORDER BY is_default DESC, created_at ASC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        if addr is not None:
            ctx.user_lat = float(addr["lat"])
            ctx.user_lng = float(addr["lng"])
            ctx.user_area = str(addr["area"] or "Indiranagar")

        orders = conn.execute(
            """
            SELECT o.restaurant_id, o.items_snapshot_json, r.cuisine_tags_json
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            WHERE o.user_id = ? AND o.status != 'CANCELLED'
            ORDER BY o.placed_at DESC
            LIMIT 25
            """,
            (user_id,),
        ).fetchall()
        for row in orders:
            rid = str(row["restaurant_id"])
            ctx.ordered_restaurant_ids.add(rid)
            ctx.restaurant_order_counts[rid] += 1
            for tag in json.loads(row["cuisine_tags_json"] or "[]"):
                ctx.cuisine_counts[str(tag)] += 1
            for item in json.loads(row["items_snapshot_json"] or "[]"):
                mid = item.get("menu_item_id")
                if mid:
                    mid_str = str(mid)
                    ctx.ordered_dish_ids.add(mid_str)
                    ctx.dish_order_counts[mid_str] += max(1, int(item.get("quantity") or 1))
    return ctx


def _extract_single_message_filters(
    message: str, default_budget: int = 250
) -> GenieFoodFilters:
    lower = message.lower().strip()
    f = GenieFoodFilters()

    # Reset markers
    if any(k in lower for k in ("reset filter", "clear filter", "show all", "any food")):
        return f

    # Pure veg / Veg / Non-veg
    has_non_veg = bool(
        re.search(r"\bnon[\s-]?veg\b|\bchicken\b|\bmutton\b|\bfish\b|\bprawn\b", lower)
    )
    if "pure veg" in lower:
        f.veg_only = True
        f.pure_veg_kitchen_only = True
    elif has_non_veg:
        f.veg_only = False
    elif re.search(r"\b(veg|vegetarian)\b", lower):
        f.veg_only = True

    # Dietary tags
    if "vegan" in lower:
        f.dietary_tags.append("Vegan")
        if f.veg_only is None:
            f.veg_only = True
    if "gluten free" in lower or "gluten-free" in lower:
        f.dietary_tags.append("Gluten-Free")
        if "gluten" not in f.exclude_allergens:
            f.exclude_allergens.append("gluten")
    if "low carb" in lower or "keto" in lower:
        f.dietary_tags.append("Low-Carb")
    if "high fiber" in lower or "high-fiber" in lower or "fibre" in lower:
        f.dietary_tags.append("High-Fiber")

    # Price bounds (hard ceiling vs approximate target budget)
    max_price_match = re.search(
        r"(?:under|below|less than|max|within|upto|up to)\s*(?:₹|rs\.?|inr)?\s*(\d{2,4})(?!\s*(?:min|mins|minute|minutes|kcal|cal|calories|g\b|gm|grams))",
        lower,
    )
    if max_price_match:
        f.max_price = int(max_price_match.group(1))
    else:
        approx_match = re.search(
            r"(?:for\s+)?(?:about|around|approx(?:imately)?|roughly|near|~)\s*(?:₹|rs\.?|inr)?\s*(\d{2,4})(?!\s*(?:min|mins|minute|minutes|kcal|cal|calories|g\b|gm|grams))",
            lower,
        )
        if not approx_match:
            approx_match = re.search(
                r"\bfor\s*(?:₹|rs\.?|inr)\s*(\d{2,4})(?!\s*(?:min|mins|minute|minutes|kcal|cal|calories|g\b|gm|grams))",
                lower,
            )
        if approx_match:
            val = int(approx_match.group(1))
            f.target_price = val
            f.max_price = max(val + 30, int(round(val * 1.15)))
        elif any(k in lower for k in ("within budget", "budget", "cheap", "affordable")):
            f.max_price = max(120, min(default_budget, 250))

    if "cheapest" in lower or "lowest price" in lower or "price low" in lower:
        f.sort_by = "price_low"
    elif "expensive" in lower or "premium" in lower or "price high" in lower:
        f.sort_by = "price_high"

    # Protein & calorie filters
    prot_match = re.search(r"(\d{1,3})\s*(?:g|gm|grams)?\s*(?:of\s+)?protein", lower)
    if prot_match:
        f.min_protein_g = int(prot_match.group(1))
    elif not re.search(r"\b(?:low|no|less)\s+protein\b", lower) and any(
        k in lower
        for k in (
            "high protein",
            "high-protein",
            "protein rich",
            "protein-rich",
            "rich in protein",
            "lots of protein",
            "lot of protein",
            "more protein",
            "good protein",
            "packed with protein",
            "full of protein",
            "with protein",
            "protein food",
            "protein meal",
            "protein dish",
            "protein bowl",
            "gym",
            "post workout",
            "post-workout",
        )
    ):
        f.min_protein_g = 18
        if f.sort_by == "recommended":
            f.sort_by = "protein_high"

    cal_match = re.search(
        r"(?:under|below|less than|max)\s*(\d{2,4})\s*(?:kcal|cal|calories)\b", lower
    )
    if cal_match:
        f.max_calories = int(cal_match.group(1))
    elif any(k in lower for k in ("low calorie", "low-calorie", "light meal", "light food")):
        f.max_calories = 480
        if f.sort_by == "recommended":
            f.sort_by = "calories_low"

    # Spice level
    if any(k in lower for k in ("mild", "not spicy", "no spice", "less spicy", "low spice")):
        f.spice_level = "Mild"
    elif "medium spice" in lower or "medium spicy" in lower:
        f.spice_level = "Medium"
    elif any(k in lower for k in ("extra spicy", "very spicy", "fiery", "spicy")):
        f.spice_level = "Spicy"

    # Delivery time & rating
    time_match = re.search(
        r"(?:under|within|less than|below|max)\s*(\d{1,3})\s*(?:min|mins|minute|minutes)\b",
        lower,
    )
    if time_match:
        f.max_delivery_time_mins = int(time_match.group(1))
        f.prefer_fastest = True
    elif any(k in lower for k in ("fast delivery", "quick delivery", "fast food", "quick bite", "fastest")):
        f.max_delivery_time_mins = 25
        f.prefer_fastest = True
        if f.sort_by == "recommended":
            f.sort_by = "delivery_time"
    elif re.search(r"\b(?:fast|quick|quickly|asap|in a hurry|hurry|urgent|soon|express)\b", lower):
        f.prefer_fastest = True
        if f.sort_by == "recommended":
            f.sort_by = "delivery_time"

    if any(k in lower for k in ("4.5+", "top rated", "top-rated", "best rated", "highest rated")):
        f.min_rating = 4.5
        if f.sort_by == "recommended":
            f.sort_by = "rating"
    elif any(k in lower for k in ("nearest", "closest", "nearby")) and f.sort_by == "recommended":
        f.sort_by = "distance"

    if any(k in lower for k in ("bestseller", "best seller", "popular", "signature")):
        f.bestseller_only = True

    # Allergen exclusions (natural language: "lactose intolerant", "allergic to milk", "no ghee", etc.)
    added_exclusions, _removed_exclusions = extract_allergen_exclusions_from_text(message)
    for canonical in added_exclusions:
        if canonical not in f.exclude_allergens:
            f.exclude_allergens.append(canonical)

    # Cuisines
    for cuisine in KNOWN_CUISINES:
        if cuisine.lower() in lower:
            f.cuisines.append(cuisine)
    if "dessert" in lower and "Desserts" not in f.cuisines:
        f.cuisines.append("Desserts")

    # Dish / ingredient keywords
    hits = [kw for kw in DISH_KEYWORDS if re.search(rf"\b{re.escape(kw)}s?\b", lower)]
    if hits:
        f.search_query = " ".join(hits[:2])

    return f


def _is_filter_reset_command(message: str) -> bool:
    lower = (message or "").lower().strip()
    return any(
        k in lower for k in ("reset filter", "clear filter", "show all", "any food")
    )


def _is_new_topic_or_order_message(message: str) -> bool:
    lower = (message or "").lower().strip()
    if re.search(
        r"\b(?:order\s+me|order\s+some|order\s+for\s+me|order\s+(?:a|an|any|anything|something)|buy\s+me|get\s+me|place\s+an?\s+order|i\s+want\s+to\s+order)\b",
        lower,
    ) or lower.startswith("order "):
        return True
    if re.search(
        r"\b(?:anything|something|some\s+food|any\s+food|any\s+dish|any\s+meal|food\s+for\s+me|what\s+should\s+i\s+eat|give\s+me\s+a\s+list)\b",
        lower,
    ):
        return True
    if re.search(
        r"\b(?:recommend|find)\s+(?:me\s+)?(?:some\s+)?(?:food|dishes|meals)\b",
        lower,
    ):
        return True
    return False


def is_order_tracking_intent(
    message: str, *, has_active_order: bool = False
) -> bool:
    """Match natural order-tracking questions without hijacking food discovery or complaints."""
    norm = (message or "").lower().replace("\u2019", "'")
    norm = " ".join(norm.split()).strip()
    if not norm:
        return False

    # Always honor unambiguous explicit tracking phrases.
    if any(
        phrase in norm
        for phrase in (
            "where is my order",
            "order status",
            "delivery status",
            "my delivery",
            "track order",
            "track my",
            "track ",
        )
    ):
        return True
    stripped = re.sub(r"[?!.]+$", "", norm).strip()
    if stripped in ("track", "status"):
        return True

    # Never hijack complaints, refund/cancel flows, or food discovery delivery-time queries.
    if any(
        bad in norm
        for bad in (
            "spoilt",
            "spoiled",
            "stale",
            "cold",
            "tastes",
            "taste bad",
            "missing",
            "wrong item",
            "refund",
            "cancel",
            "review",
            "fast delivery",
            "delivery time",
            "food under",
            "delivered in",
        )
    ) or re.search(r"\bunder\s+\d+\s*(?:min|mins|minute|minutes)\b", norm):
        return False

    tracking_patterns = (
        r"\bwhere(?:'s|s| is| are)?\s+(?:my|the|our)\s+(?:food|order|meal|delivery|parcel|package|rider|delivery\s+partner|driver|biryani|stuff)\b",
        r"\bwhen\s+(?:will|is|does|would)\s+(?:my|the)\s+(?:food|order|meal|delivery|parcel)\s+(?:arrive|come|reach|get\s+here|be\s+(?:here|delivered|ready))",
        r"\b(?:is|has)\s+my\s+(?:food|order|meal|delivery|parcel)\s+(?:on\s+the\s+way|coming|arriving|ready|here|late|delayed|dispatched|picked\s+up|out\s+for\s+delivery|been\s+picked)",
        r"\bhow\s+(?:long|much\s+longer|much\s+time)\b.*\b(?:my|the)\s+(?:food|order|meal|delivery)\b",
        r"\b(?:status|eta|update)\s+(?:of|on|for)\s+my\s+(?:food|order|meal|delivery)\b",
        r"\bmy\s+(?:food|order|meal)(?:'s|s)?\s+(?:status|eta)\b",
        r"\border\s+update\b",
    )
    if any(re.search(pat, norm) for pat in tracking_patterns):
        return True

    if has_active_order and len(stripped.split()) <= 6:
        if re.search(
            r"^(?:where(?:'s| is)\s+it|is\s+it\s+(?:here|coming|on\s+the\s+way|close|near)(?:\s+yet)?|how\s+(?:long|much\s+longer)(?:\s+will\s+it\s+take)?|eta|any\s+update|when\s+will\s+it\s+(?:arrive|come|reach))\b",
            stripped,
        ):
            return True

    return False


_CONFIRMATION_ONLY_RE = re.compile(
    r"^(?:yes|yep|yeah|y|ok|okay|sure|no|nope|go ahead|yes,? go ahead|yes please|confirm|approve|proceed|do it)(?:\s+go\s+ahead|\s+please|\s+proceed)?$"
)


_LLM_NON_DISH_QUERY_RE = re.compile(
    r"\b(?:order|status|track|tracking|delivery|deliver|rider|eta|cancel|refund|where|arrive|update)\b",
    re.IGNORECASE,
)


def _is_non_discovery_history_turn(h_text: str) -> bool:
    lower = (h_text or "").lower().strip()
    if not lower or lower.startswith("[approve]") or lower.startswith("[reject]"):
        return True
    cleaned = " ".join(re.sub(r"[.!?,]+", " ", lower).split())
    if _CONFIRMATION_ONLY_RE.match(cleaned):
        return True
    if is_order_tracking_intent(h_text):
        return True
    if lower.startswith("add ") or "add to cart" in lower:
        return True
    return any(
        p in lower
        for p in (
            "cancel order",
            "cancel my order",
            "track ",
            "reorder",
            "clear cart",
            "apply coupon",
            "the food i ordered",
            "spoilt",
            "spoiled",
            "tastes bad",
            "ingredients in",
            "ingredients of",
            "ingredients for",
            "show ingredients",
        )
    )


def extract_food_filters(
    message: str,
    history: list[Any] | None = None,
    overrides: Any | None = None,
    default_budget: int = 250,
    memory: GenieMemoryState | None = None,
) -> GenieFoodFilters:
    """Parse current message + sticky memory + multi-turn history + explicit UI overrides."""
    current = _extract_single_message_filters(message, default_budget=default_budget)
    is_reset = _is_filter_reset_command(message)

    # 1. Seed sticky dietary safety constraints from persistent server-side memory
    sticky_exclusions: list[str] = []
    sticky_dietary_tags: list[str] = []
    sticky_veg_only: bool | None = None
    sticky_pure_veg = False
    sticky_spice: Literal["Mild", "Medium", "Spicy"] | None = None

    if memory is not None:
        sticky_exclusions = list(memory.exclude_allergens)
        sticky_dietary_tags = list(memory.dietary_tags)
        sticky_veg_only = memory.veg_only
        sticky_pure_veg = memory.pure_veg_kitchen_only
        sticky_spice = memory.spice_level

    # 2. Scan history chronologically so dietary/allergen safety constraints ALWAYS persist
    #    across every turn, and soft refinements carry over while on the same topic.
    history_user_turns: list[str] = []
    if history:
        for turn in history[-20:]:
            role = turn.role if hasattr(turn, "role") else turn.get("role")
            content = turn.content if hasattr(turn, "content") else turn.get("content", "")
            if role == "user" and str(content).strip():
                history_user_turns.append(str(content).strip())

    hist_exclusions: list[str] = []
    hist_dietary_tags: list[str] = []
    hist_veg_only: bool | None = None
    hist_pure_veg = False

    if not is_reset and history_user_turns:
        for h_text in history_user_turns:
            if _is_filter_reset_command(h_text):
                hist_exclusions = []
                hist_dietary_tags = []
                hist_veg_only = None
                hist_pure_veg = False
                continue
            prev_added, prev_removed = extract_allergen_exclusions_from_text(h_text)
            if prev_removed:
                hist_exclusions = [a for a in hist_exclusions if a not in prev_removed]
                sticky_exclusions = [a for a in sticky_exclusions if a not in prev_removed]
            for a in prev_added:
                if a not in hist_exclusions:
                    hist_exclusions.append(a)
            prev_f = _extract_single_message_filters(h_text, default_budget=default_budget)
            for tag in prev_f.dietary_tags:
                if tag not in hist_dietary_tags:
                    hist_dietary_tags.append(tag)
            if prev_f.veg_only is not None:
                hist_veg_only = prev_f.veg_only
            if prev_f.pure_veg_kitchen_only:
                hist_pure_veg = True
                hist_veg_only = True

    # Apply explicit removals from the current message before merging exclusions
    _curr_added, curr_removed = extract_allergen_exclusions_from_text(message)
    merged_exclusions: list[str] = []
    for src in (sticky_exclusions, hist_exclusions, current.exclude_allergens):
        for term in src:
            c = canonicalize_allergen_term(term)
            if c and c not in curr_removed and c not in merged_exclusions:
                merged_exclusions.append(c)
    current.exclude_allergens = merged_exclusions

    merged_tags: list[str] = []
    for src in (sticky_dietary_tags, hist_dietary_tags, current.dietary_tags):
        for tag in src:
            if tag not in merged_tags:
                merged_tags.append(tag)
    current.dietary_tags = merged_tags

    if current.veg_only is None:
        if hist_veg_only is not None:
            current.veg_only = hist_veg_only
        elif sticky_veg_only is not None:
            current.veg_only = sticky_veg_only
    if not current.pure_veg_kitchen_only:
        if hist_pure_veg and current.veg_only is not False:
            current.pure_veg_kitchen_only = True
            current.veg_only = True
        elif sticky_pure_veg and current.veg_only is not False:
            current.pure_veg_kitchen_only = True
            current.veg_only = True

    if current.spice_level is None and sticky_spice is not None and not is_reset:
        current.spice_level = sticky_spice

    # 3. Carry over prior food topic & soft refinements ONLY when current turn is a refinement
    #    (skip for standalone/open-scope/order messages and skip action turns in history)
    if (
        history_user_turns
        and not current.search_query
        and not current.cuisines
        and not is_reset
        and not _is_new_topic_or_order_message(message)
        and not is_order_tracking_intent(message)
    ):
        for h_text in reversed(history_user_turns):
            if _is_filter_reset_command(h_text):
                break
            if _is_non_discovery_history_turn(h_text):
                continue
            prev = _extract_single_message_filters(h_text, default_budget=default_budget)
            if current.max_price is None and prev.max_price is not None:
                current.max_price = prev.max_price
            if current.min_protein_g is None and prev.min_protein_g is not None:
                current.min_protein_g = prev.min_protein_g
            if current.max_calories is None and prev.max_calories is not None:
                current.max_calories = prev.max_calories
            if current.spice_level is None and prev.spice_level is not None:
                current.spice_level = prev.spice_level
            if current.max_delivery_time_mins is None and prev.max_delivery_time_mins is not None:
                current.max_delivery_time_mins = prev.max_delivery_time_mins
            if current.min_rating is None and prev.min_rating is not None:
                current.min_rating = prev.min_rating
            if prev.search_query or prev.cuisines:
                current.search_query = prev.search_query
                current.cuisines = list(prev.cuisines)
                break

    # Apply explicit UI filter chip overrides
    if overrides is not None:
        data = overrides.model_dump(exclude_none=True) if hasattr(overrides, "model_dump") else dict(overrides)
        if data.get("veg_only") is not None:
            current.veg_only = bool(data["veg_only"])
        if data.get("pure_veg_kitchen_only") is True:
            current.pure_veg_kitchen_only = True
            current.veg_only = True
        if data.get("max_price") is not None:
            current.max_price = int(data["max_price"])
        if data.get("min_protein_g") is not None:
            current.min_protein_g = int(data["min_protein_g"])
        if data.get("max_calories") is not None:
            current.max_calories = int(data["max_calories"])
        if data.get("spice_level") in ("Mild", "Medium", "Spicy"):
            current.spice_level = data["spice_level"]
        if data.get("max_delivery_time_mins") is not None:
            current.max_delivery_time_mins = int(data["max_delivery_time_mins"])
        if data.get("min_rating") is not None:
            current.min_rating = float(data["min_rating"])
        if data.get("cuisine") and str(data["cuisine"]) not in current.cuisines:
            current.cuisines.append(str(data["cuisine"]))
        if data.get("sort_by") in ALLOWED_SORTS:
            current.sort_by = str(data["sort_by"])

    return current


def merge_llm_filters(
    base: GenieFoodFilters, llm_filters: dict[str, Any] | None
) -> GenieFoodFilters:
    """Merge LLM-extracted filter hints while keeping deterministic safety constraints authoritative."""
    if not isinstance(llm_filters, dict):
        return base

    merged = base.model_copy(deep=True)

    # Hard safety: never let an LLM turn veg_only=True back to False/None
    if merged.veg_only is None and isinstance(llm_filters.get("veg_only"), bool):
        merged.veg_only = llm_filters["veg_only"]
    if not merged.pure_veg_kitchen_only and llm_filters.get("pure_veg_kitchen_only") is True:
        merged.pure_veg_kitchen_only = True
        merged.veg_only = True

    if merged.max_price is None and isinstance(llm_filters.get("max_price"), (int, float)):
        val = int(llm_filters["max_price"])
        if 30 <= val <= 5000:
            merged.max_price = val
    elif isinstance(llm_filters.get("max_price"), (int, float)):
        val = int(llm_filters["max_price"])
        if 30 <= val < merged.max_price:
            merged.max_price = val

    if merged.max_calories is None and isinstance(llm_filters.get("max_calories"), (int, float)):
        val = int(llm_filters["max_calories"])
        if 80 <= val <= 3000:
            merged.max_calories = val

    if merged.min_protein_g is None and isinstance(llm_filters.get("min_protein_g"), (int, float)):
        val = int(llm_filters["min_protein_g"])
        if 1 <= val <= 150:
            merged.min_protein_g = val

    if merged.spice_level is None and llm_filters.get("spice_level") in ("Mild", "Medium", "Spicy"):
        merged.spice_level = llm_filters["spice_level"]

    if merged.min_rating is None and isinstance(llm_filters.get("min_rating"), (int, float)):
        val = float(llm_filters["min_rating"])
        if 1.0 <= val <= 5.0:
            merged.min_rating = val

    if merged.max_delivery_time_mins is None and isinstance(
        llm_filters.get("max_delivery_time_mins"), (int, float)
    ):
        val = int(llm_filters["max_delivery_time_mins"])
        if 10 <= val <= 120:
            merged.max_delivery_time_mins = val
    if llm_filters.get("prefer_fastest") is True:
        merged.prefer_fastest = True
    if merged.target_price is None and isinstance(
        llm_filters.get("target_price"), (int, float)
    ):
        val = int(llm_filters["target_price"])
        if 30 <= val <= 5000:
            merged.target_price = val

    if not merged.search_query and isinstance(llm_filters.get("search_query"), str):
        sq = llm_filters["search_query"].strip()
        if sq and len(sq) <= 60 and not _LLM_NON_DISH_QUERY_RE.search(sq):
            merged.search_query = sq

    if isinstance(llm_filters.get("cuisines"), list):
        for c in llm_filters["cuisines"]:
            cs = str(c).strip()
            for known in KNOWN_CUISINES:
                if known.lower() == cs.lower() and known not in merged.cuisines:
                    merged.cuisines.append(known)

    if isinstance(llm_filters.get("exclude_allergens"), list):
        for a in llm_filters["exclude_allergens"]:
            clean = canonicalize_allergen_term(str(a))
            if clean and clean not in merged.exclude_allergens:
                merged.exclude_allergens.append(clean)

    if merged.sort_by == "recommended" and llm_filters.get("sort_by") in ALLOWED_SORTS:
        merged.sort_by = str(llm_filters["sort_by"])

    return merged


def _format_applied_filters(filters: GenieFoodFilters) -> list[str]:
    labels: list[str] = []
    if filters.pure_veg_kitchen_only:
        labels.append("Pure Veg Kitchens")
    elif filters.veg_only is True:
        labels.append("Veg Only")
    elif filters.veg_only is False:
        labels.append("Non-Veg")
    for tag in filters.dietary_tags:
        labels.append(tag)
    for c in filters.cuisines:
        labels.append(c)
    if filters.search_query:
        labels.append(f'"{filters.search_query}"')
    if filters.target_price is not None:
        labels.append(f"~₹{filters.target_price} Budget")
    elif filters.max_price is not None:
        labels.append(f"Under ₹{filters.max_price}")
    if filters.min_protein_g is not None:
        labels.append(f"{filters.min_protein_g}g+ Protein")
    if filters.max_calories is not None:
        labels.append(f"Under {filters.max_calories} kcal")
    if filters.spice_level:
        labels.append(f"{filters.spice_level} Spice")
    for a in filters.exclude_allergens:
        labels.append(format_exclusion_label(a))
    if filters.max_delivery_time_mins is not None:
        labels.append(f"Under {filters.max_delivery_time_mins} min")
    if filters.prefer_fastest:
        labels.append("Fastest Delivery")
    if filters.min_rating is not None:
        labels.append(f"{filters.min_rating}+ Rating")
    if filters.bestseller_only:
        labels.append("Bestseller")
    return labels


def _build_restaurants_filter_href(filters: GenieFoodFilters) -> str:
    params: dict[str, str] = {}
    if filters.pure_veg_kitchen_only:
        params["veg_only"] = "true"
    if filters.cuisines:
        params["cuisine"] = filters.cuisines[0]
    if filters.search_query:
        params["search"] = filters.search_query
    if filters.min_rating is not None:
        params["min_rating"] = str(filters.min_rating)
    if filters.max_delivery_time_mins is not None:
        params["max_delivery_time"] = str(filters.max_delivery_time_mins)
    if filters.max_price is not None:
        params["max_cost_for_two"] = str(max(150, filters.max_price * 2))
    if filters.sort_by == "price_low":
        params["sort_by"] = "price_low"
    elif filters.sort_by == "price_high":
        params["sort_by"] = "price_high"
    elif filters.sort_by == "rating":
        params["sort_by"] = "rating"
    elif filters.sort_by == "delivery_time":
        params["sort_by"] = "delivery_time"
    elif filters.sort_by == "distance":
        params["sort_by"] = "distance"
    return f"/restaurants?{urlencode(params)}" if params else "/restaurants"


def _load_candidates(ctx: UserRecommendationContext) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT m.*,
                   r.name AS restaurant_name,
                   r.locality AS restaurant_locality,
                   r.cuisine_tags_json,
                   r.rating AS restaurant_rating,
                   r.delivery_time_mins,
                   r.cost_for_two,
                   r.lat AS restaurant_lat,
                   r.lng AS restaurant_lng,
                   r.distance_base_km,
                   r.is_pure_veg
            FROM menu_items m
            JOIN restaurants r ON r.id = m.restaurant_id
            WHERE r.is_open = 1
            """
        ).fetchall()

    candidates: list[dict[str, Any]] = []
    for row in rows:
        sellable = compute_sellable_stock(row)
        if sellable <= 0:
            continue
        ingredients = json.loads(row["ingredients_json"] or "[]")
        allergens = json.loads(row["allergens_json"] or "[]")
        cuisines = json.loads(row["cuisine_tags_json"] or "[]")
        tags = json.loads(row["dietary_tags_json"] or "[]")
        if not tags:
            tags = derive_dietary_tags_for_existing_dish(
                is_veg=bool(row["is_veg"]),
                allergens=allergens,
                ingredients=ingredients,
                calories=int(row["calories"] or 0),
                protein_g=int(row["protein_g"] or 0),
                carbs_g=int(row["carbs_g"] or 0),
                fiber_g=int(row["fiber_g"] or 3),
            )
        dist = _haversine_km(
            ctx.user_lat,
            ctx.user_lng,
            float(row["restaurant_lat"]),
            float(row["restaurant_lng"]),
        )
        if dist == 0.0:
            dist = float(row["distance_base_km"] or 2.0)

        matched_profile_allergens = match_dish_allergens(
            ingredients, allergens, ctx.allergens, ctx.allergen_ingredients
        )
        candidates.append(
            {
                "dish_id": str(row["id"]),
                "dish_name": str(row["name"]),
                "description": str(row["description"] or ""),
                "category": str(row["category"] or ""),
                "restaurant_id": str(row["restaurant_id"]),
                "restaurant_name": str(row["restaurant_name"]),
                "restaurant_locality": str(row["restaurant_locality"] or ""),
                "cuisines": cuisines,
                "is_pure_veg": bool(row["is_pure_veg"]),
                "price": int(row["price"]),
                "is_veg": bool(row["is_veg"]),
                "is_bestseller": bool(row["is_bestseller"]),
                "spice_level": str(row["spice_level"] or "Medium"),
                "calories": int(row["calories"] or 0),
                "protein_g": int(row["protein_g"] or 0),
                "rating": float(row["rating"] or 4.2),
                "restaurant_rating": float(row["restaurant_rating"] or 4.2),
                "cost_for_two": int(row["cost_for_two"] or 400),
                "delivery_time_mins": int(row["delivery_time_mins"] or 30),
                "distance_km": dist,
                "ingredients": ingredients,
                "allergens": allergens,
                "dietary_tags": tags,
                "available_stock": sellable,
                "image_url": str(row["image_url"] or "") if "image_url" in row.keys() else "",
                "matched_allergens": matched_profile_allergens,
                "has_allergen_warning": bool(matched_profile_allergens),
            }
        )
    return candidates


def _matches_filters(c: dict[str, Any], f: GenieFoodFilters) -> bool:
    if f.pure_veg_kitchen_only and not c["is_pure_veg"]:
        return False
    if f.veg_only is True and not c["is_veg"]:
        return False
    if f.veg_only is False and c["is_veg"]:
        return False
    if f.max_price is not None and c["price"] > f.max_price:
        return False
    if f.min_price is not None and c["price"] < f.min_price:
        return False
    if f.max_calories is not None and c["calories"] > f.max_calories:
        return False
    if f.min_protein_g is not None and c["protein_g"] < f.min_protein_g:
        return False
    if f.spice_level:
        spice_up = c["spice_level"].upper()
        if f.spice_level.lower() == "spicy":
            if spice_up not in ("HOT", "SPICY"):
                return False
        elif spice_up != f.spice_level.upper():
            return False
    if f.min_rating is not None and c["rating"] < f.min_rating and c["restaurant_rating"] < f.min_rating:
        return False
    if f.max_delivery_time_mins is not None and c["delivery_time_mins"] > f.max_delivery_time_mins:
        return False
    if f.bestseller_only and not c["is_bestseller"]:
        return False
    if f.exclude_allergens:
        if match_dish_allergens(c["ingredients"], c["allergens"], [], f.exclude_allergens):
            return False
    if f.dietary_tags:
        lower_tags = {t.lower() for t in c["dietary_tags"]}
        if not all(dt.lower() in lower_tags for dt in f.dietary_tags):
            return False
    if f.cuisines:
        cuis_blob = " ".join(c["cuisines"]).lower()
        if not any(req.lower() in cuis_blob for req in f.cuisines):
            return False
    if f.search_query:
        ing_blob = " ".join(str(i.get("name", "")) for i in c["ingredients"])
        blob = f"{c['dish_name']} {c['description']} {c['category']} {c['restaurant_name']} {' '.join(c['cuisines'])} {ing_blob}".lower()
        tokens = [t for t in f.search_query.lower().split() if len(t) > 1]
        if tokens and not all(t in blob for t in tokens):
            return False
    return True


def _score_candidate(
    c: dict[str, Any],
    ctx: UserRecommendationContext,
    filters: GenieFoodFilters,
    preferred_set: set[str],
) -> tuple[float, list[str]]:
    score = 0.0
    reasons: list[str] = []

    if filters.search_query:
        score += 28.0
        reasons.append(f'Matches "{filters.search_query}"')
    if c["dish_id"] in preferred_set:
        score += 14.0

    # Dietary alignment
    pref = ctx.diet_preference.lower()
    if pref in ("veg", "vegetarian"):
        if c["is_veg"]:
            score += 14.0
            reasons.append("Matches veg preference")
        elif filters.veg_only is not False:
            score -= 35.0
    elif pref == "vegan":
        if any(t.lower() == "vegan" for t in c["dietary_tags"]):
            score += 16.0
            reasons.append("Vegan pick")
    elif "protein" in pref and c["protein_g"] >= 18:
        score += 12.0
        reasons.append(f"High protein ({c['protein_g']}g)")

    if filters.min_protein_g is not None and c["protein_g"] >= filters.min_protein_g:
        tag = f"High protein ({c['protein_g']}g)"
        if tag not in reasons:
            reasons.append(tag)

    if filters.spice_level:
        spice_up = c["spice_level"].upper()
        is_match = (
            spice_up in ("HOT", "SPICY")
            if filters.spice_level.lower() == "spicy"
            else spice_up == filters.spice_level.upper()
        )
        if is_match:
            reasons.append(f"{filters.spice_level} spice")
    elif c["spice_level"].upper() == ctx.spice_level.upper():
        score += 7.0
        reasons.append(f"Matches {ctx.spice_level.lower()} spice")

    if c["price"] <= ctx.default_budget:
        score += 7.0
        if filters.max_price is not None:
            reasons.append(f"Under ₹{filters.max_price}")
        else:
            reasons.append("Fits your budget")

    if c["restaurant_id"] in ctx.favourite_restaurant_ids:
        score += 10.0
        reasons.append("Favourite kitchen")

    if c["restaurant_id"] in ctx.ordered_restaurant_ids or any(
        ctx.cuisine_counts.get(tag, 0) > 0 for tag in c["cuisines"]
    ):
        score += 7.0
        if len(reasons) < 3:
            reasons.append("Based on past orders")

    if c["has_allergen_warning"]:
        score -= 55.0

    # Quality & convenience
    score += c["rating"] * 3.5
    if c["is_bestseller"]:
        score += 5.0
        if len(reasons) < 3:
            reasons.append("Bestseller")

    if c["delivery_time_mins"] <= 25:
        score += 5.0
        if len(reasons) < 3:
            reasons.append(f"Fast ({c['delivery_time_mins']}m)")

    score += max(0.0, 5.0 - c["distance_km"])
    return round(score, 2), reasons[:3]


def _build_follow_ups(filters: GenieFoodFilters) -> list[str]:
    chips: list[str] = []
    if filters.max_price is None:
        chips.append("Under ₹250")
    if filters.veg_only is None:
        chips.append("Pure veg only")
    if filters.min_protein_g is None:
        chips.append("High protein")
    if filters.spice_level is None:
        chips.append("Mild spice")
    if filters.max_delivery_time_mins is None:
        chips.append("Under 25 mins")
    return chips[:3]


def recommend_food(
    user_id: str,
    filters: GenieFoodFilters,
    limit: int = 5,
    preferred_dish_ids: list[str] | None = None,
    avoid_profile_allergens_when_possible: bool = True,
) -> RecommendationBundle:
    """Filter and rank in-stock dishes & kitchens strictly from the DB for `user_id`."""
    ctx = load_user_recommendation_context(user_id)
    candidates = _load_candidates(ctx)
    preferred_set = set(preferred_dish_ids or [])

    if avoid_profile_allergens_when_possible:
        safe_pool = [c for c in candidates if not c["has_allergen_warning"]]
        if safe_pool:
            candidates = safe_pool

    effective = filters.model_copy(deep=True)
    matched = [c for c in candidates if _matches_filters(c, effective)]
    relaxed = False

    # Progressive soft relaxation — NEVER relax veg_only, pure_veg_kitchen_only, or exclude_allergens
    relax_steps = ("bestseller_only", "max_delivery_time_mins", "spice_level", "search_query")
    for step in relax_steps:
        if matched:
            break
        if step == "bestseller_only" and effective.bestseller_only:
            effective.bestseller_only = False
            relaxed = True
        elif step == "max_delivery_time_mins" and effective.max_delivery_time_mins is not None:
            effective.max_delivery_time_mins = None
            relaxed = True
        elif step == "spice_level" and effective.spice_level is not None:
            effective.spice_level = None
            relaxed = True
        elif step == "search_query" and effective.search_query is not None:
            effective.search_query = None
            relaxed = True
        else:
            continue
        matched = [c for c in candidates if _matches_filters(c, effective)]

    scored: list[tuple[dict[str, Any], float, list[str]]] = []
    for c in matched:
        sc, reasons = _score_candidate(c, ctx, effective, preferred_set)
        scored.append((c, sc, reasons))

    sort_by = effective.sort_by
    if sort_by == "price_low":
        scored.sort(key=lambda x: (x[0]["price"], -x[1]))
    elif sort_by == "price_high":
        scored.sort(key=lambda x: (-x[0]["price"], -x[1]))
    elif sort_by == "rating":
        scored.sort(key=lambda x: (-x[0]["rating"], -x[1]))
    elif sort_by == "delivery_time":
        scored.sort(key=lambda x: (x[0]["delivery_time_mins"], -x[1]))
    elif sort_by == "distance":
        scored.sort(key=lambda x: (x[0]["distance_km"], -x[1]))
    elif sort_by == "protein_high":
        scored.sort(key=lambda x: (-x[0]["protein_g"], -x[1]))
    elif sort_by == "calories_low":
        scored.sort(key=lambda x: (x[0]["calories"], -x[1]))
    else:
        scored.sort(key=lambda x: (-x[1], -x[0]["rating"]))

    top_dishes = []
    for c, sc, reasons in scored[:limit]:
        ing_complete = bool(c.get("ingredients"))
        safety_warns: list[str] = []
        if not ing_complete:
            safety_warns.append("Ingredient data incomplete — cannot be guaranteed allergy-safe.")
        if c["has_allergen_warning"] and c["matched_allergens"]:
            safety_warns.append(f"Allergen conflict: {', '.join(c['matched_allergens'])}.")
        why_fits = list(reasons)
        if not why_fits:
            why_fits.append(f"In stock ({c['available_stock']} left) · ₹{c['price']}")
        top_dishes.append(
            GenieDishRecommendation(
                dish_id=c["dish_id"],
                dish_name=c["dish_name"],
                category=c["category"],
                restaurant_id=c["restaurant_id"],
                restaurant_name=c["restaurant_name"],
                restaurant_locality=c["restaurant_locality"],
                price=c["price"],
                is_veg=c["is_veg"],
                is_bestseller=c["is_bestseller"],
                spice_level=c["spice_level"],
                calories=c["calories"],
                protein_g=c["protein_g"],
                rating=c["rating"],
                delivery_time_mins=c["delivery_time_mins"],
                distance_km=c["distance_km"],
                dietary_tags=c["dietary_tags"],
                available_stock=c["available_stock"],
                image_url=c.get("image_url", ""),
                has_allergen_warning=c["has_allergen_warning"],
                matched_allergens=c["matched_allergens"],
                ingredient_data_complete=ing_complete,
                safety_warnings=safety_warns,
                why_it_fits=why_fits,
                score=sc,
                match_reasons=reasons,
                href=f"/restaurants/{c['restaurant_id']}",
            )
        )

    # Collect top distinct restaurants from the matched dishes
    rest_seen: set[str] = set()
    matching_restaurants: list[dict[str, Any]] = []
    for c, _, _ in scored:
        rid = c["restaurant_id"]
        if rid in rest_seen:
            continue
        rest_seen.add(rid)
        matching_restaurants.append(
            {
                "id": rid,
                "name": c["restaurant_name"],
                "cuisines": c["cuisines"][:2],
                "distance_km": c["distance_km"],
                "rating": c["restaurant_rating"],
                "cost_for_two": c["cost_for_two"],
            }
        )
        if len(matching_restaurants) >= 3:
            break

    return RecommendationBundle(
        recommendations=top_dishes,
        matching_restaurants=matching_restaurants,
        applied_filters=_format_applied_filters(filters),
        follow_up_suggestions=_build_follow_ups(effective),
        restaurants_filter_href=_build_restaurants_filter_href(effective),
        filters_relaxed=relaxed,
        effective_filters=effective,
    )


def list_excluded_dish_names(
    user_id: str, filters: GenieFoodFilters
) -> list[str]:
    """Return dish names excluded by hard dietary safety filters for reply grounding checks."""
    has_hard_safety = bool(
        filters.exclude_allergens
        or filters.veg_only is not None
        or filters.pure_veg_kitchen_only
        or filters.dietary_tags
    )
    if not has_hard_safety:
        return []
    safety_only = GenieFoodFilters(
        exclude_allergens=list(filters.exclude_allergens),
        veg_only=filters.veg_only,
        pure_veg_kitchen_only=filters.pure_veg_kitchen_only,
        dietary_tags=list(filters.dietary_tags),
    )
    ctx = load_user_recommendation_context(user_id)
    candidates = _load_candidates(ctx)
    return [
        c["dish_name"]
        for c in candidates
        if not _matches_filters(c, safety_only)
    ]


def build_compact_catalog_for_llm(
    user_id: str,
    max_dishes: int = 36,
    safety_filters: GenieFoodFilters | None = None,
    remembered_preferences: list[str] | None = None,
) -> dict[str, Any]:
    """Return compact grounded menu + customer profile context for Gemini/OpenRouter.

    Pre-filters excluded allergen/dietary dishes whenever `safety_filters` is provided
    so the LLM never sees unsafe dishes (e.g. milk/dairy items for a lactose-intolerant user).
    """
    ctx = load_user_recommendation_context(user_id)
    candidates = _load_candidates(ctx)

    if safety_filters is not None:
        has_hard_safety = bool(
            safety_filters.exclude_allergens
            or safety_filters.veg_only is not None
            or safety_filters.pure_veg_kitchen_only
            or safety_filters.dietary_tags
        )
        if has_hard_safety:
            safety_only = GenieFoodFilters(
                exclude_allergens=list(safety_filters.exclude_allergens),
                veg_only=safety_filters.veg_only,
                pure_veg_kitchen_only=safety_filters.pure_veg_kitchen_only,
                dietary_tags=list(safety_filters.dietary_tags),
            )
            candidates = [c for c in candidates if _matches_filters(c, safety_only)]

    candidates.sort(key=lambda c: (not c["is_bestseller"], -c["rating"]))
    compact_dishes = [
        {
            "id": c["dish_id"],
            "name": c["dish_name"],
            "restaurant": c["restaurant_name"],
            "cuisines": c["cuisines"][:2],
            "price": c["price"],
            "veg": c["is_veg"],
            "spice": c["spice_level"],
            "kcal": c["calories"],
            "protein_g": c["protein_g"],
            "rating": c["rating"],
            "eta_min": c["delivery_time_mins"],
            "allergens": c["allergens"],
            "dietary_tags": c["dietary_tags"],
        }
        for c in candidates[:max_dishes]
    ]
    return {
        "profile": {
            "diet_preference": ctx.diet_preference,
            "spice_level": ctx.spice_level,
            "default_budget": ctx.default_budget,
            "allergens": ctx.allergens,
            "allergen_ingredients": ctx.allergen_ingredients,
            "remembered_preferences": remembered_preferences or [],
            "area": ctx.user_area,
        },
        "dishes": compact_dishes,
    }
