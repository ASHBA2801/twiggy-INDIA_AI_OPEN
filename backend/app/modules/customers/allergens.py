"""Shared allergen normalization and matching helpers for customer menus and carts."""

from __future__ import annotations

import json
import re
import sqlite3

# Plant-based alternatives that must NOT trigger dairy/lactose/milk/butter/cream matches
_PLANT_DAIRY_PHRASES: tuple[str, ...] = (
    "coconut milk",
    "coconut cream",
    "coconut yogurt",
    "coconut curd",
    "almond milk",
    "oat milk",
    "soy milk",
    "soya milk",
    "rice milk",
    "cashew milk",
    "cashew cream",
    "hemp milk",
)

_NON_DAIRY_BUTTER_PHRASES: tuple[str, ...] = (
    "peanut butter",
    "almond butter",
    "cashew butter",
    "cocoa butter",
    "shea butter",
    "butternut",
)

_DAIRY_TARGET_TOKENS: frozenset[str] = frozenset(
    {
        "dairy",
        "milk",
        "lactose",
        "cream",
        "malai",
        "butter",
        "benne",
        "ghee",
        "paneer",
        "curd",
        "dahi",
        "yogurt",
        "yoghurt",
        "buttermilk",
        "chaas",
        "rabri",
        "khoya",
        "mawa",
        "whey",
        "casein",
        "cheese",
        "mozzarella",
        "burrata",
        "parmesan",
        "parmigiano",
        "cheddar",
        "feta",
        "ricotta",
        "mascarpone",
        "scamorza",
        "bocconcini",
        "chantilly",
        "custard",
        "kulfi",
    }
)

_NUT_TARGET_TOKENS: frozenset[str] = frozenset(
    {
        "nut",
        "cashew",
        "almond",
        "pistachio",
        "walnut",
        "pecan",
        "hazelnut",
        "macadamia",
        "peanut",
        "groundnut",
    }
)

_GLUTEN_TARGET_TOKENS: frozenset[str] = frozenset(
    {
        "gluten",
        "wheat",
        "maida",
        "atta",
        "rava",
        "semolina",
        "sooji",
        "sourdough",
        "bulgur",
        "barley",
        "rye",
        "ladyfinger",
        "pasta",
        "noodle",
        "vermicelli",
        "couscous",
        "seitan",
        "brioche",
        "bread",
        "flour",
    }
)

_GLUTEN_FREE_FLOUR_MARKERS: frozenset[str] = frozenset(
    {
        "rice",
        "ragi",
        "oat",
        "almond",
        "coconut",
        "besan",
        "gram",
        "corn",
        "millet",
        "buckwheat",
        "jowar",
        "bajra",
    }
)


def normalize_string_list(
    values: list[str], max_items: int = 50, max_len: int = 80
) -> list[str]:
    """Normalize, split comma-separated values, trim, and deduplicate case-insensitively."""
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in values:
        if not isinstance(raw, str):
            continue
        for part in raw.split(","):
            item = " ".join(part.strip().split())
            if not item:
                continue
            item = item[:max_len]
            key = item.lower()
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(item)
            if len(cleaned) >= max_items:
                return cleaned
    return cleaned


def _stem_token(word: str) -> str:
    w = word.lower()
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "i"
    if len(w) > 4 and w.endswith("y"):
        return w[:-1] + "i"
    if len(w) > 4 and w.endswith("oes"):
        return w[:-2]
    if len(w) > 4 and w.endswith(("ches", "shes", "xes", "zes", "sses")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _tokenize_stemmed(text: str) -> set[str]:
    return {_stem_token(tok) for tok in re.findall(r"[a-z0-9]+", text.lower())}


def _raw_tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _is_plant_based_dairy_alternative(target_lower: str) -> bool:
    return any(p in target_lower for p in _PLANT_DAIRY_PHRASES) or any(
        p in target_lower for p in _NON_DAIRY_BUTTER_PHRASES
    )


def _term_matches_target(term: str, target: str) -> bool:
    term_lower = term.strip().lower()
    target_lower = target.strip().lower()
    term_tokens = _tokenize_stemmed(term_lower)
    if not term_tokens:
        return False
    target_tokens = _tokenize_stemmed(target_lower)
    if not target_tokens:
        return False
    raw_target = _raw_tokens(target_lower)

    # Group expansion for dairy / lactose / milk
    # Note: specific derivatives like "ghee" intentionally fall through to exact token match.
    if term_lower in ("dairy", "lactose", "milk") or (
        len(term_tokens) == 1 and next(iter(term_tokens)) in ("dairi", "lactose", "milk")
    ):
        if _is_plant_based_dairy_alternative(target_lower):
            return False
        if (raw_target & _DAIRY_TARGET_TOKENS) or (target_tokens & _DAIRY_TARGET_TOKENS):
            return True
        if any(tok.endswith(("milk", "cheese")) for tok in raw_target):
            return True
        return False

    # Guards for standalone "butter", "cream", "yogurt", "curd" against plant-based alternatives
    if term_lower == "butter" and any(p in target_lower for p in _NON_DAIRY_BUTTER_PHRASES):
        return False
    if term_lower in ("cream", "yogurt", "yoghurt", "curd") and any(
        p in target_lower for p in _PLANT_DAIRY_PHRASES
    ):
        return False

    # Group expansion for nut / nuts / tree nut(s) (avoids coconut, butternut, nutmeg)
    if term_lower in ("nut", "nuts", "tree nut", "tree nuts"):
        if "tree nuts" in target_lower:
            return True
        if "pine" in raw_target and ("nut" in raw_target or "nuts" in raw_target):
            return True
        return bool(target_tokens & _NUT_TARGET_TOKENS)

    # Group expansion for gluten / celiac
    if term_lower in ("gluten", "celiac", "caeliac"):
        if "gluten" in target_lower or "gluten" in target_tokens:
            return True
        if "soy sauce" in target_lower or "soya sauce" in target_lower:
            return True
        if (target_tokens & _GLUTEN_TARGET_TOKENS) or (raw_target & _GLUTEN_TARGET_TOKENS):
            if "flour" in raw_target and (raw_target & _GLUTEN_FREE_FLOUR_MARKERS):
                return False
            return True
        return False

    for t in term_tokens:
        if t in target_tokens:
            continue
        # Special case: "milk" matches compound milk words like "buttermilk"
        if t == "milk" and any(tok.endswith("milk") for tok in target_tokens):
            continue
        return False
    return True


def match_dish_allergens(
    ingredients: list[dict[str, object]],
    dish_allergens: list[str],
    profile_allergens: list[str],
    profile_allergen_ingredients: list[str],
) -> list[str]:
    """Return ordered list of matched ingredient/allergen names for a dish."""
    user_terms = normalize_string_list(
        [*profile_allergen_ingredients, *profile_allergens],
        max_items=100,
    )
    if not user_terms:
        return []

    matched: list[str] = []
    seen_lower: set[str] = set()

    for ing in ingredients:
        name = str(ing.get("name", "")).strip()
        if not name:
            continue
        if any(_term_matches_target(term, name) for term in user_terms):
            key = name.lower()
            if key not in seen_lower:
                seen_lower.add(key)
                matched.append(name)

    for cat in dish_allergens:
        label = str(cat).strip()
        if not label:
            continue
        if any(_term_matches_target(term, label) for term in user_terms):
            key = label.lower()
            if key not in seen_lower:
                seen_lower.add(key)
                matched.append(label)

    return matched


def get_user_allergen_profile(
    conn: sqlite3.Connection, user_id: str
) -> tuple[list[str], list[str]]:
    """Return (allergens, allergen_ingredients) for a customer user."""
    row = conn.execute(
        "SELECT allergens_json, allergen_ingredients_json FROM customer_profiles WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if row is None:
        return [], []
    allergens = json.loads(row["allergens_json"]) if row["allergens_json"] else []
    allergen_ingredients = (
        json.loads(row["allergen_ingredients_json"])
        if row["allergen_ingredients_json"]
        else []
    )
    return allergens, allergen_ingredients
