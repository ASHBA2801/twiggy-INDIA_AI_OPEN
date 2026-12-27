from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from fastapi import HTTPException, status
from pydantic import BaseModel

from app.database.db import get_connection

SupportIssueCategory = Literal[
    "FOOD_QUALITY",
    "MISSING_ITEM",
    "MISSING_ORDER",
    "CANCELLED_ORDER",
    "DAMAGED_PACKAGING",
    "WRONG_ORDER",
    "LATE_DELIVERY",
    "UNSAFE_FOOD",
    "RESTAURANT_BEHAVIOUR",
    "DELIVERY_PARTNER_BEHAVIOUR",
    "OTHER",
]
SupportResolutionType = Literal[
    "REFUND",
    "PARTIAL_REFUND",
    "RETURN",
    "REPLACEMENT",
    "QUALITY_AUDIT",
    "FORMAL_WARNING",
    "LEGAL_REVIEW",
]
SupportTicketStatus = Literal["OPEN", "IN_REVIEW", "RESOLVED"]
SupportActorType = Literal["CUSTOMER", "RESTAURANT", "SYSTEM", "AGENT", "MANAGER"]
SupportEventType = Literal["CREATED", "STATUS_CHANGED", "MESSAGE", "RESOLVED"]

VALID_ISSUE_CATEGORIES: tuple[str, ...] = (
    "FOOD_QUALITY",
    "MISSING_ITEM",
    "MISSING_ORDER",
    "CANCELLED_ORDER",
    "DAMAGED_PACKAGING",
    "WRONG_ORDER",
    "LATE_DELIVERY",
    "UNSAFE_FOOD",
    "RESTAURANT_BEHAVIOUR",
    "DELIVERY_PARTNER_BEHAVIOUR",
    "OTHER",
)
VALID_RESOLUTIONS: tuple[str, ...] = (
    "REFUND",
    "PARTIAL_REFUND",
    "RETURN",
    "REPLACEMENT",
    "QUALITY_AUDIT",
    "FORMAL_WARNING",
    "LEGAL_REVIEW",
)
VALID_TICKET_STATUSES: tuple[str, ...] = ("OPEN", "IN_REVIEW", "RESOLVED")


class SupportTicketTimelineStep(BaseModel):
    key: SupportTicketStatus
    label: str
    detail: str
    completed: bool
    active: bool


class SupportTicketEventResponse(BaseModel):
    id: str
    actor_type: SupportActorType
    actor_label: str
    event_type: SupportEventType
    message: str
    created_at: str


class SupportTicketResponse(BaseModel):
    id: str
    order_id: str | None = None
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    order_status: str | None = None
    order_grand_total: int | None = None
    subject: str
    issue_category: SupportIssueCategory
    requested_resolution: SupportResolutionType
    description: str
    status: SupportTicketStatus
    resolution_note: str = ""
    conversation_id: str | None = None
    conversation_summary: str = ""
    evidence: dict[str, Any] = {}
    timeline: list[SupportTicketTimelineStep]
    events: list[SupportTicketEventResponse]
    created_at: str
    updated_at: str
    resolved_at: str | None = None



class AdminSupportTicketResponse(SupportTicketResponse):
    user_id: str

def _category_label(category: str) -> str:
    return category.replace("_", " ").title()


def _resolution_label(resolution: str) -> str:
    return resolution.replace("_", " ").title()


def _build_default_subject(
    *, issue_category: str, requested_resolution: str, order_id: str | None
) -> str:
    cat = _category_label(issue_category)
    if order_id:
        return f"{cat} · Order {order_id}"
    return f"Service Request · {cat} ({_resolution_label(requested_resolution)})"


def _build_timeline(ticket_status: str) -> list[SupportTicketTimelineStep]:
    st = ticket_status.upper()
    if st == "OPEN":
        return [
            SupportTicketTimelineStep(
                key="OPEN",
                label="Request Logged",
                detail="Received and queued for review.",
                completed=True,
                active=True,
            ),
            SupportTicketTimelineStep(
                key="IN_REVIEW",
                label="Under Review",
                detail="Support and kitchen team are investigating.",
                completed=False,
                active=False,
            ),
            SupportTicketTimelineStep(
                key="RESOLVED",
                label="Resolved",
                detail="Resolution shared and request closed.",
                completed=False,
                active=False,
            ),
        ]
    if st == "IN_REVIEW":
        return [
            SupportTicketTimelineStep(
                key="OPEN",
                label="Request Logged",
                detail="Received and queued for review.",
                completed=True,
                active=False,
            ),
            SupportTicketTimelineStep(
                key="IN_REVIEW",
                label="Under Review",
                detail="Currently being reviewed by the support or restaurant team.",
                completed=True,
                active=True,
            ),
            SupportTicketTimelineStep(
                key="RESOLVED",
                label="Resolved",
                detail="Awaiting final resolution confirmation.",
                completed=False,
                active=False,
            ),
        ]
    return [
        SupportTicketTimelineStep(
            key="OPEN",
            label="Request Logged",
            detail="Received and queued for review.",
            completed=True,
            active=False,
        ),
        SupportTicketTimelineStep(
            key="IN_REVIEW",
            label="Under Review",
            detail="Reviewed by the team.",
            completed=True,
            active=False,
        ),
        SupportTicketTimelineStep(
            key="RESOLVED",
            label="Resolved",
            detail="Request has been resolved.",
            completed=True,
            active=True,
        ),
    ]


def _get_user_display_name(conn: Any, user_id: str) -> str:
    row = conn.execute(
        "SELECT full_name FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if row and row["full_name"]:
        return str(row["full_name"]).strip()
    return "Customer"


def _row_to_ticket_response(
    conn: Any, row: Any, *, events_rows: list[Any] | None = None
) -> SupportTicketResponse:
    tid = str(row["id"])
    if events_rows is None:
        events_rows = conn.execute(
            """
            SELECT id, actor_type, actor_label, event_type, message, created_at
            FROM support_ticket_events
            WHERE ticket_id = ?
            ORDER BY created_at ASC, id ASC
            """,
            (tid,),
        ).fetchall()

    events = [
        SupportTicketEventResponse(
            id=str(e["id"]),
            actor_type=e["actor_type"],
            actor_label=str(e["actor_label"]),
            event_type=e["event_type"],
            message=str(e["message"]),
            created_at=str(e["created_at"]),
        )
        for e in events_rows
    ]
    if not events:
        events = [
            SupportTicketEventResponse(
                id=f"evt-legacy-{tid}",
                actor_type="CUSTOMER",
                actor_label="Customer",
                event_type="CREATED",
                message=str(row["description"]),
                created_at=str(row["created_at"]),
            )
        ]

    row_keys = set(row.keys())
    order_id = str(row["order_id"]) if row["order_id"] else None
    rest_id = str(row["restaurant_id"]) if row["restaurant_id"] else None
    rest_name = str(row["restaurant_name"]) if "restaurant_name" in row_keys and row["restaurant_name"] else None
    order_status = str(row["order_status"]) if "order_status" in row_keys and row["order_status"] else None
    order_grand_total = (
        int(row["order_grand_total"])
        if "order_grand_total" in row_keys and row["order_grand_total"] is not None
        else None
    )
    raw_subject = str(row["subject"]).strip() if "subject" in row_keys and row["subject"] else ""
    subject = raw_subject or _build_default_subject(
        issue_category=str(row["issue_category"]),
        requested_resolution=str(row["requested_resolution"]),
        order_id=order_id,
    )
    resolution_note = (
        str(row["resolution_note"])
        if "resolution_note" in row_keys and row["resolution_note"] is not None
        else ""
    )
    resolved_at = (
        str(row["resolved_at"])
        if "resolved_at" in row_keys and row["resolved_at"]
        else None
    )
    ticket_status = str(row["status"])

    import json as _json
    raw_evidence = str(row["evidence_json"]) if "evidence_json" in row_keys and row["evidence_json"] else "{}"
    try:
        evidence_obj = _json.loads(raw_evidence)
        if not isinstance(evidence_obj, dict):
            evidence_obj = {}
    except (ValueError, TypeError):
        evidence_obj = {}
    conv_id = str(row["conversation_id"]) if "conversation_id" in row_keys and row["conversation_id"] else None
    conv_summary = str(row["conversation_summary"]) if "conversation_summary" in row_keys and row["conversation_summary"] else ""

    return SupportTicketResponse(
        id=tid,
        order_id=order_id,
        restaurant_id=rest_id,
        restaurant_name=rest_name,
        order_status=order_status,
        order_grand_total=order_grand_total,
        subject=subject,
        issue_category=row["issue_category"],
        requested_resolution=row["requested_resolution"],
        description=str(row["description"]),
        status=ticket_status,
        resolution_note=resolution_note,
        conversation_id=conv_id,
        conversation_summary=conv_summary,
        evidence=evidence_obj,
        timeline=_build_timeline(ticket_status),
        events=events,
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        resolved_at=resolved_at,
    )


_TICKET_SELECT_SQL = """
    SELECT
        t.*,
        r.name AS restaurant_name,
        o.status AS order_status,
        o.grand_total AS order_grand_total
    FROM order_support_tickets t
    LEFT JOIN restaurants r ON r.id = t.restaurant_id
    LEFT JOIN orders o ON o.id = t.order_id
"""


def _insert_event(
    conn: Any,
    *,
    ticket_id: str,
    actor_type: SupportActorType,
    actor_label: str,
    event_type: SupportEventType,
    message: str,
    created_at: str,
) -> None:
    evt_id = f"evt-{uuid4().hex[:10]}"
    conn.execute(
        """
        INSERT INTO support_ticket_events (
            id, ticket_id, actor_type, actor_label, event_type, message, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (evt_id, ticket_id, actor_type, actor_label, event_type, message, created_at),
    )


def create_support_ticket_for_user(
    user_id: str,
    *,
    order_id: str | None = None,
    issue_category: str,
    requested_resolution: str,
    description: str,
    subject: str = "",
    raw_message: str = "",
    idempotency_key: str | None = None,
    evidence: dict[str, Any] | None = None,
    conversation_summary: str = "",
    escalate_to_crm: bool = False,
) -> SupportTicketResponse:
    """Create a support ticket (order-linked or general service request) with initial events."""
    import json as _json
    cat = issue_category.strip().upper()
    if cat not in VALID_ISSUE_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"issue_category must be one of {', '.join(VALID_ISSUE_CATEGORIES)}.",
        )
    res = requested_resolution.strip().upper()
    if res not in VALID_RESOLUTIONS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"requested_resolution must be one of {', '.join(VALID_RESOLUTIONS)}.",
        )
    desc = description.strip()[:800]
    if len(desc) < 5:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Please provide a description of at least 5 characters.",
        )

    cleaned_order_id = order_id.strip().upper() if order_id and order_id.strip() else None
    clean_idem = (idempotency_key or "").strip()[:120] or None
    now_iso = datetime.now(timezone.utc).isoformat()
    ticket_id = f"TKT-{uuid4().hex[:8].upper()}"

    with get_connection() as conn:
        if clean_idem:
            existing = conn.execute(
                f"{_TICKET_SELECT_SQL} WHERE t.user_id = ? AND t.idempotency_key = ?",
                (user_id, clean_idem),
            ).fetchone()
            if existing is not None:
                return _row_to_ticket_response(conn, existing)

        restaurant_id: str | None = None
        if cleaned_order_id is not None:
            order_row = conn.execute(
                "SELECT id, user_id, restaurant_id FROM orders WHERE id = ?",
                (cleaned_order_id,),
            ).fetchone()
            if order_row is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Order not found.",
                )
            if str(order_row["user_id"]) != str(user_id):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You do not own this order.",
                )
            # Server-derived restaurant_id — never trust client input.
            restaurant_id = str(order_row["restaurant_id"])

        final_subject = (subject.strip()[:120] if subject else "") or _build_default_subject(
            issue_category=cat,
            requested_resolution=res,
            order_id=cleaned_order_id,
        )
        customer_label = _get_user_display_name(conn, user_id)

        evidence_json = _json.dumps(evidence or {})
        conv_summary_clean = (conversation_summary or "").strip()[:1000]

        conv_id: str | None = None
        assigned_agent_id: str | None = None
        if escalate_to_crm or cat == "UNSAFE_FOOD":
            agent_row = conn.execute(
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
            if agent_row is not None:
                assigned_agent_id = str(agent_row["id"])
            conv_id = f"CONV-{uuid4().hex[:8].upper()}"
            priority = "URGENT" if cat == "UNSAFE_FOOD" else ("HIGH" if cat in ("MISSING_ORDER", "WRONG_ORDER", "MISSING_ITEM") else "NORMAL")
            esc_reason = "UNSAFE_FOOD_SAFETY_ESCALATION" if cat == "UNSAFE_FOOD" else "GENIE_COMPLAINT_ESCALATION"
            conn.execute(
                """
                INSERT INTO support_conversations (
                    id, customer_user_id, order_id, subject, status, escalation_reason,
                    ai_confusion_count, human_request_count, assigned_agent_id,
                    priority, created_at, updated_at, escalated_at
                ) VALUES (?, ?, ?, ?, 'WAITING_AGENT', ?, 0, 1, ?, ?, ?, ?, ?)
                """,
                (
                    conv_id,
                    user_id,
                    cleaned_order_id,
                    final_subject,
                    esc_reason,
                    assigned_agent_id,
                    priority,
                    now_iso,
                    now_iso,
                    now_iso,
                ),
            )
            handoff_content = (
                f"Escalated complaint {ticket_id} ({_category_label(cat)} · {_resolution_label(res)}).\n"
                f"Summary: {conv_summary_clean or desc}\n"
                + (f"Evidence: {evidence_json}\n" if evidence else "")
            ).strip()
            conn.execute(
                """
                INSERT INTO support_conversation_messages (
                    id, conversation_id, sender_type, sender_user_id, sender_label,
                    content, metadata_json, is_internal, created_at
                ) VALUES (?, ?, 'SYSTEM', NULL, 'Twiggy Genie Handoff', ?, ?, 0, ?)
                """,
                (
                    f"cmsg-{uuid4().hex[:10]}",
                    conv_id,
                    handoff_content,
                    _json.dumps({"ticket_id": ticket_id, "order_id": cleaned_order_id, "issue_category": cat, "evidence": evidence or {}}),
                    now_iso,
                ),
            )

        conn.execute(
            """
            INSERT INTO order_support_tickets (
                id, order_id, user_id, restaurant_id, subject, issue_category,
                requested_resolution, description, raw_message, status,
                resolution_note, filed_by_user_id, assigned_agent_id, conversation_id,
                idempotency_key, evidence_json, conversation_summary,
                created_at, updated_at, resolved_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', '', ?, ?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (
                ticket_id,
                cleaned_order_id,
                user_id,
                restaurant_id,
                final_subject,
                cat,
                res,
                desc,
                (raw_message or desc)[:800],
                user_id,
                assigned_agent_id,
                conv_id,
                clean_idem,
                evidence_json,
                conv_summary_clean,
                now_iso,
                now_iso,
            ),
        )
        if conv_id:
            conn.execute(
                "UPDATE support_conversations SET linked_ticket_id = ? WHERE id = ?",
                (ticket_id, conv_id),
            )
        _insert_event(
            conn,
            ticket_id=ticket_id,
            actor_type="CUSTOMER",
            actor_label=customer_label,
            event_type="CREATED",
            message=desc,
            created_at=now_iso,
        )
        system_msg = (
            f"Ticket logged for order {cleaned_order_id} ({_resolution_label(res)} requested)."
            if cleaned_order_id
            else f"Service request logged ({_resolution_label(res)} requested)."
        )
        if conv_id:
            system_msg += f" Escalated to CRM support queue ({conv_id})."
        _insert_event(
            conn,
            ticket_id=ticket_id,
            actor_type="SYSTEM",
            actor_label="Twiggy Support",
            event_type="STATUS_CHANGED",
            message=system_msg,
            created_at=now_iso,
        )

        row = conn.execute(
            f"{_TICKET_SELECT_SQL} WHERE t.id = ?", (ticket_id,)
        ).fetchone()
        return _row_to_ticket_response(conn, row)


def list_support_tickets_for_user(
    user_id: str,
    *,
    order_id: str | None = None,
    status_filter: str | None = None,
) -> list[SupportTicketResponse]:
    clauses = ["t.user_id = ?"]
    params: list[Any] = [user_id]
    if order_id and order_id.strip():
        clauses.append("t.order_id = ?")
        params.append(order_id.strip().upper())
    if status_filter and status_filter.strip():
        st = status_filter.strip().upper()
        if st == "ACTIVE":
            clauses.append("t.status IN ('OPEN', 'IN_REVIEW')")
        elif st in VALID_TICKET_STATUSES:
            clauses.append("t.status = ?")
            params.append(st)

    where_sql = " AND ".join(clauses)
    with get_connection() as conn:
        rows = conn.execute(
            f"{_TICKET_SELECT_SQL} WHERE {where_sql} ORDER BY t.updated_at DESC, t.created_at DESC",
            tuple(params),
        ).fetchall()
        return [_row_to_ticket_response(conn, r) for r in rows]


def get_support_ticket_for_user(user_id: str, ticket_id: str) -> SupportTicketResponse:
    tid = ticket_id.strip().upper()
    with get_connection() as conn:
        row = conn.execute(
            f"{_TICKET_SELECT_SQL} WHERE t.id = ?", (tid,)
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Support ticket not found.",
            )
        if str(row["user_id"]) != str(user_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not own this support ticket.",
            )
        return _row_to_ticket_response(conn, row)


def add_customer_ticket_message(
    user_id: str, ticket_id: str, message: str
) -> SupportTicketResponse:
    tid = ticket_id.strip().upper()
    cleaned = message.strip()[:600]
    if len(cleaned) < 2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Message must be at least 2 characters.",
        )
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM order_support_tickets WHERE id = ?", (tid,)
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Support ticket not found.",
            )
        if str(row["user_id"]) != str(user_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not own this support ticket.",
            )
        if str(row["status"]) == "RESOLVED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This support ticket is already resolved.",
            )

        customer_label = _get_user_display_name(conn, user_id)
        _insert_event(
            conn,
            ticket_id=tid,
            actor_type="CUSTOMER",
            actor_label=customer_label,
            event_type="MESSAGE",
            message=cleaned,
            created_at=now_iso,
        )
        conn.execute(
            "UPDATE order_support_tickets SET updated_at = ? WHERE id = ?",
            (now_iso, tid),
        )
        refreshed = conn.execute(
            f"{_TICKET_SELECT_SQL} WHERE t.id = ?", (tid,)
        ).fetchone()
        return _row_to_ticket_response(conn, refreshed)


def resolve_support_ticket_by_customer(
    user_id: str, ticket_id: str, note: str = ""
) -> SupportTicketResponse:
    tid = ticket_id.strip().upper()
    cleaned_note = note.strip()[:500]
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM order_support_tickets WHERE id = ?", (tid,)
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Support ticket not found.",
            )
        if str(row["user_id"]) != str(user_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not own this support ticket.",
            )
        if str(row["status"]) == "RESOLVED":
            refreshed = conn.execute(
                f"{_TICKET_SELECT_SQL} WHERE t.id = ?", (tid,)
            ).fetchone()
            return _row_to_ticket_response(conn, refreshed)

        existing_note = str(row["resolution_note"] or "") if "resolution_note" in row.keys() else ""
        final_note = existing_note or cleaned_note or "Marked resolved by customer."
        customer_label = _get_user_display_name(conn, user_id)
        conn.execute(
            """
            UPDATE order_support_tickets
            SET status = 'RESOLVED', resolution_note = ?, resolved_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (final_note, now_iso, now_iso, tid),
        )
        _insert_event(
            conn,
            ticket_id=tid,
            actor_type="CUSTOMER",
            actor_label=customer_label,
            event_type="RESOLVED",
            message=cleaned_note or "Customer marked this service request as resolved.",
            created_at=now_iso,
        )
        refreshed = conn.execute(
            f"{_TICKET_SELECT_SQL} WHERE t.id = ?", (tid,)
        ).fetchone()
        return _row_to_ticket_response(conn, refreshed)


# ---------------------------------------------------------------------------
# Restaurant Owner operational support handlers (zero customer PII exposed)
# ---------------------------------------------------------------------------

def list_support_tickets_for_restaurant(
    restaurant_id: str,
) -> list[SupportTicketResponse]:
    with get_connection() as conn:
        rows = conn.execute(
            f"{_TICKET_SELECT_SQL} WHERE t.restaurant_id = ? ORDER BY t.updated_at DESC, t.created_at DESC",
            (restaurant_id,),
        ).fetchall()
        return [_row_to_ticket_response(conn, r) for r in rows]


def update_support_ticket_for_restaurant(
    restaurant_id: str,
    ticket_id: str,
    *,
    new_status: Literal["IN_REVIEW", "RESOLVED"],
    resolution_note: str = "",
) -> SupportTicketResponse:
    tid = ticket_id.strip().upper()
    cleaned_note = resolution_note.strip()[:500]
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM order_support_tickets WHERE id = ?", (tid,)
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Support ticket not found.",
            )
        if str(row["restaurant_id"] or "") != str(restaurant_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This support ticket does not belong to your restaurant.",
            )

        rest_row = conn.execute(
            "SELECT name FROM restaurants WHERE id = ?", (restaurant_id,)
        ).fetchone()
        actor_label = str(rest_row["name"]) if rest_row and rest_row["name"] else "Restaurant Team"

        return _apply_ticket_staff_update(
            conn,
            row,
            new_status=new_status,
            cleaned_note=cleaned_note,
            actor_type="RESTAURANT",
            actor_label=actor_label,
            now_iso=now_iso,
        )


def _apply_ticket_staff_update(
    conn: Any,
    row: Any,
    *,
    new_status: Literal["IN_REVIEW", "RESOLVED"],
    cleaned_note: str,
    actor_type: SupportActorType,
    actor_label: str,
    now_iso: str,
) -> SupportTicketResponse:
    tid = str(row["id"])
    final_note = cleaned_note or str(row["resolution_note"] or "")
    resolved_at = now_iso if new_status == "RESOLVED" else None
    event_type: SupportEventType = "RESOLVED" if new_status == "RESOLVED" else "STATUS_CHANGED"
    action = (
        "marked this request as resolved."
        if new_status == "RESOLVED"
        else "started reviewing this request."
    )
    event_label = "Restaurant team" if actor_type == "RESTAURANT" else actor_label

    conn.execute(
        """
        UPDATE order_support_tickets
        SET status = ?, resolution_note = ?, resolved_at = COALESCE(?, resolved_at), updated_at = ?
        WHERE id = ?
        """,
        (new_status, final_note, resolved_at, now_iso, tid),
    )
    _insert_event(
        conn,
        ticket_id=tid,
        actor_type=actor_type,
        actor_label=actor_label,
        event_type=event_type,
        message=cleaned_note or f"{event_label} {action}",
        created_at=now_iso,
    )
    refreshed = conn.execute(
        f"{_TICKET_SELECT_SQL} WHERE t.id = ?", (tid,)
    ).fetchone()
    return _row_to_ticket_response(conn, refreshed)


def get_support_ticket_for_admin(ticket_id: str) -> AdminSupportTicketResponse:
    with get_connection() as conn:
        row = conn.execute(
            f"{_TICKET_SELECT_SQL} WHERE t.id = ?", (ticket_id.strip().upper(),)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Support ticket not found.")
        ticket = _row_to_ticket_response(conn, row)
        return AdminSupportTicketResponse(**ticket.model_dump(), user_id=str(row["user_id"]))


def update_support_ticket_for_admin(
    ticket_id: str,
    *,
    new_status: Literal["IN_REVIEW", "RESOLVED"],
    resolution_note: str = "",
) -> AdminSupportTicketResponse:
    tid = ticket_id.strip().upper()
    with get_connection() as conn:
        # Take the write lock before reading the current state on SQLite and PostgreSQL.
        locked = conn.execute(
            "UPDATE order_support_tickets SET status = status WHERE id = ?", (tid,)
        )
        if locked.rowcount != 1:
            raise HTTPException(status_code=404, detail="Support ticket not found.")
        row = conn.execute(
            f"{_TICKET_SELECT_SQL} WHERE t.id = ?", (tid,)
        ).fetchone()
        cleaned_note = resolution_note.strip()
        if row["status"] == "RESOLVED":
            if new_status != "RESOLVED" or (cleaned_note and cleaned_note != row["resolution_note"]):
                raise HTTPException(status_code=409, detail="This support ticket is already resolved.")
            ticket = _row_to_ticket_response(conn, row)
        elif row["status"] == new_status and not cleaned_note:
            ticket = _row_to_ticket_response(conn, row)
        else:
            ticket = _apply_ticket_staff_update(
                conn,
                row,
                new_status=new_status,
                cleaned_note=cleaned_note,
                actor_type="SYSTEM",
                actor_label="Twiggy Support",
                now_iso=datetime.now(timezone.utc).isoformat(),
            )
        return AdminSupportTicketResponse(**ticket.model_dump(), user_id=str(row["user_id"]))
