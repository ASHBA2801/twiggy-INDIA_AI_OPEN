"""Shared allergen normalization and matching helpers for customer menus and carts."""

from __future__ import annotations

import json
import re
import sqlite3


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


def _term_matches_target(term: str, target: str) -> bool:
    term_tokens = _tokenize_stemmed(term)
    if not term_tokens:
        return False
    target_tokens = _tokenize_stemmed(target)
    if not target_tokens:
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
