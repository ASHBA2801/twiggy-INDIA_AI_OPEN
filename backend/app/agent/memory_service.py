"""Persistent multi-turn context memory service for Twiggy's Genie chatbot.

Stores per-user sticky dietary/intolerance constraints (e.g. lactose intolerance,
allergens, vegan/veg preference, spice preference) and recent conversation turns
in `genie_user_memory` so Genie never loses dietary safety context across turns,
sliding client history windows, or page reloads.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.database.db import get_connection

MAX_STORED_TURNS = 20

# Ordered longest-first so multi-word terms like "tree nut" match before "nut"
_ALLERGEN_CANONICAL_MAP: tuple[tuple[str, str], ...] = (
    ("lactose intolerance", "lactose"),
    ("lactose intolerant", "lactose"),
    ("milk products", "milk"),
    ("dairy products", "dairy"),
    ("tree nuts", "tree nut"),
    ("tree nut", "tree nut"),
    ("gluten intolerance", "gluten"),
    ("gluten intolerant", "gluten"),
    ("caeliac", "gluten"),
    ("celiac", "gluten"),
    ("groundnuts", "peanut"),
    ("groundnut", "peanut"),
    ("peanuts", "peanut"),
    ("peanut", "peanut"),
    ("cashews", "cashew"),
    ("cashew", "cashew"),
    ("almonds", "almond"),
    ("almond", "almond"),
    ("pistachios", "pistachio"),
    ("pistachio", "pistachio"),
    ("walnuts", "walnut"),
    ("walnut", "walnut"),
    ("mushrooms", "mushroom"),
    ("mushroom", "mushroom"),
    ("onions", "onion"),
    ("onion", "onion"),
    ("prawns", "prawn"),
    ("prawn", "prawn"),
    ("shrimps", "shrimp"),
    ("shrimp", "shrimp"),
    ("eggs", "egg"),
    ("egg", "egg"),
    ("nuts", "nut"),
    ("nut", "nut"),
    ("lactose", "lactose"),
    ("dairy", "dairy"),
    ("milk", "milk"),
    ("cheese", "cheese"),
    ("paneer", "paneer"),
    ("butter", "butter"),
    ("ghee", "ghee"),
    ("cream", "cream"),
    ("curd", "curd"),
    ("yogurt", "yogurt"),
    ("yoghurt", "yogurt"),
    ("gluten", "gluten"),
    ("wheat", "wheat"),
    ("soy", "soy"),
    ("soya", "soy"),
    ("shellfish", "shellfish"),
    ("seafood", "seafood"),
    ("fish", "fish"),
    ("sesame", "sesame"),
    ("pineapple", "pineapple"),
    ("garlic", "garlic"),
)

_ALLERGEN_KEYS_RE = "|".join(
    re.escape(phrase) for phrase, _ in _ALLERGEN_CANONICAL_MAP
)

_EXCLUSION_LABEL_MAP: dict[str, str] = {
    "lactose": "Lactose & Dairy-Free",
    "dairy": "Dairy-Free",
    "milk": "Milk & Dairy-Free",
    "gluten": "Gluten-Free",
    "nut": "Nut-Free",
    "tree nut": "Tree Nut-Free",
}

_MEMORY_RESET_PHRASES: tuple[str, ...] = (
    "clear memory",
    "reset memory",
    "forget my preferences",
    "forget preferences",
    "forget everything",
    "wipe memory",
)


class GenieMemoryState(BaseModel):
    exclude_allergens: list[str] = Field(default_factory=list)
    dietary_tags: list[str] = Field(default_factory=list)
    veg_only: bool | None = None
    pure_veg_kitchen_only: bool = False
    spice_level: Literal["Mild", "Medium", "Spicy"] | None = None
    recent_turns: list[dict[str, str]] = Field(default_factory=list)
    last_recommended_dish_ids: list[str] = Field(default_factory=list)


def is_memory_reset_intent(message: str) -> bool:
    lower = (message or "").lower().strip()
    return any(phrase in lower for phrase in _MEMORY_RESET_PHRASES)


def canonicalize_allergen_term(raw: str) -> str:
    clean = " ".join((raw or "").strip().lower().split())
    if not clean:
        return ""
    for phrase, canonical in _ALLERGEN_CANONICAL_MAP:
        if clean == phrase:
            return canonical
    # Check if phrase appears inside a longer LLM string like "lactose intolerance" or "no dairy"
    for phrase, canonical in _ALLERGEN_CANONICAL_MAP:
        if re.search(rf"\b{re.escape(phrase)}\b", clean):
            return canonical
    return clean


def _dedupe_lower(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        c = item.strip().lower()
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _extract_terms_from_fragment(fragment: str) -> list[str]:
    """Extract canonical allergen terms from a short clause like 'milk and peanuts'."""
    lower = (fragment or "").lower()
    # Stop at contrastive conjunctions that end the exclusion list
    lower = re.split(r"\b(?:but|however|except|instead|and\s+i\s+want|i\s+want|find|show|recommend|give)\b", lower)[0]
    found: list[str] = []
    consumed_spans: list[tuple[int, int]] = []
    for phrase, canonical in _ALLERGEN_CANONICAL_MAP:
        for match in re.finditer(rf"\b{re.escape(phrase)}\b", lower):
            span = match.span()
            if any(span[0] >= s[0] and span[1] <= s[1] for s in consumed_spans):
                continue
            consumed_spans.append(span)
            if canonical not in found:
                found.append(canonical)
    return found


def extract_allergen_exclusions_from_text(message: str) -> tuple[list[str], list[str]]:
    """Parse natural-language allergy/intolerance/avoidance statements.

    Returns `(added_exclusions, removed_exclusions)` with canonical lowercase terms.
    Explicit removals/negations are parsed first so e.g. "not lactose intolerant"
    never adds "lactose" to exclusions.
    """
    lower = (message or "").lower().strip()
    if not lower:
        return [], []

    removed: list[str] = []
    added: list[str] = []

    # 1. Explicit removals / negations FIRST
    removal_patterns = (
        rf"\b(?:not|no\s+longer|never|stopped\s+being)\s+(?:lactose\s+)?(?:intolerant|allergic|sensitive)\s*(?:to\s+({_ALLERGEN_KEYS_RE}(?:[\s,]+(?:and|or)?\s*{_ALLERGEN_KEYS_RE})*))?",
        rf"\bnot\s+({_ALLERGEN_KEYS_RE})\s+(?:intolerant|allergic|sensitive)\b",
        rf"\bno\s+longer\s+avoid(?:ing)?\s+({_ALLERGEN_KEYS_RE}(?:[\s,]+(?:and|or)?\s*{_ALLERGEN_KEYS_RE})*)",
        rf"\b({_ALLERGEN_KEYS_RE})\s+(?:is|are)\s+(?:fine|ok|okay|allowed)\b",
        rf"\b(?:include|re-?add|allow|forget)\s+({_ALLERGEN_KEYS_RE}(?:[\s,]+(?:and|or)?\s*{_ALLERGEN_KEYS_RE})*)",
    )
    masked = lower
    for pat in removal_patterns:
        for match in re.finditer(pat, masked):
            frag = match.group(0)
            if "lactose" in frag:
                removed.append("lactose")
            elif match.lastindex and match.group(1):
                removed.extend(_extract_terms_from_fragment(match.group(1)))
            else:
                removed.extend(_extract_terms_from_fragment(frag))
        masked = re.sub(pat, " ", masked)

    # 2. Direct condition terms (lactose intolerant / celiac)
    if re.search(r"\blactose\s+(?:intoleran(?:t|ce)|sensitiv(?:e|ity)|free)\b|\bintolerant\s+to\s+lactose\b|\bno\s+lactose\b|\bwithout\s+lactose\b", masked):
        added.append("lactose")
    if re.search(r"\b(?:celiac|caeliac)\b|\bgluten\s+(?:intoleran(?:t|ce)|sensitiv(?:e|ity))\b|\bintolerant\s+to\s+gluten\b", masked):
        added.append("gluten")

    # 3. "<term> allergy / intolerance / intolerant / sensitive / -free"
    suffix_pat = rf"\b({_ALLERGEN_KEYS_RE})[\s-]+(?:free|allergy|allergies|intolerance|intolerant|sensitivity)\b"
    for match in re.finditer(suffix_pat, masked):
        added.append(canonicalize_allergen_term(match.group(1)))

    # 4. Prefix clauses: "no X", "without X", "allergic to X", "avoid X", "can't eat/have/drink/digest X", etc.
    prefix_pat = (
        r"\b(?:"
        r"allergic\s+to|allergy\s+to|intolerant\s+to|sensitive\s+to|"
        r"avoid(?:ing)?|exclude|stay\s+away\s+from|skip|"
        r"can['’]?t\s+(?:eat|have|consume|digest|drink|take)|"
        r"cannot\s+(?:eat|have|consume|digest|drink|take)|"
        r"don['’]?t\s+(?:eat|have|consume|drink|want)|"
        r"do\s+not\s+(?:eat|have|consume|drink|want)|"
        r"never\s+(?:eat|have|consume|drink)|"
        r"without|no"
        r")\s+([^.!?;]+)"
    )
    for match in re.finditer(prefix_pat, masked):
        clause = match.group(1)
        # For "no <term>" / "without <term>" keep the match tightly scoped so
        # "no spicy food" doesn't grab unrelated words later in the sentence.
        added.extend(_extract_terms_from_fragment(clause))

    # 5. Reverse phrasing: "my allergen is X" / "allergens: X"
    rev_pat = r"\b(?:my\s+)?allergen(?:s)?\s+(?:is|are|:)\s*([^.!?;]+)"
    for match in re.finditer(rev_pat, masked):
        added.extend(_extract_terms_from_fragment(match.group(1)))

    removed_clean = _dedupe_lower(removed)
    added_clean = [a for a in _dedupe_lower(added) if a not in removed_clean]
    return added_clean, removed_clean


def is_personal_memory_declaration(message: str) -> bool:
    """Return True if the message declares a standing personal dietary rule or condition."""
    lower = (message or "").lower().strip()
    if not lower:
        return False

    personal_cues = (
        "i'm ",
        "i’m ",
        "i am ",
        "im ",
        "i have ",
        "i've ",
        "i’ve ",
        "my allergy",
        "my allergen",
        "my diet",
        "remember ",
        "keep in mind",
        "note that",
        "for me",
        "intolerant",
        "intolerance",
        "allergic",
        "allergy",
        "celiac",
        "caeliac",
        "sensitive to",
        "can't eat",
        "can’t eat",
        "cannot eat",
        "can't have",
        "can’t have",
        "cannot have",
        "can't digest",
        "can’t digest",
        "cannot digest",
        "can't drink",
        "can’t drink",
        "cannot drink",
        "don't eat",
        "don’t eat",
        "do not eat",
        "never eat",
    )
    if any(cue in lower for cue in personal_cues):
        return True

    # Standalone "avoid dairy/milk/peanuts..." without a dish search verb is treated as personal memory
    if re.search(r"\bavoid(?:ing)?\s+", lower) and not re.search(
        r"\b(?:recommend|find|show|search|list)\b", lower
    ):
        return True

    return False


def format_exclusion_label(term: str) -> str:
    clean = term.strip().lower()
    if clean in _EXCLUSION_LABEL_MAP:
        return _EXCLUSION_LABEL_MAP[clean]
    return f"No {clean.title()}"


def format_remembered_preferences(state: GenieMemoryState) -> list[str]:
    labels: list[str] = []
    for a in state.exclude_allergens:
        labels.append(format_exclusion_label(a))
    for tag in state.dietary_tags:
        if tag not in labels:
            labels.append(tag)
    if state.pure_veg_kitchen_only:
        labels.append("Pure Veg Kitchens")
    elif state.veg_only is True:
        labels.append("Veg Only")
    elif state.veg_only is False:
        labels.append("Non-Veg")
    if state.spice_level:
        labels.append(f"{state.spice_level} Spice")
    return labels


def load_genie_memory(user_id: str) -> GenieMemoryState:
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT exclude_allergens_json, dietary_tags_json, veg_only,
                   pure_veg_kitchen_only, spice_level, recent_turns_json,
                   last_recommended_dish_ids_json
            FROM genie_user_memory
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()
    if row is None:
        return GenieMemoryState()

    veg_raw = row["veg_only"]
    veg_only: bool | None = None if veg_raw is None else bool(veg_raw)
    spice = row["spice_level"] if row["spice_level"] in ("Mild", "Medium", "Spicy") else None
    return GenieMemoryState(
        exclude_allergens=_dedupe_lower(json.loads(row["exclude_allergens_json"] or "[]")),
        dietary_tags=list(json.loads(row["dietary_tags_json"] or "[]")),
        veg_only=veg_only,
        pure_veg_kitchen_only=bool(row["pure_veg_kitchen_only"]),
        spice_level=spice,
        recent_turns=list(json.loads(row["recent_turns_json"] or "[]"))[-MAX_STORED_TURNS:],
        last_recommended_dish_ids=list(
            json.loads(row["last_recommended_dish_ids_json"] or "[]")
        )[:10],
    )


def save_genie_memory(user_id: str, state: GenieMemoryState) -> None:
    now = datetime.now(timezone.utc).isoformat()
    veg_db = None if state.veg_only is None else (1 if state.veg_only else 0)
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO genie_user_memory (
                user_id, exclude_allergens_json, dietary_tags_json, veg_only,
                pure_veg_kitchen_only, spice_level, recent_turns_json,
                last_recommended_dish_ids_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (user_id) DO UPDATE SET
                exclude_allergens_json = excluded.exclude_allergens_json,
                dietary_tags_json = excluded.dietary_tags_json,
                veg_only = excluded.veg_only,
                pure_veg_kitchen_only = excluded.pure_veg_kitchen_only,
                spice_level = excluded.spice_level,
                recent_turns_json = excluded.recent_turns_json,
                last_recommended_dish_ids_json = excluded.last_recommended_dish_ids_json,
                updated_at = excluded.updated_at
            """,
            (
                user_id,
                json.dumps(_dedupe_lower(state.exclude_allergens)),
                json.dumps(state.dietary_tags),
                veg_db,
                1 if state.pure_veg_kitchen_only else 0,
                state.spice_level,
                json.dumps(state.recent_turns[-MAX_STORED_TURNS:]),
                json.dumps(state.last_recommended_dish_ids[:10]),
                now,
            ),
        )


def clear_genie_memory(user_id: str) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM genie_user_memory WHERE user_id = ?", (user_id,))


def update_genie_memory_from_user_turn(
    user_id: str, message: str
) -> tuple[GenieMemoryState, list[str]]:
    """Update sticky dietary memory when the user declares/retracts personal preferences.

    Returns `(updated_state, newly_remembered_labels)`.
    """
    state = load_genie_memory(user_id)
    added_exclusions, removed_exclusions = extract_allergen_exclusions_from_text(message)
    is_personal = is_personal_memory_declaration(message)
    lower = (message or "").lower()
    changed = False
    newly_remembered: list[str] = []

    if removed_exclusions:
        updated = [a for a in state.exclude_allergens if a not in removed_exclusions]
        if updated != state.exclude_allergens:
            state.exclude_allergens = updated
            changed = True

    if is_personal and added_exclusions:
        for term in added_exclusions:
            if term not in state.exclude_allergens:
                state.exclude_allergens.append(term)
                newly_remembered.append(format_exclusion_label(term))
                changed = True

    if is_personal:
        if "vegan" in lower and "Vegan" not in state.dietary_tags:
            state.dietary_tags.append("Vegan")
            if state.veg_only is None:
                state.veg_only = True
            newly_remembered.append("Vegan")
            changed = True
        if ("gluten free" in lower or "gluten-free" in lower) and "Gluten-Free" not in state.dietary_tags:
            state.dietary_tags.append("Gluten-Free")
            if "gluten" not in state.exclude_allergens:
                state.exclude_allergens.append("gluten")
            newly_remembered.append("Gluten-Free")
            changed = True

        # Only persist veg/non-veg on explicit personal statements (e.g. "I'm vegetarian")
        if re.search(r"\b(?:i['’]?m|i\s+am|im)\s+(?:a\s+)?(?:pure\s+)?(?:veg|vegetarian)\b", lower):
            state.veg_only = True
            if "pure veg" in lower:
                state.pure_veg_kitchen_only = True
                newly_remembered.append("Pure Veg Kitchens")
            else:
                newly_remembered.append("Veg Only")
            changed = True
        elif re.search(r"\b(?:i['’]?m|i\s+am|im)\s+(?:a\s+)?non[\s-]?veg\b", lower):
            state.veg_only = False
            state.pure_veg_kitchen_only = False
            newly_remembered.append("Non-Veg")
            changed = True

        if re.search(r"\b(?:prefer|like|only\s+eat)\s+(?:mild|less\s+spicy|not\s+spicy)\b|\bcan['’]?t\s+(?:eat|handle)\s+spicy\b", lower):
            if state.spice_level != "Mild":
                state.spice_level = "Mild"
                newly_remembered.append("Mild Spice")
                changed = True

    if changed:
        save_genie_memory(user_id, state)

    return state, newly_remembered


def append_genie_conversation_turn(
    user_id: str,
    user_msg: str,
    assistant_reply: str,
    recommended_dish_ids: list[str],
) -> None:
    state = load_genie_memory(user_id)
    state.recent_turns.append({"role": "user", "content": user_msg[:600]})
    state.recent_turns.append({"role": "assistant", "content": assistant_reply[:600]})
    state.recent_turns = state.recent_turns[-MAX_STORED_TURNS:]
    if recommended_dish_ids:
        state.last_recommended_dish_ids = [str(i) for i in recommended_dish_ids[:10]]
    save_genie_memory(user_id, state)


def merge_conversation_history(
    client_history: list[Any], stored_turns: list[dict[str, str]]
) -> list[dict[str, str]]:
    """Combine client-provided history with older stored turns when they overlap."""
    normalized_client: list[dict[str, str]] = []
    for turn in client_history or []:
        role = turn.role if hasattr(turn, "role") else turn.get("role")
        content = turn.content if hasattr(turn, "content") else turn.get("content", "")
        if role in ("user", "assistant") and str(content).strip():
            normalized_client.append({"role": str(role), "content": str(content).strip()[:600]})

    if not normalized_client:
        return []

    if not stored_turns:
        return normalized_client[-MAX_STORED_TURNS:]

    first_c = normalized_client[0]
    overlap_idx = -1
    for i, st in enumerate(stored_turns):
        if st.get("role") == first_c["role"] and st.get("content", "").strip() == first_c["content"]:
            overlap_idx = i
            break

    if overlap_idx > 0:
        merged = stored_turns[:overlap_idx] + normalized_client
        return merged[-MAX_STORED_TURNS:]

    return normalized_client[-MAX_STORED_TURNS:]
