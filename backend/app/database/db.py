"""SQLite database initialization and connection helpers for Twiggy.

Uses short-lived connections per operation with WAL mode and foreign keys enabled.
Respects settings.database_path (overrideable via TWIGGY_DB_PATH for tests).
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.core.config import settings


def resolve_db_path() -> Path:
    env_override = os.getenv("TWIGGY_DB_PATH")
    return Path(env_override if env_override else settings.database_path)


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    db_path = resolve_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    account_type TEXT NOT NULL CHECK (account_type IN ('CUSTOMER', 'RESTAURANT', 'DELIVERY_PARTNER')),
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customer_profiles (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    diet_preference TEXT NOT NULL DEFAULT 'ANY',
    allergens_json TEXT NOT NULL DEFAULT '[]',
    allergen_ingredients_json TEXT NOT NULL DEFAULT '[]',
    spice_level TEXT NOT NULL DEFAULT 'MEDIUM',
    default_budget INTEGER NOT NULL DEFAULT 450,
    favourite_restaurant_ids_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customer_addresses (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    line1 TEXT NOT NULL,
    landmark TEXT NOT NULL DEFAULT '',
    area TEXT NOT NULL,
    city TEXT NOT NULL DEFAULT 'Bengaluru',
    pincode TEXT NOT NULL DEFAULT '560038',
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS restaurants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    slug TEXT UNIQUE NOT NULL,
    cuisine_tags_json TEXT NOT NULL,
    rating REAL NOT NULL,
    rating_count INTEGER NOT NULL,
    delivery_time_mins INTEGER NOT NULL,
    cost_for_two INTEGER NOT NULL,
    distance_base_km REAL NOT NULL,
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    locality TEXT NOT NULL,
    offer_text TEXT NOT NULL DEFAULT '',
    is_pure_veg INTEGER NOT NULL DEFAULT 0,
    fssai_license TEXT NOT NULL,
    hero_theme TEXT NOT NULL,
    is_open INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS menu_items (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    price INTEGER NOT NULL,
    is_veg INTEGER NOT NULL,
    is_bestseller INTEGER NOT NULL DEFAULT 0,
    spice_level TEXT NOT NULL DEFAULT 'MEDIUM',
    calories INTEGER NOT NULL,
    protein_g INTEGER NOT NULL,
    carbs_g INTEGER NOT NULL,
    fat_g INTEGER NOT NULL,
    rating REAL NOT NULL,
    rating_count INTEGER NOT NULL,
    ingredients_json TEXT NOT NULL,
    allergens_json TEXT NOT NULL,
    is_available INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS carts (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id TEXT REFERENCES restaurants(id) ON DELETE SET NULL,
    coupon_code TEXT,
    tip_amount INTEGER NOT NULL DEFAULT 0,
    opt_out_cutlery INTEGER NOT NULL DEFAULT 0,
    cooking_instructions TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cart_items (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    menu_item_id TEXT NOT NULL REFERENCES menu_items(id) ON DELETE CASCADE,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    allergen_note TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (user_id, menu_item_id)
);

-- Internal-only table used to assign ONE delivery partner to a customer's order.
-- Never exposed as a list/directory endpoint to customer users.
CREATE TABLE IF NOT EXISTS delivery_partner_directory (
    id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    vehicle_label TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
    address_snapshot_json TEXT NOT NULL,
    items_snapshot_json TEXT NOT NULL,
    item_total INTEGER NOT NULL,
    delivery_fee INTEGER NOT NULL,
    platform_fee INTEGER NOT NULL,
    tax_amount INTEGER NOT NULL,
    discount_amount INTEGER NOT NULL,
    tip_amount INTEGER NOT NULL,
    grand_total INTEGER NOT NULL,
    coupon_code TEXT,
    payment_method TEXT NOT NULL,
    cooking_instructions TEXT NOT NULL DEFAULT '',
    opt_out_cutlery INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK (status IN ('CONFIRMED', 'PREPARING', 'PICKED_UP', 'ON_THE_WAY', 'DELIVERED', 'CANCELLED')),
    assigned_partner_id TEXT REFERENCES delivery_partner_directory(id),
    placed_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(SCHEMA_SQL)

        profile_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(customer_profiles)").fetchall()
        }
        if "allergen_ingredients_json" not in profile_cols:
            conn.execute(
                "ALTER TABLE customer_profiles ADD COLUMN allergen_ingredients_json TEXT NOT NULL DEFAULT '[]'"
            )

        cart_item_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(cart_items)").fetchall()
        }
        if "allergen_note" not in cart_item_cols:
            conn.execute(
                "ALTER TABLE cart_items ADD COLUMN allergen_note TEXT NOT NULL DEFAULT ''"
            )
