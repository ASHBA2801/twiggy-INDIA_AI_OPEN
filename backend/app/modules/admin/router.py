"""Platform administration endpoints for authenticated, allowlisted accounts."""

import json
import logging
import re
import secrets
from datetime import datetime, timezone
from sqlite3 import Error as SQLiteError
from time import monotonic
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg import Error as PostgreSQLError

from app.core.cache import invalidate_catalog_cache, invalidate_user_cache
from app.core.permissions import AccountType, RestaurantMembershipRole
from app.core.security import AuthenticatedUser, hash_password
from app.database.db import get_connection
from app.mcp.admin_tokens import router as admin_mcp_tokens_router
from app.modules.admin.ai import router as ai_router
from app.modules.admin.authorization import (
    is_admin_user_id,
    require_active_portal_session,
    require_admin,
)
from app.modules.admin.finance import (
    build_admin_delivery_partner_dto,
    compute_partner_payout_windows,
    finance_router,
)
from app.modules.admin.orders import orders_router
from app.modules.admin.schemas import (
    AdminAccess,
    AdminComplaint,
    AdminDeliveryPartner,
    AdminHealth,
    AdminPage,
    AdminRestaurant,
    AdminRestaurantUser,
    AdminReview,
    AdminUser,
    CreateAdminDeliveryPartner,
    CreateAdminDeliveryPartnerResponse,
    CreateAdminRestaurantWithOwner,
    CreateAdminRestaurantWithOwnerResponse,
    CreateAdminUser,
    CreateAdminUserResponse,
    DeleteAdminDeliveryPartnerResponse,
    DeleteAdminUserResponse,
    DeliveryPartnerAvailability,
    UpdateAdminComplaint,
    UpdateAdminDeliveryPartner,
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

_USER_COLUMNS = "id, email, full_name, phone, account_type, is_active, created_at, updated_at"
_RESTAURANT_COLUMNS = """
    r.id, r.name, r.slug, r.locality, r.cuisine_tags_json, r.rating, r.rating_count,
    r.delivery_time_mins, r.cost_for_two, r.is_pure_veg, r.fssai_license, r.offer_text,
    r.is_open, r.commission_rate_pct, r.prep_sla_mins,
    (SELECT COUNT(*) FROM restaurant_memberships rm WHERE rm.restaurant_id = r.id) AS users_count,
    (SELECT COUNT(*) FROM restaurant_memberships rm WHERE rm.restaurant_id = r.id AND rm.membership_role = 'OWNER') AS owners_count,
    (SELECT COUNT(*) FROM restaurant_memberships rm WHERE rm.restaurant_id = r.id AND rm.membership_role = 'HANDLER') AS handlers_count
"""
_RESTAURANT_USER_COLUMNS = """
    u.id, u.email, u.full_name, u.phone, u.account_type, u.is_active, u.created_at, u.updated_at,
    rm.id AS membership_id, rm.restaurant_id, rm.membership_role, rm.station_label,
    rm.is_active AS membership_is_active
"""
_DELIVERY_PARTNER_COLUMNS = """
    dp.id AS partner_id, u.id AS user_id, dp.display_name, u.full_name, u.email, u.phone,
    dp.vehicle_label, dp.rating, dp.rating_count, dp.availability_status,
    u.is_active AS user_is_active, dp.is_active AS partner_is_active,
    dp.location_updated_at, u.created_at, u.updated_at,
    (SELECT COUNT(*) FROM orders o WHERE o.assigned_partner_id = dp.id
        AND o.status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY', 'PICKED_UP', 'ON_THE_WAY')) AS active_orders_count,
    (SELECT COUNT(*) FROM orders o WHERE o.assigned_partner_id = dp.id
        AND o.status = 'DELIVERED') AS completed_deliveries_count,
    (SELECT COALESCE(SUM(o.partner_payout_amount), 0) FROM orders o WHERE o.assigned_partner_id = dp.id
        AND o.status = 'DELIVERED') AS total_payout_earned,
    (SELECT COALESCE(SUM(o.tip_amount), 0) FROM orders o WHERE o.assigned_partner_id = dp.id
        AND o.status = 'DELIVERED') AS total_tips_earned
"""
_SLUG_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_STARTED_AT = monotonic()
_logger = logging.getLogger(__name__)


def _search_pattern(query: str) -> str:
    escaped = query.strip().lower().replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return f"%{escaped}%"


def _normalize_email(email: str) -> str:
    normalized = email.strip().lower()
    if "@" not in normalized:
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    local, _, domain = normalized.partition("@")
    if not local or not domain or "." not in domain or " " in normalized:
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    return normalized


def _generate_temporary_password() -> str:
    return f"Twg-{secrets.token_urlsafe(9)}9!"


def _slugify_restaurant_name(name: str) -> str:
    slug = _SLUG_NON_ALNUM_RE.sub("-", name.strip().lower()).strip("-")
    return (slug[:48].rstrip("-")) or "kitchen"


def _parse_cuisine_tags(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(item) for item in parsed if str(item).strip()]
    except (ValueError, TypeError):
        pass
    return []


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


def _admin_restaurant(row: Any) -> AdminRestaurant:
    data = dict(row)
    cuisine_raw = data.pop("cuisine_tags_json", "[]")
    data["cuisine_tags"] = _parse_cuisine_tags(cuisine_raw)
    data["is_pure_veg"] = bool(data["is_pure_veg"])
    data["is_open"] = bool(data["is_open"])
    return AdminRestaurant(**data)


def _admin_restaurant_user(row: Any) -> AdminRestaurantUser:
    data = dict(row)
    data["membership_is_active"] = bool(data["membership_is_active"])
    return AdminRestaurantUser(**data, is_admin=is_admin_user_id(data["id"]))


def _admin_delivery_partner(
    row: Any,
    window: dict[str, int] | None = None,
) -> AdminDeliveryPartner:
    return build_admin_delivery_partner_dto(row, window)


def _has_picked_up_deliveries(conn: Any, partner_id: str) -> bool:
    row = conn.execute(
        """
        SELECT 1 FROM orders
        WHERE assigned_partner_id = ?
          AND status IN ('PICKED_UP', 'ON_THE_WAY')
        LIMIT 1
        """,
        (partner_id,),
    ).fetchone()
    return row is not None


@router.get("/access", response_model=AdminAccess)
def get_admin_access(
    user: AuthenticatedUser = Depends(require_active_portal_session),
) -> AdminAccess:
    return AdminAccess(is_admin=is_admin_user_id(user.id))


@protected.get("/users", response_model=AdminPage[AdminUser])
def list_admin_users(
    q: SearchText = "",
    is_active: bool | None = None,
    account_type: AccountType | None = None,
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
    if account_type is not None:
        conditions.append("account_type = ?")
        params.append(account_type.value)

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


@protected.get("/users/{user_id}", response_model=AdminUser)
def get_admin_user(user_id: UUID) -> AdminUser:
    with get_connection() as conn:
        row = conn.execute(
            f"SELECT {_USER_COLUMNS} FROM users WHERE id = ?",
            (str(user_id),),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="User account not found.")
    return _admin_user(row)


@protected.post("/users", response_model=CreateAdminUserResponse, status_code=status.HTTP_201_CREATED)
def create_admin_user(
    payload: CreateAdminUser,
    admin: AuthenticatedUser = Depends(require_admin),
) -> CreateAdminUserResponse:
    email = _normalize_email(payload.email)
    full_name = payload.full_name.strip()
    if not full_name:
        raise HTTPException(status_code=422, detail="Full name cannot be blank.")
    phone = payload.phone.strip()
    temp_password = (
        payload.temporary_password
        if payload.temporary_password is not None
        else _generate_temporary_password()
    )
    now = datetime.now(timezone.utc).isoformat()
    user_id = str(uuid4())
    active = int(payload.is_active)

    with get_connection() as conn:
        existing = conn.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone()
        if existing is not None:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")

        restaurant_id = (payload.restaurant_id or "").strip() or None
        if payload.account_type == AccountType.RESTAURANT and restaurant_id:
            rest = conn.execute("SELECT id FROM restaurants WHERE id = ?", (restaurant_id,)).fetchone()
            if rest is None:
                raise HTTPException(status_code=404, detail="Selected restaurant was not found.")

        row = conn.execute(
            f"""
            INSERT INTO users (
                id, email, full_name, phone, password_hash, account_type,
                is_active, auth_provider, avatar_url, email_verified, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'PASSWORD', '', 1, ?, ?)
            RETURNING {_USER_COLUMNS}
            """,
            (
                user_id,
                email,
                full_name,
                phone,
                hash_password(temp_password),
                payload.account_type.value,
                active,
                now,
                now,
            ),
        ).fetchone()
        if payload.account_type in (AccountType.CUSTOMER, AccountType.DELIVERY_PARTNER):
            conn.execute(
                "INSERT INTO customer_profiles (user_id, updated_at) VALUES (?, ?)",
                (user_id, now),
            )

        if payload.account_type == AccountType.RESTAURANT and restaurant_id:
            default_station = (
                "Owner Desk"
                if payload.membership_role == RestaurantMembershipRole.OWNER
                else "General Kitchen"
            )
            station_label = payload.station_label.strip() or default_station
            conn.execute(
                """
                INSERT INTO restaurant_memberships (
                    id, user_id, restaurant_id, membership_role, station_label,
                    is_active, created_by_user_id, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"rm-{uuid4().hex[:12]}",
                    user_id,
                    restaurant_id,
                    payload.membership_role.value,
                    station_label,
                    active,
                    str(admin.id),
                    now,
                    now,
                ),
            )
        elif payload.account_type == AccountType.DELIVERY_PARTNER:
            vehicle_label = payload.vehicle_label.strip() or "Two-Wheeler"
            conn.execute(
                """
                INSERT INTO delivery_partner_directory (
                    id, user_id, display_name, vehicle_label, rating, rating_count,
                    availability_status, is_active
                )
                VALUES (?, ?, ?, ?, 4.8, 0, 'NOT_AVAILABLE', ?)
                """,
                (f"dp-{uuid4().hex[:10]}", user_id, full_name, vehicle_label, active),
            )

    invalidate_user_cache(user_id)
    if payload.account_type in (AccountType.RESTAURANT, AccountType.DELIVERY_PARTNER):
        invalidate_catalog_cache()
    return CreateAdminUserResponse(user=_admin_user(row), temporary_password=temp_password)


@protected.patch("/users/{user_id}", response_model=AdminUser)
def update_admin_user(user_id: UUID, payload: UpdateAdminUser) -> AdminUser:
    uid = str(user_id)
    if payload.is_active is False and is_admin_user_id(uid):
        raise HTTPException(status_code=409, detail="Administrator accounts cannot be deactivated here.")

    now = datetime.now(timezone.utc).isoformat()
    set_clauses: list[str] = []
    params: list[Any] = []

    with get_connection() as conn:
        current = conn.execute(
            f"SELECT {_USER_COLUMNS} FROM users WHERE id = ?",
            (uid,),
        ).fetchone()
        if current is None:
            raise HTTPException(status_code=404, detail="User account not found.")

        if payload.full_name is not None:
            full_name = payload.full_name.strip()
            if not full_name:
                raise HTTPException(status_code=422, detail="Full name cannot be blank.")
            set_clauses.append("full_name = ?")
            params.append(full_name)

        if payload.email is not None:
            email = _normalize_email(payload.email)
            existing = conn.execute(
                "SELECT id FROM users WHERE LOWER(email) = ? AND id <> ?",
                (email, uid),
            ).fetchone()
            if existing is not None:
                raise HTTPException(status_code=409, detail="An account with this email already exists.")
            set_clauses.append("email = ?")
            params.append(email)

        if payload.phone is not None:
            set_clauses.append("phone = ?")
            params.append(payload.phone.strip())

        if payload.is_active is not None:
            set_clauses.append("is_active = ?")
            params.append(int(payload.is_active))

        if payload.temporary_password is not None:
            set_clauses.append("password_hash = ?")
            params.append(hash_password(payload.temporary_password))

        set_clauses.append("updated_at = ?")
        params.append(now)
        params.append(uid)

        row = conn.execute(
            f"""
            UPDATE users
            SET {", ".join(set_clauses)}
            WHERE id = ?
            RETURNING {_USER_COLUMNS}
            """,
            tuple(params),
        ).fetchone()

        if current["account_type"] == AccountType.DELIVERY_PARTNER.value and payload.is_active is not None:
            conn.execute(
                "UPDATE delivery_partner_directory SET is_active = ? WHERE user_id = ?",
                (int(payload.is_active), uid),
            )
            if payload.is_active is False:
                conn.execute(
                    """
                    UPDATE delivery_partner_directory
                    SET availability_status = 'NOT_AVAILABLE'
                    WHERE user_id = ?
                      AND NOT EXISTS (
                          SELECT 1 FROM orders
                          WHERE assigned_partner_id = delivery_partner_directory.id
                            AND status IN ('PICKED_UP', 'ON_THE_WAY')
                      )
                    """,
                    (uid,),
                )

        if payload.is_active is False:
            revoke_user_sessions_in_transaction(
                conn, uid, revoked_at=now, reason="ACCOUNT_DEACTIVATED"
            )
        elif payload.temporary_password is not None:
            revoke_user_sessions_in_transaction(
                conn, uid, revoked_at=now, reason="PASSWORD_RESET"
            )

    invalidate_user_cache(uid)
    if current["account_type"] == AccountType.DELIVERY_PARTNER.value and payload.is_active is not None:
        invalidate_catalog_cache()
    return _admin_user(row)


@protected.delete("/users/{user_id}", response_model=DeleteAdminUserResponse)
def delete_admin_user(
    user_id: UUID,
    admin: AuthenticatedUser = Depends(require_admin),
) -> DeleteAdminUserResponse:
    uid = str(user_id)
    if uid == str(admin.id) or is_admin_user_id(uid):
        raise HTTPException(status_code=409, detail="Administrator accounts cannot be deleted here.")

    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        existing = conn.execute("SELECT id FROM users WHERE id = ?", (uid,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="User account not found.")

        revoke_user_sessions_in_transaction(
            conn, uid, revoked_at=now, reason="ACCOUNT_DELETED"
        )

        partner = conn.execute(
            "SELECT id FROM delivery_partner_directory WHERE user_id = ?",
            (uid,),
        ).fetchone()
        if partner is not None:
            partner_id = partner["id"]
            conn.execute(
                "UPDATE orders SET assigned_partner_id = NULL WHERE assigned_partner_id = ?",
                (partner_id,),
            )
            conn.execute(
                "UPDATE delivery_partner_notifications SET assigned_partner_id = NULL WHERE assigned_partner_id = ?",
                (partner_id,),
            )
            conn.execute("DELETE FROM delivery_partner_directory WHERE id = ?", (partner_id,))

        conn.execute("UPDATE orders SET handled_by_user_id = NULL WHERE handled_by_user_id = ?", (uid,))
        conn.execute(
            "UPDATE restaurant_memberships SET created_by_user_id = NULL WHERE created_by_user_id = ?",
            (uid,),
        )
        conn.execute(
            "UPDATE pickup_qr_keys SET generated_by_user_id = NULL WHERE generated_by_user_id = ?",
            (uid,),
        )
        conn.execute(
            "UPDATE restaurant_business_days SET opening_stock_by_user_id = NULL WHERE opening_stock_by_user_id = ?",
            (uid,),
        )
        conn.execute(
            "UPDATE restaurant_settlement_batches SET initiated_by_user_id = NULL WHERE initiated_by_user_id = ?",
            (uid,),
        )
        conn.execute(
            "UPDATE order_support_tickets SET filed_by_user_id = NULL WHERE filed_by_user_id = ?",
            (uid,),
        )
        conn.execute(
            "UPDATE order_support_tickets SET assigned_agent_id = NULL WHERE assigned_agent_id = ?",
            (uid,),
        )
        conn.execute(
            "UPDATE support_conversations SET assigned_agent_id = NULL WHERE assigned_agent_id = ?",
            (uid,),
        )
        conn.execute(
            "UPDATE support_conversations SET assigned_manager_id = NULL WHERE assigned_manager_id = ?",
            (uid,),
        )
        conn.execute(
            "UPDATE support_conversation_messages SET sender_user_id = NULL WHERE sender_user_id = ?",
            (uid,),
        )
        conn.execute(
            "UPDATE crm_legal_referrals SET created_by_manager_id = NULL WHERE created_by_manager_id = ?",
            (uid,),
        )
        conn.execute("DELETE FROM users WHERE id = ?", (uid,))

    invalidate_user_cache(uid)
    invalidate_catalog_cache()
    return DeleteAdminUserResponse(deleted=True, id=uid)


@protected.get("/restaurants", response_model=AdminPage[AdminRestaurant])
def list_admin_restaurants(
    q: SearchText = "",
    is_open: bool | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 20,
) -> AdminPage[AdminRestaurant]:
    conditions: list[str] = []
    params: list[Any] = []
    if q.strip():
        conditions.append(
            "(LOWER(r.name) LIKE ? ESCAPE '!' OR LOWER(r.locality) LIKE ? ESCAPE '!' "
            "OR LOWER(r.slug) LIKE ? ESCAPE '!' OR LOWER(r.id) LIKE ? ESCAPE '!' "
            "OR LOWER(r.cuisine_tags_json) LIKE ? ESCAPE '!')"
        )
        params.extend([_search_pattern(q)] * 5)
    if is_open is not None:
        conditions.append("r.is_open = ?")
        params.append(int(is_open))

    rows, total = _load_page(
        columns=_RESTAURANT_COLUMNS,
        source="restaurants r",
        conditions=conditions,
        params=params,
        order="LOWER(r.name) ASC, r.id",
        page=page,
        page_size=page_size,
    )
    return AdminPage(
        items=[_admin_restaurant(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@protected.get("/restaurants/{restaurant_id}", response_model=AdminRestaurant)
def get_admin_restaurant(restaurant_id: str) -> AdminRestaurant:
    with get_connection() as conn:
        row = conn.execute(
            f"SELECT {_RESTAURANT_COLUMNS} FROM restaurants r WHERE r.id = ?",
            (restaurant_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Restaurant not found.")
    return _admin_restaurant(row)


@protected.get("/restaurants/{restaurant_id}/users", response_model=AdminPage[AdminRestaurantUser])
def list_admin_restaurant_users(
    restaurant_id: str,
    q: SearchText = "",
    is_active: bool | None = None,
    role: RestaurantMembershipRole | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 20,
) -> AdminPage[AdminRestaurantUser]:
    with get_connection() as conn:
        rest = conn.execute("SELECT id FROM restaurants WHERE id = ?", (restaurant_id,)).fetchone()
    if rest is None:
        raise HTTPException(status_code=404, detail="Restaurant not found.")

    conditions: list[str] = ["rm.restaurant_id = ?"]
    params: list[Any] = [restaurant_id]
    if q.strip():
        conditions.append(
            "(LOWER(u.email) LIKE ? ESCAPE '!' OR LOWER(u.full_name) LIKE ? ESCAPE '!' "
            "OR LOWER(rm.station_label) LIKE ? ESCAPE '!' OR LOWER(u.id) LIKE ? ESCAPE '!')"
        )
        params.extend([_search_pattern(q)] * 4)
    if is_active is not None:
        conditions.append("u.is_active = ?")
        params.append(int(is_active))
    if role is not None:
        conditions.append("rm.membership_role = ?")
        params.append(role.value)

    rows, total = _load_page(
        columns=_RESTAURANT_USER_COLUMNS,
        source="restaurant_memberships rm JOIN users u ON u.id = rm.user_id",
        conditions=conditions,
        params=params,
        order="CASE WHEN rm.membership_role = 'OWNER' THEN 0 ELSE 1 END, u.created_at DESC, u.id",
        page=page,
        page_size=page_size,
    )
    return AdminPage(
        items=[_admin_restaurant_user(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@protected.post(
    "/restaurants",
    response_model=CreateAdminRestaurantWithOwnerResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_admin_restaurant_with_owner(
    payload: CreateAdminRestaurantWithOwner,
    admin: AuthenticatedUser = Depends(require_admin),
) -> CreateAdminRestaurantWithOwnerResponse:
    name = payload.name.strip()
    locality = payload.locality.strip()
    owner_full_name = payload.owner_full_name.strip()
    if len(name) < 2:
        raise HTTPException(status_code=422, detail="Restaurant name must be at least 2 characters.")
    if len(locality) < 2:
        raise HTTPException(status_code=422, detail="Locality must be at least 2 characters.")
    if not owner_full_name:
        raise HTTPException(status_code=422, detail="Owner full name cannot be blank.")

    owner_email = _normalize_email(payload.owner_email)
    owner_phone = payload.owner_phone.strip()
    cuisine_tags = [tag.strip() for tag in payload.cuisine_tags if tag and tag.strip()] or ["Indian"]
    fssai_license = payload.fssai_license.strip() or f"112{secrets.randbelow(10**11):011d}"
    offer_text = payload.offer_text.strip()
    temp_password = (
        payload.temporary_password
        if payload.temporary_password is not None
        else _generate_temporary_password()
    )
    now = datetime.now(timezone.utc).isoformat()
    owner_id = str(uuid4())
    membership_id = f"rm-{uuid4().hex[:12]}"

    with get_connection() as conn:
        existing_user = conn.execute(
            "SELECT id FROM users WHERE LOWER(email) = ?",
            (owner_email,),
        ).fetchone()
        if existing_user is not None:
            raise HTTPException(status_code=409, detail="An account with this owner email already exists.")

        base_slug = _slugify_restaurant_name(name)
        slug = base_slug
        restaurant_id = f"rest-{base_slug}"
        if conn.execute(
            "SELECT id FROM restaurants WHERE slug = ? OR id = ?",
            (slug, restaurant_id),
        ).fetchone():
            suffix = uuid4().hex[:6]
            slug = f"{base_slug}-{suffix}"
            restaurant_id = f"rest-{slug}"

        conn.execute(
            """
            INSERT INTO restaurants (
                id, name, slug, cuisine_tags_json, rating, rating_count,
                delivery_time_mins, cost_for_two, distance_base_km, lat, lng,
                locality, offer_text, is_pure_veg, fssai_license, hero_theme,
                image_url, is_open, credited_balance, commission_rate_pct, prep_sla_mins
            )
            VALUES (?, ?, ?, ?, 4.5, 0, ?, ?, 2.5, 12.9716, 77.6412, ?, ?, ?, ?, 'vermilion-tiffin', '', ?, 0, ?, ?)
            """,
            (
                restaurant_id,
                name,
                slug,
                json.dumps(cuisine_tags),
                payload.delivery_time_mins,
                payload.cost_for_two,
                locality,
                offer_text,
                int(payload.is_pure_veg),
                fssai_license,
                int(payload.is_open),
                payload.commission_rate_pct,
                payload.prep_sla_mins,
            ),
        )

        conn.execute(
            """
            INSERT INTO users (
                id, email, full_name, phone, password_hash, account_type,
                is_active, auth_provider, avatar_url, email_verified, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, 'RESTAURANT', 1, 'PASSWORD', '', 1, ?, ?)
            """,
            (
                owner_id,
                owner_email,
                owner_full_name,
                owner_phone,
                hash_password(temp_password),
                now,
                now,
            ),
        )
        conn.execute(
            "INSERT INTO customer_profiles (user_id, updated_at) VALUES (?, ?)",
            (owner_id, now),
        )
        conn.execute(
            """
            INSERT INTO restaurant_memberships (
                id, user_id, restaurant_id, membership_role, station_label,
                is_active, created_by_user_id, created_at, updated_at
            )
            VALUES (?, ?, ?, 'OWNER', 'Owner Desk', 1, ?, ?, ?)
            """,
            (membership_id, owner_id, restaurant_id, str(admin.id), now, now),
        )

        rest_row = conn.execute(
            f"SELECT {_RESTAURANT_COLUMNS} FROM restaurants r WHERE r.id = ?",
            (restaurant_id,),
        ).fetchone()
        owner_row = conn.execute(
            f"""
            SELECT {_RESTAURANT_USER_COLUMNS}
            FROM restaurant_memberships rm
            JOIN users u ON u.id = rm.user_id
            WHERE rm.id = ?
            """,
            (membership_id,),
        ).fetchone()

    invalidate_catalog_cache()
    invalidate_user_cache(owner_id)
    return CreateAdminRestaurantWithOwnerResponse(
        restaurant=_admin_restaurant(rest_row),
        owner=_admin_restaurant_user(owner_row),
        temporary_password=temp_password,
    )


@protected.get("/delivery-partners", response_model=AdminPage[AdminDeliveryPartner])
def list_admin_delivery_partners(
    q: SearchText = "",
    availability_status: DeliveryPartnerAvailability | None = None,
    is_active: bool | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 20,
) -> AdminPage[AdminDeliveryPartner]:
    conditions: list[str] = ["u.account_type = 'DELIVERY_PARTNER'"]
    params: list[Any] = []
    if q.strip():
        conditions.append(
            "(LOWER(u.full_name) LIKE ? ESCAPE '!' OR LOWER(dp.display_name) LIKE ? ESCAPE '!' "
            "OR LOWER(u.email) LIKE ? ESCAPE '!' OR LOWER(u.phone) LIKE ? ESCAPE '!' "
            "OR LOWER(dp.vehicle_label) LIKE ? ESCAPE '!' OR LOWER(dp.id) LIKE ? ESCAPE '!' "
            "OR LOWER(u.id) LIKE ? ESCAPE '!')"
        )
        params.extend([_search_pattern(q)] * 7)
    if availability_status is not None:
        conditions.append("dp.availability_status = ?")
        params.append(availability_status)
    if is_active is not None:
        if is_active:
            conditions.append("(u.is_active = 1 AND dp.is_active = 1)")
        else:
            conditions.append("(u.is_active = 0 OR dp.is_active = 0)")

    rows, total = _load_page(
        columns=_DELIVERY_PARTNER_COLUMNS,
        source="delivery_partner_directory dp JOIN users u ON u.id = dp.user_id",
        conditions=conditions,
        params=params,
        order="CASE dp.availability_status WHEN 'AVAILABLE' THEN 0 WHEN 'BUSY' THEN 1 ELSE 2 END, u.created_at DESC, dp.id",
        page=page,
        page_size=page_size,
    )
    partner_ids = [str(row["partner_id"]) for row in rows]
    with get_connection() as conn:
        windows = compute_partner_payout_windows(conn, partner_ids=partner_ids)
    return AdminPage(
        items=[_admin_delivery_partner(row, windows.get(str(row["partner_id"]))) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@protected.get("/delivery-partners/{partner_id}", response_model=AdminDeliveryPartner)
def get_admin_delivery_partner(partner_id: str) -> AdminDeliveryPartner:
    with get_connection() as conn:
        row = conn.execute(
            f"""
            SELECT {_DELIVERY_PARTNER_COLUMNS}
            FROM delivery_partner_directory dp
            JOIN users u ON u.id = dp.user_id
            WHERE dp.id = ?
            """,
            (partner_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Delivery partner not found.")
        windows = compute_partner_payout_windows(conn, partner_ids=[partner_id])
    return _admin_delivery_partner(row, windows.get(partner_id))


@protected.post(
    "/delivery-partners",
    response_model=CreateAdminDeliveryPartnerResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_admin_delivery_partner(
    payload: CreateAdminDeliveryPartner,
) -> CreateAdminDeliveryPartnerResponse:
    email = _normalize_email(payload.email)
    full_name = payload.full_name.strip()
    if not full_name:
        raise HTTPException(status_code=422, detail="Full name cannot be blank.")
    display_name = (payload.display_name if payload.display_name is not None else full_name).strip()
    if not display_name:
        raise HTTPException(status_code=422, detail="Display name cannot be blank.")
    vehicle_label = payload.vehicle_label.strip()
    if not vehicle_label:
        raise HTTPException(status_code=422, detail="Vehicle label cannot be blank.")
    phone = payload.phone.strip()
    temp_password = (
        payload.temporary_password
        if payload.temporary_password is not None
        else _generate_temporary_password()
    )
    now = datetime.now(timezone.utc).isoformat()
    user_id = str(uuid4())
    partner_id = f"dp-{uuid4().hex[:10]}"
    active = int(payload.is_active)
    availability = payload.availability_status if payload.is_active else "NOT_AVAILABLE"

    with get_connection() as conn:
        existing = conn.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone()
        if existing is not None:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")

        conn.execute(
            """
            INSERT INTO users (
                id, email, full_name, phone, password_hash, account_type,
                is_active, auth_provider, avatar_url, email_verified, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, 'DELIVERY_PARTNER', ?, 'PASSWORD', '', 1, ?, ?)
            """,
            (
                user_id,
                email,
                full_name,
                phone,
                hash_password(temp_password),
                active,
                now,
                now,
            ),
        )
        conn.execute(
            "INSERT INTO customer_profiles (user_id, updated_at) VALUES (?, ?)",
            (user_id, now),
        )
        conn.execute(
            """
            INSERT INTO delivery_partner_directory (
                id, user_id, display_name, vehicle_label, rating, rating_count,
                availability_status, is_active
            )
            VALUES (?, ?, ?, ?, 4.8, 0, ?, ?)
            """,
            (partner_id, user_id, display_name, vehicle_label, availability, active),
        )
        row = conn.execute(
            f"""
            SELECT {_DELIVERY_PARTNER_COLUMNS}
            FROM delivery_partner_directory dp
            JOIN users u ON u.id = dp.user_id
            WHERE dp.id = ?
            """,
            (partner_id,),
        ).fetchone()

    invalidate_user_cache(user_id)
    invalidate_catalog_cache()
    return CreateAdminDeliveryPartnerResponse(
        partner=_admin_delivery_partner(row),
        temporary_password=temp_password,
    )


@protected.patch("/delivery-partners/{partner_id}", response_model=AdminDeliveryPartner)
def update_admin_delivery_partner(
    partner_id: str,
    payload: UpdateAdminDeliveryPartner,
) -> AdminDeliveryPartner:
    now = datetime.now(timezone.utc).isoformat()
    user_sets: list[str] = []
    user_params: list[Any] = []
    partner_sets: list[str] = []
    partner_params: list[Any] = []

    with get_connection() as conn:
        current = conn.execute(
            """
            SELECT dp.id AS partner_id, dp.user_id, dp.is_active AS partner_is_active,
                   dp.availability_status, u.is_active AS user_is_active
            FROM delivery_partner_directory dp
            JOIN users u ON u.id = dp.user_id
            WHERE dp.id = ?
            """,
            (partner_id,),
        ).fetchone()
        if current is None:
            raise HTTPException(status_code=404, detail="Delivery partner not found.")

        uid = str(current["user_id"])
        if payload.is_active is False and is_admin_user_id(uid):
            raise HTTPException(status_code=409, detail="Administrator accounts cannot be deactivated here.")

        if payload.full_name is not None:
            full_name = payload.full_name.strip()
            if not full_name:
                raise HTTPException(status_code=422, detail="Full name cannot be blank.")
            user_sets.append("full_name = ?")
            user_params.append(full_name)

        if payload.display_name is not None:
            display_name = payload.display_name.strip()
            if not display_name:
                raise HTTPException(status_code=422, detail="Display name cannot be blank.")
            partner_sets.append("display_name = ?")
            partner_params.append(display_name)

        if payload.email is not None:
            email = _normalize_email(payload.email)
            existing = conn.execute(
                "SELECT id FROM users WHERE LOWER(email) = ? AND id <> ?",
                (email, uid),
            ).fetchone()
            if existing is not None:
                raise HTTPException(status_code=409, detail="An account with this email already exists.")
            user_sets.append("email = ?")
            user_params.append(email)

        if payload.phone is not None:
            user_sets.append("phone = ?")
            user_params.append(payload.phone.strip())

        if payload.vehicle_label is not None:
            vehicle_label = payload.vehicle_label.strip()
            if not vehicle_label:
                raise HTTPException(status_code=422, detail="Vehicle label cannot be blank.")
            partner_sets.append("vehicle_label = ?")
            partner_params.append(vehicle_label)

        has_picked_up = _has_picked_up_deliveries(conn, partner_id)
        target_active = (
            payload.is_active
            if payload.is_active is not None
            else (bool(current["user_is_active"]) and bool(current["partner_is_active"]))
        )

        if payload.availability_status is not None:
            if has_picked_up:
                raise HTTPException(
                    status_code=409,
                    detail="Cannot change availability while the partner has an active picked-up delivery.",
                )
            if payload.availability_status == "AVAILABLE" and not target_active:
                raise HTTPException(
                    status_code=409,
                    detail="Disabled delivery partners cannot be marked available.",
                )
            partner_sets.append("availability_status = ?")
            partner_params.append(payload.availability_status)

        if payload.is_active is not None:
            user_sets.append("is_active = ?")
            user_params.append(int(payload.is_active))
            partner_sets.append("is_active = ?")
            partner_params.append(int(payload.is_active))
            if payload.is_active is False and not has_picked_up and payload.availability_status is None:
                partner_sets.append("availability_status = ?")
                partner_params.append("NOT_AVAILABLE")

        if payload.temporary_password is not None:
            user_sets.append("password_hash = ?")
            user_params.append(hash_password(payload.temporary_password))

        user_sets.append("updated_at = ?")
        user_params.append(now)
        user_params.append(uid)
        conn.execute(
            f"UPDATE users SET {', '.join(user_sets)} WHERE id = ?",
            tuple(user_params),
        )

        if partner_sets:
            partner_params.append(partner_id)
            conn.execute(
                f"UPDATE delivery_partner_directory SET {', '.join(partner_sets)} WHERE id = ?",
                tuple(partner_params),
            )

        if payload.is_active is False:
            revoke_user_sessions_in_transaction(
                conn, uid, revoked_at=now, reason="ACCOUNT_DEACTIVATED"
            )
        elif payload.temporary_password is not None:
            revoke_user_sessions_in_transaction(
                conn, uid, revoked_at=now, reason="PASSWORD_RESET"
            )

        row = conn.execute(
            f"""
            SELECT {_DELIVERY_PARTNER_COLUMNS}
            FROM delivery_partner_directory dp
            JOIN users u ON u.id = dp.user_id
            WHERE dp.id = ?
            """,
            (partner_id,),
        ).fetchone()
        windows = compute_partner_payout_windows(conn, partner_ids=[partner_id])

    invalidate_user_cache(uid)
    invalidate_catalog_cache()
    return _admin_delivery_partner(row, windows.get(partner_id))


@protected.delete("/delivery-partners/{partner_id}", response_model=DeleteAdminDeliveryPartnerResponse)
def delete_admin_delivery_partner(
    partner_id: str,
    admin: AuthenticatedUser = Depends(require_admin),
) -> DeleteAdminDeliveryPartnerResponse:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        partner = conn.execute(
            "SELECT id, user_id FROM delivery_partner_directory WHERE id = ?",
            (partner_id,),
        ).fetchone()
        if partner is None:
            raise HTTPException(status_code=404, detail="Delivery partner not found.")

        uid = str(partner["user_id"])
        if uid == str(admin.id) or is_admin_user_id(uid):
            raise HTTPException(status_code=409, detail="Administrator accounts cannot be deleted here.")

        if _has_picked_up_deliveries(conn, partner_id):
            raise HTTPException(
                status_code=409,
                detail="Cannot delete a delivery partner with an active picked-up delivery.",
            )

        revoke_user_sessions_in_transaction(
            conn, uid, revoked_at=now, reason="ACCOUNT_DELETED"
        )
        conn.execute(
            "UPDATE orders SET assigned_partner_id = NULL WHERE assigned_partner_id = ?",
            (partner_id,),
        )
        conn.execute(
            "UPDATE delivery_partner_notifications SET assigned_partner_id = NULL WHERE assigned_partner_id = ?",
            (partner_id,),
        )
        conn.execute("UPDATE orders SET handled_by_user_id = NULL WHERE handled_by_user_id = ?", (uid,))
        conn.execute(
            "UPDATE restaurant_memberships SET created_by_user_id = NULL WHERE created_by_user_id = ?",
            (uid,),
        )
        conn.execute(
            "UPDATE pickup_qr_keys SET generated_by_user_id = NULL WHERE generated_by_user_id = ?",
            (uid,),
        )
        conn.execute(
            "UPDATE restaurant_business_days SET opening_stock_by_user_id = NULL WHERE opening_stock_by_user_id = ?",
            (uid,),
        )
        conn.execute(
            "UPDATE restaurant_settlement_batches SET initiated_by_user_id = NULL WHERE initiated_by_user_id = ?",
            (uid,),
        )
        conn.execute("DELETE FROM delivery_partner_directory WHERE id = ?", (partner_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (uid,))

    invalidate_user_cache(uid)
    invalidate_catalog_cache()
    return DeleteAdminDeliveryPartnerResponse(deleted=True, partner_id=partner_id, user_id=uid)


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
                    (SELECT COUNT(*) FROM delivery_partner_directory) AS delivery_partners_total,
                    (SELECT COUNT(*) FROM delivery_partner_directory dp
                     JOIN users u ON u.id = dp.user_id
                     WHERE u.is_active = 1 AND dp.is_active = 1
                       AND dp.availability_status = 'AVAILABLE') AS delivery_partners_available,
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


router.include_router(finance_router)
router.include_router(orders_router)
router.include_router(protected)
router.include_router(ai_router)
router.include_router(admin_mcp_tokens_router)
