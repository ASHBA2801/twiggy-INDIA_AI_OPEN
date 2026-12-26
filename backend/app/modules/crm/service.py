"""Core service layer for Twiggy CRM support conversations, order investigation, formal complaints, agent management, and legal assistance."""

from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status

from app.core.permissions import AccountType
from app.core.security import hash_password
from app.database.db import get_connection
from app.modules.auth.sessions import revoke_user_sessions_in_transaction
from app.modules.crm.schemas import (
    CrmAgentOverviewResponse,
    CrmAgentSummary,
    CrmManagerOverviewResponse,
    CrmOrderTrackingDetail,
    CrmOrderTrackingItem,
    LegalCounselOption,
    LegalReferralResponse,
    SupportConversationMessageResponse,
    SupportConversationResponse,
)
from app.modules.support.service import (
    SupportTicketResponse,
    _TICKET_SELECT_SQL,
    _insert_event,
    _row_to_ticket_response,
)

_HUMAN_REQUEST_RE = re.compile(
    r"\b("
    r"human|real\s+person|live\s+agent|live\s+support|support\s+agent|"
    r"customer\s+support|customer\s+care|relationship\s+agent|relationship\s+manager|"
    r"speak\s+(?:with|to)\s+(?:someone|a\s+person|support|agent|human|care|representative|manager)|"
    r"talk\s+(?:with|to)\s+(?:someone|a\s+person|support|agent|human|care|representative|manager)|"
    r"connect\s+(?:me\s+)?(?:to|with)\s+(?:an?\s+)?(?:agent|human|support|representative|person|manager)|"
    r"transfer\s+(?:me\s+)?(?:to|with)\s+(?:an?\s+)?(?:agent|human|support)|"
    r"need\s+(?:an?\s+)?(?:agent|human|support\s+person)"
    r")\b",
    re.IGNORECASE,
)

_AI_CONFUSED_RE = re.compile(
    r"\b("
    r"not\s+helping|doesn'?t\s+understand|don'?t\s+understand|not\s+understand|"
    r"useless|stupid\s+bot|wrong\s+answer|can'?t\s+help|still\s+broken|"
    r"nothing\s+works|no\s+sense|gibberish|makes?\s+no\s+sense"
    r")\b",
    re.IGNORECASE,
)

_ORDER_ID_RE = re.compile(r"\b(TWG-[A-Z0-9-]+)\b", re.IGNORECASE)

_LEGAL_DIRECTORY: tuple[LegalCounselOption, ...] = (
    LegalCounselOption(
        id="leg-fssai-01",
        firm_name="Veritas Food & Regulatory Chambers",
        specialty="FSSAI Compliance & Food Safety Liability",
        categories=["FOOD_SAFETY", "REGULATORY_FSSAI"],
        contact_email="fssai.desk@veritaslegal.example",
        contact_phone="+91 80 4110 2201",
        jurisdiction="Bengaluru & Karnataka High Court",
        statutory_guidance="Preserve food sample/photos, batch invoice, and restaurant FSSAI license number under Food Safety and Standards Act, 2006.",
        sla_response="4 business hours (2 hours for Critical)",
    ),
    LegalCounselOption(
        id="leg-conduct-02",
        firm_name="NyayaShield Workplace & Conduct Counsel",
        specialty="Harassment, Verbal Abuse & Field Misconduct",
        categories=["HARASSMENT_OR_MISCONDUCT"],
        contact_email="conduct@nyayashield.example",
        contact_phone="+91 80 4110 2202",
        jurisdiction="Pan-India Arbitration & Bengaluru District Court",
        statutory_guidance="Export full chat logs, delivery GPS timestamps, and call metadata before issuing a formal show-cause or suspension notice.",
        sla_response="2 business hours",
    ),
    LegalCounselOption(
        id="leg-consumer-03",
        firm_name="Deccan Consumer Dispute Advocates",
        specialty="E-Commerce Consumer Protection & Refund Disputes",
        categories=["CONSUMER_DISPUTE", "OTHER"],
        contact_email="disputes@deccanlegal.example",
        contact_phone="+91 80 4110 2203",
        jurisdiction="District Consumer Disputes Redressal Commission",
        statutory_guidance="Compile order invoice, payment transaction ID, support ticket timeline, and prior refund offers under Consumer Protection Act, 2019.",
        sla_response="1 business day",
    ),
    LegalCounselOption(
        id="leg-fraud-04",
        firm_name="Sentinel Cyber & Fraud Legal Desk",
        specialty="Payment Fraud, Missing Order Theft & Chargebacks",
        categories=["FRAUD_OR_THEFT"],
        contact_email="fraud.legal@sentinelcounsel.example",
        contact_phone="+91 80 4110 2204",
        jurisdiction="Cyber Crime Cell & Financial Ombudsman Liaison",
        statutory_guidance="Freeze payout cache for disputed order, retain QR handover logs, and record customer verification statements.",
        sla_response="3 business hours",
    ),
)

ACTIVE_CONVERSATION_STATUSES = (
    "WAITING_AGENT",
    "AGENT_ACTIVE",
    "ESCALATED_MANAGER",
    "LEGAL_ESCALATED",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_email(email: str) -> str:
    normalized = email.strip().lower()
    if "@" not in normalized:
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    local, _, domain = normalized.partition("@")
    if not local or not domain or "." not in domain or " " in normalized:
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    return normalized


def _gen_temp_password() -> str:
    return f"Twg-{secrets.token_urlsafe(9)}9!"


def _get_user_row(conn: Any, user_id: str) -> Any:
    return conn.execute(
        "SELECT id, email, full_name, phone, account_type, is_active FROM users WHERE id = ?",
        (str(user_id),),
    ).fetchone()


def _pick_least_loaded_agent(conn: Any) -> tuple[str | None, str | None]:
    row = conn.execute(
        """
        SELECT u.id, u.full_name,
               (SELECT COUNT(*) FROM support_conversations sc
                WHERE sc.assigned_agent_id = u.id
                  AND sc.status IN ('AGENT_ACTIVE', 'WAITING_AGENT')) AS load_cnt
        FROM users u
        WHERE u.account_type = 'CUSTOMER_RELATIONSHIP_AGENT' AND u.is_active = 1
        ORDER BY load_cnt ASC, u.created_at ASC
        LIMIT 1
        """
    ).fetchone()
    if row is None:
        return None, None
    return str(row["id"]), str(row["full_name"] or "Support Agent")


def _pick_active_manager(conn: Any) -> tuple[str | None, str | None]:
    row = conn.execute(
        """
        SELECT id, full_name FROM users
        WHERE account_type = 'CUSTOMER_RELATIONSHIP_MANAGER' AND is_active = 1
        ORDER BY created_at ASC
        LIMIT 1
        """
    ).fetchone()
    if row is None:
        return None, None
    return str(row["id"]), str(row["full_name"] or "Relationship Manager")


def _insert_conv_message(
    conn: Any,
    *,
    conversation_id: str,
    sender_type: str,
    sender_user_id: str | None,
    sender_label: str,
    content: str,
    metadata: dict[str, Any] | None = None,
    is_internal: bool = False,
    created_at: str | None = None,
) -> dict[str, Any]:
    ts = created_at or _now_iso()
    mid = f"cmsg-{uuid4().hex[:10]}"
    meta_json = json.dumps(metadata or {})
    conn.execute(
        """
        INSERT INTO support_conversation_messages (
            id, conversation_id, sender_type, sender_user_id, sender_label,
            content, metadata_json, is_internal, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            mid,
            conversation_id,
            sender_type,
            sender_user_id,
            sender_label,
            content,
            meta_json,
            int(bool(is_internal)),
            ts,
        ),
    )
    return {
        "id": mid,
        "conversation_id": conversation_id,
        "sender_type": sender_type,
        "sender_user_id": sender_user_id,
        "sender_label": sender_label,
        "content": content,
        "metadata": metadata or {},
        "is_internal": bool(is_internal),
        "created_at": ts,
    }


_CONV_SELECT_SQL = """
    SELECT
        sc.*,
        cu.full_name AS customer_name,
        cu.email AS customer_email,
        ag.full_name AS assigned_agent_name,
        mg.full_name AS assigned_manager_name,
        o.status AS order_status,
        (SELECT COUNT(*) FROM support_conversation_messages m
         WHERE m.conversation_id = sc.id AND m.is_internal = 0) AS public_msg_count,
        (SELECT COUNT(*) FROM support_conversation_messages m
         WHERE m.conversation_id = sc.id) AS total_msg_count,
        (SELECT m.content FROM support_conversation_messages m
         WHERE m.conversation_id = sc.id AND m.is_internal = 0
         ORDER BY m.created_at DESC, m.id DESC LIMIT 1) AS last_public_msg
    FROM support_conversations sc
    LEFT JOIN users cu ON cu.id = sc.customer_user_id
    LEFT JOIN users ag ON ag.id = sc.assigned_agent_id
    LEFT JOIN users mg ON mg.id = sc.assigned_manager_id
    LEFT JOIN orders o ON o.id = sc.order_id
"""


def _row_to_conversation_response(
    conn: Any,
    row: Any,
    *,
    include_messages: bool = True,
    include_internal: bool = False,
    include_customer_email: bool = False,
) -> SupportConversationResponse:
    cid = str(row["id"])
    msgs: list[SupportConversationMessageResponse] = []
    if include_messages:
        where_extra = "" if include_internal else "AND is_internal = 0"
        msg_rows = conn.execute(
            f"""
            SELECT id, conversation_id, sender_type, sender_user_id, sender_label,
                   content, metadata_json, is_internal, created_at
            FROM support_conversation_messages
            WHERE conversation_id = ? {where_extra}
            ORDER BY created_at ASC, id ASC
            """,
            (cid,),
        ).fetchall()
        for m in msg_rows:
            try:
                meta = json.loads(m["metadata_json"] or "{}")
            except (TypeError, ValueError):
                meta = {}
            msgs.append(
                SupportConversationMessageResponse(
                    id=str(m["id"]),
                    conversation_id=str(m["conversation_id"]),
                    sender_type=str(m["sender_type"]),
                    sender_user_id=str(m["sender_user_id"]) if m["sender_user_id"] else None,
                    sender_label=str(m["sender_label"] or ""),
                    content=str(m["content"]),
                    metadata=meta if isinstance(meta, dict) else {},
                    is_internal=bool(m["is_internal"]),
                    created_at=str(m["created_at"]),
                )
            )

    msg_count = int(row["total_msg_count"] if include_internal else row["public_msg_count"] or 0)
    return SupportConversationResponse(
        id=cid,
        customer_user_id=str(row["customer_user_id"]),
        customer_name=str(row["customer_name"] or "Customer"),
        customer_email=str(row["customer_email"]) if include_customer_email and row["customer_email"] else None,
        order_id=str(row["order_id"]) if row["order_id"] else None,
        order_status=str(row["order_status"]) if row["order_status"] else None,
        subject=str(row["subject"] or ""),
        status=str(row["status"]),
        escalation_reason=str(row["escalation_reason"] or ""),
        ai_confusion_count=int(row["ai_confusion_count"] or 0),
        human_request_count=int(row["human_request_count"] or 0),
        assigned_agent_id=str(row["assigned_agent_id"]) if row["assigned_agent_id"] else None,
        assigned_agent_name=str(row["assigned_agent_name"]) if row["assigned_agent_name"] else None,
        assigned_manager_id=str(row["assigned_manager_id"]) if row["assigned_manager_id"] else None,
        assigned_manager_name=str(row["assigned_manager_name"]) if row["assigned_manager_name"] else None,
        linked_ticket_id=str(row["linked_ticket_id"]) if row["linked_ticket_id"] else None,
        legal_case_status=str(row["legal_case_status"] or "NONE"),
        legal_notes=str(row["legal_notes"] or ""),
        legal_reference_code=str(row["legal_reference_code"] or ""),
        priority=str(row["priority"] or "NORMAL"),
        message_count=msg_count,
        last_message_preview=str(row["last_public_msg"] or "")[:160],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        escalated_at=str(row["escalated_at"]) if row["escalated_at"] else None,
        resolved_at=str(row["resolved_at"]) if row["resolved_at"] else None,
        messages=msgs,
    )


def _is_unintelligible_text(text: str) -> bool:
    cleaned = text.strip()
    if len(cleaned) < 3:
        return True
    alpha = [ch for ch in cleaned if ch.isalpha()]
    if len(alpha) < 2:
        return True
    # Check for gibberish consonant mash like "asdfghjkl", "xkcdzqw"
    lower = cleaned.lower()
    words = re.findall(r"[a-z]+", lower)
    if not words:
        return True
    vowels = set("aeiou")
    if all(not any(v in w for v in vowels) for w in words):
        return True
    if len(words) == 1 and len(words[0]) >= 9 and not any(
        k in lower for k in ("order", "refund", "cancel", "deliver", "missing", "support", "agent", "status", "payment", "receipt", "complaint", "restaurant", "tracking", "help", "hello")
    ):
        # Single long token with no known food/support root -> likely mash
        return True
    return False


def _deterministic_ai_triage(
    conn: Any,
    customer_user_id: str,
    order_id: str | None,
    message: str,
) -> tuple[bool, str]:
    """Return (understood, reply_text) using DB-grounded customer context."""
    lower = message.lower()

    if _AI_CONFUSED_RE.search(message) or _is_unintelligible_text(message):
        return (
            False,
            "I wasn't able to fully understand your issue, so I'm connecting you with a Customer Relationship Agent right away.",
        )

    order_match = _ORDER_ID_RE.search(message)
    target_order_id = order_match.group(1).upper() if order_match else order_id

    if any(w in lower for w in ("hello", "hi", "hey", "help")):
        return (
            True,
            "Hi! I'm Twiggy AI Support. I can help check your order status, explain cancellations or refunds, or guide you on filing a complaint. How can I help you today? (If you'd prefer a human agent, just let me know.)",
        )

    if any(w in lower for w in ("where", "track", "status", "late", "delay", "eta", "missing", "not arrived")) or target_order_id:
        if target_order_id:
            row = conn.execute(
                """
                SELECT o.id, o.status, o.grand_total, o.estimated_delivery_mins, r.name AS restaurant_name
                FROM orders o
                JOIN restaurants r ON r.id = o.restaurant_id
                WHERE o.id = ? AND o.user_id = ?
                """,
                (target_order_id, customer_user_id),
            ).fetchone()
            if row is not None:
                st = str(row["status"])
                return (
                    True,
                    f"Order {row['id']} from {row['restaurant_name']} is currently {st} (total ₹{row['grand_total']}, ETA ~{row['estimated_delivery_mins']} min). If it looks missing or incorrect, ask to speak with customer support and I'll escalate this thread.",
                )
        latest = conn.execute(
            """
            SELECT o.id, o.status, o.grand_total, r.name AS restaurant_name
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            WHERE o.user_id = ?
            ORDER BY o.placed_at DESC
            LIMIT 1
            """,
            (customer_user_id,),
        ).fetchone()
        if latest is not None:
            return (
                True,
                f"Your latest order is {latest['id']} from {latest['restaurant_name']} — status: {latest['status']} (₹{latest['grand_total']}). Let me know if you need a refund, replacement, or a Customer Relationship Agent to investigate.",
            )
        return (
            True,
            "I don't see any orders on your account yet. Please share an order ID or ask for a Customer Relationship Agent if you need assistance.",
        )

    if any(w in lower for w in ("refund", "money", "payment", "charged", "double", "upi", "cancel")):
        return (
            True,
            "For cancelled orders or duplicate charges, refunds return to the original payment method within 3–5 business days. If your order was cancelled unexpectedly or needs manual review, tell me your order ID or ask to connect with customer support.",
        )

    if any(w in lower for w in ("rude", "behav", "abuse", "harass", "shout", "threat", "misbehav", "food safety", "poison", "bug", "hair")):
        return (
            False,
            "This sounds like a serious conduct or safety concern that needs a human specialist. Connecting you to a Customer Relationship Agent now so they can log a formal complaint.",
        )

    if any(w in lower for w in ("cold", "stale", "missing item", "wrong", "damaged", "spill", "quality", "complaint")):
        return (
            True,
            "I'm sorry about that! You can file an order complaint directly from the Support page for a refund or replacement, or reply here asking for a Customer Relationship Agent if you'd like us to handle it with you.",
        )

    return (
        False,
        "I'm not completely sure how to resolve that automatically. Let me connect you with a Customer Relationship Agent who can take a closer look.",
    )


def _escalate_conversation_to_agent(
    conn: Any,
    *,
    conversation_id: str,
    reason: str,
    now_iso: str,
    priority: str = "NORMAL",
) -> tuple[str, str | None, str | None]:
    agent_id, agent_name = _pick_least_loaded_agent(conn)
    manager_id, _ = _pick_active_manager(conn)
    new_status = "AGENT_ACTIVE" if agent_id else "WAITING_AGENT"

    conn.execute(
        """
        UPDATE support_conversations
        SET status = ?, escalation_reason = ?, assigned_agent_id = ?,
            assigned_manager_id = COALESCE(assigned_manager_id, ?),
            priority = ?, escalated_at = COALESCE(escalated_at, ?), updated_at = ?
        WHERE id = ?
        """,
        (new_status, reason, agent_id, manager_id, priority, now_iso, now_iso, conversation_id),
    )

    if reason == "CUSTOMER_REQUESTED_MULTIPLE_TIMES":
        reason_label = "because you asked to speak with customer support"
    elif reason == "AI_UNABLE_TO_UNDERSTAND":
        reason_label = "because our AI assistant could not fully resolve your issue"
    else:
        reason_label = "for specialist review"

    if agent_name:
        sys_msg = f"Connected to Customer Relationship Agent {agent_name} {reason_label}. You are now chatting with our support team."
    else:
        sys_msg = f"Queued for the next available Customer Relationship Agent {reason_label}. An agent will reply shortly."

    _insert_conv_message(
        conn,
        conversation_id=conversation_id,
        sender_type="SYSTEM",
        sender_user_id=None,
        sender_label="Twiggy Support",
        content=sys_msg,
        metadata={"escalation_reason": reason, "assigned_agent_id": agent_id},
        created_at=now_iso,
    )
    return new_status, agent_id, agent_name


# ---------------------------------------------------------------------------
# Customer-facing support conversation endpoints
# ---------------------------------------------------------------------------

def create_customer_conversation(
    customer_user_id: str,
    *,
    order_id: str | None = None,
    subject: str = "",
    initial_message: str | None = None,
) -> SupportConversationResponse:
    now_iso = _now_iso()
    conv_id = f"CONV-{uuid4().hex[:8].upper()}"
    cleaned_order_id = order_id.strip().upper() if order_id and order_id.strip() else None

    with get_connection() as conn:
        if cleaned_order_id is not None:
            ord_row = conn.execute(
                "SELECT id, user_id FROM orders WHERE id = ?", (cleaned_order_id,)
            ).fetchone()
            if ord_row is None:
                raise HTTPException(status_code=404, detail="Order not found.")
            if str(ord_row["user_id"]) != str(customer_user_id):
                raise HTTPException(status_code=403, detail="You do not own this order.")

        final_subject = (subject.strip()[:140]) or (
            f"Support chat · Order {cleaned_order_id}" if cleaned_order_id else "Customer Support Chat"
        )
        conn.execute(
            """
            INSERT INTO support_conversations (
                id, customer_user_id, order_id, subject, status,
                escalation_reason, ai_confusion_count, human_request_count,
                legal_case_status, priority, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'AI_ACTIVE', '', 0, 0, 'NONE', 'NORMAL', ?, ?)
            """,
            (conv_id, str(customer_user_id), cleaned_order_id, final_subject, now_iso, now_iso),
        )
        _insert_conv_message(
            conn,
            conversation_id=conv_id,
            sender_type="AI",
            sender_user_id=None,
            sender_label="Twiggy AI Support",
            content=(
                "Hi! I'm Twiggy's AI Support Assistant. Tell me what's going on with your order or account "
                "and I'll try to help right away. If I can't resolve it—or if you'd like to speak with a "
                "Customer Relationship Agent—I'll connect you with our team."
            ),
            created_at=now_iso,
        )

    if initial_message and initial_message.strip():
        return post_customer_conversation_message(
            customer_user_id, conv_id, initial_message.strip()
        )

    return get_customer_conversation(customer_user_id, conv_id)


def list_customer_conversations(customer_user_id: str) -> list[SupportConversationResponse]:
    with get_connection() as conn:
        rows = conn.execute(
            f"{_CONV_SELECT_SQL} WHERE sc.customer_user_id = ? ORDER BY sc.updated_at DESC, sc.created_at DESC",
            (str(customer_user_id),),
        ).fetchall()
        return [
            _row_to_conversation_response(conn, r, include_messages=False, include_internal=False)
            for r in rows
        ]


def get_customer_conversation(customer_user_id: str, conversation_id: str) -> SupportConversationResponse:
    cid = conversation_id.strip().upper()
    with get_connection() as conn:
        row = conn.execute(
            f"{_CONV_SELECT_SQL} WHERE sc.id = ?", (cid,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Support conversation not found.")
        if str(row["customer_user_id"]) != str(customer_user_id):
            raise HTTPException(status_code=403, detail="You do not own this conversation.")
        return _row_to_conversation_response(
            conn, row, include_messages=True, include_internal=False
        )


def post_customer_conversation_message(
    customer_user_id: str,
    conversation_id: str,
    content: str,
) -> SupportConversationResponse:
    cid = conversation_id.strip().upper()
    cleaned = content.strip()[:1200]
    if not cleaned:
        raise HTTPException(status_code=422, detail="Message cannot be empty.")
    now_iso = _now_iso()

    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM support_conversations WHERE id = ?", (cid,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Support conversation not found.")
        if str(row["customer_user_id"]) != str(customer_user_id):
            raise HTTPException(status_code=403, detail="You do not own this conversation.")
        if str(row["status"]) == "RESOLVED":
            raise HTTPException(status_code=409, detail="This support conversation is already resolved.")

        user_row = _get_user_row(conn, customer_user_id)
        customer_label = str(user_row["full_name"] or "Customer") if user_row else "Customer"

        _insert_conv_message(
            conn,
            conversation_id=cid,
            sender_type="CUSTOMER",
            sender_user_id=str(customer_user_id),
            sender_label=customer_label,
            content=cleaned,
            created_at=now_iso,
        )

        current_status = str(row["status"])
        if current_status == "AI_ACTIVE":
            human_count = int(row["human_request_count"] or 0)
            confusion_count = int(row["ai_confusion_count"] or 0)

            if _HUMAN_REQUEST_RE.search(cleaned):
                human_count += 1
                conn.execute(
                    "UPDATE support_conversations SET human_request_count = ?, updated_at = ? WHERE id = ?",
                    (human_count, now_iso, cid),
                )
                if human_count >= 2:
                    _escalate_conversation_to_agent(
                        conn,
                        conversation_id=cid,
                        reason="CUSTOMER_REQUESTED_MULTIPLE_TIMES",
                        now_iso=now_iso,
                        priority="HIGH",
                    )
                else:
                    _insert_conv_message(
                        conn,
                        conversation_id=cid,
                        sender_type="AI",
                        sender_user_id=None,
                        sender_label="Twiggy AI Support",
                        content=(
                            "I'm here to help resolve this quickly! Share your order ID or tell me what happened, "
                            "and I'll look it up. If you still want to speak with a Customer Relationship Agent, "
                            "just ask once more and I'll connect you right away."
                        ),
                        metadata={"human_request_count": human_count},
                        created_at=now_iso,
                    )
            else:
                understood, ai_reply = _deterministic_ai_triage(
                    conn,
                    str(customer_user_id),
                    str(row["order_id"]) if row["order_id"] else None,
                    cleaned,
                )
                if understood:
                    _insert_conv_message(
                        conn,
                        conversation_id=cid,
                        sender_type="AI",
                        sender_user_id=None,
                        sender_label="Twiggy AI Support",
                        content=ai_reply,
                        metadata={"understood": True},
                        created_at=now_iso,
                    )
                    conn.execute(
                        "UPDATE support_conversations SET updated_at = ? WHERE id = ?",
                        (now_iso, cid),
                    )
                else:
                    confusion_count += 1
                    conn.execute(
                        "UPDATE support_conversations SET ai_confusion_count = ?, updated_at = ? WHERE id = ?",
                        (confusion_count, now_iso, cid),
                    )
                    _insert_conv_message(
                        conn,
                        conversation_id=cid,
                        sender_type="AI",
                        sender_user_id=None,
                        sender_label="Twiggy AI Support",
                        content=ai_reply,
                        metadata={"understood": False, "ai_confusion_count": confusion_count},
                        created_at=now_iso,
                    )
                    _escalate_conversation_to_agent(
                        conn,
                        conversation_id=cid,
                        reason="AI_UNABLE_TO_UNDERSTAND",
                        now_iso=now_iso,
                        priority="HIGH",
                    )
        else:
            conn.execute(
                "UPDATE support_conversations SET updated_at = ? WHERE id = ?",
                (now_iso, cid),
            )

        refreshed = conn.execute(f"{_CONV_SELECT_SQL} WHERE sc.id = ?", (cid,)).fetchone()
        return _row_to_conversation_response(
            conn, refreshed, include_messages=True, include_internal=False
        )


# ---------------------------------------------------------------------------
# CRM Agent workflows
# ---------------------------------------------------------------------------

def get_crm_agent_overview(agent_user_id: str) -> CrmAgentOverviewResponse:
    with get_connection() as conn:
        assigned = conn.execute(
            """SELECT COUNT(*) AS cnt FROM support_conversations
               WHERE assigned_agent_id = ? AND status IN ('AGENT_ACTIVE', 'WAITING_AGENT', 'ESCALATED_MANAGER', 'LEGAL_ESCALATED')""",
            (str(agent_user_id),),
        ).fetchone()
        waiting = conn.execute(
            "SELECT COUNT(*) AS cnt FROM support_conversations WHERE status = 'WAITING_AGENT'"
        ).fetchone()
        escalated = conn.execute(
            "SELECT COUNT(*) AS cnt FROM support_conversations WHERE status IN ('ESCALATED_MANAGER', 'LEGAL_ESCALATED')"
        ).fetchone()
        resolved = conn.execute(
            "SELECT COUNT(*) AS cnt FROM support_conversations WHERE assigned_agent_id = ? AND status = 'RESOLVED'",
            (str(agent_user_id),),
        ).fetchone()
        complaints = conn.execute(
            "SELECT COUNT(*) AS cnt FROM order_support_tickets WHERE filed_by_user_id = ?",
            (str(agent_user_id),),
        ).fetchone()
        orders = conn.execute(
            "SELECT COUNT(*) AS cnt FROM orders WHERE status = 'CANCELLED' OR dispatch_status = 'WAITING_FOR_PARTNER'"
        ).fetchone()
    return CrmAgentOverviewResponse(
        assigned_active=int(assigned["cnt"] or 0) if assigned else 0,
        waiting_unassigned=int(waiting["cnt"] or 0) if waiting else 0,
        escalated_manager=int(escalated["cnt"] or 0) if escalated else 0,
        resolved_by_me=int(resolved["cnt"] or 0) if resolved else 0,
        formal_complaints_filed=int(complaints["cnt"] or 0) if complaints else 0,
        missing_or_cancelled_orders=int(orders["cnt"] or 0) if orders else 0,
    )


def list_crm_conversations_for_agent(
    agent_user_id: str,
    *,
    scope: str = "all",
    status_filter: str | None = None,
    q: str = "",
) -> list[SupportConversationResponse]:
    clauses: list[str] = []
    params: list[Any] = []
    sc = scope.strip().lower()
    if sc == "mine":
        clauses.append("sc.assigned_agent_id = ?")
        params.append(str(agent_user_id))
    elif sc == "unassigned":
        clauses.append("sc.assigned_agent_id IS NULL AND sc.status = 'WAITING_AGENT'")
    if status_filter and status_filter.strip():
        clauses.append("sc.status = ?")
        params.append(status_filter.strip().upper())
    if q.strip():
        pat = f"%{q.strip().lower()}%"
        clauses.append(
            "(LOWER(sc.id) LIKE ? OR LOWER(sc.subject) LIKE ? OR LOWER(COALESCE(sc.order_id, '')) LIKE ? OR LOWER(COALESCE(cu.full_name, '')) LIKE ?)"
        )
        params.extend([pat, pat, pat, pat])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_connection() as conn:
        rows = conn.execute(
            f"{_CONV_SELECT_SQL} {where_sql} ORDER BY sc.updated_at DESC, sc.created_at DESC LIMIT 100",
            tuple(params),
        ).fetchall()
        return [
            _row_to_conversation_response(
                conn, r, include_messages=False, include_internal=True, include_customer_email=True
            )
            for r in rows
        ]


def get_crm_conversation_detail(conversation_id: str) -> SupportConversationResponse:
    cid = conversation_id.strip().upper()
    with get_connection() as conn:
        row = conn.execute(f"{_CONV_SELECT_SQL} WHERE sc.id = ?", (cid,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Support conversation not found.")
        return _row_to_conversation_response(
            conn, row, include_messages=True, include_internal=True, include_customer_email=True
        )


def claim_conversation(agent_user_id: str, conversation_id: str) -> SupportConversationResponse:
    cid = conversation_id.strip().upper()
    now_iso = _now_iso()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM support_conversations WHERE id = ?", (cid,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Support conversation not found.")
        if str(row["status"]) == "RESOLVED":
            raise HTTPException(status_code=409, detail="Cannot claim a resolved conversation.")
        user_row = _get_user_row(conn, agent_user_id)
        label = str(user_row["full_name"] or "Support Agent") if user_row else "Support Agent"
        conn.execute(
            """
            UPDATE support_conversations
            SET assigned_agent_id = ?, status = CASE WHEN status IN ('AI_ACTIVE','WAITING_AGENT') THEN 'AGENT_ACTIVE' ELSE status END,
                escalated_at = COALESCE(escalated_at, ?), updated_at = ?
            WHERE id = ?
            """,
            (str(agent_user_id), now_iso, now_iso, cid),
        )
        _insert_conv_message(
            conn,
            conversation_id=cid,
            sender_type="SYSTEM",
            sender_user_id=None,
            sender_label="Twiggy Support",
            content=f"{label} claimed this conversation.",
            is_internal=False,
            created_at=now_iso,
        )
        refreshed = conn.execute(f"{_CONV_SELECT_SQL} WHERE sc.id = ?", (cid,)).fetchone()
        return _row_to_conversation_response(
            conn, refreshed, include_messages=True, include_internal=True, include_customer_email=True
        )


def post_staff_conversation_message(
    staff_user_id: str,
    conversation_id: str,
    content: str,
    *,
    sender_type: str,
    is_internal: bool = False,
) -> SupportConversationResponse:
    cid = conversation_id.strip().upper()
    cleaned = content.strip()[:1200]
    if not cleaned:
        raise HTTPException(status_code=422, detail="Message cannot be empty.")
    now_iso = _now_iso()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM support_conversations WHERE id = ?", (cid,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Support conversation not found.")
        user_row = _get_user_row(conn, staff_user_id)
        label = str(user_row["full_name"] or sender_type.title()) if user_row else sender_type.title()

        _insert_conv_message(
            conn,
            conversation_id=cid,
            sender_type=sender_type,
            sender_user_id=str(staff_user_id),
            sender_label=label,
            content=cleaned,
            is_internal=is_internal,
            created_at=now_iso,
        )
        if sender_type == "AGENT" and not row["assigned_agent_id"]:
            conn.execute(
                "UPDATE support_conversations SET assigned_agent_id = ?, status = 'AGENT_ACTIVE', updated_at = ? WHERE id = ?",
                (str(staff_user_id), now_iso, cid),
            )
        elif sender_type == "MANAGER" and not row["assigned_manager_id"]:
            conn.execute(
                "UPDATE support_conversations SET assigned_manager_id = ?, updated_at = ? WHERE id = ?",
                (str(staff_user_id), now_iso, cid),
            )
        else:
            conn.execute(
                "UPDATE support_conversations SET updated_at = ? WHERE id = ?",
                (now_iso, cid),
            )

        refreshed = conn.execute(f"{_CONV_SELECT_SQL} WHERE sc.id = ?", (cid,)).fetchone()
        return _row_to_conversation_response(
            conn, refreshed, include_messages=True, include_internal=True, include_customer_email=True
        )


def escalate_conversation_to_manager(
    agent_user_id: str,
    conversation_id: str,
    *,
    reason: str,
    priority: str = "HIGH",
    flag_legal_review: bool = False,
) -> SupportConversationResponse:
    cid = conversation_id.strip().upper()
    now_iso = _now_iso()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM support_conversations WHERE id = ?", (cid,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Support conversation not found.")
        manager_id, manager_name = _pick_active_manager(conn)
        legal_status = "REVIEWING" if flag_legal_review else str(row["legal_case_status"] or "NONE")
        conn.execute(
            """
            UPDATE support_conversations
            SET status = 'ESCALATED_MANAGER',
                escalation_reason = ?,
                assigned_manager_id = COALESCE(?, assigned_manager_id),
                priority = ?,
                legal_case_status = ?,
                escalated_at = COALESCE(escalated_at, ?),
                updated_at = ?
            WHERE id = ?
            """,
            (reason.strip()[:500], manager_id, priority, legal_status, now_iso, now_iso, cid),
        )
        note = f"Escalated to Customer Relationship Manager{f' ({manager_name})' if manager_name else ''}: {reason.strip()[:300]}"
        if flag_legal_review:
            note += " [Flagged for potential legal review]"
        _insert_conv_message(
            conn,
            conversation_id=cid,
            sender_type="SYSTEM",
            sender_user_id=str(agent_user_id),
            sender_label="Twiggy Support",
            content=note,
            is_internal=True,
            created_at=now_iso,
        )
        refreshed = conn.execute(f"{_CONV_SELECT_SQL} WHERE sc.id = ?", (cid,)).fetchone()
        return _row_to_conversation_response(
            conn, refreshed, include_messages=True, include_internal=True, include_customer_email=True
        )


def resolve_conversation(
    staff_user_id: str,
    conversation_id: str,
    *,
    note: str = "",
    sender_type: str = "AGENT",
) -> SupportConversationResponse:
    cid = conversation_id.strip().upper()
    now_iso = _now_iso()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM support_conversations WHERE id = ?", (cid,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Support conversation not found.")
        user_row = _get_user_row(conn, staff_user_id)
        label = str(user_row["full_name"] or sender_type.title()) if user_row else sender_type.title()
        conn.execute(
            "UPDATE support_conversations SET status = 'RESOLVED', resolved_at = ?, updated_at = ? WHERE id = ?",
            (now_iso, now_iso, cid),
        )
        _insert_conv_message(
            conn,
            conversation_id=cid,
            sender_type="SYSTEM",
            sender_user_id=str(staff_user_id),
            sender_label=label,
            content=note.strip() or f"Conversation marked resolved by {label}.",
            is_internal=False,
            created_at=now_iso,
        )
        refreshed = conn.execute(f"{_CONV_SELECT_SQL} WHERE sc.id = ?", (cid,)).fetchone()
        return _row_to_conversation_response(
            conn, refreshed, include_messages=True, include_internal=True, include_customer_email=True
        )


def search_orders_for_crm(
    *,
    q: str = "",
    status_filter: str | None = None,
    limit: int = 40,
) -> list[CrmOrderTrackingItem]:
    clauses: list[str] = []
    params: list[Any] = []
    if status_filter and status_filter.strip():
        st = status_filter.strip().upper()
        if st == "MISSING_OR_CANCELLED":
            clauses.append("(o.status = 'CANCELLED' OR o.dispatch_status = 'WAITING_FOR_PARTNER')")
        elif st == "ACTIVE":
            clauses.append(
                "o.status IN ('CONFIRMED','PREPARING','PACKED','ORDER_READY','PICKED_UP','ON_THE_WAY')"
            )
        else:
            clauses.append("o.status = ?")
            params.append(st)
    if q.strip():
        pat = f"%{q.strip().lower()}%"
        clauses.append(
            "(LOWER(o.id) LIKE ? OR LOWER(r.name) LIKE ? OR LOWER(COALESCE(cu.full_name,'')) LIKE ? OR LOWER(COALESCE(dp.display_name,'')) LIKE ?)"
        )
        params.extend([pat, pat, pat, pat])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_connection() as conn:
        rows = conn.execute(
            f"""
            SELECT o.id, o.status, o.dispatch_status, o.waitlist_reason, o.grand_total,
                   o.payment_method, o.placed_at, o.updated_at, o.delivered_at,
                   o.estimated_delivery_mins, o.restaurant_id,
                   r.name AS restaurant_name,
                   cu.full_name AS customer_name,
                   dp.display_name AS delivery_partner_name,
                   dp.vehicle_label AS delivery_vehicle,
                   (SELECT COUNT(*) FROM order_support_tickets t
                    WHERE t.order_id = o.id AND t.status IN ('OPEN','IN_REVIEW')) AS open_ticket_count
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            LEFT JOIN users cu ON cu.id = o.user_id
            LEFT JOIN delivery_partner_directory dp ON dp.id = o.assigned_partner_id
            {where_sql}
            ORDER BY o.placed_at DESC
            LIMIT ?
            """,
            (*params, max(1, min(limit, 100))),
        ).fetchall()
    return [
        CrmOrderTrackingItem(
            order_id=str(r["id"]),
            status=str(r["status"]),
            dispatch_status=str(r["dispatch_status"] or ""),
            waitlist_reason=str(r["waitlist_reason"] or ""),
            customer_name=str(r["customer_name"] or ""),
            restaurant_id=str(r["restaurant_id"]),
            restaurant_name=str(r["restaurant_name"]),
            delivery_partner_name=str(r["delivery_partner_name"]) if r["delivery_partner_name"] else None,
            delivery_vehicle=str(r["delivery_vehicle"]) if r["delivery_vehicle"] else None,
            grand_total=int(r["grand_total"] or 0),
            payment_method=str(r["payment_method"] or ""),
            placed_at=str(r["placed_at"]),
            updated_at=str(r["updated_at"]),
            delivered_at=str(r["delivered_at"]) if r["delivered_at"] else None,
            estimated_delivery_mins=int(r["estimated_delivery_mins"] or 28),
            is_missing_or_cancelled=(
                str(r["status"]) == "CANCELLED"
                or str(r["dispatch_status"] or "") == "WAITING_FOR_PARTNER"
            ),
            open_ticket_count=int(r["open_ticket_count"] or 0),
        )
        for r in rows
    ]


def get_order_tracking_detail_for_crm(order_id: str) -> CrmOrderTrackingDetail:
    oid = order_id.strip().upper()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT o.*, r.name AS restaurant_name,
                   cu.full_name AS customer_name, cu.email AS customer_email, cu.phone AS customer_phone,
                   dp.id AS partner_id, dp.display_name AS delivery_partner_name,
                   dp.vehicle_label AS delivery_vehicle, dp.current_lat AS partner_lat, dp.current_lng AS partner_lng,
                   (SELECT COUNT(*) FROM order_support_tickets t
                    WHERE t.order_id = o.id AND t.status IN ('OPEN','IN_REVIEW')) AS open_ticket_count
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            LEFT JOIN users cu ON cu.id = o.user_id
            LEFT JOIN delivery_partner_directory dp ON dp.id = o.assigned_partner_id
            WHERE o.id = ?
            """,
            (oid,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Order not found.")
        ticket_rows = conn.execute(
            "SELECT id, issue_category, requested_resolution, status, subject, created_at FROM order_support_tickets WHERE order_id = ? ORDER BY created_at DESC",
            (oid,),
        ).fetchall()

    try:
        addr = json.loads(row["address_snapshot_json"] or "{}")
    except (TypeError, ValueError):
        addr = {}
    try:
        items = json.loads(row["items_snapshot_json"] or "[]")
    except (TypeError, ValueError):
        items = []

    return CrmOrderTrackingDetail(
        order_id=str(row["id"]),
        status=str(row["status"]),
        dispatch_status=str(row["dispatch_status"] or ""),
        waitlist_reason=str(row["waitlist_reason"] or ""),
        customer_user_id=str(row["user_id"]),
        customer_name=str(row["customer_name"] or ""),
        customer_email=str(row["customer_email"] or ""),
        customer_phone=str(row["customer_phone"] or ""),
        restaurant_id=str(row["restaurant_id"]),
        restaurant_name=str(row["restaurant_name"]),
        delivery_partner_id=str(row["partner_id"]) if row["partner_id"] else None,
        delivery_partner_name=str(row["delivery_partner_name"]) if row["delivery_partner_name"] else None,
        delivery_vehicle=str(row["delivery_vehicle"]) if row["delivery_vehicle"] else None,
        partner_current_lat=float(row["partner_lat"]) if row["partner_lat"] is not None else None,
        partner_current_lng=float(row["partner_lng"]) if row["partner_lng"] is not None else None,
        grand_total=int(row["grand_total"] or 0),
        payment_method=str(row["payment_method"] or ""),
        placed_at=str(row["placed_at"]),
        updated_at=str(row["updated_at"]),
        delivered_at=str(row["delivered_at"]) if row["delivered_at"] else None,
        estimated_delivery_mins=int(row["estimated_delivery_mins"] or 28),
        is_missing_or_cancelled=(
            str(row["status"]) == "CANCELLED"
            or str(row["dispatch_status"] or "") == "WAITING_FOR_PARTNER"
        ),
        open_ticket_count=int(row["open_ticket_count"] or 0),
        address_snapshot=addr if isinstance(addr, dict) else {},
        items=items if isinstance(items, list) else [],
        cooking_instructions=str(row["cooking_instructions"] or ""),
        transaction_id=str(row["transaction_id"] or ""),
        invoice_number=str(row["invoice_number"] or ""),
        packed_at=str(row["packed_at"]) if row["packed_at"] else None,
        ready_at=str(row["ready_at"]) if row["ready_at"] else None,
        picked_up_at=str(row["picked_up_at"]) if row["picked_up_at"] else None,
        linked_tickets=[dict(t) for t in ticket_rows],
    )


def register_formal_complaint_by_agent(
    staff_user_id: str,
    *,
    customer_user_id: str | None = None,
    conversation_id: str | None = None,
    order_id: str | None = None,
    restaurant_id: str | None = None,
    target_type: str = "ORDER",
    issue_category: str,
    requested_resolution: str = "FORMAL_WARNING",
    subject: str = "",
    description: str,
    actor_type: str = "AGENT",
) -> SupportTicketResponse:
    now_iso = _now_iso()
    ticket_id = f"TKT-{uuid4().hex[:8].upper()}"
    cleaned_order_id = order_id.strip().upper() if order_id and order_id.strip() else None
    cleaned_conv_id = conversation_id.strip().upper() if conversation_id and conversation_id.strip() else None

    with get_connection() as conn:
        resolved_customer_id = customer_user_id.strip() if customer_user_id else None
        resolved_rest_id = restaurant_id.strip() if restaurant_id else None
        resolved_partner_id: str | None = None

        if cleaned_conv_id:
            conv = conn.execute(
                "SELECT id, customer_user_id, order_id FROM support_conversations WHERE id = ?",
                (cleaned_conv_id,),
            ).fetchone()
            if conv is None:
                raise HTTPException(status_code=404, detail="Conversation not found.")
            resolved_customer_id = resolved_customer_id or str(conv["customer_user_id"])
            cleaned_order_id = cleaned_order_id or (str(conv["order_id"]) if conv["order_id"] else None)

        if cleaned_order_id:
            ord_row = conn.execute(
                "SELECT id, user_id, restaurant_id, assigned_partner_id FROM orders WHERE id = ?",
                (cleaned_order_id,),
            ).fetchone()
            if ord_row is None:
                raise HTTPException(status_code=404, detail="Order not found.")
            resolved_customer_id = resolved_customer_id or str(ord_row["user_id"])
            resolved_rest_id = resolved_rest_id or str(ord_row["restaurant_id"])
            if target_type == "DELIVERY_PARTNER" and ord_row["assigned_partner_id"]:
                resolved_partner_id = str(ord_row["assigned_partner_id"])

        if not resolved_customer_id:
            raise HTTPException(
                status_code=422,
                detail="Provide a conversation_id, order_id, or customer_user_id to file a formal complaint.",
            )

        staff_row = _get_user_row(conn, staff_user_id)
        staff_label = str(staff_row["full_name"] or actor_type.title()) if staff_row else actor_type.title()

        final_subject = (subject.strip()[:140]) or (
            f"Formal Complaint · {issue_category.replace('_', ' ').title()}"
            + (f" ({cleaned_order_id})" if cleaned_order_id else "")
        )
        conn.execute(
            """
            INSERT INTO order_support_tickets (
                id, order_id, user_id, restaurant_id, subject, issue_category,
                requested_resolution, description, raw_message, status, resolution_note,
                filed_by_user_id, target_type, target_partner_id, assigned_agent_id,
                conversation_id, created_at, updated_at, resolved_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'IN_REVIEW', '', ?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (
                ticket_id,
                cleaned_order_id,
                resolved_customer_id,
                resolved_rest_id,
                final_subject,
                issue_category,
                requested_resolution,
                description.strip()[:1000],
                description.strip()[:1000],
                str(staff_user_id),
                target_type,
                resolved_partner_id,
                str(staff_user_id),
                cleaned_conv_id,
                now_iso,
                now_iso,
            ),
        )
        _insert_event(
            conn,
            ticket_id=ticket_id,
            actor_type=actor_type,  # type: ignore[arg-type]
            actor_label=staff_label,
            event_type="CREATED",
            message=f"Formal complaint registered ({issue_category.replace('_', ' ').title()} · target: {target_type}): {description.strip()[:600]}",
            created_at=now_iso,
        )
        if cleaned_conv_id:
            conn.execute(
                "UPDATE support_conversations SET linked_ticket_id = ?, updated_at = ? WHERE id = ?",
                (ticket_id, now_iso, cleaned_conv_id),
            )
            _insert_conv_message(
                conn,
                conversation_id=cleaned_conv_id,
                sender_type="SYSTEM",
                sender_user_id=str(staff_user_id),
                sender_label=staff_label,
                content=f"Formal complaint {ticket_id} registered for {issue_category.replace('_', ' ').title()}.",
                metadata={"ticket_id": ticket_id, "issue_category": issue_category},
                created_at=now_iso,
            )

        row = conn.execute(f"{_TICKET_SELECT_SQL} WHERE t.id = ?", (ticket_id,)).fetchone()
        return _row_to_ticket_response(conn, row)


def list_formal_complaints_for_crm(*, q: str = "", limit: int = 50) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if q.strip():
        pat = f"%{q.strip().lower()}%"
        clauses.append(
            "(LOWER(t.id) LIKE ? OR LOWER(t.subject) LIKE ? OR LOWER(COALESCE(t.order_id,'')) LIKE ? OR LOWER(t.issue_category) LIKE ?)"
        )
        params.extend([pat, pat, pat, pat])
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_connection() as conn:
        rows = conn.execute(
            f"""
            SELECT t.id, t.order_id, t.user_id, t.restaurant_id, t.subject,
                   t.issue_category, t.requested_resolution, t.description, t.status,
                   t.target_type, t.target_partner_id, t.filed_by_user_id, t.conversation_id,
                   t.created_at, t.updated_at,
                   r.name AS restaurant_name,
                   cu.full_name AS customer_name,
                   fb.full_name AS filed_by_name,
                   dp.display_name AS target_partner_name
            FROM order_support_tickets t
            LEFT JOIN restaurants r ON r.id = t.restaurant_id
            LEFT JOIN users cu ON cu.id = t.user_id
            LEFT JOIN users fb ON fb.id = t.filed_by_user_id
            LEFT JOIN delivery_partner_directory dp ON dp.id = t.target_partner_id
            {where_sql}
            ORDER BY t.updated_at DESC, t.created_at DESC
            LIMIT ?
            """,
            (*params, max(1, min(limit, 100))),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# CRM Manager workflows
# ---------------------------------------------------------------------------

def _build_agent_summary(row: Any) -> CrmAgentSummary:
    return CrmAgentSummary(
        id=str(row["id"]),
        email=str(row["email"]),
        full_name=str(row["full_name"] or ""),
        phone=str(row["phone"] or ""),
        is_active=bool(row["is_active"]),
        active_queries_count=int(row["active_queries_count"] or 0),
        resolved_queries_count=int(row["resolved_queries_count"] or 0),
        formal_complaints_filed=int(row["formal_complaints_filed"] or 0),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def list_crm_agents() -> list[CrmAgentSummary]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT u.id, u.email, u.full_name, u.phone, u.is_active, u.created_at, u.updated_at,
                   (SELECT COUNT(*) FROM support_conversations sc
                    WHERE sc.assigned_agent_id = u.id
                      AND sc.status IN ('WAITING_AGENT','AGENT_ACTIVE','ESCALATED_MANAGER','LEGAL_ESCALATED')) AS active_queries_count,
                   (SELECT COUNT(*) FROM support_conversations sc
                    WHERE sc.assigned_agent_id = u.id AND sc.status = 'RESOLVED') AS resolved_queries_count,
                   (SELECT COUNT(*) FROM order_support_tickets t
                    WHERE t.filed_by_user_id = u.id) AS formal_complaints_filed
            FROM users u
            WHERE u.account_type = 'CUSTOMER_RELATIONSHIP_AGENT'
            ORDER BY u.is_active DESC, u.created_at DESC
            """
        ).fetchall()
    return [_build_agent_summary(r) for r in rows]


def create_crm_agent_account(
    *,
    full_name: str,
    email: str,
    phone: str = "",
    temporary_password: str | None = None,
    is_active: bool = True,
) -> tuple[CrmAgentSummary, str]:
    normalized_email = _normalize_email(email)
    cleaned_name = full_name.strip()
    if not cleaned_name:
        raise HTTPException(status_code=422, detail="Full name cannot be blank.")
    temp_pw = temporary_password if temporary_password is not None else _gen_temp_password()
    now_iso = _now_iso()
    uid = str(uuid4())
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE LOWER(email) = ?", (normalized_email,)
        ).fetchone()
        if existing is not None:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        conn.execute(
            """
            INSERT INTO users (
                id, email, full_name, phone, password_hash, account_type,
                is_active, auth_provider, avatar_url, email_verified, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'PASSWORD', '', 1, ?, ?)
            """,
            (
                uid,
                normalized_email,
                cleaned_name,
                phone.strip(),
                hash_password(temp_pw),
                AccountType.CUSTOMER_RELATIONSHIP_AGENT.value,
                int(bool(is_active)),
                now_iso,
                now_iso,
            ),
        )
        row = conn.execute(
            """
            SELECT u.id, u.email, u.full_name, u.phone, u.is_active, u.created_at, u.updated_at,
                   0 AS active_queries_count, 0 AS resolved_queries_count, 0 AS formal_complaints_filed
            FROM users u WHERE u.id = ?
            """,
            (uid,),
        ).fetchone()
    return _build_agent_summary(row), temp_pw


def update_crm_agent_account(
    agent_user_id: str,
    *,
    full_name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    is_active: bool | None = None,
    temporary_password: str | None = None,
) -> CrmAgentSummary:
    now_iso = _now_iso()
    with get_connection() as conn:
        target = conn.execute(
            "SELECT id, account_type FROM users WHERE id = ?", (str(agent_user_id),)
        ).fetchone()
        if target is None or str(target["account_type"]) != AccountType.CUSTOMER_RELATIONSHIP_AGENT.value:
            raise HTTPException(status_code=404, detail="Customer Relationship Agent not found.")

        sets: list[str] = []
        params: list[Any] = []
        if full_name is not None:
            cleaned = full_name.strip()
            if not cleaned:
                raise HTTPException(status_code=422, detail="Full name cannot be blank.")
            sets.append("full_name = ?")
            params.append(cleaned)
        if email is not None:
            norm = _normalize_email(email)
            dup = conn.execute(
                "SELECT id FROM users WHERE LOWER(email) = ? AND id <> ?", (norm, str(agent_user_id))
            ).fetchone()
            if dup is not None:
                raise HTTPException(status_code=409, detail="An account with this email already exists.")
            sets.append("email = ?")
            params.append(norm)
        if phone is not None:
            sets.append("phone = ?")
            params.append(phone.strip())
        if is_active is not None:
            sets.append("is_active = ?")
            params.append(int(bool(is_active)))
        if temporary_password is not None:
            sets.append("password_hash = ?")
            params.append(hash_password(temporary_password))

        sets.append("updated_at = ?")
        params.append(now_iso)
        params.append(str(agent_user_id))
        conn.execute(f"UPDATE users SET {', '.join(sets)} WHERE id = ?", tuple(params))

        if is_active is False:
            revoke_user_sessions_in_transaction(conn, str(agent_user_id), revoked_at=now_iso, reason="ACCOUNT_DEACTIVATED")
        elif temporary_password is not None:
            revoke_user_sessions_in_transaction(conn, str(agent_user_id), revoked_at=now_iso, reason="PASSWORD_RESET")

        row = conn.execute(
            """
            SELECT u.id, u.email, u.full_name, u.phone, u.is_active, u.created_at, u.updated_at,
                   (SELECT COUNT(*) FROM support_conversations sc
                    WHERE sc.assigned_agent_id = u.id
                      AND sc.status IN ('WAITING_AGENT','AGENT_ACTIVE','ESCALATED_MANAGER','LEGAL_ESCALATED')) AS active_queries_count,
                   (SELECT COUNT(*) FROM support_conversations sc
                    WHERE sc.assigned_agent_id = u.id AND sc.status = 'RESOLVED') AS resolved_queries_count,
                   (SELECT COUNT(*) FROM order_support_tickets t
                    WHERE t.filed_by_user_id = u.id) AS formal_complaints_filed
            FROM users u WHERE u.id = ?
            """,
            (str(agent_user_id),),
        ).fetchone()
    return _build_agent_summary(row)


def reassign_conversation(
    manager_user_id: str,
    conversation_id: str,
    *,
    agent_user_id: str | None,
    note: str = "",
) -> SupportConversationResponse:
    cid = conversation_id.strip().upper()
    now_iso = _now_iso()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM support_conversations WHERE id = ?", (cid,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Support conversation not found.")
        agent_name = "Unassigned Queue"
        new_status = "WAITING_AGENT" if agent_user_id is None else "AGENT_ACTIVE"
        if agent_user_id:
            ag = conn.execute(
                "SELECT id, full_name, is_active FROM users WHERE id = ? AND account_type = 'CUSTOMER_RELATIONSHIP_AGENT'",
                (str(agent_user_id),),
            ).fetchone()
            if ag is None:
                raise HTTPException(status_code=404, detail="Target agent not found.")
            if not ag["is_active"]:
                raise HTTPException(status_code=409, detail="Target agent is inactive.")
            agent_name = str(ag["full_name"] or "Agent")

        if str(row["status"]) in ("ESCALATED_MANAGER", "LEGAL_ESCALATED"):
            new_status = str(row["status"])

        conn.execute(
            """
            UPDATE support_conversations
            SET assigned_agent_id = ?, assigned_manager_id = ?, status = ?, updated_at = ?
            WHERE id = ?
            """,
            (agent_user_id, str(manager_user_id), new_status, now_iso, cid),
        )
        msg = f"Manager reassigned this query to {agent_name}." + (f" Note: {note.strip()}" if note.strip() else "")
        _insert_conv_message(
            conn,
            conversation_id=cid,
            sender_type="SYSTEM",
            sender_user_id=str(manager_user_id),
            sender_label="Relationship Manager",
            content=msg,
            is_internal=True,
            created_at=now_iso,
        )
        refreshed = conn.execute(f"{_CONV_SELECT_SQL} WHERE sc.id = ?", (cid,)).fetchone()
        return _row_to_conversation_response(
            conn, refreshed, include_messages=True, include_internal=True, include_customer_email=True
        )


def list_all_queries_for_manager(
    *,
    agent_id: str | None = None,
    status_filter: str | None = None,
    priority: str | None = None,
    legal_case_status: str | None = None,
    q: str = "",
) -> list[SupportConversationResponse]:
    clauses: list[str] = []
    params: list[Any] = []
    if agent_id and agent_id.strip():
        clauses.append("sc.assigned_agent_id = ?")
        params.append(agent_id.strip())
    if status_filter and status_filter.strip():
        clauses.append("sc.status = ?")
        params.append(status_filter.strip().upper())
    if priority and priority.strip():
        clauses.append("sc.priority = ?")
        params.append(priority.strip().upper())
    if legal_case_status and legal_case_status.strip():
        clauses.append("sc.legal_case_status = ?")
        params.append(legal_case_status.strip().upper())
    if q.strip():
        pat = f"%{q.strip().lower()}%"
        clauses.append(
            "(LOWER(sc.id) LIKE ? OR LOWER(sc.subject) LIKE ? OR LOWER(COALESCE(sc.order_id,'')) LIKE ? OR LOWER(COALESCE(cu.full_name,'')) LIKE ?)"
        )
        params.extend([pat, pat, pat, pat])
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_connection() as conn:
        rows = conn.execute(
            f"{_CONV_SELECT_SQL} {where_sql} ORDER BY sc.updated_at DESC, sc.created_at DESC LIMIT 150",
            tuple(params),
        ).fetchall()
        return [
            _row_to_conversation_response(
                conn, r, include_messages=False, include_internal=True, include_customer_email=True
            )
            for r in rows
        ]


def get_crm_manager_overview() -> CrmManagerOverviewResponse:
    agents = list_crm_agents()
    with get_connection() as conn:
        counts_rows = conn.execute(
            "SELECT status, COUNT(*) AS cnt FROM support_conversations GROUP BY status"
        ).fetchall()
        status_map = {str(r["status"]): int(r["cnt"] or 0) for r in counts_rows}
        open_complaints = conn.execute(
            "SELECT COUNT(*) AS cnt FROM order_support_tickets WHERE status IN ('OPEN','IN_REVIEW')"
        ).fetchone()
        active_legal = conn.execute(
            "SELECT COUNT(*) AS cnt FROM crm_legal_referrals WHERE status NOT IN ('RESOLVED','CLOSED')"
        ).fetchone()
    return CrmManagerOverviewResponse(
        total_agents=len(agents),
        active_agents=sum(1 for a in agents if a.is_active),
        ai_active_chats=status_map.get("AI_ACTIVE", 0),
        waiting_agent_chats=status_map.get("WAITING_AGENT", 0),
        agent_active_chats=status_map.get("AGENT_ACTIVE", 0),
        escalated_manager_chats=status_map.get("ESCALATED_MANAGER", 0),
        legal_escalated_chats=status_map.get("LEGAL_ESCALATED", 0),
        resolved_chats=status_map.get("RESOLVED", 0),
        open_formal_complaints=int(open_complaints["cnt"] or 0) if open_complaints else 0,
        active_legal_referrals=int(active_legal["cnt"] or 0) if active_legal else 0,
        agents=agents,
    )


# ---------------------------------------------------------------------------
# Legal assistance directory & referrals (Manager only)
# ---------------------------------------------------------------------------

def list_legal_directory(*, category: str | None = None, q: str = "") -> list[LegalCounselOption]:
    results = list(_LEGAL_DIRECTORY)
    if category and category.strip():
        cat = category.strip().upper()
        results = [item for item in results if cat in item.categories]
    if q.strip():
        needle = q.strip().lower()
        results = [
            item
            for item in results
            if needle in item.firm_name.lower()
            or needle in item.specialty.lower()
            or needle in item.statutory_guidance.lower()
        ]
    return results


def _referral_select(conn: Any, where_sql: str = "", params: tuple[Any, ...] = ()) -> list[LegalReferralResponse]:
    rows = conn.execute(
        f"""
        SELECT lr.*, cu.full_name AS customer_name, mg.full_name AS manager_name
        FROM crm_legal_referrals lr
        LEFT JOIN users cu ON cu.id = lr.customer_user_id
        LEFT JOIN users mg ON mg.id = lr.created_by_manager_id
        {where_sql}
        ORDER BY lr.updated_at DESC, lr.created_at DESC
        """,
        params,
    ).fetchall()
    return [
        LegalReferralResponse(
            id=str(r["id"]),
            conversation_id=str(r["conversation_id"]) if r["conversation_id"] else None,
            ticket_id=str(r["ticket_id"]) if r["ticket_id"] else None,
            order_id=str(r["order_id"]) if r["order_id"] else None,
            customer_user_id=str(r["customer_user_id"]) if r["customer_user_id"] else None,
            customer_name=str(r["customer_name"]) if r["customer_name"] else None,
            created_by_manager_id=str(r["created_by_manager_id"]) if r["created_by_manager_id"] else None,
            created_by_manager_name=str(r["manager_name"]) if r["manager_name"] else None,
            category=str(r["category"]),
            severity=str(r["severity"]),
            counsel_firm=str(r["counsel_firm"] or ""),
            counsel_contact=str(r["counsel_contact"] or ""),
            summary=str(r["summary"]),
            evidence_notes=str(r["evidence_notes"] or ""),
            status=str(r["status"]),
            created_at=str(r["created_at"]),
            updated_at=str(r["updated_at"]),
        )
        for r in rows
    ]


def list_legal_referrals() -> list[LegalReferralResponse]:
    with get_connection() as conn:
        return _referral_select(conn)


def create_legal_referral(
    manager_user_id: str,
    *,
    conversation_id: str | None = None,
    ticket_id: str | None = None,
    order_id: str | None = None,
    customer_user_id: str | None = None,
    category: str,
    severity: str = "HIGH",
    counsel_firm: str = "",
    counsel_contact: str = "",
    summary: str,
    evidence_notes: str = "",
) -> LegalReferralResponse:
    now_iso = _now_iso()
    ref_id = f"LEG-{uuid4().hex[:8].upper()}"
    cid = conversation_id.strip().upper() if conversation_id and conversation_id.strip() else None
    tid = ticket_id.strip().upper() if ticket_id and ticket_id.strip() else None
    oid = order_id.strip().upper() if order_id and order_id.strip() else None

    firm = counsel_firm.strip()
    contact = counsel_contact.strip()
    if not firm:
        matches = list_legal_directory(category=category)
        if matches:
            firm = matches[0].firm_name
            contact = contact or f"{matches[0].contact_email} · {matches[0].contact_phone}"

    with get_connection() as conn:
        cust_id = customer_user_id.strip() if customer_user_id else None
        if cid:
            conv = conn.execute(
                "SELECT id, customer_user_id, order_id, linked_ticket_id FROM support_conversations WHERE id = ?",
                (cid,),
            ).fetchone()
            if conv is None:
                raise HTTPException(status_code=404, detail="Conversation not found.")
            cust_id = cust_id or str(conv["customer_user_id"])
            oid = oid or (str(conv["order_id"]) if conv["order_id"] else None)
            tid = tid or (str(conv["linked_ticket_id"]) if conv["linked_ticket_id"] else None)

        conn.execute(
            """
            INSERT INTO crm_legal_referrals (
                id, conversation_id, ticket_id, order_id, customer_user_id,
                created_by_manager_id, category, severity, counsel_firm, counsel_contact,
                summary, evidence_notes, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'COUNSEL_NOTIFIED', ?, ?)
            """,
            (
                ref_id,
                cid,
                tid,
                oid,
                cust_id,
                str(manager_user_id),
                category,
                severity,
                firm,
                contact,
                summary.strip()[:1000],
                evidence_notes.strip()[:1200],
                now_iso,
                now_iso,
            ),
        )
        if cid:
            conn.execute(
                """
                UPDATE support_conversations
                SET status = 'LEGAL_ESCALATED',
                    legal_case_status = 'LEGAL_COUNSEL_REQUESTED',
                    legal_notes = ?,
                    legal_reference_code = ?,
                    assigned_manager_id = ?,
                    priority = 'URGENT',
                    updated_at = ?
                WHERE id = ?
                """,
                (summary.strip()[:500], ref_id, str(manager_user_id), now_iso, cid),
            )
            _insert_conv_message(
                conn,
                conversation_id=cid,
                sender_type="SYSTEM",
                sender_user_id=str(manager_user_id),
                sender_label="Relationship Manager",
                content=f"Legal referral {ref_id} created ({category.replace('_', ' ').title()} -> {firm or 'Legal Desk'}).",
                is_internal=True,
                created_at=now_iso,
            )
        rows = _referral_select(conn, "WHERE lr.id = ?", (ref_id,))
        return rows[0]


def update_legal_referral(
    referral_id: str,
    *,
    status_value: str | None = None,
    counsel_firm: str | None = None,
    counsel_contact: str | None = None,
    evidence_notes: str | None = None,
) -> LegalReferralResponse:
    rid = referral_id.strip().upper()
    now_iso = _now_iso()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM crm_legal_referrals WHERE id = ?", (rid,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Legal referral not found.")
        sets: list[str] = []
        params: list[Any] = []
        if status_value is not None:
            sets.append("status = ?")
            params.append(status_value)
        if counsel_firm is not None:
            sets.append("counsel_firm = ?")
            params.append(counsel_firm.strip()[:160])
        if counsel_contact is not None:
            sets.append("counsel_contact = ?")
            params.append(counsel_contact.strip()[:160])
        if evidence_notes is not None:
            sets.append("evidence_notes = ?")
            params.append(evidence_notes.strip()[:1200])
        sets.append("updated_at = ?")
        params.append(now_iso)
        params.append(rid)
        conn.execute(f"UPDATE crm_legal_referrals SET {', '.join(sets)} WHERE id = ?", tuple(params))

        if status_value and row["conversation_id"]:
            mapped = {
                "IN_PROGRESS": "LEGAL_ASSIGNED",
                "RESOLVED": "CLOSED",
                "CLOSED": "CLOSED",
            }.get(status_value)
            if mapped:
                conn.execute(
                    "UPDATE support_conversations SET legal_case_status = ?, updated_at = ? WHERE id = ?",
                    (mapped, now_iso, str(row["conversation_id"])),
                )
        rows = _referral_select(conn, "WHERE lr.id = ?", (rid,))
        return rows[0]
