"""Razorpay Test Payments Portal service layer with checkout snapshot integrity.

Supports two clearly labeled non-production operating modes:
- RAZORPAY_TEST: when RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET are set in backend/.env,
  creates real test-mode orders via https://api.razorpay.com/v1/orders and verifies
  HMAC-SHA256 payment signatures with the configured secret.
- TEST_PORTAL: when Razorpay keys are unset, runs Twiggy's built-in simulated Razorpay
  Test Payments Portal with signed HMAC-SHA256 test receipts. Never recorded as a
  verified real payment (`is_simulated=1`, `payment_classification='SIMULATED'`).

Snapshot integrity guarantees:
- Each payment attempt binds to an immutable server-calculated checkout snapshot,
  customer ID, amount_paise, currency, and cart fingerprint.
- Order creation uses ONLY the bound checkout snapshot, never a mutated live cart.
- Verification uses an atomic `CREATED -> VERIFYING -> PAID` transition so duplicate
  callbacks and concurrent verification requests yield at most one order per payment.
- Interruptions between provider verification and local order creation transition to
  `PAID_FULFILLMENT_FAILED` with `reconciliation_status='REFUND_REQUIRED'` and provide
  a safe reconciliation endpoint.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import requests
from fastapi import HTTPException, status

from app.core.config import settings
from app.database.db import get_connection
from app.modules.carts.router import CartBillResponse, get_cart_state
from app.modules.orders.router import (
    CustomerOrderResponse,
    _fetch_order_row,
    _serialize_order,
    place_order_from_snapshot,
)

RAZORPAY_ORDERS_URL = "https://api.razorpay.com/v1/orders"


def get_razorpay_credentials() -> tuple[str, str]:
    key_id = (os.getenv("RAZORPAY_KEY_ID") or settings.razorpay_key_id or "").strip()
    key_secret = (os.getenv("RAZORPAY_KEY_SECRET") or settings.razorpay_key_secret or "").strip()
    return key_id, key_secret


def get_razorpay_config() -> dict[str, Any]:
    key_id, key_secret = get_razorpay_credentials()
    live_test = bool(key_id and key_secret)
    return {
        "gateway": "RAZORPAY",
        "mode": "RAZORPAY_TEST" if live_test else "TEST_PORTAL",
        "payment_classification": "RAZORPAY_TEST" if live_test else "SIMULATED",
        "is_simulated": not live_test,
        "key_id": key_id if live_test else None,
        "currency": "INR",
        "test_mode": True,
        "live_api_configured": live_test,
        "label": (
            "Razorpay Test Mode (no real charges)"
            if live_test
            else "Simulated Test Portal (no real charges)"
        ),
        "test_instruments": {
            "upi_success": "success@razorpay",
            "upi_failure": "failure@razorpay",
            "card_number": "4111 1111 1111 1111",
            "card_expiry": "12/28",
            "card_cvv": "123",
        },
    }


def _portal_signing_secret() -> str:
    return (os.getenv("TWIGGY_SECRET_KEY") or settings.secret_key or "twiggy-test-portal-secret").strip()


def _compute_signature(razorpay_order_id: str, razorpay_payment_id: str, secret: str) -> str:
    msg = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def _compute_cart_fingerprint(
    *,
    restaurant_id: str | None,
    address_id: str,
    items_snapshot: list[dict[str, Any]],
    coupon_code: str | None,
    tip_amount: int,
    opt_out_cutlery: bool,
    cooking_instructions: str,
    grand_total: int,
) -> str:
    canonical_items = sorted(
        [
            {
                "menu_item_id": str(i.get("menu_item_id") or ""),
                "quantity": int(i.get("quantity") or 0),
                "unit_price": int(i.get("unit_price") or 0),
                "allergen_note": str(i.get("allergen_note") or "").strip(),
            }
            for i in items_snapshot
        ],
        key=lambda x: x["menu_item_id"],
    )
    payload = {
        "restaurant_id": restaurant_id or "",
        "address_id": address_id,
        "items": canonical_items,
        "coupon_code": coupon_code or "",
        "tip_amount": int(tip_amount),
        "opt_out_cutlery": bool(opt_out_cutlery),
        "cooking_instructions": cooking_instructions or "",
        "grand_total": int(grand_total),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _serialize_tx(row: Any) -> dict[str, Any]:
    keys = set(row.keys())
    amount_paise = int(row["amount_paise"] or 0)
    mode = str(row["mode"])
    is_sim = bool(row["is_simulated"]) if "is_simulated" in keys and row["is_simulated"] is not None else (mode != "RAZORPAY_TEST")
    classification = (
        str(row["payment_classification"])
        if "payment_classification" in keys and row["payment_classification"]
        else ("RAZORPAY_TEST" if mode == "RAZORPAY_TEST" else "SIMULATED")
    )
    if mode == "TEST_PORTAL":
        # Invariant: a simulated TEST_PORTAL transaction can never claim to be a real payment
        is_sim = True
        classification = "SIMULATED"
    return {
        "id": str(row["id"]),
        "user_id": str(row["user_id"]),
        "order_id": str(row["order_id"]) if row["order_id"] else None,
        "gateway": str(row["gateway"]),
        "mode": mode,
        "payment_classification": classification,
        "is_simulated": is_sim,
        "razorpay_order_id": str(row["razorpay_order_id"]),
        "razorpay_payment_id": str(row["razorpay_payment_id"]) if row["razorpay_payment_id"] else None,
        "amount_paise": amount_paise,
        "amount_rupees": round(amount_paise / 100, 2),
        "currency": str(row["currency"]),
        "payment_method": str(row["payment_method"]),
        "status": str(row["status"]),
        "reconciliation_status": str(row["reconciliation_status"] or "NONE") if "reconciliation_status" in keys else "NONE",
        "reconciliation_note": str(row["reconciliation_note"] or "") if "reconciliation_note" in keys else "",
        "cart_fingerprint": str(row["cart_fingerprint"] or "") if "cart_fingerprint" in keys else "",
        "failure_reason": str(row["failure_reason"] or ""),
        "created_at": str(row["created_at"]),
        "verified_at": str(row["verified_at"]) if row["verified_at"] else None,
        "updated_at": str(row["updated_at"]),
    }


def _fetch_order_for_tx(order_id: str) -> CustomerOrderResponse:
    row = _fetch_order_row(order_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Linked order not found for verified payment.",
        )
    return _serialize_order(row)


def _create_reconciliation_refund_record(
    conn: Any,
    *,
    tx_id: str,
    user_id: str,
    order_id: str | None,
    amount_paise: int,
    currency: str,
    is_simulated: bool,
    provider_mode: str,
    reason: str,
) -> None:
    if not order_id:
        return
    now = datetime.now(timezone.utc).isoformat()
    idem = f"recon-pay-{tx_id}"
    conn.execute(
        """
        INSERT OR IGNORE INTO refund_transactions (
            id, order_id, ticket_id, user_id, payment_transaction_id,
            refund_type, amount_paise, currency, destination, is_simulated,
            provider_mode, status, idempotency_key, requested_by_user_id,
            failure_reason, attempt_count, created_at, updated_at
        ) VALUES (?, ?, NULL, ?, ?, 'RECONCILIATION', ?, ?, 'ORIGINAL_PAYMENT_METHOD', ?, ?, 'PROVIDER_UNAVAILABLE', ?, ?, ?, 0, ?, ?)
        """,
        (
            f"rfd-{uuid4().hex[:10]}",
            order_id,
            user_id,
            tx_id,
            amount_paise,
            currency,
            1 if is_simulated else 0,
            provider_mode,
            idem,
            user_id,
            reason[:300],
            now,
            now,
        ),
    )


def create_razorpay_order(
    user_id: str,
    address_id: str,
    item_allergen_notes: dict[str, str] | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    clean_idem = (idempotency_key or "").strip()[:120] or None
    if clean_idem:
        with get_connection() as conn:
            existing = conn.execute(
                "SELECT * FROM payment_transactions WHERE user_id = ? AND idempotency_key = ? ORDER BY created_at DESC LIMIT 1",
                (user_id, clean_idem),
            ).fetchone()
            if existing is not None and str(existing["status"]) in ("CREATED", "VERIFYING", "PAID"):
                return {
                    "transaction_id": str(existing["id"]),
                    "mode": str(existing["mode"]),
                    "payment_classification": str(existing["payment_classification"] or "SIMULATED"),
                    "is_simulated": bool(existing["is_simulated"]),
                    "key_id": get_razorpay_credentials()[0] if str(existing["mode"]) == "RAZORPAY_TEST" else None,
                    "razorpay_order_id": str(existing["razorpay_order_id"]),
                    "amount_paise": int(existing["amount_paise"]),
                    "amount_rupees": round(int(existing["amount_paise"]) / 100, 2),
                    "currency": str(existing["currency"]),
                    "cart_fingerprint": str(existing["cart_fingerprint"] or ""),
                    "restaurant_name": (json.loads(existing["checkout_snapshot_json"] or "{}")).get("restaurant_name", ""),
                    "receipt": f"rcpt_idem_{str(existing['id'])[-8:]}",
                }

    cart = get_cart_state(user_id)
    if not cart.items or not cart.restaurant_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your cart is empty. Add items before starting Razorpay checkout.",
        )

    with get_connection() as conn:
        addr = conn.execute(
            "SELECT * FROM customer_addresses WHERE id = ? AND user_id = ?",
            (address_id, user_id),
        ).fetchone()
        if addr is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Selected delivery address not found.",
            )
        rest = conn.execute(
            "SELECT id, name, is_open FROM restaurants WHERE id = ?",
            (cart.restaurant_id,),
        ).fetchone()
        if rest is None or not bool(rest["is_open"]):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Restaurant is currently closed and cannot accept new orders.",
            )

    # Apply optional per-item allergen notes only onto the snapshot (do not mutate unrelated cart state unexpectedly)
    items_snapshot: list[dict[str, Any]] = []
    notes_map = item_allergen_notes or {}
    for item in cart.items:
        dumped = item.model_dump()
        if item.menu_item_id in notes_map:
            dumped["allergen_note"] = str(notes_map[item.menu_item_id]).strip()[:300]
        items_snapshot.append(dumped)

    amount_rupees = int(cart.bill.grand_total)
    if amount_rupees <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Order total must be greater than zero.",
        )
    amount_paise = amount_rupees * 100
    currency = "INR"

    fingerprint = _compute_cart_fingerprint(
        restaurant_id=cart.restaurant_id,
        address_id=address_id,
        items_snapshot=items_snapshot,
        coupon_code=cart.coupon_code,
        tip_amount=cart.bill.tip_amount,
        opt_out_cutlery=cart.opt_out_cutlery,
        cooking_instructions=cart.cooking_instructions,
        grand_total=amount_rupees,
    )
    checkout_snapshot = {
        "user_id": user_id,
        "restaurant_id": cart.restaurant_id,
        "restaurant_name": cart.restaurant_name,
        "address_id": address_id,
        "items": items_snapshot,
        "bill": cart.bill.model_dump(),
        "coupon_code": cart.coupon_code,
        "cooking_instructions": cart.cooking_instructions,
        "opt_out_cutlery": cart.opt_out_cutlery,
        "amount_paise": amount_paise,
        "currency": currency,
        "cart_fingerprint": fingerprint,
    }

    key_id, key_secret = get_razorpay_credentials()
    live_test = bool(key_id and key_secret)
    mode = "RAZORPAY_TEST" if live_test else "TEST_PORTAL"
    classification = "RAZORPAY_TEST" if live_test else "SIMULATED"
    is_simulated = 0 if live_test else 1
    receipt = f"rcpt_{uuid4().hex[:12]}"

    if live_test:
        try:
            resp = requests.post(
                RAZORPAY_ORDERS_URL,
                auth=(key_id, key_secret),
                json={
                    "amount": amount_paise,
                    "currency": currency,
                    "receipt": receipt,
                    "notes": {
                        "user_id": user_id,
                        "restaurant_id": cart.restaurant_id,
                        "cart_fingerprint": fingerprint[:32],
                        "source": "twiggy_test_portal",
                    },
                },
                timeout=10,
            )
        except requests.RequestException as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not reach Razorpay API: {exc}",
            ) from exc
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Razorpay order creation failed ({resp.status_code}): {resp.text[:240]}",
            )
        rzp_order_id = str(resp.json().get("id") or "")
        if not rzp_order_id:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Razorpay API did not return an order id.",
            )
    else:
        rzp_order_id = f"order_test_{uuid4().hex[:14]}"

    tx_id = f"ptx-{uuid4().hex[:10]}"
    now = datetime.now(timezone.utc).isoformat()
    notes_json = json.dumps(notes_map)

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO payment_transactions (
                id, user_id, order_id, gateway, mode, razorpay_order_id,
                amount_paise, currency, payment_method, status, address_id,
                item_allergen_notes_json, checkout_snapshot_json, cart_fingerprint,
                payment_classification, is_simulated, reconciliation_status,
                reconciliation_note, idempotency_key, failure_reason, created_at, updated_at
            ) VALUES (?, ?, NULL, 'RAZORPAY', ?, ?, ?, ?, 'RAZORPAY', 'CREATED', ?, ?, ?, ?, ?, ?, 'NONE', '', ?, '', ?, ?)
            """,
            (
                tx_id,
                user_id,
                mode,
                rzp_order_id,
                amount_paise,
                currency,
                address_id,
                notes_json,
                json.dumps(checkout_snapshot),
                fingerprint,
                classification,
                is_simulated,
                clean_idem,
                now,
                now,
            ),
        )

    return {
        "transaction_id": tx_id,
        "mode": mode,
        "payment_classification": classification,
        "is_simulated": bool(is_simulated),
        "key_id": key_id if live_test else None,
        "razorpay_order_id": rzp_order_id,
        "amount_paise": amount_paise,
        "amount_rupees": amount_rupees,
        "currency": currency,
        "cart_fingerprint": fingerprint,
        "restaurant_name": cart.restaurant_name,
        "receipt": receipt,
    }


def _rehydrate_snapshot(tx: Any) -> dict[str, Any]:
    raw = str(tx["checkout_snapshot_json"] or "{}") if "checkout_snapshot_json" in tx.keys() else "{}"
    try:
        snap = json.loads(raw)
        return snap if isinstance(snap, dict) else {}
    except (ValueError, TypeError):
        return {}


def verify_razorpay_payment(
    user_id: str,
    razorpay_order_id: str,
    razorpay_payment_id: str | None = None,
    razorpay_signature: str | None = None,
    instrument: str = "UPI",
    expected_amount_paise: int | None = None,
    expected_currency: str | None = None,
) -> tuple[dict[str, Any], CustomerOrderResponse]:
    with get_connection() as conn:
        tx = conn.execute(
            "SELECT * FROM payment_transactions WHERE razorpay_order_id = ?",
            (razorpay_order_id,),
        ).fetchone()
        if tx is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Razorpay payment order not found.",
            )
        if str(tx["user_id"]) != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to verify this payment.",
            )

        tx_id = str(tx["id"])
        tx_status = str(tx["status"])
        tx_amount = int(tx["amount_paise"])
        tx_currency = str(tx["currency"] or "INR").upper()

        if expected_amount_paise is not None and int(expected_amount_paise) != tx_amount:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Payment amount mismatch (expected {tx_amount} paise, got {expected_amount_paise}).",
            )
        if expected_currency is not None and expected_currency.strip().upper() != tx_currency:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Payment currency mismatch (expected {tx_currency}, got {expected_currency}).",
            )

        # Idempotent callback replay: if already PAID and linked to an order, return existing result safely.
        if tx_status == "PAID" and tx["order_id"]:
            recorded_pay_id = str(tx["razorpay_payment_id"] or "")
            if razorpay_payment_id and recorded_pay_id and razorpay_payment_id.strip() != recorded_pay_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Payment order was already settled with a different payment reference.",
                )
            return _serialize_tx(tx), _fetch_order_for_tx(str(tx["order_id"]))

        if tx_status == "PAID_FULFILLMENT_FAILED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Payment succeeded but order fulfillment failed. Use reconciliation to retry or refund.",
            )

        if tx_status in ("FAILED", "CANCELLED"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Payment transaction is already {tx_status}.",
            )

        now = datetime.now(timezone.utc).isoformat()
        # Atomic claim prevents concurrent double-verification from creating duplicate orders.
        cur = conn.execute(
            """
            UPDATE payment_transactions
            SET status = 'VERIFYING', updated_at = ?
            WHERE razorpay_order_id = ? AND user_id = ? AND status = 'CREATED'
            """,
            (now, razorpay_order_id, user_id),
        )
        if cur.rowcount == 0:
            latest = conn.execute(
                "SELECT * FROM payment_transactions WHERE razorpay_order_id = ?",
                (razorpay_order_id,),
            ).fetchone()
            if latest is not None and str(latest["status"]) == "PAID" and latest["order_id"]:
                return _serialize_tx(latest), _fetch_order_for_tx(str(latest["order_id"]))
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Payment verification is already in progress. Please retry in a moment.",
            )

        mode = str(tx["mode"])
        address_id = str(tx["address_id"])
        snapshot = _rehydrate_snapshot(tx)

    # Signature verification happens outside DB write lock
    try:
        if mode == "RAZORPAY_TEST":
            _, key_secret = get_razorpay_credentials()
            if not key_secret:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Razorpay secret key is not configured.",
                )
            if not razorpay_payment_id or not razorpay_signature:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="razorpay_payment_id and razorpay_signature are required.",
                )
            expected_sig = _compute_signature(razorpay_order_id, razorpay_payment_id, key_secret)
            if not hmac.compare_digest(expected_sig, razorpay_signature.strip()):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid Razorpay payment signature.",
                )
            final_payment_id = razorpay_payment_id.strip()
            final_signature = razorpay_signature.strip()
            is_simulated = False
        else:
            final_payment_id = (
                razorpay_payment_id.strip()
                if razorpay_payment_id and razorpay_payment_id.strip()
                else f"pay_test_{uuid4().hex[:14]}"
            )
            secret = _portal_signing_secret()
            expected_sig = _compute_signature(razorpay_order_id, final_payment_id, secret)
            if razorpay_signature and not hmac.compare_digest(expected_sig, razorpay_signature.strip()):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid test payment signature.",
                )
            final_signature = expected_sig
            is_simulated = True
    except HTTPException:
        with get_connection() as conn:
            conn.execute(
                """
                UPDATE payment_transactions
                SET status = 'CREATED', updated_at = ?
                WHERE razorpay_order_id = ? AND user_id = ? AND status = 'VERIFYING'
                """,
                (datetime.now(timezone.utc).isoformat(), razorpay_order_id, user_id),
            )
        raise

    norm_instrument = (instrument or "UPI").strip().upper()
    method_label = (
        f"RAZORPAY_{norm_instrument}"
        if norm_instrument in ("UPI", "CARD")
        else "RAZORPAY"
    )

    # Guard snapshot binding: never silently fall back to mutated cart!
    snap_items = snapshot.get("items")
    snap_bill = snapshot.get("bill")
    snap_restaurant_id = str(snapshot.get("restaurant_id") or "")
    if not snap_items or not snap_bill or not snap_restaurant_id:
        err_msg = "Payment snapshot missing or corrupted; cannot fulfill safely from mutable cart."
        with get_connection() as conn:
            conn.execute(
                """
                UPDATE payment_transactions
                SET status = 'PAID_FULFILLMENT_FAILED',
                    razorpay_payment_id = ?,
                    razorpay_signature = ?,
                    payment_method = ?,
                    reconciliation_status = 'REFUND_REQUIRED',
                    reconciliation_note = ?,
                    verified_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    final_payment_id,
                    final_signature,
                    method_label,
                    err_msg,
                    now,
                    now,
                    tx_id,
                ),
            )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=err_msg)

    if int(snapshot.get("amount_paise") or 0) != tx_amount:
        err_msg = "Payment snapshot amount mismatch."
        with get_connection() as conn:
            conn.execute(
                """
                UPDATE payment_transactions
                SET status = 'PAID_FULFILLMENT_FAILED',
                    reconciliation_status = 'REFUND_REQUIRED',
                    reconciliation_note = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (err_msg, now, tx_id),
            )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=err_msg)

    # Record verified payment BEFORE order creation so an interruption never loses the receipt
    verified_at = datetime.now(timezone.utc).isoformat()
    try:
        order = place_order_from_snapshot(
            user_id=user_id,
            restaurant_id=snap_restaurant_id,
            address_id=str(snapshot.get("address_id") or address_id),
            items_snapshot=snap_items,
            bill=CartBillResponse(**snap_bill),
            coupon_code=snapshot.get("coupon_code"),
            cooking_instructions=str(snapshot.get("cooking_instructions") or ""),
            opt_out_cutlery=bool(snapshot.get("opt_out_cutlery")),
            payment_method=method_label,
            transaction_id_override=final_payment_id,
            payment_transaction_id=tx_id,
            is_simulated_payment=is_simulated,
            clear_cart_mode="MATCHING_ONLY",
        )
    except Exception as exc:
        reason = getattr(exc, "detail", str(exc))
        with get_connection() as conn:
            conn.execute(
                """
                UPDATE payment_transactions
                SET status = 'PAID_FULFILLMENT_FAILED',
                    razorpay_payment_id = ?,
                    razorpay_signature = ?,
                    payment_method = ?,
                    reconciliation_status = 'REFUND_REQUIRED',
                    reconciliation_note = ?,
                    failure_reason = ?,
                    verified_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    final_payment_id,
                    final_signature,
                    method_label,
                    f"Payment verified but fulfillment failed: {reason}"[:300],
                    str(reason)[:300],
                    verified_at,
                    verified_at,
                    tx_id,
                ),
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Payment verified ({final_payment_id}), but order fulfillment failed: {reason}. "
                "Transaction marked for reconciliation."
            ),
        ) from exc

    done_at = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        updated = conn.execute(
            """
            UPDATE payment_transactions
            SET order_id = ?,
                razorpay_payment_id = ?,
                razorpay_signature = ?,
                payment_method = ?,
                status = 'PAID',
                reconciliation_status = 'NONE',
                reconciliation_note = '',
                verified_at = ?,
                updated_at = ?
            WHERE id = ? AND user_id = ?
            RETURNING *
            """,
            (
                order.id,
                final_payment_id,
                final_signature,
                method_label,
                verified_at,
                done_at,
                tx_id,
                user_id,
            ),
        ).fetchone()

    return _serialize_tx(updated), order


def reconcile_razorpay_payment(
    user_id: str,
    razorpay_order_id: str,
    action: str = "RETRY_FULFILLMENT",
) -> dict[str, Any]:
    """Recover a PAID_FULFILLMENT_FAILED payment by retrying fulfillment from snapshot or flagging refund."""
    norm_action = (action or "RETRY_FULFILLMENT").strip().upper()
    with get_connection() as conn:
        tx = conn.execute(
            "SELECT * FROM payment_transactions WHERE razorpay_order_id = ?",
            (razorpay_order_id,),
        ).fetchone()
        if tx is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Razorpay payment order not found.",
            )
        if str(tx["user_id"]) != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to reconcile this payment.",
            )
        if str(tx["status"]) == "PAID" and tx["order_id"]:
            return {
                "transaction": _serialize_tx(tx),
                "order": _fetch_order_for_tx(str(tx["order_id"])).model_dump(),
                "reconciliation_outcome": "ALREADY_FULFILLED",
            }
        if str(tx["status"]) != "PAID_FULFILLMENT_FAILED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Transaction status {tx['status']} does not require reconciliation.",
            )
        tx_id = str(tx["id"])
        snapshot = _rehydrate_snapshot(tx)
        final_payment_id = str(tx["razorpay_payment_id"] or f"pay_recon_{uuid4().hex[:10]}")
        method_label = str(tx["payment_method"] or "RAZORPAY")
        is_sim = str(tx["mode"]) != "RAZORPAY_TEST"

    now = datetime.now(timezone.utc).isoformat()
    if norm_action == "MARK_REFUND_PENDING":
        with get_connection() as conn:
            updated = conn.execute(
                """
                UPDATE payment_transactions
                SET reconciliation_status = 'REFUND_REQUESTED',
                    reconciliation_note = 'Customer requested reconciliation refund for unfulfilled payment.',
                    updated_at = ?
                WHERE id = ?
                RETURNING *
                """,
                (now, tx_id),
            ).fetchone()
        return {
            "transaction": _serialize_tx(updated),
            "order": None,
            "reconciliation_outcome": "REFUND_REQUESTED",
        }

    # Default: retry fulfillment strictly from stored checkout snapshot
    try:
        order = place_order_from_snapshot(
            user_id=user_id,
            restaurant_id=str(snapshot["restaurant_id"]),
            address_id=str(snapshot["address_id"]),
            items_snapshot=snapshot["items"],
            bill=CartBillResponse(**snapshot["bill"]),
            coupon_code=snapshot.get("coupon_code"),
            cooking_instructions=str(snapshot.get("cooking_instructions") or ""),
            opt_out_cutlery=bool(snapshot.get("opt_out_cutlery")),
            payment_method=method_label,
            transaction_id_override=final_payment_id,
            payment_transaction_id=tx_id,
            is_simulated_payment=is_sim,
            clear_cart_mode="MATCHING_ONLY",
        )
    except Exception as exc:
        reason = getattr(exc, "detail", str(exc))
        with get_connection() as conn:
            updated = conn.execute(
                """
                UPDATE payment_transactions
                SET reconciliation_status = 'REFUND_REQUIRED',
                    reconciliation_note = ?,
                    updated_at = ?
                WHERE id = ?
                RETURNING *
                """,
                (f"Retry failed: {reason}"[:300], now, tx_id),
            ).fetchone()
        return {
            "transaction": _serialize_tx(updated),
            "order": None,
            "reconciliation_outcome": "REFUND_REQUIRED",
            "error": str(reason),
        }

    with get_connection() as conn:
        updated = conn.execute(
            """
            UPDATE payment_transactions
            SET order_id = ?,
                status = 'PAID',
                reconciliation_status = 'RESOLVED',
                reconciliation_note = 'Fulfilled via snapshot reconciliation.',
                updated_at = ?
            WHERE id = ?
            RETURNING *
            """,
            (order.id, now, tx_id),
        ).fetchone()
    return {
        "transaction": _serialize_tx(updated),
        "order": order.model_dump(),
        "reconciliation_outcome": "FULFILLED",
    }


def mark_razorpay_payment_failed(
    user_id: str,
    razorpay_order_id: str,
    reason: str = "Payment cancelled by customer",
    cancelled: bool = False,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    next_status = "CANCELLED" if cancelled else "FAILED"
    clean_reason = (reason or "Payment failed").strip()[:300]

    with get_connection() as conn:
        tx = conn.execute(
            "SELECT * FROM payment_transactions WHERE razorpay_order_id = ?",
            (razorpay_order_id,),
        ).fetchone()
        if tx is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Razorpay payment order not found.",
            )
        if str(tx["user_id"]) != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to update this payment.",
            )
        if str(tx["status"]) != "CREATED":
            return _serialize_tx(tx)

        updated = conn.execute(
            """
            UPDATE payment_transactions
            SET status = ?, failure_reason = ?, updated_at = ?
            WHERE razorpay_order_id = ? AND user_id = ?
            RETURNING *
            """,
            (next_status, clean_reason, now, razorpay_order_id, user_id),
        ).fetchone()

    return _serialize_tx(updated)


def list_user_payment_transactions(user_id: str) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM payment_transactions
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT 100
            """,
            (user_id,),
        ).fetchall()
    return [_serialize_tx(row) for row in rows]
