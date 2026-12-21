from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.authorization import get_current_user
from app.core.permissions import AccountType, RestaurantMembershipRole, get_allowed_workspaces
from app.core.security import (
    AuthenticatedUser,
    create_access_token,
    hash_password,
    verify_password,
)
from app.database.db import get_connection
from app.modules.auth.schemas import (
    AuthTokenResponse,
    CurrentUserResponse,
    LoginRequest,
    PublicRegisterRequest,
    RestaurantMembershipSummary,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _load_restaurant_memberships(user_id: str) -> list[RestaurantMembershipSummary]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT rm.restaurant_id, r.name AS restaurant_name, rm.membership_role,
                   rm.station_label, r.is_open
            FROM restaurant_memberships rm
            JOIN restaurants r ON r.id = rm.restaurant_id
            WHERE rm.user_id = ? AND rm.is_active = 1
            ORDER BY rm.membership_role DESC, r.name ASC
            """,
            (user_id,),
        ).fetchall()
    return [
        RestaurantMembershipSummary(
            restaurant_id=row["restaurant_id"],
            restaurant_name=row["restaurant_name"],
            role=RestaurantMembershipRole(row["membership_role"]),
            station_label=row["station_label"],
            is_open=bool(row["is_open"]),
        )
        for row in rows
    ]


def _build_user_response(
    *, user_id: str, email: str, full_name: str, phone: str, account_type: AccountType
) -> CurrentUserResponse:
    memberships = (
        _load_restaurant_memberships(user_id)
        if account_type == AccountType.RESTAURANT
        else []
    )
    return CurrentUserResponse(
        id=user_id,
        email=email,
        full_name=full_name,
        phone=phone,
        account_type=account_type,
        allowed_workspaces=sorted(
            get_allowed_workspaces(account_type), key=lambda ws: ws.value
        ),
        restaurant_memberships=memberships,
    )


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(payload: PublicRegisterRequest) -> AuthTokenResponse:
    """Public registration ALWAYS creates a CUSTOMER account."""
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Please enter a valid email address.",
        )

    now = datetime.now(timezone.utc).isoformat()
    user_id = str(uuid4())
    full_name = payload.full_name.strip() or email.split("@")[0].replace(".", " ").title()
    phone = payload.phone.strip()

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE email = ?", (email,)
        ).fetchone()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )

        conn.execute(
            """
            INSERT INTO users (id, email, full_name, phone, password_hash, account_type, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'CUSTOMER', 1, ?, ?)
            """,
            (user_id, email, full_name, phone, hash_password(payload.password), now, now),
        )
        conn.execute(
            """
            INSERT INTO customer_profiles (user_id, diet_preference, allergens_json, spice_level, default_budget, favourite_restaurant_ids_json, updated_at)
            VALUES (?, 'ANY', '[]', 'MEDIUM', 450, '[]', ?)
            """,
            (user_id, now),
        )
        conn.execute(
            """
            INSERT INTO customer_addresses (id, user_id, label, line1, landmark, area, city, pincode, lat, lng, is_default, created_at)
            VALUES (?, ?, 'Home', '18, 12th Main Road, Indiranagar', 'Near ESI Hospital', 'Indiranagar', 'Bengaluru', '560038', 12.9716, 77.6412, 1, ?)
            """,
            (f"addr-{uuid4().hex[:10]}", user_id, now),
        )

    auth_user = AuthenticatedUser(
        id=UUID(user_id),
        email=email,
        account_type=AccountType.CUSTOMER,
        is_active=True,
    )
    return AuthTokenResponse(
        access_token=create_access_token(auth_user),
        user=_build_user_response(
            user_id=user_id,
            email=email,
            full_name=full_name,
            phone=phone,
            account_type=AccountType.CUSTOMER,
        ),
    )


@router.post("/login", response_model=AuthTokenResponse)
def login(payload: LoginRequest) -> AuthTokenResponse:
    email = payload.email.strip().lower()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT id, email, full_name, phone, password_hash, account_type, is_active
            FROM users WHERE email = ?
            """,
            (email,),
        ).fetchone()

    if row is None or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not row["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive.",
        )

    account_type = AccountType(row["account_type"])
    auth_user = AuthenticatedUser(
        id=UUID(row["id"]),
        email=row["email"],
        account_type=account_type,
        is_active=True,
    )
    return AuthTokenResponse(
        access_token=create_access_token(auth_user),
        user=_build_user_response(
            user_id=row["id"],
            email=row["email"],
            full_name=row["full_name"],
            phone=row["phone"],
            account_type=account_type,
        ),
    )


@router.get("/me", response_model=CurrentUserResponse)
def me(user: AuthenticatedUser = Depends(get_current_user)) -> CurrentUserResponse:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT full_name, phone FROM users WHERE id = ?", (str(user.id),)
        ).fetchone()
    return _build_user_response(
        user_id=str(user.id),
        email=user.email,
        full_name=row["full_name"] if row else "",
        phone=row["phone"] if row else "",
        account_type=user.account_type,
    )
