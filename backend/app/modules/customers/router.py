from __future__ import annotations

import json
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.authorization import require_permission
from app.core.cache import invalidate_user_cache
from app.core.permissions import Permission
from app.core.security import AuthenticatedUser
from app.database.db import get_connection
from app.modules.customers.allergens import normalize_string_list

router = APIRouter(prefix="/customer", tags=["customer-profile"])


class CustomerProfileResponse(BaseModel):
    user_id: str
    email: str
    full_name: str
    phone: str
    diet_preference: str
    allergens: list[str]
    allergen_ingredients: list[str] = []
    spice_level: str
    default_budget: int
    favourite_restaurant_ids: list[str]


class UpdateCustomerProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    diet_preference: str | None = Field(
        default=None, pattern="^(ANY|VEG|VEGAN|HIGH_PROTEIN|EGGETARIAN)$"
    )
    allergens: list[str] | None = None
    allergen_ingredients: list[str] | None = None
    spice_level: str | None = Field(default=None, pattern="^(MILD|MEDIUM|HOT)$")
    default_budget: int | None = Field(default=None, ge=100, le=5000)
    toggle_favourite_restaurant_id: str | None = None


class AddressResponse(BaseModel):
    id: str
    label: str
    line1: str
    landmark: str
    area: str
    city: str
    pincode: str
    lat: float
    lng: float
    is_default: bool


class CreateAddressRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=40)
    line1: str = Field(min_length=3, max_length=200)
    landmark: str = Field(default="", max_length=120)
    area: str = Field(min_length=2, max_length=100)
    city: str = Field(default="Bengaluru", min_length=2, max_length=80)
    pincode: str = Field(default="560038", min_length=4, max_length=12)
    lat: float = 12.9716
    lng: float = 77.6412
    is_default: bool = False


class UpdateAddressRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, min_length=1, max_length=40)
    line1: str | None = Field(default=None, min_length=3, max_length=200)
    landmark: str | None = Field(default=None, max_length=120)
    area: str | None = Field(default=None, min_length=2, max_length=100)
    city: str | None = Field(default=None, min_length=2, max_length=80)
    pincode: str | None = Field(default=None, min_length=4, max_length=12)
    is_default: bool | None = None


def _read_profile(user: AuthenticatedUser) -> CustomerProfileResponse:
    with get_connection() as conn:
        user_row = conn.execute(
            "SELECT email, full_name, phone FROM users WHERE id = ?", (str(user.id),)
        ).fetchone()
        prof = conn.execute(
            "SELECT * FROM customer_profiles WHERE user_id = ?", (str(user.id),)
        ).fetchone()
        if prof is None:
            now = datetime.now(timezone.utc).isoformat()
            conn.execute(
                """
                INSERT INTO customer_profiles (user_id, diet_preference, allergens_json, allergen_ingredients_json, spice_level, default_budget, favourite_restaurant_ids_json, updated_at)
                VALUES (?, 'ANY', '[]', '[]', 'MEDIUM', 450, '[]', ?)
                """,
                (str(user.id), now),
            )
            prof = conn.execute(
                "SELECT * FROM customer_profiles WHERE user_id = ?", (str(user.id),)
            ).fetchone()

    allergen_ingredients_raw = (
        prof["allergen_ingredients_json"]
        if "allergen_ingredients_json" in prof.keys() and prof["allergen_ingredients_json"]
        else "[]"
    )

    return CustomerProfileResponse(
        user_id=str(user.id),
        email=user_row["email"] if user_row else user.email,
        full_name=user_row["full_name"] if user_row else "",
        phone=user_row["phone"] if user_row else "",
        diet_preference=prof["diet_preference"],
        allergens=json.loads(prof["allergens_json"]),
        allergen_ingredients=json.loads(allergen_ingredients_raw),
        spice_level=prof["spice_level"],
        default_budget=int(prof["default_budget"]),
        favourite_restaurant_ids=json.loads(prof["favourite_restaurant_ids_json"]),
    )


@router.get("/profile", response_model=CustomerProfileResponse)
def get_profile(
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_MANAGE_PROFILE)
    ),
) -> CustomerProfileResponse:
    return _read_profile(user)


@router.patch("/profile", response_model=CustomerProfileResponse)
def update_profile(
    payload: UpdateCustomerProfileRequest,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_MANAGE_PREFERENCES)
    ),
) -> CustomerProfileResponse:
    now = datetime.now(timezone.utc).isoformat()
    uid = str(user.id)
    with get_connection() as conn:
        if payload.full_name is not None or payload.phone is not None:
            current_u = conn.execute(
                "SELECT full_name, phone FROM users WHERE id = ?", (uid,)
            ).fetchone()
            new_name = (
                payload.full_name.strip()
                if payload.full_name is not None
                else current_u["full_name"]
            )
            new_phone = (
                payload.phone.strip()
                if payload.phone is not None
                else current_u["phone"]
            )
            conn.execute(
                "UPDATE users SET full_name = ?, phone = ?, updated_at = ? WHERE id = ?",
                (new_name, new_phone, now, uid),
            )

        prof = conn.execute(
            "SELECT * FROM customer_profiles WHERE user_id = ?", (uid,)
        ).fetchone()
        if prof is None:
            conn.execute(
                """
                INSERT INTO customer_profiles (user_id, diet_preference, allergens_json, allergen_ingredients_json, spice_level, default_budget, favourite_restaurant_ids_json, updated_at)
                VALUES (?, 'ANY', '[]', '[]', 'MEDIUM', 450, '[]', ?)
                """,
                (uid, now),
            )
            prof = conn.execute(
                "SELECT * FROM customer_profiles WHERE user_id = ?", (uid,)
            ).fetchone()

        diet = payload.diet_preference if payload.diet_preference is not None else prof["diet_preference"]
        allergens = (
            normalize_string_list(payload.allergens)
            if payload.allergens is not None
            else json.loads(prof["allergens_json"])
        )
        existing_allergen_ingredients = (
            json.loads(prof["allergen_ingredients_json"])
            if "allergen_ingredients_json" in prof.keys() and prof["allergen_ingredients_json"]
            else []
        )
        allergen_ingredients = (
            normalize_string_list(payload.allergen_ingredients)
            if payload.allergen_ingredients is not None
            else existing_allergen_ingredients
        )
        spice = payload.spice_level if payload.spice_level is not None else prof["spice_level"]
        budget = payload.default_budget if payload.default_budget is not None else int(prof["default_budget"])
        favs = json.loads(prof["favourite_restaurant_ids_json"])

        if payload.toggle_favourite_restaurant_id:
            rid = payload.toggle_favourite_restaurant_id
            if rid in favs:
                favs = [x for x in favs if x != rid]
            else:
                favs.append(rid)

        conn.execute(
            """
            UPDATE customer_profiles
            SET diet_preference = ?, allergens_json = ?, allergen_ingredients_json = ?,
                spice_level = ?, default_budget = ?, favourite_restaurant_ids_json = ?, updated_at = ?
            WHERE user_id = ?
            """,
            (
                diet,
                json.dumps(allergens),
                json.dumps(allergen_ingredients),
                spice,
                budget,
                json.dumps(favs),
                now,
                uid,
            ),
        )

    invalidate_user_cache(uid)
    return _read_profile(user)


def _serialize_address(row) -> AddressResponse:
    return AddressResponse(
        id=row["id"],
        label=row["label"],
        line1=row["line1"],
        landmark=row["landmark"],
        area=row["area"],
        city=row["city"],
        pincode=row["pincode"],
        lat=float(row["lat"]),
        lng=float(row["lng"]),
        is_default=bool(row["is_default"]),
    )


@router.get("/addresses", response_model=list[AddressResponse])
def list_addresses(
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_MANAGE_ADDRESSES)
    ),
) -> list[AddressResponse]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM customer_addresses
            WHERE user_id = ?
            ORDER BY is_default DESC, created_at ASC
            """,
            (str(user.id),),
        ).fetchall()
    return [_serialize_address(r) for r in rows]


@router.post(
    "/addresses",
    response_model=AddressResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_address(
    payload: CreateAddressRequest,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_MANAGE_ADDRESSES)
    ),
) -> AddressResponse:
    now = datetime.now(timezone.utc).isoformat()
    uid = str(user.id)
    addr_id = f"addr-{uuid4().hex[:10]}"
    with get_connection() as conn:
        count = conn.execute(
            "SELECT COUNT(*) AS c FROM customer_addresses WHERE user_id = ?", (uid,)
        ).fetchone()["c"]
        make_default = payload.is_default or count == 0
        if make_default:
            conn.execute(
                "UPDATE customer_addresses SET is_default = 0 WHERE user_id = ?", (uid,)
            )
        conn.execute(
            """
            INSERT INTO customer_addresses (id, user_id, label, line1, landmark, area, city, pincode, lat, lng, is_default, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                addr_id,
                uid,
                payload.label.strip(),
                payload.line1.strip(),
                payload.landmark.strip(),
                payload.area.strip(),
                payload.city.strip(),
                payload.pincode.strip(),
                payload.lat,
                payload.lng,
                1 if make_default else 0,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM customer_addresses WHERE id = ?", (addr_id,)
        ).fetchone()
    invalidate_user_cache(uid)
    return _serialize_address(row)


@router.patch("/addresses/{address_id}", response_model=AddressResponse)
def update_address(
    address_id: str,
    payload: UpdateAddressRequest,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_MANAGE_ADDRESSES)
    ),
) -> AddressResponse:
    uid = str(user.id)
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT * FROM customer_addresses WHERE id = ?", (address_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Address not found.")
        if existing["user_id"] != uid:
            raise HTTPException(status_code=403, detail="You do not own this address.")

        if payload.is_default:
            conn.execute(
                "UPDATE customer_addresses SET is_default = 0 WHERE user_id = ?", (uid,)
            )
        conn.execute(
            """
            UPDATE customer_addresses
            SET label = ?, line1 = ?, landmark = ?, area = ?, city = ?, pincode = ?, is_default = ?
            WHERE id = ?
            """,
            (
                payload.label.strip() if payload.label is not None else existing["label"],
                payload.line1.strip() if payload.line1 is not None else existing["line1"],
                payload.landmark.strip() if payload.landmark is not None else existing["landmark"],
                payload.area.strip() if payload.area is not None else existing["area"],
                payload.city.strip() if payload.city is not None else existing["city"],
                payload.pincode.strip() if payload.pincode is not None else existing["pincode"],
                1 if (payload.is_default if payload.is_default is not None else bool(existing["is_default"])) else 0,
                address_id,
            ),
        )
        row = conn.execute(
            "SELECT * FROM customer_addresses WHERE id = ?", (address_id,)
        ).fetchone()
    invalidate_user_cache(uid)
    return _serialize_address(row)


@router.delete("/addresses/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_address(
    address_id: str,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_MANAGE_ADDRESSES)
    ),
) -> Response:
    uid = str(user.id)
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT * FROM customer_addresses WHERE id = ?", (address_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Address not found.")
        if existing["user_id"] != uid:
            raise HTTPException(status_code=403, detail="You do not own this address.")
        conn.execute("DELETE FROM customer_addresses WHERE id = ?", (address_id,))
        if existing["is_default"]:
            replacement = conn.execute(
                "SELECT id FROM customer_addresses WHERE user_id = ? ORDER BY created_at ASC LIMIT 1",
                (uid,),
            ).fetchone()
            if replacement is not None:
                conn.execute(
                    "UPDATE customer_addresses SET is_default = 1 WHERE id = ?",
                    (replacement["id"],),
                )
    invalidate_user_cache(uid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
