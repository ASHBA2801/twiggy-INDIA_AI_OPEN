"""Refund eligibility, cumulative limit enforcement, provider adapter, and recovery service."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import requests
from fastapi import HTTPException, status

from app.database.db import get_connection
from app.modules.payments.service import get_razorpay_credentials
from app.modules.refunds.schemas import (
    CreateRefundRequest,
    OrderResolutionOptionsResponse,
    RefundTransactionResponse,
)

_COUNTED_REFUND_STATUSES = ("REQUESTED", "PENDING_APPROVAL", "PROCESSING", "REFUNDED", "PROVIDER_UNAVAILABLE")


def _status_label(st: str, is_sim: bool) -> str:
    if st == "REFUNDED":
        return "Simulated Refund Confirmed" if is_sim else "Refunded"
    if st == "PROVIDER_UNAVAILABLE":
        return "Pending · Payment Provider Unavailable"
    if st == "PENDING_APPROVAL":
        return "Pending Human Approval"
    if st == "FAILED":
        return "Refund Failed · Retry Available"
    return st.replace("_", " ").title()


def _serialize_refund(row: Any) -> RefundTransactionResponse:
    amount_paise = int(row["amount_paise"] or 0)
    is_sim = bool(row["is_simulated"])
    st = str(row["status"])
    return RefundTransactionResponse(
        id=str(row["id"]),
        order_id=str(row["order_id"]),
        ticket_id=str(row["ticket_id"]) if row["ticket_id"] else None,
        user_id=str(row["user_id"]),
        payment_transaction_id=str(row["payment_transaction_id"]) if row["payment_transaction_id"] else None,
        refund_type=str(row["refund_type"]),  # type: ignore[arg-type]
        amount_paise=amount_paise,
        amount_rupees=round(amount_paise / 100, 2),
        currency=str(row["currency"] or "INR"),
        destination=str(row["destination"] or "ORIGINAL_PAYMENT_METHOD"),
        is_simulated=is_sim,
        provider_mode=str(row["provider_mode"] or "SIMULATED"),
        status=st,  # type: ignore[arg-type]
        status_label=_status_label(st, is_sim),
        idempotency_key=str(row["idempotency_key"]),
        requested_by_user_id=str(row["requested_by_user_id"]) if row["requested_by_user_id"] else None,
        approved_by_user_id=str(row["approved_by_user_id"]) if row["approved_by_user_id"] else None,
        provider_refund_id=str(row["provider_refund_id"]) if row["provider_refund_id"] else None,
        failure_reason=str(row["failure_reason"] or ""),
        attempt_count=int(row["attempt_count"] or 0),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        completed_at=str(row["completed_at"]) if row["completed_at"] else None,
    )


def _sum_counted_refunds_paise(conn: Any, order_id: str) -> int:
    placeholders = ",".join("?" for _ in _COUNTED_REFUND_STATUSES)
    row = conn.execute(
        f"""
        SELECT COALESCE(SUM(amount_paise), 0) AS total
        FROM refund_transactions
        WHERE order_id = ? AND status IN ({placeholders})
        """,
        (order_id, *_COUNTED_REFUND_STATUSES),
    ).fetchone()
    return int(row["total"] or 0) if row else 0


def evaluate_order_resolution_eligibility(
    order_id: str,
    *,
    owner_user_id: str | None = None,
    issue_category: str | None = None,
    missing_item_names: list[str] | None = None,
) -> OrderResolutionOptionsResponse:
    with get_connection() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id.strip().upper(),)).fetchone()
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found.")
        if owner_user_id is not None and str(order["user_id"]) != str(owner_user_id):
            raise HTTPException(status_code=403, detail="You do not own this order.")

        oid = str(order["id"])
        st = str(order["status"])
        total_rupees = int(order["grand_total"] or 0)
        total_paise = total_rupees * 100
        counted = _sum_counted_refunds_paise(conn, oid)
        remaining = max(0, total_paise - counted)
        is_sim = bool(order["is_simulated_payment"]) if "is_simulated_payment" in order.keys() else True
        pm = str(order["payment_method"] or "UPI")

        can_cancel = st in ("CONFIRMED", "PREPARING")
        cancel_reason = (
            "Order has not been packed yet and can be cancelled immediately."
            if can_cancel
            else f"Order is already {st.replace('_', ' ').title()}; direct cancellation is closed."
        )
        can_replace = st in ("DELIVERED", "PICKED_UP", "ON_THE_WAY")
        can_return = st == "DELIVERED" and (issue_category or "").upper() in ("WRONG_ORDER", "DAMAGED_PACKAGING", "UNSAFE_FOOD")
        return_note = (
            "Eligible for sealed-item/unsafe-food review pickup by support."
            if can_return
            else "Prepared food returns apply only to wrong, damaged, or unsafe-food reports."
        )

        cat = (issue_category or "").upper()
        proposed_paise = 0
        proposed_type: str | None = None
        requires_human = False
        reason = "No active issue category supplied."

        if remaining <= 0:
            reason = "Order total has already been fully refunded or has a pending full refund."
        elif st == "CANCELLED":
            proposed_type = "FULL"
            proposed_paise = remaining
            requires_human = False
            reason = "Cancelled order qualifies for a full refund."
        elif cat == "UNSAFE_FOOD":
            proposed_type = "FULL"
            proposed_paise = remaining
            requires_human = True
            reason = "Unsafe-food reports always route to an authorized human agent/manager for priority review and refund."
        elif cat == "MISSING_ORDER":
            proposed_type = "FULL"
            proposed_paise = remaining
            requires_human = True
            reason = "Missing-order claims require human verification of QR pickup and delivery logs."
        elif cat in ("MISSING_ITEM", "WRONG_ORDER", "DAMAGED_PACKAGING"):
            items = json.loads(order["items_snapshot_json"] or "[]")
            matched_sum = 0
            if missing_item_names:
                lowered = {n.strip().lower() for n in missing_item_names if n.strip()}
                for it in items:
                    if str(it.get("name") or "").strip().lower() in lowered:
                        matched_sum += int(it.get("line_total") or it.get("unit_price") or 0) * 100
            if matched_sum > 0:
                proposed_paise = min(matched_sum, remaining)
                proposed_type = "PARTIAL" if proposed_paise < total_paise else "FULL"
                requires_human = st == "DELIVERED"
                reason = "Partial refund proposed for the reported item(s); agent review required for delivered orders."
            else:
                proposed_paise = min(max(remaining // 2, 100), remaining)
                proposed_type = "PARTIAL"
                requires_human = True
                reason = "Discretionary partial refund estimate pending human review."
        elif cat == "LATE_DELIVERY":
            proposed_paise = min(max(int(total_paise * 0.15), 100), remaining)
            proposed_type = "PARTIAL"
            requires_human = True
            reason = "Late-delivery goodwill credit requires human agent approval."
        elif st == "DELIVERED":
            proposed_paise = min(remaining, total_paise)
            proposed_type = "PARTIAL"
            requires_human = True
            reason = "Delivered orders require human review before issuing refunds."

        destination = (
            f"Original {pm} (Simulated)" if is_sim else f"Original {pm} (Razorpay Test Mode)"
        )

        return OrderResolutionOptionsResponse(
            order_id=oid,
            order_status=st,
            grand_total_rupees=total_rupees,
            payment_method=pm,
            is_simulated_payment=is_sim,
            can_cancel=can_cancel,
            cancellation_reason=cancel_reason,
            can_request_replacement=can_replace,
            can_request_return=can_return,
            return_note=return_note,
            already_refunded_or_pending_paise=counted,
            remaining_refundable_paise=remaining,
            proposed_refund_type=proposed_type,  # type: ignore[arg-type]
            proposed_refund_amount_paise=proposed_paise,
            proposed_destination=destination,
            requires_human_approval=requires_human,
            eligibility_reason=reason,
        )


def _execute_provider_refund(
    *,
    provider_mode: str,
    razorpay_payment_id: str | None,
    amount_paise: int,
    idempotency_key: str,
    simulate_unavailable: bool,
) -> tuple[str, str | None, dict[str, Any], str]:
    """Return `(status, provider_refund_id, response_payload, failure_reason)`."""
    if simulate_unavailable or os.getenv("TWIGGY_SIMULATE_REFUND_OUTAGE", "").strip().lower() in ("1", "true"):
        return (
            "PROVIDER_UNAVAILABLE",
            None,
            {"error": "Payment provider temporarily unavailable"},
            "Payment provider is currently unavailable. Refund preserved for retry recovery.",
        )

    if provider_mode == "RAZORPAY_TEST" and razorpay_payment_id:
        key_id, key_secret = get_razorpay_credentials()
        if not key_id or not key_secret:
            return (
                "PROVIDER_UNAVAILABLE",
                None,
                {"error": "Razorpay test credentials not configured"},
                "Razorpay test credentials are unavailable. Retry once configured.",
            )
        try:
            resp = requests.post(
                f"https://api.razorpay.com/v1/payments/{razorpay_payment_id}/refund",
                auth=(key_id, key_secret),
                json={"amount": amount_paise, "notes": {"idempotency_key": idempotency_key}},
                timeout=10,
            )
            if resp.status_code >= 400:
                return (
                    "FAILED",
                    None,
                    {"status_code": resp.status_code, "body": resp.text[:300]},
                    f"Razorpay test refund failed ({resp.status_code}).",
                )
            data = resp.json()
            rid = str(data.get("id") or "")
            if not rid:
                return ("PROVIDER_UNAVAILABLE", None, data, "Provider did not return a refund ID.")
            return ("REFUNDED", rid, data, "")
        except requests.RequestException as exc:
            return ("PROVIDER_UNAVAILABLE", None, {"error": str(exc)}, f"Could not reach provider: {exc}")

    # Built-in simulated refund confirmation (clearly marked is_simulated=1)
    sim_id = f"rfnd_sim_{uuid4().hex[:12]}"
    return (
        "REFUNDED",
        sim_id,
        {"simulated": True, "provider": "TWIGGY_TEST_PORTAL", "amount_paise": amount_paise},
        "",
    )


def create_or_execute_refund(
    payload: CreateRefundRequest,
    *,
    actor_user_id: str,
    is_staff_approver: bool,
    auto_approve: bool = False,
) -> RefundTransactionResponse:
    now_iso = datetime.now(timezone.utc).isoformat()
    oid = payload.order_id.strip().upper()
    idem = payload.idempotency_key.strip()

    with get_connection() as conn:
        # Idempotency check prevents duplicate refunds on retries
        existing = conn.execute(
            "SELECT * FROM refund_transactions WHERE idempotency_key = ?",
            (idem,),
        ).fetchone()
        if existing is not None:
            if not is_staff_approver and str(existing["user_id"]) != actor_user_id:
                raise HTTPException(status_code=403, detail="You do not have permission to access this refund.")
            return _serialize_refund(existing)

        order = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found.")
        order_owner = str(order["user_id"])
        if not is_staff_approver and order_owner != actor_user_id:
            raise HTTPException(status_code=403, detail="You do not have permission to refund this order.")

        total_paise = int(order["grand_total"] or 0) * 100
        already = _sum_counted_refunds_paise(conn, oid)
        if already + int(payload.amount_paise) > total_paise:
            remaining = max(0, total_paise - already)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Refund amount ₹{payload.amount_paise / 100:.2f} exceeds remaining refundable limit "
                    f"of ₹{remaining / 100:.2f} (order total ₹{total_paise / 100:.2f}, already refunded/pending ₹{already / 100:.2f})."
                ),
            )

        pay_tx_id = str(order["payment_transaction_id"]) if "payment_transaction_id" in order.keys() and order["payment_transaction_id"] else None
        rzp_pay_id: str | None = None
        provider_mode = "SIMULATED"
        is_sim = 1
        if pay_tx_id:
            ptx = conn.execute("SELECT mode, razorpay_payment_id FROM payment_transactions WHERE id = ?", (pay_tx_id,)).fetchone()
            if ptx is not None and str(ptx["mode"]) == "RAZORPAY_TEST":
                provider_mode = "RAZORPAY_TEST"
                is_sim = 0
                rzp_pay_id = str(ptx["razorpay_payment_id"]) if ptx["razorpay_payment_id"] else None

        refund_id = f"RFD-{uuid4().hex[:8].upper()}"
        should_execute_now = is_staff_approver or auto_approve
        initial_status = "PROCESSING" if should_execute_now else "PENDING_APPROVAL"
        approved_by = actor_user_id if is_staff_approver else None

        conn.execute(
            """
            INSERT INTO refund_transactions (
                id, order_id, ticket_id, user_id, payment_transaction_id,
                refund_type, amount_paise, currency, destination, is_simulated,
                provider_mode, status, idempotency_key, requested_by_user_id,
                approved_by_user_id, attempt_count, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'INR', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                refund_id,
                oid,
                payload.ticket_id,
                order_owner,
                pay_tx_id,
                payload.refund_type,
                int(payload.amount_paise),
                payload.destination,
                is_sim,
                provider_mode,
                initial_status,
                idem,
                actor_user_id,
                approved_by,
                1 if should_execute_now else 0,
                now_iso,
                now_iso,
            ),
        )

    if should_execute_now:
        res_status, provider_ref, resp_obj, fail_reason = _execute_provider_refund(
            provider_mode=provider_mode,
            razorpay_payment_id=rzp_pay_id,
            amount_paise=int(payload.amount_paise),
            idempotency_key=idem,
            simulate_unavailable=payload.simulate_provider_unavailable,
        )
        done_iso = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            conn.execute(
                """
                UPDATE refund_transactions
                SET status = ?, provider_refund_id = ?, provider_response_json = ?,
                    failure_reason = ?, completed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    res_status,
                    provider_ref,
                    json.dumps(resp_obj),
                    fail_reason,
                    done_iso if res_status == "REFUNDED" else None,
                    done_iso,
                    refund_id,
                ),
            )
            if payload.ticket_id:
                evt_msg = (
                    f"{'Simulated refund' if is_sim else 'Refund'} {refund_id} for ₹{payload.amount_paise / 100:.2f} "
                    f"confirmed (ref: {provider_ref})."
                    if res_status == "REFUNDED"
                    else f"Refund {refund_id} status: {res_status}. {fail_reason}"
                )
                conn.execute(
                    """
                    INSERT INTO support_ticket_events (id, ticket_id, actor_type, actor_label, event_type, message, created_at)
                    VALUES (?, ?, ?, ?, 'MESSAGE', ?, ?)
                    """,
                    (
                        f"evt-{uuid4().hex[:10]}",
                        payload.ticket_id,
                        "AGENT" if is_staff_approver else "SYSTEM",
                        "Twiggy Support Refund Desk",
                        evt_msg,
                        done_iso,
                    ),
                )

    with get_connection() as conn:
        row = conn.execute("SELECT * FROM refund_transactions WHERE id = ?", (refund_id,)).fetchone()
        return _serialize_refund(row)


def retry_refund_transaction(
    refund_id: str,
    *,
    actor_user_id: str,
    is_staff: bool,
    simulate_provider_unavailable: bool = False,
) -> RefundTransactionResponse:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM refund_transactions WHERE id = ?", (refund_id.strip().upper(),)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Refund transaction not found.")
        if not is_staff and str(row["user_id"]) != actor_user_id:
            raise HTTPException(status_code=403, detail="You do not have permission to retry this refund.")
        if str(row["status"]) == "REFUNDED":
            return _serialize_refund(row)
        if str(row["status"]) not in ("PROVIDER_UNAVAILABLE", "FAILED", "PENDING_APPROVAL"):
            raise HTTPException(status_code=409, detail=f"Refund in status {row['status']} cannot be retried.")
        if str(row["status"]) == "PENDING_APPROVAL" and not is_staff:
            raise HTTPException(status_code=403, detail="Only an authorized CRM agent or manager can approve this refund.")
        rid = str(row["id"])
        provider_mode = str(row["provider_mode"])
        amount_paise = int(row["amount_paise"])
        idem = str(row["idempotency_key"])
        attempts = int(row["attempt_count"] or 0) + 1
        rzp_pay_id: str | None = None
        if row["payment_transaction_id"]:
            ptx = conn.execute("SELECT razorpay_payment_id FROM payment_transactions WHERE id = ?", (str(row["payment_transaction_id"]),)).fetchone()
            if ptx and ptx["razorpay_payment_id"]:
                rzp_pay_id = str(ptx["razorpay_payment_id"])

    res_status, provider_ref, resp_obj, fail_reason = _execute_provider_refund(
        provider_mode=provider_mode,
        razorpay_payment_id=rzp_pay_id,
        amount_paise=amount_paise,
        idempotency_key=idem,
        simulate_unavailable=simulate_provider_unavailable,
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE refund_transactions
            SET status = ?, provider_refund_id = ?, provider_response_json = ?,
                failure_reason = ?, attempt_count = ?, approved_by_user_id = COALESCE(approved_by_user_id, ?),
                completed_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                res_status,
                provider_ref,
                json.dumps(resp_obj),
                fail_reason,
                attempts,
                actor_user_id if is_staff else None,
                now_iso if res_status == "REFUNDED" else None,
                now_iso,
                rid,
            ),
        )
        updated = conn.execute("SELECT * FROM refund_transactions WHERE id = ?", (rid,)).fetchone()
        return _serialize_refund(updated)


def list_refunds_for_user(user_id: str, order_id: str | None = None) -> list[RefundTransactionResponse]:
    with get_connection() as conn:
        if order_id:
            rows = conn.execute(
                "SELECT * FROM refund_transactions WHERE user_id = ? AND order_id = ? ORDER BY created_at DESC",
                (user_id, order_id.strip().upper()),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM refund_transactions WHERE user_id = ? ORDER BY created_at DESC LIMIT 100",
                (user_id,),
            ).fetchall()
        return [_serialize_refund(r) for r in rows]


def list_all_refunds_for_crm(order_id: str | None = None) -> list[RefundTransactionResponse]:
    with get_connection() as conn:
        if order_id:
            rows = conn.execute(
                "SELECT * FROM refund_transactions WHERE order_id = ? ORDER BY created_at DESC",
                (order_id.strip().upper(),),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM refund_transactions ORDER BY created_at DESC LIMIT 100"
            ).fetchall()
        return [_serialize_refund(r) for r in rows]
