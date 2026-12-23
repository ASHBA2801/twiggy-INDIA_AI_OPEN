"""Server-backed user session lifecycle, sliding idle timeout & revocation.

Every login (Email+Password or Google OAuth) and registration creates a persistent
row in `user_sessions`. Tokens carry `sid` (session ID) and `jti` inside their
HMAC-SHA256 payload, and `verify_access_token` checks both cryptographic integrity
and live session state (active, unrevoked, matching SHA-256 token hash, within
absolute `expires_at` and sliding `idle_expires_at`).
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status

from app.core.cache import invalidate_user_cache
from app.core.config import settings
from app.core.permissions import AccountType
from app.database.db import get_connection

_TOUCH_THROTTLE_SECONDS = 15.0


def get_session_ttl_seconds() -> int:
    raw = os.getenv("TWIGGY_TOKEN_TTL_SECONDS")
    if raw is not None and raw.strip():
        try:
            return max(1, int(raw))
        except ValueError:
            pass
    return max(1, int(settings.access_token_ttl_seconds))


def get_session_idle_timeout_seconds() -> int:
    raw = os.getenv("TWIGGY_SESSION_IDLE_TIMEOUT_SECONDS")
    if raw is not None and raw.strip():
        try:
            return max(1, int(raw))
        except ValueError:
            pass
    return max(1, int(settings.session_idle_timeout_seconds))


def get_session_max_active() -> int:
    raw = os.getenv("TWIGGY_SESSION_MAX_ACTIVE")
    if raw is not None and raw.strip():
        try:
            return max(1, int(raw))
        except ValueError:
            pass
    return max(1, int(settings.session_max_active))


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _parse_iso(ts: str | None) -> datetime:
    if not ts:
        return datetime.fromtimestamp(0, tz=timezone.utc)
    dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def parse_device_label(user_agent: str) -> str:
    ua = (user_agent or "").strip()
    if not ua:
        return "Web Browser"
    lower = ua.lower()

    browser = "Browser"
    if "edg/" in lower or "edge/" in lower:
        browser = "Edge"
    elif "firefox/" in lower:
        browser = "Firefox"
    elif "chrome/" in lower and "chromium" not in lower:
        browser = "Chrome"
    elif "safari/" in lower and "chrome/" not in lower:
        browser = "Safari"
    elif "curl" in lower or "httpx" in lower or "python" in lower or "testclient" in lower:
        browser = "API Client"

    os_name = ""
    if "iphone" in lower or "ipad" in lower:
        os_name = "iOS"
    elif "android" in lower:
        os_name = "Android"
    elif "windows" in lower:
        os_name = "Windows"
    elif "mac os" in lower or "macintosh" in lower:
        os_name = "macOS"
    elif "linux" in lower:
        os_name = "Linux"

    return f"{browser} on {os_name}" if os_name else browser


def _serialize_session(
    row: Any,
    *,
    now: datetime | None = None,
    current_session_id: str | None = None,
) -> dict[str, Any]:
    ref_now = now or datetime.now(timezone.utc)
    expires_dt = _parse_iso(row["expires_at"])
    idle_dt = _parse_iso(row["idle_expires_at"])
    effective_expiry = min(expires_dt, idle_dt)
    remaining = max(0, int((effective_expiry - ref_now).total_seconds()))
    idle_remaining = max(0, int((idle_dt - ref_now).total_seconds()))
    is_active = (
        row["revoked_at"] is None
        and expires_dt > ref_now
        and idle_dt > ref_now
    )
    sid = str(row["id"])
    return {
        "session_id": sid,
        "auth_method": str(row["auth_method"]),
        "device_label": parse_device_label(str(row["user_agent"] or "")),
        "ip_address": str(row["ip_address"] or ""),
        "created_at": str(row["created_at"]),
        "last_activity_at": str(row["last_activity_at"]),
        "expires_at": str(row["expires_at"]),
        "idle_expires_at": str(row["idle_expires_at"]),
        "expires_in_seconds": remaining,
        "idle_expires_in_seconds": idle_remaining,
        "idle_timeout_seconds": get_session_idle_timeout_seconds(),
        "is_active": is_active,
        "is_current": current_session_id is not None and sid == current_session_id,
    }


def create_session(
    user: Any,
    *,
    auth_method: str = "PASSWORD",
    user_agent: str = "",
    ip_address: str = "",
    ttl_seconds: int | None = None,
    idle_timeout_seconds: int | None = None,
) -> tuple[str, dict[str, Any]]:
    """Create a persistent server-backed session and return `(access_token, session_info)`."""
    from app.core.security import create_access_token

    ttl = get_session_ttl_seconds() if ttl_seconds is None else max(1, int(ttl_seconds))
    idle_ttl = (
        get_session_idle_timeout_seconds()
        if idle_timeout_seconds is None
        else max(1, int(idle_timeout_seconds))
    )
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    expires_dt = now + timedelta(seconds=ttl)
    idle_dt = min(now + timedelta(seconds=idle_ttl), expires_dt)
    expires_iso = expires_dt.isoformat()
    idle_iso = idle_dt.isoformat()

    session_id = f"sess-{uuid4().hex[:16]}"
    jti = secrets.token_hex(12)
    token = create_access_token(
        user,
        ttl_seconds=ttl,
        session_id=session_id,
        jti=jti,
    )
    token_hash = hash_session_token(token)
    clean_method = "GOOGLE" if str(auth_method).upper() == "GOOGLE" else "PASSWORD"
    clean_ua = (user_agent or "")[:240]
    clean_ip = (ip_address or "")[:64]
    max_active = get_session_max_active()

    with get_connection() as conn:
        # Serialize session creation with account activity changes.
        active_account = conn.execute(
            "UPDATE users SET is_active = is_active WHERE id = ? AND is_active = 1",
            (str(user.id),),
        )
        if active_account.rowcount != 1:
            raise HTTPException(status_code=403, detail="Account is inactive.")
        # Mark already-expired active rows for this user before counting active slots
        conn.execute(
            """
            UPDATE user_sessions
            SET revoked_at = ?, revoked_reason = 'EXPIRED'
            WHERE user_id = ? AND revoked_at IS NULL
              AND (expires_at <= ? OR idle_expires_at <= ?)
            """,
            (now_iso, str(user.id), now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO user_sessions (
                id, user_id, token_hash, auth_method, user_agent, ip_address,
                created_at, last_activity_at, expires_at, idle_expires_at,
                revoked_at, revoked_reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, '')
            """,
            (
                session_id,
                str(user.id),
                token_hash,
                clean_method,
                clean_ua,
                clean_ip,
                now_iso,
                now_iso,
                expires_iso,
                idle_iso,
            ),
        )

        active_rows = conn.execute(
            """
            SELECT id FROM user_sessions
            WHERE user_id = ? AND revoked_at IS NULL
            ORDER BY last_activity_at DESC, created_at DESC
            """,
            (str(user.id),),
        ).fetchall()
        if len(active_rows) > max_active:
            overflow_ids = [str(r["id"]) for r in active_rows[max_active:]]
            for old_sid in overflow_ids:
                conn.execute(
                    """
                    UPDATE user_sessions
                    SET revoked_at = ?, revoked_reason = 'MAX_SESSIONS_EXCEEDED'
                    WHERE id = ?
                    """,
                    (now_iso, old_sid),
                )

        row = conn.execute(
            "SELECT * FROM user_sessions WHERE id = ?", (session_id,)
        ).fetchone()

    return token, _serialize_session(row, now=now, current_session_id=session_id)


def validate_and_touch_session(
    session_id: str,
    user_id: str,
    raw_token: str,
) -> Any:
    """Validate the current DB state so revocations apply across workers."""
    from app.core.security import AuthenticatedUser, InvalidTokenError

    token_hash = hash_session_token(raw_token)
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    idle_ttl = get_session_idle_timeout_seconds()

    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT s.id AS session_id, s.user_id, s.token_hash, s.auth_method,
                   s.created_at, s.last_activity_at, s.expires_at, s.idle_expires_at,
                   s.revoked_at, s.revoked_reason,
                   u.email, u.account_type, u.is_active
            FROM user_sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.id = ?
            """,
            (session_id,),
        ).fetchone()

        if row is None or str(row["user_id"]) != str(user_id):
            raise InvalidTokenError("Session not found.", reason="invalid")

        if row["revoked_at"] is not None:
            reason_code = (
                "expired"
                if str(row["revoked_reason"] or "").upper() == "EXPIRED"
                else "revoked"
            )
            raise InvalidTokenError(
                "Your session has been signed out or revoked. Please sign in again.",
                reason=reason_code,
            )

        if not hmac.compare_digest(str(row["token_hash"]), token_hash):
            raise InvalidTokenError(
                "This session token has been replaced. Please use the refreshed token or sign in again.",
                reason="revoked",
            )

        expires_dt = _parse_iso(row["expires_at"])
        idle_dt = _parse_iso(row["idle_expires_at"])
        if expires_dt <= now:
            conn.execute(
                "UPDATE user_sessions SET revoked_at = ?, revoked_reason = 'EXPIRED' WHERE id = ? AND revoked_at IS NULL",
                (now_iso, session_id),
            )
            raise InvalidTokenError(
                "Your session has expired. Please sign in again.",
                reason="expired",
            )
        if idle_dt <= now:
            conn.execute(
                "UPDATE user_sessions SET revoked_at = ?, revoked_reason = 'IDLE_EXPIRED' WHERE id = ? AND revoked_at IS NULL",
                (now_iso, session_id),
            )
            raise InvalidTokenError(
                "Your session expired due to inactivity. Please sign in again.",
                reason="idle_expired",
            )

        if not row["is_active"]:
            raise InvalidTokenError("Account is inactive.", reason="revoked")

        last_activity = _parse_iso(row["last_activity_at"])
        if idle_ttl <= 30 or (now - last_activity).total_seconds() >= _TOUCH_THROTTLE_SECONDS:
            new_idle_dt = min(now + timedelta(seconds=idle_ttl), expires_dt)
            touched = conn.execute(
                """
                UPDATE user_sessions
                SET last_activity_at = ?, idle_expires_at = ?
                WHERE id = ? AND revoked_at IS NULL AND token_hash = ?
                """,
                (now_iso, new_idle_dt.isoformat(), session_id, token_hash),
            )
            if touched.rowcount != 1:
                raise InvalidTokenError("Your session has been revoked.", reason="revoked")

    return AuthenticatedUser(
        id=UUID(str(row["user_id"])),
        email=str(row["email"]),
        account_type=AccountType(row["account_type"]),
        is_active=True,
        session_id=session_id,
    )


def refresh_session(
    session_id: str,
    user: Any,
    *,
    user_agent: str = "",
    ip_address: str = "",
) -> tuple[str, dict[str, Any]]:
    """Extend an active session's expiry, rotate its bearer token, and invalidate the old token."""
    from app.core.security import create_access_token

    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    ttl = get_session_ttl_seconds()
    idle_ttl = get_session_idle_timeout_seconds()
    new_expires_dt = now + timedelta(seconds=ttl)
    new_idle_dt = min(now + timedelta(seconds=idle_ttl), new_expires_dt)
    new_expires_iso = new_expires_dt.isoformat()
    new_idle_iso = new_idle_dt.isoformat()

    jti = secrets.token_hex(12)
    new_token = create_access_token(
        user,
        ttl_seconds=ttl,
        session_id=session_id,
        jti=jti,
    )
    new_hash = hash_session_token(new_token)

    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM user_sessions WHERE id = ? AND user_id = ?",
            (session_id, str(user.id)),
        ).fetchone()
        if row is None or row["revoked_at"] is not None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session is no longer active. Please sign in again.",
                headers={"WWW-Authenticate": "Bearer", "X-Session-Status": "revoked"},
            )
        if _parse_iso(row["expires_at"]) <= now or _parse_iso(row["idle_expires_at"]) <= now:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has expired. Please sign in again.",
                headers={"WWW-Authenticate": "Bearer", "X-Session-Status": "expired"},
            )

        clean_ua = (user_agent or str(row["user_agent"] or ""))[:240]
        clean_ip = (ip_address or str(row["ip_address"] or ""))[:64]
        conn.execute(
            """
            UPDATE user_sessions
            SET token_hash = ?, last_activity_at = ?, expires_at = ?, idle_expires_at = ?,
                user_agent = ?, ip_address = ?
            WHERE id = ?
            """,
            (new_hash, now_iso, new_expires_iso, new_idle_iso, clean_ua, clean_ip, session_id),
        )
        updated = conn.execute(
            "SELECT * FROM user_sessions WHERE id = ?", (session_id,)
        ).fetchone()

    return new_token, _serialize_session(updated, now=now, current_session_id=session_id)


def revoke_session(
    session_id: str,
    *,
    owner_user_id: str | None = None,
    reason: str = "LOGOUT",
) -> dict[str, Any]:
    """Revoke a session by ID, verifying ownership when `owner_user_id` is supplied."""
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM user_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found.",
            )
        if owner_user_id is not None and str(row["user_id"]) != str(owner_user_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not own this session.",
            )
        if row["revoked_at"] is None:
            conn.execute(
                "UPDATE user_sessions SET revoked_at = ?, revoked_reason = ? WHERE id = ?",
                (now_iso, reason, session_id),
            )
            row = conn.execute(
                "SELECT * FROM user_sessions WHERE id = ?", (session_id,)
            ).fetchone()

    return _serialize_session(row, now=now)


def revoke_user_sessions_in_transaction(
    conn: Any,
    user_id: str,
    *,
    revoked_at: str,
    reason: str,
    keep_session_id: str | None = None,
) -> int:
    """Revoke a user's sessions in the caller's transaction."""
    query = """
        UPDATE user_sessions
        SET revoked_at = ?, revoked_reason = ?
        WHERE user_id = ? AND revoked_at IS NULL
    """
    params = (revoked_at, reason, user_id)
    if keep_session_id:
        query += " AND id != ?"
        params += (keep_session_id,)
    return conn.execute(query, params).rowcount


def revoke_all_user_sessions(
    user_id: str,
    *,
    keep_session_id: str | None = None,
    reason: str = "LOGOUT_ALL",
) -> int:
    """Revoke all active sessions belonging to a user, optionally keeping one."""
    with get_connection() as conn:
        revoked = revoke_user_sessions_in_transaction(
            conn,
            user_id,
            revoked_at=datetime.now(timezone.utc).isoformat(),
            reason=reason,
            keep_session_id=keep_session_id,
        )
    if not keep_session_id:
        invalidate_user_cache(user_id)
    return revoked


def list_user_sessions(
    user_id: str,
    *,
    current_session_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return active (non-expired, non-revoked) sessions for a user, cleaning up expired rows."""
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE user_sessions
            SET revoked_at = ?, revoked_reason = 'EXPIRED'
            WHERE user_id = ? AND revoked_at IS NULL
              AND (expires_at <= ? OR idle_expires_at <= ?)
            """,
            (now_iso, user_id, now_iso, now_iso),
        )
        rows = conn.execute(
            """
            SELECT * FROM user_sessions
            WHERE user_id = ? AND revoked_at IS NULL
            ORDER BY last_activity_at DESC, created_at DESC
            """,
            (user_id,),
        ).fetchall()
    return [
        _serialize_session(r, now=now, current_session_id=current_session_id)
        for r in rows
    ]


def get_session_info(session_id: str, user_id: str) -> dict[str, Any] | None:
    now = datetime.now(timezone.utc)
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM user_sessions WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        ).fetchone()
    if row is None:
        return None
    return _serialize_session(row, now=now, current_session_id=session_id)
