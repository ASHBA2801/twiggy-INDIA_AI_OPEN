"""Platform administration endpoints for authenticated, allowlisted accounts."""

import logging
from datetime import datetime, timezone
from sqlite3 import Error as SQLiteError
from time import monotonic
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import Error as PostgreSQLError

from app.core.cache import invalidate_user_cache
from app.core.security import AuthenticatedUser
from app.database.db import get_connection
from app.modules.admin.ai import router as ai_router
from app.modules.admin.authorization import (
    is_admin_user_id,
    require_active_portal_session,
    require_admin,
)
from app.modules.admin.schemas import (
    AdminAccess,
    AdminComplaint,
    AdminHealth,
    AdminPage,
    AdminReview,
    AdminUser,
    UpdateAdminComplaint,
    UpdateAdminUser,
)
from app.modules.auth.sessions import revoke_user_sessions_in_transaction
from app.modules.support.service import (
    AdminSupportTicketResponse,
    SupportTicketStatus,
    get_support_ticket_for_admin,
    update_support_ticket_for_admin,
)

router = APIRouter(prefix="/admin", tags=["admin"])
protected = APIRouter(dependencies=[Depends(require_admin)])

PageNumber = Annotated[int, Query(ge=1, le=2_147_483_647)]
PageSize = Annotated[int, Query(ge=1, le=100)]
SearchText = Annotated[str, Query(max_length=120)]

_USER_COLUMNS = "id, email, full_name, account_type, is_active, created_at, updated_at"
_STARTED_AT = monotonic()
_logger = logging.getLogger(__name__)


def _search_pattern(query: str) -> str:
    escaped = query.strip().lower().replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return f"%{escaped}%"


def _load_page(
    *,
    columns: str,
    source: str,
    conditions: list[str],
    params: list[Any],
    order: str,
    page: int,
    page_size: int,
) -> tuple[list[Any], int]:
    # SQL fragments are module-owned. Search and filter values are bound separately.
    where = "WHERE " + " AND ".join(conditions) if conditions else ""
    with get_connection() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) AS total FROM {source} {where}", tuple(params)
        ).fetchone()["total"]
        rows = conn.execute(
            f"SELECT {columns} FROM {source} {where} ORDER BY {order} LIMIT ? OFFSET ?",
            (*params, page_size, (page - 1) * page_size),
        ).fetchall()
    return rows, total


def _admin_user(row: Any) -> AdminUser:
    return AdminUser(**dict(row), is_admin=is_admin_user_id(row["id"]))


@router.get("/access", response_model=AdminAccess)
def get_admin_access(
    user: AuthenticatedUser = Depends(require_active_portal_session),
) -> AdminAccess:
    return AdminAccess(is_admin=is_admin_user_id(user.id))


@protected.get("/users", response_model=AdminPage[AdminUser])
def list_admin_users(
    q: SearchText = "",
    is_active: bool | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 20,
) -> AdminPage[AdminUser]:
    conditions: list[str] = []
    params: list[Any] = []
    if q.strip():
        conditions.append(
            "(LOWER(email) LIKE ? ESCAPE '!' OR LOWER(full_name) LIKE ? ESCAPE '!' "
            "OR LOWER(id) LIKE ? ESCAPE '!')"
        )
        params.extend([_search_pattern(q)] * 3)
    if is_active is not None:
        conditions.append("is_active = ?")
        params.append(int(is_active))

    rows, total = _load_page(
        columns=_USER_COLUMNS,
        source="users",
        conditions=conditions,
        params=params,
        order="created_at DESC, id",
        page=page,
        page_size=page_size,
    )
    return AdminPage(items=[_admin_user(row) for row in rows], total=total, page=page, page_size=page_size)


@protected.patch("/users/{user_id}", response_model=AdminUser)
def update_admin_user(user_id: UUID, payload: UpdateAdminUser) -> AdminUser:
    uid = str(user_id)
    if not payload.is_active and is_admin_user_id(uid):
        raise HTTPException(status_code=409, detail="Administrator accounts cannot be deactivated here.")

    now = datetime.now(timezone.utc).isoformat()
    active = int(payload.is_active)
    with get_connection() as conn:
        row = conn.execute(
            f"""
            UPDATE users
            SET updated_at = CASE WHEN is_active = ? THEN updated_at ELSE ? END,
                is_active = ?
            WHERE id = ?
            RETURNING {_USER_COLUMNS}
            """,
            (active, now, active, uid),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="User account not found.")
        if not payload.is_active:
            revoke_user_sessions_in_transaction(
                conn, uid, revoked_at=now, reason="ACCOUNT_DEACTIVATED"
            )
    invalidate_user_cache(uid)
    return _admin_user(row)


@protected.get("/health", response_model=AdminHealth)
def get_admin_health() -> AdminHealth:
    uptime = int(monotonic() - _STARTED_AT)
    now = datetime.now(timezone.utc).isoformat()
    try:
        with get_connection() as conn:
            metrics = conn.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM users) AS users_total,
                    (SELECT COUNT(*) FROM users WHERE is_active = 1) AS users_active,
                    (SELECT COUNT(*) FROM user_sessions s JOIN users u ON u.id = s.user_id
                     WHERE u.is_active = 1 AND s.revoked_at IS NULL AND s.expires_at > ?
                       AND s.idle_expires_at > ?) AS sessions_active,
                    (SELECT COUNT(*) FROM restaurants) AS restaurants_total,
                    (SELECT COUNT(*) FROM orders) AS orders_total,
                    (SELECT COUNT(*) FROM restaurant_reviews) AS reviews_total,
                    (SELECT COUNT(*) FROM order_support_tickets
                     WHERE status = 'OPEN') AS complaints_open,
                    (SELECT COUNT(*) FROM order_support_tickets
                     WHERE status = 'IN_REVIEW') AS complaints_in_review,
                    (SELECT COUNT(*) FROM order_support_tickets
                     WHERE status = 'RESOLVED') AS complaints_resolved
                """,
                (now, now),
            ).fetchone()
    except (SQLiteError, PostgreSQLError) as exc:
        _logger.warning("Admin health database query failed (%s)", type(exc).__name__)
        return AdminHealth(status="degraded", database="unavailable", uptime_seconds=uptime)
    return AdminHealth(status="ok", database="ok", uptime_seconds=uptime, **dict(metrics))


@protected.get("/reviews", response_model=AdminPage[AdminReview])
def list_admin_reviews(
    q: SearchText = "",
    rating: Annotated[int | None, Query(ge=1, le=5)] = None,
    page: PageNumber = 1,
    page_size: PageSize = 20,
) -> AdminPage[AdminReview]:
    conditions: list[str] = []
    params: list[Any] = []
    if q.strip():
        conditions.append(
            "(LOWER(r.name) LIKE ? ESCAPE '!' OR LOWER(v.comment) LIKE ? ESCAPE '!' "
            "OR LOWER(v.customer_name) LIKE ? ESCAPE '!' OR LOWER(v.order_id) LIKE ? ESCAPE '!')"
        )
        params.extend([_search_pattern(q)] * 4)
    if rating is not None:
        conditions.append("v.rating = ?")
        params.append(rating)

    rows, total = _load_page(
        columns=(
            "v.id, v.restaurant_id, r.name AS restaurant_name, v.order_id, v.user_id, "
            "v.menu_item_id, v.customer_name, v.rating, v.dish_highlight, v.comment, v.created_at"
        ),
        source="restaurant_reviews v JOIN restaurants r ON r.id = v.restaurant_id",
        conditions=conditions,
        params=params,
        order="v.created_at DESC, v.id",
        page=page,
        page_size=page_size,
    )
    return AdminPage(
        items=[AdminReview(**dict(row)) for row in rows], total=total, page=page, page_size=page_size
    )


@protected.get("/complaints", response_model=AdminPage[AdminComplaint])
def list_admin_complaints(
    q: SearchText = "",
    status: SupportTicketStatus | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 20,
) -> AdminPage[AdminComplaint]:
    conditions: list[str] = []
    params: list[Any] = []
    if q.strip():
        conditions.append(
            "(LOWER(t.id) LIKE ? ESCAPE '!' OR LOWER(t.order_id) LIKE ? ESCAPE '!' "
            "OR LOWER(t.subject) LIKE ? ESCAPE '!' OR LOWER(t.description) LIKE ? ESCAPE '!' "
            "OR LOWER(r.name) LIKE ? ESCAPE '!')"
        )
        params.extend([_search_pattern(q)] * 5)
    if status is not None:
        conditions.append("t.status = ?")
        params.append(status)

    rows, total = _load_page(
        columns=(
            "t.id, t.user_id, t.order_id, t.restaurant_id, r.name AS restaurant_name, "
            "t.subject, t.issue_category, t.requested_resolution, t.status, "
            "t.created_at, t.updated_at"
        ),
        source="order_support_tickets t LEFT JOIN restaurants r ON r.id = t.restaurant_id",
        conditions=conditions,
        params=params,
        order="t.updated_at DESC, t.id",
        page=page,
        page_size=page_size,
    )
    return AdminPage(
        items=[AdminComplaint(**dict(row)) for row in rows], total=total, page=page, page_size=page_size
    )


@protected.get("/complaints/{ticket_id}", response_model=AdminSupportTicketResponse)
def get_admin_complaint(ticket_id: str) -> AdminSupportTicketResponse:
    return get_support_ticket_for_admin(ticket_id)


@protected.patch("/complaints/{ticket_id}", response_model=AdminSupportTicketResponse)
def update_admin_complaint(
    ticket_id: str,
    payload: UpdateAdminComplaint,
) -> AdminSupportTicketResponse:
    return update_support_ticket_for_admin(
        ticket_id,
        new_status=payload.status,
        resolution_note=payload.resolution_note,
    )


router.include_router(protected)
router.include_router(ai_router)
