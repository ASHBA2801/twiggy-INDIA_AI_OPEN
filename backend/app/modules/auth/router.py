from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from urllib.parse import urlencode
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse

from app.core.authorization import get_current_user
from app.core.cache import (
    NO_STORE_HEADERS,
    app_cache,
    compute_etag,
    invalidate_catalog_cache,
    invalidate_user_cache,
)
from app.core.permissions import AccountType, RestaurantMembershipRole, get_allowed_workspaces
from app.core.security import (
    AuthenticatedUser,
    hash_password,
    verify_password,
)
from app.database.db import get_connection
from app.modules.auth.google_oauth import (
    GoogleAuthError,
    GoogleAuthNotConfiguredError,
    GoogleIdentity,
    build_google_authorize_url,
    consume_one_time_exchange_payload,
    create_oauth_state,
    exchange_google_auth_code,
    get_google_client_id,
    get_google_redirect_uri,
    is_google_login_configured,
    is_google_redirect_oauth_configured,
    sanitize_relative_redirect,
    store_one_time_exchange_payload,
    verify_google_id_token,
    verify_oauth_state,
)
from app.modules.auth.schemas import (
    AuthProvidersResponse,
    AuthTokenResponse,
    CurrentUserResponse,
    DeliveryPartnerRegisterRequest,
    GoogleExchangeRequest,
    GoogleLoginRequest,
    LoginRequest,
    LogoutAllRequest,
    LogoutAllResponse,
    LogoutResponse,
    PublicRegisterRequest,
    RestaurantMembershipSummary,
    RestaurantOwnerRegisterRequest,
    SessionInfoResponse,
)
from app.modules.auth.sessions import (
    create_session,
    get_session_idle_timeout_seconds,
    get_session_info,
    get_session_ttl_seconds,
    list_user_sessions,
    refresh_session,
    revoke_all_user_sessions,
    revoke_session,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_GOOGLE_ONLY_PASSWORD_MARKER = "google_oauth_only"


def _apply_no_store(response: Response) -> None:
    for key, value in NO_STORE_HEADERS.items():
        response.headers[key] = value


def _extract_client_meta(request: Request) -> tuple[str, str]:
    user_agent = (request.headers.get("user-agent") or "")[:240]
    forwarded_for = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    ip_address = forwarded_for or (request.client.host if request.client else "")
    return user_agent, ip_address[:64]


def _resolve_public_origin(request: Request) -> str:
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
    forwarded_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
    if forwarded_host:
        scheme = forwarded_proto or request.url.scheme or "https"
        return f"{scheme}://{forwarded_host}".rstrip("/")
    return str(request.base_url).rstrip("/")


def _load_restaurant_memberships(user_id: str) -> list[RestaurantMembershipSummary]:
    hit, cached = app_cache.get("user_memberships", user_id)
    if hit and cached is not None:
        return [RestaurantMembershipSummary(**item) for item in cached]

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
    memberships = [
        RestaurantMembershipSummary(
            restaurant_id=row["restaurant_id"],
            restaurant_name=row["restaurant_name"],
            role=RestaurantMembershipRole(row["membership_role"]),
            station_label=row["station_label"],
            is_open=bool(row["is_open"]),
        )
        for row in rows
    ]
    app_cache.set(
        "user_memberships",
        user_id,
        [m.model_dump(mode="json") for m in memberships],
        ttl_seconds=45,
        tags={f"user:{user_id}", "catalog"},
    )
    return memberships


def _build_user_response(
    *,
    user_id: str,
    email: str,
    full_name: str,
    phone: str,
    account_type: AccountType,
    auth_provider: str = "PASSWORD",
    avatar_url: str = "",
    email_verified: bool = False,
    session_info: dict | None = None,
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
        auth_provider=auth_provider or "PASSWORD",
        avatar_url=avatar_url or "",
        email_verified=bool(email_verified),
        allowed_workspaces=sorted(
            get_allowed_workspaces(account_type), key=lambda ws: ws.value
        ),
        restaurant_memberships=memberships,
        session=SessionInfoResponse(**session_info) if session_info else None,
    )


def _authenticate_google_identity(
    identity: GoogleIdentity,
    *,
    user_agent: str,
    ip_address: str,
) -> AuthTokenResponse:
    """Resolve, link, or create (CUSTOMER-only) an account for a verified Google identity."""
    now = datetime.now(timezone.utc).isoformat()

    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT id, email, full_name, phone, password_hash, account_type, is_active,
                   google_sub, auth_provider, avatar_url, email_verified
            FROM users WHERE google_sub = ?
            """,
            (identity.sub,),
        ).fetchone()

        if row is None:
            row = conn.execute(
                """
                SELECT id, email, full_name, phone, password_hash, account_type, is_active,
                       google_sub, auth_provider, avatar_url, email_verified
                FROM users WHERE email = ?
                """,
                (identity.email,),
            ).fetchone()

        if row is not None:
            if not row["is_active"]:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Account is inactive.",
                )
            existing_sub = row["google_sub"]
            if existing_sub and str(existing_sub) != identity.sub:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This email address is already linked to another Google account.",
                )

            has_password = str(row["password_hash"] or "").startswith("pbkdf2_sha256$")
            new_provider = "HYBRID" if has_password else "GOOGLE"
            new_full_name = str(row["full_name"] or "").strip() or identity.full_name
            new_avatar = identity.avatar_url or str(row["avatar_url"] or "")
            conn.execute(
                """
                UPDATE users
                SET google_sub = ?, auth_provider = ?, avatar_url = ?, email_verified = 1,
                    full_name = ?, updated_at = ?
                WHERE id = ?
                """,
                (identity.sub, new_provider, new_avatar, new_full_name, now, row["id"]),
            )
            user_id = str(row["id"])
            email = str(row["email"])
            phone = str(row["phone"] or "")
            account_type = AccountType(row["account_type"])
            auth_provider = new_provider
            full_name = new_full_name
            avatar_url = new_avatar
        else:
            # Brand-new public Google registration ALWAYS creates a CUSTOMER account only.
            user_id = str(uuid4())
            email = identity.email
            full_name = identity.full_name
            phone = ""
            account_type = AccountType.CUSTOMER
            auth_provider = "GOOGLE"
            avatar_url = identity.avatar_url

            conn.execute(
                """
                INSERT INTO users (
                    id, email, full_name, phone, password_hash, account_type, is_active,
                    google_sub, auth_provider, avatar_url, email_verified, created_at, updated_at
                )
                VALUES (?, ?, ?, '', ?, 'CUSTOMER', 1, ?, 'GOOGLE', ?, 1, ?, ?)
                """,
                (
                    user_id,
                    email,
                    full_name,
                    _GOOGLE_ONLY_PASSWORD_MARKER,
                    identity.sub,
                    avatar_url,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO customer_profiles (
                    user_id, diet_preference, allergens_json, allergen_ingredients_json,
                    spice_level, default_budget, favourite_restaurant_ids_json, updated_at
                )
                VALUES (?, 'ANY', '[]', '[]', 'MEDIUM', 450, '[]', ?)
                """,
                (user_id, now),
            )
            conn.execute(
                """
                INSERT INTO customer_addresses (
                    id, user_id, label, line1, landmark, area, city, pincode, lat, lng, is_default, created_at
                )
                VALUES (?, ?, 'Home', '18, 12th Main Road, Indiranagar', 'Near ESI Hospital', 'Indiranagar', 'Bengaluru', '560038', 12.9716, 77.6412, 1, ?)
                """,
                (f"addr-{uuid4().hex[:10]}", user_id, now),
            )

    auth_user = AuthenticatedUser(
        id=UUID(user_id),
        email=email,
        account_type=account_type,
        is_active=True,
    )
    access_token, session_info = create_session(
        auth_user,
        auth_method="GOOGLE",
        user_agent=user_agent,
        ip_address=ip_address,
    )
    invalidate_user_cache(user_id)
    return AuthTokenResponse(
        access_token=access_token,
        session=SessionInfoResponse(**session_info),
        user=_build_user_response(
            user_id=user_id,
            email=email,
            full_name=full_name,
            phone=phone,
            account_type=account_type,
            auth_provider=auth_provider,
            avatar_url=avatar_url,
            email_verified=True,
            session_info=session_info,
        ),
    )


@router.get("/providers", response_model=AuthProvidersResponse)
def get_auth_providers(request: Request, response: Response):
    """Public, non-sensitive login provider capabilities & session policy metadata."""
    client_id = get_google_client_id()
    demo_pw = os.getenv("TWIGGY_DEMO_PASSWORD", "").strip()
    demo_credentials_enabled = (not demo_pw) or (demo_pw == "TwiggyPass123!")
    payload = AuthProvidersResponse(
        password_enabled=True,
        google_enabled=is_google_login_configured(),
        google_client_id=client_id or None,
        google_oauth_redirect_enabled=is_google_redirect_oauth_configured(),
        demo_credentials_enabled=demo_credentials_enabled,
        session_ttl_seconds=get_session_ttl_seconds(),
        idle_timeout_seconds=get_session_idle_timeout_seconds(),
    )
    etag = compute_etag(payload.model_dump())
    response.headers["Cache-Control"] = "public, max-age=60"
    response.headers["ETag"] = etag
    if request.headers.get("if-none-match") == etag:
        return Response(
            status_code=status.HTTP_304_NOT_MODIFIED,
            headers={"Cache-Control": "public, max-age=60", "ETag": etag},
        )
    return payload


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    payload: PublicRegisterRequest,
    request: Request,
    response: Response,
) -> AuthTokenResponse:
    """Public registration ALWAYS creates a CUSTOMER account."""
    _apply_no_store(response)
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
            INSERT INTO users (
                id, email, full_name, phone, password_hash, account_type, is_active,
                auth_provider, avatar_url, email_verified, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, 'CUSTOMER', 1, 'PASSWORD', '', 0, ?, ?)
            """,
            (user_id, email, full_name, phone, hash_password(payload.password), now, now),
        )
        conn.execute(
            """
            INSERT INTO customer_profiles (
                user_id, diet_preference, allergens_json, allergen_ingredients_json,
                spice_level, default_budget, favourite_restaurant_ids_json, updated_at
            )
            VALUES (?, 'ANY', '[]', '[]', 'MEDIUM', 450, '[]', ?)
            """,
            (user_id, now),
        )
        conn.execute(
            """
            INSERT INTO customer_addresses (
                id, user_id, label, line1, landmark, area, city, pincode, lat, lng, is_default, created_at
            )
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
    user_agent, ip_address = _extract_client_meta(request)
    access_token, session_info = create_session(
        auth_user,
        auth_method="PASSWORD",
        user_agent=user_agent,
        ip_address=ip_address,
    )
    return AuthTokenResponse(
        access_token=access_token,
        session=SessionInfoResponse(**session_info),
        user=_build_user_response(
            user_id=user_id,
            email=email,
            full_name=full_name,
            phone=phone,
            account_type=AccountType.CUSTOMER,
            auth_provider="PASSWORD",
            avatar_url="",
            email_verified=False,
            session_info=session_info,
        ),
    )


def _slugify_restaurant_name(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug[:48] or f"kitchen-{uuid4().hex[:6]}"


@router.post(
    "/register/delivery-partner",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_delivery_partner(
    payload: DeliveryPartnerRegisterRequest,
    request: Request,
    response: Response,
) -> AuthTokenResponse:
    """Dedicated registration endpoint creating a DELIVERY_PARTNER account and directory profile."""
    _apply_no_store(response)
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Please enter a valid email address.",
        )
    full_name = payload.full_name.strip()
    phone = payload.phone.strip()
    vehicle_label = payload.vehicle_label.strip()
    display_name = payload.display_name.strip() or full_name
    if not full_name or not phone or not vehicle_label:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Full name, phone number, and vehicle details are required.",
        )

    now = datetime.now(timezone.utc).isoformat()
    user_id = str(uuid4())
    partner_id = f"dp-{uuid4().hex[:8]}"

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE LOWER(email) = ?", (email,)
        ).fetchone()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )

        conn.execute(
            """
            INSERT INTO users (
                id, email, full_name, phone, password_hash, account_type, is_active,
                auth_provider, avatar_url, email_verified, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, 'DELIVERY_PARTNER', 1, 'PASSWORD', '', 0, ?, ?)
            """,
            (user_id, email, full_name, phone, hash_password(payload.password), now, now),
        )
        conn.execute(
            """
            INSERT INTO customer_profiles (
                user_id, diet_preference, allergens_json, allergen_ingredients_json,
                spice_level, default_budget, favourite_restaurant_ids_json, updated_at
            )
            VALUES (?, 'ANY', '[]', '[]', 'MEDIUM', 450, '[]', ?)
            """,
            (user_id, now),
        )
        conn.execute(
            """
            INSERT INTO delivery_partner_directory (
                id, user_id, display_name, vehicle_label, rating, rating_count,
                availability_status, current_lat, current_lng, location_updated_at, is_active
            )
            VALUES (?, ?, ?, ?, 5.0, 0, 'AVAILABLE', 12.9716, 77.6412, ?, 1)
            """,
            (partner_id, user_id, display_name, vehicle_label, now),
        )

    invalidate_catalog_cache()
    auth_user = AuthenticatedUser(
        id=UUID(user_id),
        email=email,
        account_type=AccountType.DELIVERY_PARTNER,
        is_active=True,
    )
    user_agent, ip_address = _extract_client_meta(request)
    access_token, session_info = create_session(
        auth_user,
        auth_method="PASSWORD",
        user_agent=user_agent,
        ip_address=ip_address,
    )
    return AuthTokenResponse(
        access_token=access_token,
        session=SessionInfoResponse(**session_info),
        user=_build_user_response(
            user_id=user_id,
            email=email,
            full_name=full_name,
            phone=phone,
            account_type=AccountType.DELIVERY_PARTNER,
            auth_provider="PASSWORD",
            avatar_url="",
            email_verified=False,
            session_info=session_info,
        ),
    )


@router.post(
    "/register/restaurant-owner",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_restaurant_owner(
    payload: RestaurantOwnerRegisterRequest,
    request: Request,
    response: Response,
) -> AuthTokenResponse:
    """Dedicated registration endpoint creating a RESTAURANT OWNER account and restaurant."""
    _apply_no_store(response)
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Please enter a valid email address.",
        )
    full_name = payload.full_name.strip()
    phone = payload.phone.strip()
    restaurant_name = payload.restaurant_name.strip()
    locality = payload.locality.strip()
    fssai_license = payload.fssai_license.strip() or f"FSSAI-{uuid4().hex[:10].upper()}"
    cuisine_tags = [tag.strip() for tag in payload.cuisine_tags if tag.strip()][:8]
    if not cuisine_tags:
        cuisine_tags = ["South Indian"] if payload.is_pure_veg else ["Indian"]

    if not full_name or not phone or not restaurant_name or not locality:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Owner name, phone, restaurant name, and locality are required.",
        )

    now = datetime.now(timezone.utc).isoformat()
    user_id = str(uuid4())
    membership_id = str(uuid4())
    base_slug = _slugify_restaurant_name(restaurant_name)

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE LOWER(email) = ?", (email,)
        ).fetchone()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )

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
            VALUES (?, ?, ?, ?, 4.5, 0, 30, ?, 2.5, 12.9716, 77.6412, ?, '', ?, ?, 'vermilion-tiffin', '', 1, 0, 18.0, 20)
            """,
            (
                restaurant_id,
                restaurant_name,
                slug,
                json.dumps(cuisine_tags),
                payload.cost_for_two,
                locality,
                int(payload.is_pure_veg),
                fssai_license,
            ),
        )
        conn.execute(
            """
            INSERT INTO users (
                id, email, full_name, phone, password_hash, account_type, is_active,
                auth_provider, avatar_url, email_verified, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, 'RESTAURANT', 1, 'PASSWORD', '', 0, ?, ?)
            """,
            (user_id, email, full_name, phone, hash_password(payload.password), now, now),
        )
        conn.execute(
            """
            INSERT INTO restaurant_memberships (
                id, user_id, restaurant_id, membership_role, station_label,
                is_active, created_by_user_id, created_at, updated_at
            )
            VALUES (?, ?, ?, 'OWNER', 'Owner Desk', 1, ?, ?, ?)
            """,
            (membership_id, user_id, restaurant_id, user_id, now, now),
        )

    invalidate_catalog_cache()
    invalidate_user_cache(user_id)
    auth_user = AuthenticatedUser(
        id=UUID(user_id),
        email=email,
        account_type=AccountType.RESTAURANT,
        is_active=True,
    )
    user_agent, ip_address = _extract_client_meta(request)
    access_token, session_info = create_session(
        auth_user,
        auth_method="PASSWORD",
        user_agent=user_agent,
        ip_address=ip_address,
    )
    return AuthTokenResponse(
        access_token=access_token,
        session=SessionInfoResponse(**session_info),
        user=_build_user_response(
            user_id=user_id,
            email=email,
            full_name=full_name,
            phone=phone,
            account_type=AccountType.RESTAURANT,
            auth_provider="PASSWORD",
            avatar_url="",
            email_verified=False,
            session_info=session_info,
        ),
    )


@router.post("/login", response_model=AuthTokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
) -> AuthTokenResponse:
    _apply_no_store(response)
    email = payload.email.strip().lower()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT id, email, full_name, phone, password_hash, account_type, is_active,
                   auth_provider, avatar_url, email_verified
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
    user_agent, ip_address = _extract_client_meta(request)
    access_token, session_info = create_session(
        auth_user,
        auth_method="PASSWORD",
        user_agent=user_agent,
        ip_address=ip_address,
    )
    return AuthTokenResponse(
        access_token=access_token,
        session=SessionInfoResponse(**session_info),
        user=_build_user_response(
            user_id=row["id"],
            email=row["email"],
            full_name=row["full_name"],
            phone=row["phone"],
            account_type=account_type,
            auth_provider=str(row["auth_provider"] or "PASSWORD"),
            avatar_url=str(row["avatar_url"] or ""),
            email_verified=bool(row["email_verified"]),
            session_info=session_info,
        ),
    )


@router.post("/google", response_model=AuthTokenResponse)
def login_with_google(
    payload: GoogleLoginRequest,
    request: Request,
    response: Response,
) -> AuthTokenResponse:
    """Authenticate using a verified Google Identity Services ID token."""
    _apply_no_store(response)
    try:
        identity = verify_google_id_token(payload.credential)
    except GoogleAuthNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except GoogleAuthError as exc:
        status_code = (
            status.HTTP_403_FORBIDDEN
            if "verified" in str(exc).lower()
            else status.HTTP_401_UNAUTHORIZED
        )
        raise HTTPException(
            status_code=status_code,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"} if status_code == 401 else None,
        ) from exc

    user_agent, ip_address = _extract_client_meta(request)
    return _authenticate_google_identity(
        identity,
        user_agent=user_agent,
        ip_address=ip_address,
    )


@router.get("/google/start")
def start_google_oauth_redirect(
    request: Request,
    redirect_to: str = Query(default="/login"),
) -> RedirectResponse:
    """Optional OAuth 2.0 Authorization Code redirect start (requires GOOGLE_CLIENT_SECRET)."""
    redirect_uri = get_google_redirect_uri() or (
        f"{_resolve_public_origin(request)}/api/auth/google/callback"
    )
    try:
        state = create_oauth_state(redirect_to=redirect_to)
        auth_url = build_google_authorize_url(redirect_uri=redirect_uri, state=state)
    except GoogleAuthNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND, headers=NO_STORE_HEADERS)


@router.get("/google/callback")
def handle_google_oauth_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
) -> RedirectResponse:
    """OAuth 2.0 redirect callback returning a 60s single-use exchange code (never an access token)."""
    target_path = "/login"
    if state:
        try:
            state_payload = verify_oauth_state(state)
            target_path = sanitize_relative_redirect(
                str(state_payload.get("redirect_to") or "/login")
            )
        except GoogleAuthError as exc:
            qs = urlencode({"google_error": str(exc)})
            return RedirectResponse(
                url=f"{target_path}?{qs}",
                status_code=status.HTTP_302_FOUND,
                headers=NO_STORE_HEADERS,
            )
    else:
        qs = urlencode({"google_error": "Missing OAuth state parameter."})
        return RedirectResponse(
            url=f"{target_path}?{qs}",
            status_code=status.HTTP_302_FOUND,
            headers=NO_STORE_HEADERS,
        )

    if error:
        qs = urlencode({"google_error": f"Google sign-in was cancelled or denied ({error})."})
        return RedirectResponse(
            url=f"{target_path}?{qs}",
            status_code=status.HTTP_302_FOUND,
            headers=NO_STORE_HEADERS,
        )

    redirect_uri = get_google_redirect_uri() or (
        f"{_resolve_public_origin(request)}/api/auth/google/callback"
    )
    try:
        identity = exchange_google_auth_code(code or "", redirect_uri=redirect_uri)
        user_agent, ip_address = _extract_client_meta(request)
        auth_resp = _authenticate_google_identity(
            identity,
            user_agent=user_agent,
            ip_address=ip_address,
        )
    except (GoogleAuthNotConfiguredError, GoogleAuthError, HTTPException) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
        qs = urlencode({"google_error": str(detail)})
        return RedirectResponse(
            url=f"{target_path}?{qs}",
            status_code=status.HTTP_302_FOUND,
            headers=NO_STORE_HEADERS,
        )

    one_time_code = store_one_time_exchange_payload(auth_resp.model_dump(mode="json"))
    qs = urlencode({"google_code": one_time_code})
    return RedirectResponse(
        url=f"{target_path}?{qs}",
        status_code=status.HTTP_302_FOUND,
        headers=NO_STORE_HEADERS,
    )


@router.post("/google/exchange", response_model=AuthTokenResponse)
def exchange_google_one_time_code(
    payload: GoogleExchangeRequest,
    response: Response,
) -> AuthTokenResponse:
    """Exchange a single-use 60-second OAuth callback code for a Twiggy session token."""
    _apply_no_store(response)
    stored = consume_one_time_exchange_payload(payload.code)
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google sign-in code is invalid, expired, or already used. Please try again.",
        )
    return AuthTokenResponse(**stored)


@router.get("/me", response_model=CurrentUserResponse)
def me(
    response: Response,
    user: AuthenticatedUser = Depends(get_current_user),
) -> CurrentUserResponse:
    _apply_no_store(response)
    with get_connection() as conn:
        row = conn.execute(
            "SELECT full_name, phone, auth_provider, avatar_url, email_verified FROM users WHERE id = ?",
            (str(user.id),),
        ).fetchone()
    session_info = (
        get_session_info(user.session_id, str(user.id)) if user.session_id else None
    )
    return _build_user_response(
        user_id=str(user.id),
        email=user.email,
        full_name=row["full_name"] if row else "",
        phone=row["phone"] if row else "",
        account_type=user.account_type,
        auth_provider=str(row["auth_provider"] or "PASSWORD") if row else "PASSWORD",
        avatar_url=str(row["avatar_url"] or "") if row else "",
        email_verified=bool(row["email_verified"]) if row else False,
        session_info=session_info,
    )


@router.post("/session/refresh", response_model=AuthTokenResponse)
def refresh_current_session(
    request: Request,
    response: Response,
    user: AuthenticatedUser = Depends(get_current_user),
) -> AuthTokenResponse:
    """Extend session expiry and rotate the active bearer token."""
    _apply_no_store(response)
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive.",
        )
    user_agent, ip_address = _extract_client_meta(request)
    if user.session_id:
        new_token, session_info = refresh_session(
            user.session_id,
            user,
            user_agent=user_agent,
            ip_address=ip_address,
        )
    else:
        new_token, session_info = create_session(
            user,
            auth_method="PASSWORD",
            user_agent=user_agent,
            ip_address=ip_address,
        )

    with get_connection() as conn:
        row = conn.execute(
            "SELECT full_name, phone, auth_provider, avatar_url, email_verified FROM users WHERE id = ?",
            (str(user.id),),
        ).fetchone()
    return AuthTokenResponse(
        access_token=new_token,
        session=SessionInfoResponse(**session_info),
        user=_build_user_response(
            user_id=str(user.id),
            email=user.email,
            full_name=row["full_name"] if row else "",
            phone=row["phone"] if row else "",
            account_type=user.account_type,
            auth_provider=str(row["auth_provider"] or "PASSWORD") if row else "PASSWORD",
            avatar_url=str(row["avatar_url"] or "") if row else "",
            email_verified=bool(row["email_verified"]) if row else False,
            session_info=session_info,
        ),
    )


@router.post("/logout", response_model=LogoutResponse)
def logout_current_session(
    response: Response,
    user: AuthenticatedUser = Depends(get_current_user),
) -> LogoutResponse:
    """Revoke the current server session and clear this user's cached state."""
    _apply_no_store(response)
    if user.session_id:
        revoke_session(user.session_id, owner_user_id=str(user.id), reason="LOGOUT")
    cleared = invalidate_user_cache(str(user.id))
    return LogoutResponse(
        logged_out=True,
        session_id=user.session_id,
        cleared_cache_entries=cleared,
    )


@router.post("/logout-all", response_model=LogoutAllResponse)
def logout_all_sessions(
    response: Response,
    payload: LogoutAllRequest | None = None,
    user: AuthenticatedUser = Depends(get_current_user),
) -> LogoutAllResponse:
    """Revoke all active sessions for the signed-in user (optionally keeping current)."""
    _apply_no_store(response)
    keep_current = bool(payload.keep_current) if payload is not None else False
    revoked_count = revoke_all_user_sessions(
        str(user.id),
        keep_session_id=user.session_id if keep_current else None,
        reason="LOGOUT_ALL",
    )
    cleared = invalidate_user_cache(str(user.id)) if not keep_current else 0
    return LogoutAllResponse(
        revoked_count=revoked_count,
        kept_current=keep_current,
        cleared_cache_entries=cleared,
    )


@router.get("/sessions", response_model=list[SessionInfoResponse])
def get_active_sessions(
    response: Response,
    user: AuthenticatedUser = Depends(get_current_user),
) -> list[SessionInfoResponse]:
    """List active sessions belonging strictly to the signed-in user."""
    _apply_no_store(response)
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive.",
        )
    sessions = list_user_sessions(str(user.id), current_session_id=user.session_id)
    return [SessionInfoResponse(**s) for s in sessions]


@router.delete("/sessions/{session_id}", response_model=SessionInfoResponse)
def revoke_specific_session(
    session_id: str,
    response: Response,
    user: AuthenticatedUser = Depends(get_current_user),
) -> SessionInfoResponse:
    """Revoke one of the signed-in user's own sessions (`403` for another user's session)."""
    _apply_no_store(response)
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive.",
        )
    revoked = revoke_session(
        session_id,
        owner_user_id=str(user.id),
        reason="USER_REVOKED",
    )
    return SessionInfoResponse(**revoked)
