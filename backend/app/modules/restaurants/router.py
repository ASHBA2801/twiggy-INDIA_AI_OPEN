from __future__ import annotations

import json
import math

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel

from app.core.authorization import require_permission
from app.core.cache import app_cache, compute_etag
from app.core.permissions import Permission
from app.core.security import AuthenticatedUser
from app.database.db import get_connection
from app.modules.customers.allergens import get_user_allergen_profile, match_dish_allergens
from app.modules.restaurants.inventory_service import compute_sellable_stock
from app.modules.restaurants.nutrition_agent import derive_dietary_tags_for_existing_dish

router = APIRouter(prefix="/customer", tags=["customer-restaurants"])


class IngredientSchema(BaseModel):
    name: str
    quantity: str
    note: str
    is_allergen: bool = False


class MenuItemResponse(BaseModel):
    id: str
    restaurant_id: str
    category: str
    name: str
    description: str
    price: int
    is_veg: bool
    is_bestseller: bool
    spice_level: str
    calories: int
    protein_g: int
    carbs_g: int
    fat_g: int
    fiber_g: int = 0
    serving_weight_g: int = 250
    rating: float
    rating_count: int
    ingredients: list[IngredientSchema]
    allergens: list[str]
    dietary_tags: list[str] = []
    nutrition_source: str = ""
    matched_allergens: list[str] = []
    has_allergen_warning: bool = False
    image_url: str = ""
    is_available: bool
    available_stock: int = 0


class RestaurantSummaryResponse(BaseModel):
    id: str
    name: str
    slug: str
    cuisine_tags: list[str]
    rating: float
    rating_count: int
    delivery_time_mins: int
    cost_for_two: int
    distance_km: float
    lat: float
    lng: float
    locality: str
    offer_text: str
    is_pure_veg: bool
    fssai_license: str
    hero_theme: str
    image_url: str = ""
    is_open: bool
    is_favourite: bool = False


class RestaurantReviewResponse(BaseModel):
    id: str
    customer_name: str
    rating: int
    dish_highlight: str
    comment: str
    created_at: str


class RestaurantDetailResponse(RestaurantSummaryResponse):
    menu_categories: list[str]
    menu_items: list[MenuItemResponse]
    reviews: list[RestaurantReviewResponse] = []


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 1)


def _get_user_coords_and_favs(user_id: str) -> tuple[float, float, set[str]]:
    hit, cached = app_cache.get("user_profile", f"coords_favs:{user_id}")
    if hit and cached is not None:
        return float(cached["lat"]), float(cached["lng"]), set(cached["favs"])

    with get_connection() as conn:
        addr = conn.execute(
            """
            SELECT lat, lng FROM customer_addresses
            WHERE user_id = ?
            ORDER BY is_default DESC, created_at ASC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        prof = conn.execute(
            "SELECT favourite_restaurant_ids_json FROM customer_profiles WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    lat = float(addr["lat"]) if addr else 12.9716
    lng = float(addr["lng"]) if addr else 77.6412
    favs = set(json.loads(prof["favourite_restaurant_ids_json"])) if prof else set()
    app_cache.set(
        "user_profile",
        f"coords_favs:{user_id}",
        {"lat": lat, "lng": lng, "favs": sorted(favs)},
        ttl_seconds=60,
        tags={f"user:{user_id}"},
    )
    return lat, lng, favs


def _load_open_restaurants_catalog() -> tuple[list[dict], bool]:
    hit, cached = app_cache.get("restaurants_list", "open_restaurants")
    if hit and cached is not None:
        return cached, True
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM restaurants WHERE is_open = 1").fetchall()
    serialized_rows = [dict(r) for r in rows]
    app_cache.set(
        "restaurants_list",
        "open_restaurants",
        serialized_rows,
        ttl_seconds=30,
        tags={"catalog"},
    )
    return serialized_rows, False


def _load_restaurant_detail_raw(restaurant_id: str) -> tuple[dict | None, bool]:
    hit, cached = app_cache.get("restaurant_detail", restaurant_id)
    if hit and cached is not None:
        return cached, True
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM restaurants WHERE id = ?", (restaurant_id,)
        ).fetchone()
        if row is None:
            return None, False
        item_rows = conn.execute(
            "SELECT * FROM menu_items WHERE restaurant_id = ? ORDER BY is_bestseller DESC, name ASC",
            (restaurant_id,),
        ).fetchall()
        review_rows = conn.execute(
            """
            SELECT id, customer_name, rating, dish_highlight, comment, created_at
            FROM restaurant_reviews
            WHERE restaurant_id = ?
            ORDER BY created_at DESC
            LIMIT 12
            """,
            (restaurant_id,),
        ).fetchall()
    bundle = {
        "restaurant": dict(row),
        "items": [dict(r) for r in item_rows],
        "reviews": [dict(r) for r in review_rows],
    }
    app_cache.set(
        "restaurant_detail",
        restaurant_id,
        bundle,
        ttl_seconds=30,
        tags={"catalog", f"restaurant:{restaurant_id}"},
    )
    return bundle, False


def _serialize_restaurant(row, user_lat: float, user_lng: float, favs: set[str]) -> RestaurantSummaryResponse:
    dist = _haversine_km(user_lat, user_lng, float(row["lat"]), float(row["lng"]))
    if dist == 0.0:
        dist = float(row["distance_base_km"])
    return RestaurantSummaryResponse(
        id=row["id"],
        name=row["name"],
        slug=row["slug"],
        cuisine_tags=json.loads(row["cuisine_tags_json"]),
        rating=float(row["rating"]),
        rating_count=int(row["rating_count"]),
        delivery_time_mins=int(row["delivery_time_mins"]),
        cost_for_two=int(row["cost_for_two"]),
        distance_km=dist,
        lat=float(row["lat"]),
        lng=float(row["lng"]),
        locality=row["locality"],
        offer_text=row["offer_text"],
        is_pure_veg=bool(row["is_pure_veg"]),
        fssai_license=row["fssai_license"],
        hero_theme=row["hero_theme"],
        image_url=str(row["image_url"] or "") if "image_url" in row.keys() else "",
        is_open=bool(row["is_open"]),
        is_favourite=row["id"] in favs,
    )


@router.get("/restaurants", response_model=list[RestaurantSummaryResponse])
def list_restaurants(
    request: Request,
    response: Response,
    sort_by: str = Query(
        default="relevance",
        pattern="^(relevance|distance|rating|price_low|price_high|delivery_time)$",
    ),
    veg_only: bool = Query(default=False),
    cuisine: str | None = Query(default=None),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_cost_for_two: int | None = Query(default=None, ge=50),
    max_delivery_time: int | None = Query(default=None, ge=5),
    search: str | None = Query(default=None),
    lat: float | None = Query(default=None),
    lng: float | None = Query(default=None),
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_BROWSE_RESTAURANTS)
    ),
):
    user_lat, user_lng, favs = _get_user_coords_and_favs(str(user.id))
    if lat is not None and lng is not None:
        user_lat, user_lng = lat, lng

    rows, cache_hit = _load_open_restaurants_catalog()
    dish_hits: set[str] = set()
    if search and search.strip():
        cache_hit = False
        term = f"%{search.strip().lower()}%"
        with get_connection() as conn:
            matched = conn.execute(
                """
                SELECT DISTINCT restaurant_id FROM menu_items
                WHERE LOWER(name) LIKE ? OR LOWER(description) LIKE ? OR LOWER(ingredients_json) LIKE ?
                """,
                (term, term, term),
            ).fetchall()
        dish_hits = {r["restaurant_id"] for r in matched}

    results = [_serialize_restaurant(row, user_lat, user_lng, favs) for row in rows]

    if veg_only:
        results = [r for r in results if r.is_pure_veg]
    if cuisine and cuisine.strip():
        c_lower = cuisine.strip().lower()
        results = [
            r for r in results if any(c_lower in tag.lower() for tag in r.cuisine_tags)
        ]
    if min_rating is not None:
        results = [r for r in results if r.rating >= min_rating]
    if max_cost_for_two is not None:
        results = [r for r in results if r.cost_for_two <= max_cost_for_two]
    if max_delivery_time is not None:
        results = [r for r in results if r.delivery_time_mins <= max_delivery_time]
    if search and search.strip():
        s_lower = search.strip().lower()
        results = [
            r
            for r in results
            if s_lower in r.name.lower()
            or s_lower in r.locality.lower()
            or any(s_lower in tag.lower() for tag in r.cuisine_tags)
            or r.id in dish_hits
        ]

    if sort_by == "distance":
        results.sort(key=lambda r: (r.distance_km, -r.rating))
    elif sort_by == "rating":
        results.sort(key=lambda r: (-r.rating, r.distance_km))
    elif sort_by == "price_low":
        results.sort(key=lambda r: (r.cost_for_two, -r.rating))
    elif sort_by == "price_high":
        results.sort(key=lambda r: (-r.cost_for_two, -r.rating))
    elif sort_by == "delivery_time":
        results.sort(key=lambda r: (r.delivery_time_mins, r.distance_km))
    else:
        # Relevance: balance rating, proximity, and favourites
        results.sort(
            key=lambda r: (
                0 if r.is_favourite else 1,
                round(r.distance_km * 0.45 - r.rating * 1.2, 3),
            )
        )

    etag = compute_etag([r.model_dump() for r in results])
    cache_headers = {
        "Cache-Control": "private, max-age=15, must-revalidate",
        "Vary": "Authorization",
        "ETag": etag,
        "X-Twiggy-Cache": "HIT" if cache_hit else "MISS",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=cache_headers)
    for k, v in cache_headers.items():
        response.headers[k] = v
    return results


@router.get("/restaurants/{restaurant_id}", response_model=RestaurantDetailResponse)
def get_restaurant_detail(
    restaurant_id: str,
    request: Request,
    response: Response,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_VIEW_MENU)
    ),
):
    user_lat, user_lng, favs = _get_user_coords_and_favs(str(user.id))
    bundle, cache_hit = _load_restaurant_detail_raw(restaurant_id)
    if bundle is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Restaurant not found.",
        )

    row = bundle["restaurant"]
    item_rows = bundle["items"]
    review_rows = bundle["reviews"]

    allergen_hit, cached_allergens = app_cache.get("user_profile", f"allergens:{user.id}")
    if allergen_hit and cached_allergens is not None:
        profile_allergens = list(cached_allergens["allergens"])
        profile_allergen_ingredients = list(cached_allergens["allergen_ingredients"])
    else:
        with get_connection() as conn:
            profile_allergens, profile_allergen_ingredients = get_user_allergen_profile(
                conn, str(user.id)
            )
        app_cache.set(
            "user_profile",
            f"allergens:{user.id}",
            {
                "allergens": list(profile_allergens),
                "allergen_ingredients": list(profile_allergen_ingredients),
            },
            ttl_seconds=60,
            tags={f"user:{user.id}"},
        )

    summary = _serialize_restaurant(row, user_lat, user_lng, favs)
    items: list[MenuItemResponse] = []
    for item in item_rows:
        raw_ingredients = json.loads(item["ingredients_json"])
        raw_allergens = json.loads(item["allergens_json"])
        raw_tags = json.loads(item["dietary_tags_json"] or "[]")
        if not raw_tags:
            raw_tags = derive_dietary_tags_for_existing_dish(
                is_veg=bool(item["is_veg"]),
                allergens=raw_allergens,
                ingredients=raw_ingredients,
                calories=int(item["calories"] or 0),
                protein_g=int(item["protein_g"] or 0),
                carbs_g=int(item["carbs_g"] or 0),
                fiber_g=int(item["fiber_g"] or 3),
            )
        matched = match_dish_allergens(
            raw_ingredients,
            raw_allergens,
            profile_allergens,
            profile_allergen_ingredients,
        )
        sellable = compute_sellable_stock(item)
        items.append(
            MenuItemResponse(
                id=item["id"],
                restaurant_id=item["restaurant_id"],
                category=item["category"],
                name=item["name"],
                description=item["description"],
                price=int(item["price"]),
                is_veg=bool(item["is_veg"]),
                is_bestseller=bool(item["is_bestseller"]),
                spice_level=item["spice_level"],
                calories=int(item["calories"]),
                protein_g=int(item["protein_g"]),
                carbs_g=int(item["carbs_g"]),
                fat_g=int(item["fat_g"]),
                fiber_g=int(item["fiber_g"] or 0),
                serving_weight_g=int(item["serving_weight_g"] or 250),
                rating=float(item["rating"]),
                rating_count=int(item["rating_count"]),
                ingredients=[IngredientSchema(**ing) for ing in raw_ingredients],
                allergens=raw_allergens,
                dietary_tags=raw_tags,
                nutrition_source=str(item["nutrition_source"] or ""),
                matched_allergens=matched,
                has_allergen_warning=bool(matched),
                image_url=str(item["image_url"] or "") if "image_url" in item.keys() else "",
                is_available=sellable > 0,
                available_stock=sellable,
            )
        )
    categories: list[str] = []
    for item in items:
        if item.category not in categories:
            categories.append(item.category)

    detail = RestaurantDetailResponse(
        **summary.model_dump(),
        menu_categories=categories,
        menu_items=items,
        reviews=[
            RestaurantReviewResponse(
                id=str(rr["id"]),
                customer_name=str(rr["customer_name"]),
                rating=int(rr["rating"]),
                dish_highlight=str(rr["dish_highlight"] or ""),
                comment=str(rr["comment"]),
                created_at=str(rr["created_at"]),
            )
            for rr in review_rows
        ],
    )
    etag = compute_etag(detail.model_dump())
    cache_headers = {
        "Cache-Control": "private, max-age=15, must-revalidate",
        "Vary": "Authorization",
        "ETag": etag,
        "X-Twiggy-Cache": "HIT" if cache_hit else "MISS",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=cache_headers)
    for k, v in cache_headers.items():
        response.headers[k] = v
    return detail
