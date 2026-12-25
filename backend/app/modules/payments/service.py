"""Razorpay Test Payments Portal service layer.

Supports two test-mode operating modes:
- RAZORPAY_TEST: when RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET are set in backend/.env,
  creates real test-mode orders via https://api.razorpay.com/v1/orders and verifies
  HMAC-SHA256 payment signatures with the configured secret.
- TEST_PORTAL: when Razorpay keys are unset, runs Twiggy's built-in Razorpay Test
  Payments Portal with signed HMAC-SHA256 test receipts using the server secret.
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
from app.modules.carts.router import get_cart_state
from app.modules.orders.router import CustomerOrderResponse, place_order_for_user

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
        "key_id": key_id if live_test else None,
        "currency": "INR",
        "test_mode": True,
        "live_api_configured": live_test,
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


def _serialize_tx(row: Any) -> dict[str, Any]:
    amount_paise = int(row["amount_paise"] or 0)
    return {
        "id": str(row["id"]),
        "user_id": str(row["user_id"]),
        "order_id": str(row["order_id"]) if row["order_id"] else None,
        "gateway": str(row["gateway"]),
        "mode": str(row["mode"]),
        "razorpay_order_id": str(row["razorpay_order_id"]),
        "razorpay_payment_id": str(row["razorpay_payment_id"]) if row["razorpay_payment_id"] else None,
        "amount_paise": amount_paise,
        "amount_rupees": round(amount_paise / 100, 2),
        "currency": str(row["currency"]),
        "payment_method": str(row["payment_method"]),
        "status": str(row["status"]),
        "failure_reason": str(row["failure_reason"] or ""),
        "created_at": str(row["created_at"]),
        "verified_at": str(row["verified_at"]) if row["verified_at"] else None,
        "updated_at": str(row["updated_at"]),
    }


def create_razorpay_order(
    user_id: str,
    address_id: str,
    item_allergen_notes: dict[str, str] | None = None,
) -> dict[str, Any]:
    cart = get_cart_state(user_id)
    if not cart.items or not cart.restaurant_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your cart is empty. Add items before starting Razorpay checkout.",
        )

    with get_connection() as conn:
        addr = conn.execute(
            "SELECT id FROM customer_addresses WHERE id = ? AND user_id = ?",
            (address_id, user_id),
        ).fetchone()
        if addr is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Selected delivery address not found.",
            )

    amount_rupees = int(cart.bill.grand_total)
    if amount_rupees <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Order total must be greater than zero.",
        )
    amount_paise = amount_rupees * 100

    key_id, key_secret = get_razorpay_credentials()
    live_test = bool(key_id and key_secret)
    mode = "RAZORPAY_TEST" if live_test else "TEST_PORTAL"
    receipt = f"rcpt_{uuid4().hex[:12]}"

    if live_test:
        try:
            resp = requests.post(
                RAZORPAY_ORDERS_URL,
                auth=(key_id, key_secret),
                json={
                    "amount": amount_paise,
                    "currency": "INR",
                    "receipt": receipt,
                    "notes": {
                        "user_id": user_id,
                        "restaurant_id": cart.restaurant_id,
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
    notes_json = json.dumps(item_allergen_notes or {})

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO payment_transactions (
                id, user_id, order_id, gateway, mode, razorpay_order_id,
                amount_paise, currency, payment_method, status, address_id,
                item_allergen_notes_json, failure_reason, created_at, updated_at
            ) VALUES (?, ?, NULL, 'RAZORPAY', ?, ?, ?, 'INR', 'RAZORPAY', 'CREATED', ?, ?, '', ?, ?)
            """,
            (
                tx_id,
                user_id,
                mode,
                rzp_order_id,
                amount_paise,
                address_id,
                notes_json,
                now,
                now,
            ),
        )

    return {
        "transaction_id": tx_id,
        "mode": mode,
        "key_id": key_id if live_test else None,
        "razorpay_order_id": rzp_order_id,
        "amount_paise": amount_paise,
        "amount_rupees": amount_rupees,
        "currency": "INR",
        "restaurant_name": cart.restaurant_name,
        "receipt": receipt,
    }


def verify_razorpay_payment(
    user_id: str,
    razorpay_order_id: str,
    razorpay_payment_id: str | None = None,
    razorpay_signature: str | None = None,
    instrument: str = "UPI",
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
        tx_status = str(tx["status"])
        if tx_status != "CREATED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Payment transaction is already {tx_status}.",
            )
        mode = str(tx["mode"])
        address_id = str(tx["address_id"])
        raw_notes = str(tx["item_allergen_notes_json"] or "{}")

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
        expected = _compute_signature(razorpay_order_id, razorpay_payment_id, key_secret)
        if not hmac.compare_digest(expected, razorpay_signature.strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Razorpay payment signature.",
            )
        final_payment_id = razorpay_payment_id.strip()
        final_signature = razorpay_signature.strip()
    else:
        final_payment_id = (
            razorpay_payment_id.strip()
            if razorpay_payment_id and razorpay_payment_id.strip()
            else f"pay_test_{uuid4().hex[:14]}"
        )
        secret = _portal_signing_secret()
        expected = _compute_signature(razorpay_order_id, final_payment_id, secret)
        if razorpay_signature and not hmac.compare_digest(expected, razorpay_signature.strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid test payment signature.",
            )
        final_signature = expected

    try:
        item_notes = json.loads(raw_notes)
        if not isinstance(item_notes, dict):
            item_notes = {}
    except (ValueError, TypeError):
        item_notes = {}

    norm_instrument = (instrument or "UPI").strip().upper()
    method_label = (
        f"RAZORPAY_{norm_instrument}"
        if norm_instrument in ("UPI", "CARD")
        else "RAZORPAY"
    )

    order = place_order_for_user(
        user_id=user_id,
        address_id=address_id,
        payment_method=method_label,
        item_allergen_notes=item_notes,
        transaction_id_override=final_payment_id,
    )

    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        updated = conn.execute(
            """
            UPDATE payment_transactions
            SET order_id = ?,
                razorpay_payment_id = ?,
                razorpay_signature = ?,
                payment_method = ?,
                status = 'PAID',
                verified_at = ?,
                updated_at = ?
            WHERE razorpay_order_id = ? AND user_id = ?
            RETURNING *
            """,
            (
                order.id,
                final_payment_id,
                final_signature,
                method_label,
                now,
                now,
                razorpay_order_id,
                user_id,
            ),
        ).fetchone()

    return _serialize_tx(updated), order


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
