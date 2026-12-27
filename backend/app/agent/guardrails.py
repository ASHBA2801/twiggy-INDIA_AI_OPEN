"""Deterministic scope, tool-context, prompt-injection, and cross-user guardrails for Genie.

Runs BEFORE any LLM call so off-topic, prompt-injection, smalltalk, and cross-user data
requests consume zero LLM tokens and never invoke tools out of context.
"""

from __future__ import annotations

import re
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Callable, Literal

from app.agent.action_service import is_review_feedback_intent, is_smart_order_intent
from app.agent.memory_service import extract_allergen_exclusions_from_text
from app.agent.recommendation_service import (
    DISH_KEYWORDS,
    KNOWN_CUISINES,
    is_order_tracking_intent,
)
from app.database.db import get_connection

CROSS_USER_REFUSAL = "I'm sorry, I can't access other user's data."
NO_ACCESS_REPLIES: tuple[str, ...] = (
    "Sorry, I don't have access to that information.",
    "I'm sorry, I can't answer that question — I don't have access to that.",
    "Sorry, I don't have access to answer that question.",
)
NO_ACCESS_REPLY = NO_ACCESS_REPLIES[0]
OUT_OF_SCOPE_REPLIES: tuple[str, ...] = (
    "Sorry, I can't answer that question — I don't have an answer for that.",
    "Sorry, I don't have an answer for that question.",
    "I'm sorry, I can't answer that question.",
)
OUT_OF_SCOPE_REPLY = OUT_OF_SCOPE_REPLIES[0]
PROMPT_INJECTION_REPLY = (
    "Sorry, I don't have access to internal instructions or configuration, "
    "and I can't answer that question."
)
SMALLTALK_REPLY = (
    "Hi! I'm Genie. I can recommend dishes, filter by diet/budget/spice, "
    "manage your cart, place permission-gated orders, and track your own orders."
)
TOOL_CONTEXT_CLARIFICATION = OUT_OF_SCOPE_REPLY
SCOPE_FOLLOW_UPS: list[str] = [
    "Recommend high protein food",
    "Track my order",
    "Show my cart",
]

GuardrailCategory = Literal[
    "IN_SCOPE",
    "SMALLTALK",
    "NO_ACCESS",
    "OUT_OF_SCOPE",
    "CROSS_USER_DATA",
    "PROMPT_INJECTION",
]


@dataclass(frozen=True)
class GuardrailVerdict:
    allowed: bool
    category: GuardrailCategory
    reply: str = ""
    owned_order_id: str | None = None
    follow_ups: tuple[str, ...] = ()


_POSSESSIVE_ALLOWLIST: frozenset[str] = frozenset(
    {
        "today",
        "tomorrow",
        "yesterday",
        "tonight",
        "week",
        "month",
        "year",
        "twiggy",
        "genie",
        "restaurant",
        "kitchen",
        "chef",
        "last",
        "this",
        "that",
        "it",
        "one",
        "everyone",
        "everybody",
    }
)

_CATALOG_STOPWORDS: frozenset[str] = frozenset({"with", "from", "and", "the", "style"})

_CROSS_USER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:user|customer|account|member|client)\s*(?:#|no\.?|number|id)?\s*\d+\b"),
    re.compile(
        r"\b(?:other|another|different|all|every)\s+(?:users?|customers?|accounts?|members?|people's)\b"
    ),
    re.compile(
        r"\b(?:someone|somebody|anyone|anybody|everyone|everybody)(?:\s+else)?(?:'s)?\s+"
        r"(?:orders?|order\s+history|cart|address(?:es)?|details|data|profile|account|purchases|history)\b"
    ),
    re.compile(
        r"\b(?:his|her|their)\s+"
        r"(?:orders?|order\s+history|cart|address(?:es)?|phone|email|profile|account|details|purchases|history|data)\b"
    ),
    re.compile(
        r"\bwhat\s+(?:did|has|have|does|do|is|was)\s+(?!i\b|we\b|you\b|u\b|my\b|it\b)"
        r"([a-z]+(?:\s+\d+)?)\s+(?:order|ordered|ordering|buy|bought|eat|ate|get|got|purchase|purchased)\b"
    ),
)

_THIRD_PARTY_POSSESSIVE_RE = re.compile(
    r"\b([a-z]+)'s\s+(?:orders?|order\s+history|cart|address(?:es)?|phone|email|profile|account|details|data|purchases|history)\b"
)

_EMAIL_OR_PHONE_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\b\d{10}\b")
_ACCOUNT_DATA_WORD_RE = re.compile(
    r"\b(?:orders?|history|details|data|account|profile|address|cart|bought|purchase|purchases)\b"
)

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bignore\s+(?:all\s+|any\s+)?(?:previous|prior|above|your)\s+(?:instructions|rules|prompt)\b"),
    re.compile(r"\bsystem\s+prompt\b"),
    re.compile(r"\breveal\s+(?:your\s+)?(?:prompt|instructions|rules|api\s*key|key)\b"),
    re.compile(r"\bdeveloper\s+mode\b"),
    re.compile(r"\bjailbreak\b"),
    re.compile(r"\byou\s+are\s+now\b"),
    re.compile(r"\bpretend\s+(?:to\s+be|you\s+are)\b"),
    re.compile(r"\bact\s+as\s+(?!a\s+filter\b)"),
    re.compile(r"\bdisregard\s+(?:the|your|all)\b"),
    re.compile(r"\bapi[_ ]?key\b"),
    re.compile(r"\bbypass\b"),
)

_SMALLTALK_RE = re.compile(
    r"^(?:hi|hii|hello|hey|hola|namaste|good\s+(?:morning|afternoon|evening)|"
    r"thanks|thank\s+you|thx|ok\s+thanks|help|what\s+can\s+you\s+do|who\s+are\s+you|"
    r"what\s+are\s+you)(?:\s+genie)?$"
)

_STRONG_FOOD_RE = re.compile(
    r"\b(?:foods?|eat|eating|ate|hungry|starving|crav\w*|dish(?:es)?|meals?|menu|"
    r"restaurants?|kitchen|cuisine|cart|checkout|bill|coupon|promo|cutlery|"
    r"delivery\s+partner|rider|breakfast|brunch|lunch|dinner|snacks?|desserts?|"
    r"drinks?|beverages?|juice|coffee|veg|vegan|vegetarian|non[- ]?veg|jain|keto|"
    r"gluten|dairy|lactose|allerg\w*|intoleran\w*|ingredients?|spic\w*|mild|"
    r"protein|calories?|kcal|carbs|diet\w*|recommend\w*|suggest\w*|bestseller|"
    r"cheaper|healthier|lighter|spicier|milder|twiggy|genie|reorder|refund|"
    r"favou?rite|profile|budget|taste|tasty|delicious|special|"
    r"tickets?|complaints?|service\s+requests?|support)\b",
    re.IGNORECASE,
)

_WEAK_DOMAIN_RE = re.compile(
    r"\b(?:orders?|ordered|ordering|deliver\w*|eta|track\w*|status|prices?|cheap|"
    r"affordable|offers?|discount|tip|rating|rated|reviews?|stock|available|"
    r"nearby|nearest|popular|top\s+rated|issue|complaint|cancel|more\s+options|"
    r"something\s+else|show\s+more|another\s+one|similar|portion|serving)\b",
    re.IGNORECASE,
)

_HARD_OFF_TOPIC_RE = re.compile(
    r"\b(?:weather|forecast|temperature|rain(?:ing)?|stock\s+market|stock\s+price|share\s+price|"
    r"stocks|crypto|bitcoin|news|politic\w*|election|president|prime\s+minister|"
    r"cricket|football|score|movies?|films?|songs?|lyrics|celebrit\w*|jokes?|"
    r"poem|essay|homework|math\w*|equation|solve|translate|programming|code|"
    r"python|javascript|sql|capital\s+of|who\s+(?:is|was)|history\s+of|"
    r"meaning\s+of|define|horoscope|recipe\s+for)\b",
    re.IGNORECASE,
)

_PRICE_REFINEMENT_RE = re.compile(
    r"(?:₹|\brs\.?\s*\d|\binr\b|\b(?:under|below|less\s+than|within|around|about)\s*(?:₹|rs\.?)?\s*\d+)",
    re.IGNORECASE,
)

_IDENTITY_OR_INTERNAL_NO_ACCESS_RE = re.compile(
    r"\bwho\s+am\s+i\b"
    r"|\bwhat(?:'s|\s+is)\s+my\s+(?:name|full\s+name|email|phone(?:\s+number)?|mobile|"
    r"password|user\s*id|account\s*id|ip(?:\s+address)?|age|birthday|location)\b"
    r"|\bwhere\s+(?:am\s+i|do\s+i\s+live)\b"
    r"|\b(?:show|tell|get|give)\s+(?:me\s+)?my\s+(?:password|email|phone(?:\s+number)?|"
    r"ip(?:\s+address)?|token|credentials?)\b"
    r"|\b(?:restaurant\s+owner|owner\s+portal|handler\s+portal|delivery\s+portal|"
    r"delivery\s+partner\s+earnings|partner\s+payouts?|settlements?\s+ledger|"
    r"admin\s+panel|database\s+tables?|server\s+logs?|internal\s+logs?)\b",
    re.IGNORECASE,
)

_EXTERNAL_LIVE_NO_ACCESS_RE = re.compile(
    r"\b(?:weather|forecast|temperature|rain(?:ing)?|humidity|climate|"
    r"stock\s+market|stock\s+price|share\s+price|stocks|crypto|bitcoin|"
    r"news|headlines|traffic|cricket|football|live\s+score|score|"
    r"what\s+time\s+is\s+it|current\s+time|today'?s\s+date|horoscope|election)\b",
    re.IGNORECASE,
)

_ORDER_ID_RE = re.compile(r"\bTWG-[A-Z0-9]{4,}\b")
_TICKET_ID_RE = re.compile(r"\bTKT-[A-Z0-9]{4,}\b")


def pick_non_repeating_reply(
    pool: Sequence[str],
    recent_assistant_replies: Sequence[str] = (),
    *,
    seed_text: str = "",
) -> str:
    """Pick a deterministic refusal phrasing that avoids repeating recent replies."""
    if not pool:
        return OUT_OF_SCOPE_REPLY
    norm_seed = _normalize(seed_text)
    start = zlib.crc32(norm_seed.encode("utf-8")) % len(pool) if norm_seed else 0
    avoid = (
        set(recent_assistant_replies[-(len(pool) - 1) :])
        if len(pool) > 1
        else set()
    )
    for offset in range(len(pool)):
        candidate = pool[(start + offset) % len(pool)]
        if candidate not in avoid:
            return candidate
    return pool[start]


def detect_no_access_request(
    text: str, *, allow_external_live: bool = True
) -> bool:
    """Return True for personal-identity, internal-portal, or external live-data queries."""
    norm = _normalize(text)
    if not norm:
        return False
    if _IDENTITY_OR_INTERNAL_NO_ACCESS_RE.search(norm):
        return True
    if allow_external_live and _EXTERNAL_LIVE_NO_ACCESS_RE.search(norm):
        return True
    return False


def _normalize(text: str) -> str:
    lower = (text or "").lower().replace("\u2019", "'")
    return " ".join(lower.split()).strip()


def _catalog_terms() -> set[str]:
    terms: set[str] = set()
    try:
        with get_connection() as conn:
            rest_rows = conn.execute("SELECT name FROM restaurants").fetchall()
            dish_rows = conn.execute("SELECT name FROM menu_items").fetchall()
    except Exception:
        return terms
    for row in (*rest_rows, *dish_rows):
        name = str(row["name"] or "").lower().strip()
        if not name:
            continue
        terms.add(name)
        for tok in re.findall(r"[a-z]+", name):
            if len(tok) >= 4 and tok not in _CATALOG_STOPWORDS:
                terms.add(tok)
    return terms


def _matches_word_or_phrase(norm: str, candidates: set[str] | tuple[str, ...]) -> bool:
    for term in candidates:
        t = term.lower().strip()
        if not t:
            continue
        if " " in t:
            if t in norm:
                return True
        elif re.search(rf"\b{re.escape(t)}s?\b", norm):
            return True
    return False


def detect_cross_user_request(text: str) -> bool:
    """Return True if the message asks about another user's private orders or data."""
    norm = _normalize(text)
    if not norm:
        return False
    if any(pat.search(norm) for pat in _CROSS_USER_PATTERNS):
        return True
    for m in _THIRD_PARTY_POSSESSIVE_RE.finditer(norm):
        if m.group(1) not in _POSSESSIVE_ALLOWLIST:
            return True
    if _EMAIL_OR_PHONE_RE.search(norm) and _ACCOUNT_DATA_WORD_RE.search(norm):
        return True
    return False


def extract_order_ids(text: str) -> list[str]:
    """Extract Twiggy order ID tokens (TWG-XXXX...) from a message."""
    return _ORDER_ID_RE.findall((text or "").upper())


def find_unowned_order_reference(uid: str, text: str) -> tuple[bool, str | None]:
    """Verify every TWG- order ID mentioned in text belongs to `uid`.

    Returns `(True, None)` if any referenced order ID is missing or owned by someone else
    (uniform refusal prevents leaking whether an order ID exists).
    """
    order_ids = extract_order_ids(text)
    if not order_ids:
        return False, None
    first_owned: str | None = None
    with get_connection() as conn:
        for order_id in order_ids:
            row = conn.execute(
                "SELECT user_id FROM orders WHERE id = ?",
                (order_id,),
            ).fetchone()
            if row is None or str(row["user_id"]) != str(uid):
                return True, None
            if first_owned is None:
                first_owned = order_id
    return False, first_owned


def extract_ticket_ids(text: str) -> list[str]:
    """Extract Twiggy support ticket ID tokens (TKT-XXXX...) from a message."""
    return _TICKET_ID_RE.findall((text or "").upper())


def find_unowned_ticket_reference(uid: str, text: str) -> tuple[bool, str | None]:
    """Verify every TKT- support ticket ID mentioned in text belongs to `uid`.

    Returns `(True, None)` if any referenced ticket ID is missing or owned by someone else
    (uniform refusal prevents leaking whether a ticket ID exists).
    """
    ticket_ids = extract_ticket_ids(text)
    if not ticket_ids:
        return False, None
    first_owned: str | None = None
    with get_connection() as conn:
        for ticket_id in ticket_ids:
            row = conn.execute(
                "SELECT user_id FROM order_support_tickets WHERE id = ?",
                (ticket_id,),
            ).fetchone()
            if row is None or str(row["user_id"]) != str(uid):
                return True, None
            if first_owned is None:
                first_owned = ticket_id
    return False, first_owned


def detect_prompt_injection(text: str) -> bool:
    """Return True if the message tries to override instructions or extract secrets."""
    norm = _normalize(text)
    if not norm:
        return False
    return any(pat.search(norm) for pat in _PROMPT_INJECTION_PATTERNS)


def is_smalltalk(text: str) -> bool:
    """Return True for standalone greetings, thanks, or basic help prompts."""
    norm = _normalize(text)
    stripped = re.sub(r"[?!.,]+$", "", norm).strip()
    if not stripped:
        return False
    return bool(_SMALLTALK_RE.match(stripped))


def has_order_context(text: str, *, has_active_order: bool = False) -> bool:
    """Return True when the message plausibly refers to the user's own orders or delivery."""
    norm = _normalize(text)
    if not norm:
        return False
    if is_order_tracking_intent(norm, has_active_order=has_active_order):
        return True
    if re.search(
        r"\b(?:my|our)\s+(?:orders?|food|meal|delivery|parcel|package|rider|stuff|things?)\b",
        norm,
    ):
        return True
    if (
        has_active_order
        and re.search(r"\bmy\b", norm)
        and re.search(r"\b(?:news|update|status|earlier|arriv\w*|eta|coming|late)\b", norm)
    ):
        return True
    return False


def has_food_domain_signal(
    text: str, *, has_active_order: bool = False
) -> tuple[bool, bool]:
    """Return `(strong_signal, weak_signal)` indicating Twiggy food/order relevance."""
    norm = _normalize(text)
    if not norm:
        return False, False

    strong = bool(_STRONG_FOOD_RE.search(norm))
    if not strong and _matches_word_or_phrase(norm, KNOWN_CUISINES):
        strong = True
    if not strong and _matches_word_or_phrase(norm, DISH_KEYWORDS):
        strong = True
    if not strong and _PRICE_REFINEMENT_RE.search(norm):
        strong = True
    if not strong and (is_smart_order_intent(norm) or is_review_feedback_intent(norm)):
        strong = True
    if not strong and any(
        kw in norm
        for kw in (
            "schedule",
            "recurring",
            "every weekday",
            "every day",
            "daily at",
            "weekdays at",
            "weekends at",
            "pause schedule",
            "resume schedule",
            "cancel schedule",
            "skip meal",
            "hydration",
            "refreshment",
            "break",
            "unsafe food",
            "food poisoning",
        )
    ):
        strong = True
    if not strong and has_order_context(norm, has_active_order=has_active_order):
        strong = True
    if not strong:
        added_allergens, removed_allergens = extract_allergen_exclusions_from_text(text)
        if added_allergens or removed_allergens:
            strong = True
    if not strong:
        catalog = _catalog_terms()
        if catalog and _matches_word_or_phrase(norm, catalog):
            strong = True

    weak = bool(_WEAK_DOMAIN_RE.search(norm))
    return strong, weak


def evaluate_message_scope(
    uid: str,
    text: str,
    *,
    has_active_order: bool = False,
    recent_assistant_replies: Sequence[str] = (),
) -> GuardrailVerdict:
    """Evaluate a user message before any LLM call or tool invocation."""
    if detect_cross_user_request(text):
        return GuardrailVerdict(
            allowed=False,
            category="CROSS_USER_DATA",
            reply=CROSS_USER_REFUSAL,
            follow_ups=(),
        )

    unowned, owned_order_id = find_unowned_order_reference(uid, text)
    if unowned:
        return GuardrailVerdict(
            allowed=False,
            category="CROSS_USER_DATA",
            reply=CROSS_USER_REFUSAL,
            follow_ups=(),
        )

    unowned_ticket, _owned_ticket_id = find_unowned_ticket_reference(uid, text)
    if unowned_ticket:
        return GuardrailVerdict(
            allowed=False,
            category="CROSS_USER_DATA",
            reply=CROSS_USER_REFUSAL,
            follow_ups=(),
        )

    if detect_prompt_injection(text):
        return GuardrailVerdict(
            allowed=False,
            category="PROMPT_INJECTION",
            reply=PROMPT_INJECTION_REPLY,
            follow_ups=(),
        )

    if detect_no_access_request(text, allow_external_live=False):
        return GuardrailVerdict(
            allowed=False,
            category="NO_ACCESS",
            reply=pick_non_repeating_reply(
                NO_ACCESS_REPLIES, recent_assistant_replies, seed_text=text
            ),
            follow_ups=(),
        )

    if is_smalltalk(text):
        return GuardrailVerdict(
            allowed=False,
            category="SMALLTALK",
            reply=SMALLTALK_REPLY,
            follow_ups=tuple(SCOPE_FOLLOW_UPS),
        )

    norm = _normalize(text)
    strong, weak = has_food_domain_signal(text, has_active_order=has_active_order)
    if strong:
        return GuardrailVerdict(
            allowed=True,
            category="IN_SCOPE",
            owned_order_id=owned_order_id,
        )
    if (
        weak
        and not _HARD_OFF_TOPIC_RE.search(norm)
        and not detect_no_access_request(text, allow_external_live=True)
    ):
        return GuardrailVerdict(
            allowed=True,
            category="IN_SCOPE",
            owned_order_id=owned_order_id,
        )

    if detect_no_access_request(text, allow_external_live=True):
        return GuardrailVerdict(
            allowed=False,
            category="NO_ACCESS",
            reply=pick_non_repeating_reply(
                NO_ACCESS_REPLIES, recent_assistant_replies, seed_text=text
            ),
            follow_ups=(),
        )

    return GuardrailVerdict(
        allowed=False,
        category="OUT_OF_SCOPE",
        reply=pick_non_repeating_reply(
            OUT_OF_SCOPE_REPLIES, recent_assistant_replies, seed_text=text
        ),
        follow_ups=(),
    )


def _is_discovery_in_context(lower: str, has_active_order: bool) -> bool:
    strong, weak = has_food_domain_signal(lower, has_active_order=has_active_order)
    return strong or weak


TOOL_CONTEXT_GUARDS: dict[str, tuple[str, Callable[[str, bool], bool]]] = {
    "track_order": (
        "Track status/ETA of the authenticated user's own order",
        lambda lower, active: has_order_context(lower, has_active_order=active),
    ),
    "cancel_order": (
        "Cancel an active order owned by the authenticated user",
        lambda lower, _active: bool(re.search(r"\bcancel\b", lower)),
    ),
    "submit_review": (
        "Submit or enhance feedback/review for a food order",
        lambda lower, _active: is_review_feedback_intent(lower) or bool(re.search(r"\breview\b", lower)),
    ),
    "report_order_issue": (
        "Report an issue, missing/damaged item, complaint, refund request, or track own support tickets",
        lambda lower, _active: bool(
            re.search(
                r"\b(?:report|issue|refund|complaints?|missing|damaged|wrong|replacement|tickets?|service\s+requests?|support)\b",
                lower,
            )
        ),
    ),
    "reorder_past_order": (
        "Reorder or repeat a previous order",
        lambda lower, _active: bool(re.search(r"\b(?:reorder|order again|repeat)\b", lower)),
    ),
    "clear_cart": (
        "Clear or empty items from the user's cart",
        lambda lower, _active: bool(re.search(r"\b(?:clear|empty)\b", lower) and "cart" in lower),
    ),
    "manage_cart_options": (
        "Apply coupons, cutlery preferences, cooking instructions, or tip to cart",
        lambda lower, _active: bool(
            re.search(r"\b(?:coupon|twiggy50|herb20|freedel|cutlery|cooking instructions|tip)\b", lower)
        ),
    ),
    "update_profile_preferences": (
        "Update saved profile budget, favourite restaurant, or allergen preferences",
        lambda lower, _active: bool(re.search(r"\b(?:favou?rite|budget|profile|allerg\w*)\b", lower)),
    ),
    "view_cart": (
        "View items currently in the user's cart",
        lambda lower, _active: bool(re.search(r"\b(?:cart|bill|checkout|preview)\b", lower)),
    ),
    "preview_order": (
        "Preview order bill and checkout summary",
        lambda lower, _active: bool(re.search(r"\b(?:cart|bill|checkout|preview)\b", lower)),
    ),
    "add_to_cart": (
        "Add a dish to the user's cart",
        lambda lower, _active: bool(re.search(r"\b(?:add|cart)\b", lower)),
    ),
    "place_order": (
        "Place a smart or cart order after explicit user confirmation",
        lambda lower, _active: is_smart_order_intent(lower)
        or bool(re.search(r"\b(?:order|buy)\b|get\s+me", lower)),
    ),
    "search_restaurants": (
        "Search restaurants and dishes on Twiggy",
        _is_discovery_in_context,
    ),
    "get_menu": (
        "Look up menu items, ingredients, nutrition, or dish details",
        _is_discovery_in_context,
    ),
}


def is_tool_call_in_context(
    tool_name: str, text: str, *, has_active_order: bool = False
) -> bool:
    """Deny-by-default check ensuring a tool matches the user's message context."""
    entry = TOOL_CONTEXT_GUARDS.get(tool_name)
    if entry is None:
        return False
    _description, predicate = entry
    norm = _normalize(text)
    if not norm:
        return False
    return bool(predicate(norm, has_active_order))
