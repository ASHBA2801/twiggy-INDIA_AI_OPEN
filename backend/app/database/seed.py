"""Idempotent minimal demo seed data for Twiggy.

Clean-slate dataset:
- 1 Platform Admin account (CUSTOMER base type; allowlisted via TWIGGY_ADMIN_USER_IDS)
- 1 Restaurant (`Dakshin Heritage Tiffin`) with 8 dishes (full ingredients, macros, allergens)
  - 1 Restaurant Owner
  - 2 Restaurant Handlers
- 2 Delivery Partners
- 1 Customer
- 1 CRM Support Manager
- 2 CRM Support Agents

Total: 10 user accounts, 1 restaurant, 8 menu items, 0 historical orders, 0 reviews,
0 support tickets, and 0 CRM conversations.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from app.core.security import hash_password, verify_password
from app.database.db import get_connection
from app.modules.restaurants.nutrition_agent import derive_dietary_tags_for_existing_dish

DEMO_CUSTOMER_ID = "11111111-1111-4111-8111-111111111111"
DEMO_CUSTOMER_EMAIL = "arjun@twiggy.local"
DEMO_CUSTOMER_PASSWORD = "TwiggyPass123!"

DEMO_OWNER_ID = "22222222-2222-4222-8222-222222222222"
DEMO_OWNER_EMAIL = "owner.dakshin@twiggy.local"
DEMO_OWNER_PASSWORD = "TwiggyPass123!"

DEMO_HANDLER_1_ID = "33333333-3333-4333-8333-333333333333"
DEMO_HANDLER_1_EMAIL = "handler.kiran@twiggy.local"
DEMO_HANDLER_1_PASSWORD = "TwiggyPass123!"

DEMO_HANDLER_2_ID = "44444444-4444-4444-8444-444444444444"
DEMO_HANDLER_2_EMAIL = "handler.divya@twiggy.local"
DEMO_HANDLER_2_PASSWORD = "TwiggyPass123!"

DEMO_ADMIN_ID = "88888888-8888-4888-8888-888888888888"
DEMO_ADMIN_EMAIL = "admin@twiggy.local"
DEMO_ADMIN_PASSWORD = "TwiggyPass123!"

DEMO_DELIVERY_PARTNER_1_ID = "77777777-7777-4777-8777-777777777701"
DEMO_DELIVERY_PARTNER_1_EMAIL = "partner.karthik@twiggy.local"
DEMO_DELIVERY_PARTNER_2_ID = "77777777-7777-4777-8777-777777777702"
DEMO_DELIVERY_PARTNER_2_EMAIL = "partner.rohan@twiggy.local"

DEMO_CRM_MANAGER_ID = "99999999-9999-4999-8999-999999999901"
DEMO_CRM_MANAGER_EMAIL = "crm.manager@twiggy.local"
DEMO_CRM_AGENT_1_ID = "99999999-9999-4999-8999-999999999902"
DEMO_CRM_AGENT_1_EMAIL = "crm.agent1@twiggy.local"
DEMO_CRM_AGENT_2_ID = "99999999-9999-4999-8999-999999999903"
DEMO_CRM_AGENT_2_EMAIL = "crm.agent2@twiggy.local"

SEED_RESTAURANT_ID = "rest-vidyarthi-tiffin"


def get_demo_password() -> str:
    """Return deployment TWIGGY_DEMO_PASSWORD when set, else default local demo password."""
    return os.getenv("TWIGGY_DEMO_PASSWORD", "").strip() or DEMO_CUSTOMER_PASSWORD


def _ing(name: str, quantity: str, note: str, is_allergen: bool = False) -> dict[str, object]:
    return {
        "name": name,
        "quantity": quantity,
        "note": note,
        "is_allergen": is_allergen,
    }


DELIVERY_PARTNER_ACCOUNTS = [
    (
        "dp-001",
        DEMO_DELIVERY_PARTNER_1_ID,
        DEMO_DELIVERY_PARTNER_1_EMAIL,
        "Karthik Nair",
        "+91 98450 31001",
        "Electric Scooter · KA-01-EV-4021",
        4.9,
        342,
        12.9742,
        77.6395,
    ),
    (
        "dp-002",
        DEMO_DELIVERY_PARTNER_2_ID,
        DEMO_DELIVERY_PARTNER_2_EMAIL,
        "Rohan Deshmukh",
        "+91 98450 31002",
        "EV Bike · KA-03-EV-8812",
        4.8,
        285,
        12.9720,
        77.6415,
    ),
]

RESTAURANTS = [
    {
        "id": SEED_RESTAURANT_ID,
        "name": "Dakshin Heritage Tiffin",
        "slug": "dakshin-heritage-tiffin",
        "cuisine_tags": ["South Indian", "Tiffin", "Filter Coffee"],
        "rating": 4.7,
        "rating_count": 2840,
        "delivery_time_mins": 21,
        "cost_for_two": 260,
        "distance_base_km": 1.1,
        "lat": 12.9749,
        "lng": 77.6387,
        "locality": "100 Feet Road, Indiranagar",
        "offer_text": "20% OFF up to ₹80 · HERB20",
        "is_pure_veg": True,
        "fssai_license": "11223344001021",
        "hero_theme": "vermilion-tiffin",
        "image_url": "/images/restaurants/rest-vidyarthi-tiffin.jpg",
    },
]

MENU_ITEMS = [
    {
        "id": "dish-ghee-podi-dosa",
        "restaurant_id": SEED_RESTAURANT_ID,
        "category": "Signature Dosas",
        "name": "Crispy Ghee Podi Roast Dosa",
        "description": "Fermented heirloom rice crepe seared in cultured A2 ghee with house-ground gun powder, paired with coconut chutney and sambar.",
        "price": 145,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MEDIUM",
        "calories": 410,
        "protein_g": 9,
        "carbs_g": 56,
        "fat_g": 17,
        "rating": 4.8,
        "rating_count": 940,
        "allergens": ["Dairy"],
        "image_url": "/images/dishes/dish-ghee-podi-dosa.jpg",
        "ingredients": [
            _ing("Sona Masoori Rice Batter", "150 g", "14-hour naturally fermented"),
            _ing("Whole Urad Dal", "45 g", "Stone-ground for crisp lace edges"),
            _ing("Cultured A2 Cow Ghee", "18 g", "Slow-clarified for nutty aroma", True),
            _ing("Roasted Chana Dal Podi", "14 g", "Coarse spiced lentil gunpowder"),
            _ing("Byadgi Red Chillies", "6 g", "Mild fruity warmth & colour"),
            _ing("Curry Leaves", "2 g", "Freshly tempered into podi"),
            _ing("Cold-Pressed Sesame Oil", "5 ml", "Toasts spice blend evenly"),
            _ing("Fresh Grated Coconut", "55 g", "Side chutney base"),
            _ing("Rock Salt (Sendha Namak)", "3 g", "Balanced seasoning"),
        ],
    },
    {
        "id": "dish-benne-masala-dosa",
        "restaurant_id": SEED_RESTAURANT_ID,
        "category": "Signature Dosas",
        "name": "Davangere Benne Masala Dosa",
        "description": "Golden thick-crisp dosa topped with white farm butter and mildly spiced potato palya.",
        "price": 165,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 495,
        "protein_g": 10,
        "carbs_g": 62,
        "fat_g": 23,
        "rating": 4.7,
        "rating_count": 620,
        "allergens": ["Dairy"],
        "image_url": "/images/dishes/dish-benne-masala-dosa.jpg",
        "ingredients": [
            _ing("Fermented Rice & Poha Batter", "175 g", "Fluffy interior with crisp base"),
            _ing("White Farm Butter (Benne)", "24 g", "Unrefined cultured butter", True),
            _ing("Yukon Potato Palya", "90 g", "Smashed lightly with mustard & green chilli"),
            _ing("Red Onions", "25 g", "Finely sliced for sweetness"),
            _ing("Roasted Green Chillies", "4 g", "Gentle bright heat"),
            _ing("Black Mustard Seeds", "2 g", "Popped in warm ghee"),
            _ing("Turmeric Root Powder", "1 g", "Earthy golden tint"),
            _ing("Fresh Coriander Leaves", "5 g", "Finishing garnish"),
        ],
    },
    {
        "id": "dish-thatte-idli",
        "restaurant_id": SEED_RESTAURANT_ID,
        "category": "Steamed Classics",
        "name": "Podi Ghee Thatte Idli (2 pcs)",
        "description": "Pillow-soft wide steamed rice cakes brushed with warm ghee and toasted lentil podi.",
        "price": 115,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 320,
        "protein_g": 8,
        "carbs_g": 52,
        "fat_g": 9,
        "rating": 4.6,
        "rating_count": 410,
        "allergens": ["Dairy"],
        "image_url": "/images/dishes/dish-thatte-idli.jpg",
        "ingredients": [
            _ing("Idli Rice", "120 g", "Soaked & steamed on muslin"),
            _ing("Husked Urad Dal", "40 g", "Aerated wet-grinder batter"),
            _ing("Sabudana (Tapioca Pearls)", "10 g", "Adds signature bounce"),
            _ing("Cultured Ghee", "10 g", "Drizzled hot before packing", True),
            _ing("House Gun Powder", "8 g", "Roasted dal & black pepper"),
            _ing("Sambar Vegetables", "70 g", "Drumstick, shallot & carrot stew"),
            _ing("Tamarind Pulp", "6 g", "Tangy depth in sambar"),
            _ing("Asafoetida (Hing)", "0.5 g", "Digestive aromatic spice"),
        ],
    },
    {
        "id": "dish-kesari-bath",
        "restaurant_id": SEED_RESTAURANT_ID,
        "category": "Sweet & Beverages",
        "name": "Saffron Pineapple Kesari Bath",
        "description": "Warm roasted rava pudding steeped in Kashmiri saffron, ripe pineapple, and toasted cashews.",
        "price": 95,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 340,
        "protein_g": 5,
        "carbs_g": 48,
        "fat_g": 14,
        "rating": 4.8,
        "rating_count": 290,
        "allergens": ["Gluten", "Dairy", "Tree Nuts"],
        "image_url": "/images/dishes/dish-kesari-bath.jpg",
        "ingredients": [
            _ing("Fine Semolina (Rava)", "65 g", "Slow-roasted in ghee", True),
            _ing("Cane Sugar", "45 g", "Dissolved in warm saffron water"),
            _ing("Ripe Vazhakulam Pineapple", "35 g", "Caramelised sweet-tart cubes"),
            _ing("Pure Cow Ghee", "18 g", "Silky rich finish", True),
            _ing("Kashmiri Saffron Strands", "0.1 g", "Infused in warm milk"),
            _ing("Roasted Cashew Halves", "12 g", "Crunchy golden topping", True),
            _ing("Green Cardamom Pods", "1 g", "Freshly crushed seeds"),
        ],
    },
    {
        "id": "dish-filter-coffee",
        "restaurant_id": SEED_RESTAURANT_ID,
        "category": "Sweet & Beverages",
        "name": "Chikmagalur Degree Filter Coffee",
        "description": "Fresh brass-filter decoction frothed with farm milk and raw cane sugar (flask of 250ml).",
        "price": 75,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 140,
        "protein_g": 5,
        "carbs_g": 14,
        "fat_g": 7,
        "rating": 4.9,
        "rating_count": 780,
        "allergens": ["Dairy"],
        "image_url": "/images/dishes/dish-filter-coffee.jpg",
        "ingredients": [
            _ing("80% Arabica Coffee Roast", "18 g", "Chikmagalur single-estate beans"),
            _ing("20% Roasted Chicory", "4.5 g", "Classic South Indian body"),
            _ing("Full-Cream Farm Milk", "190 ml", "Steamed & yard-poured", True),
            _ing("Unrefined Cane Sugar", "10 g", "Light caramel sweetness"),
            _ing("Filtered Spring Water", "55 ml", "First-press brass decoction"),
            _ing("Pinch of Cocoa Husk", "0.3 g", "Subtle aromatic finish"),
            _ing("Green Cardamom Dust", "0.1 g", "Optional micro-infusion"),
        ],
    },
    {
        "id": "dish-medu-vada",
        "restaurant_id": SEED_RESTAURANT_ID,
        "category": "Steamed Classics",
        "name": "Crispy Pepper Medu Vada (2 pcs)",
        "description": "Savory urad lentil doughnuts studded with crushed black pepper, ginger, and curry leaves.",
        "price": 99,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MEDIUM",
        "calories": 310,
        "protein_g": 11,
        "carbs_g": 38,
        "fat_g": 13,
        "rating": 4.5,
        "rating_count": 350,
        "allergens": [],
        "image_url": "/images/dishes/dish-medu-vada.jpg",
        "ingredients": [
            _ing("Whole Urad Dal", "110 g", "Whipped airy with cold water"),
            _ing("Crushed Black Peppercorns", "3 g", "Bold warm crackle"),
            _ing("Fresh Ginger Root", "5 g", "Finely minced"),
            _ing("Curry Leaves", "3 g", "Hand-torn for aroma"),
            _ing("Rice Flour", "10 g", "Crisp golden crust"),
            _ing("Cold-Pressed Peanut Oil", "12 ml", "Absorbed during frying"),
            _ing("Coconut Chutney", "50 g", "Tempered with mustard & lentil"),
            _ing("Sea Salt", "2 g", "Evenly seasoned"),
        ],
    },
    {
        "id": "dish-pesarattu-protein-dosa",
        "restaurant_id": SEED_RESTAURANT_ID,
        "category": "Signature Dosas",
        "name": "High-Protein Green Moong Pesarattu",
        "description": "Crisp whole green moong crepe packed with plant protein, ginger, cumin, and roasted chana chutney — completely dairy-free.",
        "price": 179,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MEDIUM",
        "calories": 390,
        "protein_g": 24,
        "carbs_g": 46,
        "fat_g": 10,
        "rating": 4.8,
        "rating_count": 310,
        "allergens": [],
        "image_url": "/images/dishes/dish-ghee-podi-dosa.jpg",
        "ingredients": [
            _ing("Whole Green Moong Dal", "140 g", "Soaked overnight for complete plant protein"),
            _ing("Raw Sona Masoori Rice", "25 g", "Adds crisp golden lace"),
            _ing("Fresh Ginger Root", "8 g", "Ground into bright batter"),
            _ing("Green Chillies", "5 g", "Balanced savoury heat"),
            _ing("Roasted Cumin Seeds", "3 g", "Warm earthy aroma"),
            _ing("Cold-Pressed Sesame Oil", "8 ml", "Seared crisp without dairy"),
            _ing("Roasted Chana Chutney", "60 g", "Protein-rich tangy dip"),
            _ing("Rock Salt", "3 g", "Light natural seasoning"),
        ],
    },
    {
        "id": "dish-guntur-podi-uttapam",
        "restaurant_id": SEED_RESTAURANT_ID,
        "category": "Signature Dosas",
        "name": "Fiery Guntur Chilli Podi Uttapam",
        "description": "Thick fermented rice-lentil uttapam generously dusted with fiery Guntur chilli podi, shallots, and curry leaves — dairy-free.",
        "price": 169,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "HOT",
        "calories": 380,
        "protein_g": 14,
        "carbs_g": 54,
        "fat_g": 11,
        "rating": 4.7,
        "rating_count": 245,
        "allergens": [],
        "image_url": "/images/dishes/dish-benne-masala-dosa.jpg",
        "ingredients": [
            _ing("Fermented Rice & Urad Batter", "190 g", "Naturally airy griddle base"),
            _ing("Guntur Red Chilli Podi", "18 g", "Bold fiery Andhra spice blend"),
            _ing("Caramelised Shallots", "35 g", "Sweet heat balance"),
            _ing("Fresh Green Chillies", "8 g", "Finely chopped extra kick"),
            _ing("Cold-Pressed Sesame Oil", "10 ml", "Toasted crisp edge, dairy-free"),
            _ing("Curry Leaves", "4 g", "Crackled onto hot surface"),
            _ing("Tomato-Garlic Chutney", "55 g", "Smoky spicy dipping side"),
            _ing("Sea Salt", "3 g", "Evenly seasoned"),
        ],
    },
]

# Child-before-parent order so DELETE succeeds under strict FK checks in both Postgres and SQLite.
RESET_TABLE_ORDER = (
    "refund_transactions",
    "meal_schedule_runs",
    "meal_schedules",
    "delivery_partner_wellness_prefs",
    "crm_legal_referrals",
    "support_conversation_messages",
    "support_conversations",
    "support_ticket_events",
    "order_support_tickets",
    "restaurant_reviews",
    "restaurant_payment_cache",
    "restaurant_settlement_batches",
    "restaurant_business_days",
    "delivery_partner_notifications",
    "delivery_location_logs",
    "pickup_qr_keys",
    "qr_key_recycle_pool",
    "payment_transactions",
    "genie_pending_actions",
    "genie_user_memory",
    "cart_items",
    "carts",
    "orders",
    "restaurant_memberships",
    "menu_items",
    "delivery_partner_directory",
    "restaurants",
    "customer_addresses",
    "customer_profiles",
    "crm_mcp_tokens",
    "admin_mcp_tokens",
    "restaurant_mcp_tokens",
    "mcp_access_tokens",
    "user_sessions",
    "users",
)


def reset_db_data() -> None:
    """Wipe all application data tables in FK-safe order and re-seed the clean minimal dataset.

    Preserves schema_migrations and admin AI provider/agent configuration tables.
    """
    with get_connection() as conn:
        for table in RESET_TABLE_ORDER:
            conn.execute(f"DELETE FROM {table}")
    seed_db()


def seed_db() -> None:
    """Idempotently seed the 10 demo accounts, 1 restaurant, 8 menu items, and 2 delivery partners."""
    now = datetime.now(timezone.utc).isoformat()
    demo_pw = get_demo_password()
    with get_connection() as conn:
        # 1. Restaurant (`Dakshin Heritage Tiffin`)
        for r in RESTAURANTS:
            img_url = r.get("image_url") or f"/images/restaurants/{r['id']}.jpg"
            conn.execute(
                """
                INSERT OR IGNORE INTO restaurants (
                    id, name, slug, cuisine_tags_json, rating, rating_count,
                    delivery_time_mins, cost_for_two, distance_base_km, lat, lng,
                    locality, offer_text, is_pure_veg, fssai_license, hero_theme, image_url, is_open
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    r["id"],
                    r["name"],
                    r["slug"],
                    json.dumps(r["cuisine_tags"]),
                    r["rating"],
                    r["rating_count"],
                    r["delivery_time_mins"],
                    r["cost_for_two"],
                    r["distance_base_km"],
                    r["lat"],
                    r["lng"],
                    r["locality"],
                    r["offer_text"],
                    1 if r["is_pure_veg"] else 0,
                    r["fssai_license"],
                    r["hero_theme"],
                    img_url,
                ),
            )
            conn.execute(
                """
                UPDATE restaurants
                SET image_url = CASE WHEN image_url IS NULL OR image_url = '' THEN ? ELSE image_url END,
                    hero_theme = CASE WHEN hero_theme IN ('emerald-tiffin', 'sage-bowl', 'coastal-teal') THEN ? ELSE hero_theme END
                WHERE id = ?
                """,
                (img_url, r["hero_theme"], r["id"]),
            )

        # 2. Menu items (8 dishes with full ingredients, macros, allergens & opening stock)
        for item in MENU_ITEMS:
            dish_img_url = item.get("image_url") or f"/images/dishes/{item['id']}.jpg"
            tags = derive_dietary_tags_for_existing_dish(
                is_veg=bool(item["is_veg"]),
                allergens=list(item["allergens"]),
                ingredients=list(item["ingredients"]),
                calories=int(item["calories"]),
                protein_g=int(item["protein_g"]),
                carbs_g=int(item["carbs_g"]),
                fiber_g=3,
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO menu_items (
                    id, restaurant_id, category, name, description, price, is_veg,
                    is_bestseller, spice_level, calories, protein_g, carbs_g, fat_g,
                    fiber_g, serving_weight_g, rating, rating_count, ingredients_json,
                    allergens_json, dietary_tags_json, nutrition_source, image_url, is_available,
                    stock_quantity, reserved_quantity, opening_stock_quantity,
                    picked_up_count, manual_out_of_stock, last_stocked_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 3, 250, ?, ?, ?, ?, ?, 'AI Agent · IFCT & USDA Culinary Reference', ?, 1, 40, 0, 40, 0, 0, ?)
                """,
                (
                    item["id"],
                    item["restaurant_id"],
                    item["category"],
                    item["name"],
                    item["description"],
                    item["price"],
                    1 if item["is_veg"] else 0,
                    1 if item["is_bestseller"] else 0,
                    item["spice_level"],
                    item["calories"],
                    item["protein_g"],
                    item["carbs_g"],
                    item["fat_g"],
                    item["rating"],
                    item["rating_count"],
                    json.dumps(item["ingredients"]),
                    json.dumps(item["allergens"]),
                    json.dumps(tags),
                    dish_img_url,
                    now,
                ),
            )
            conn.execute(
                """
                UPDATE menu_items
                SET image_url = ?
                WHERE id = ? AND (image_url IS NULL OR image_url = '')
                """,
                (dish_img_url, item["id"]),
            )

        missing_tags = conn.execute(
            """
            SELECT id, is_veg, allergens_json, ingredients_json, calories, protein_g, carbs_g, fiber_g
            FROM menu_items
            WHERE dietary_tags_json IS NULL OR dietary_tags_json = '[]' OR dietary_tags_json = ''
            """
        ).fetchall()
        for row in missing_tags:
            derived = derive_dietary_tags_for_existing_dish(
                is_veg=bool(row["is_veg"]),
                allergens=json.loads(row["allergens_json"] or "[]"),
                ingredients=json.loads(row["ingredients_json"] or "[]"),
                calories=int(row["calories"] or 0),
                protein_g=int(row["protein_g"] or 0),
                carbs_g=int(row["carbs_g"] or 0),
                fiber_g=int(row["fiber_g"] or 3),
            )
            conn.execute(
                "UPDATE menu_items SET dietary_tags_json = ? WHERE id = ?",
                (json.dumps(derived), row["id"]),
            )

        if os.getenv("TWIGGY_CHALLENGE_CATALOG") == "1":
            from app.database.challenge_seed import seed_challenge

            seed_challenge(conn, now)

        # 3. Demo Customer (1)
        _seed_customer_account(conn, now, demo_pw)
        # 4. Demo Restaurant Owner (1) + Handlers (2) — no customer_profiles
        _seed_restaurant_staff(conn, now, demo_pw)
        # 5. Demo Delivery Partners (2) — inherit customer portal access
        _seed_delivery_partners(conn, now, demo_pw)
        # 6. Demo Platform Admin (1) — CUSTOMER base type, allowlisted via TWIGGY_ADMIN_USER_IDS
        _seed_admin_account(conn, now, demo_pw)
        # 7. Demo CRM Manager (1) + CRM Agents (2) — no customer_profiles
        _seed_crm_accounts(conn, now, demo_pw)
        # 8. Sync all 10 demo-picker passwords to configured TWIGGY_DEMO_PASSWORD (or default)
        _sync_picker_demo_passwords(conn, now)


def _seed_customer_account(conn, now_iso: str, demo_pw: str) -> None:
    existing = conn.execute(
        "SELECT id FROM users WHERE email = ?", (DEMO_CUSTOMER_EMAIL,)
    ).fetchone()
    if existing is None:
        conn.execute(
            """
            INSERT INTO users (id, email, full_name, phone, password_hash, account_type, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'CUSTOMER', 1, ?, ?)
            """,
            (
                DEMO_CUSTOMER_ID,
                DEMO_CUSTOMER_EMAIL,
                "Arjun Mehta",
                "+91 98450 22109",
                hash_password(demo_pw),
                now_iso,
                now_iso,
            ),
        )
    conn.execute(
        """
        INSERT OR IGNORE INTO customer_profiles (
            user_id, diet_preference, allergens_json, allergen_ingredients_json,
            spice_level, default_budget, favourite_restaurant_ids_json, updated_at
        ) VALUES (?, 'ANY', '[]', '[]', 'MEDIUM', 450, ?, ?)
        """,
        (
            DEMO_CUSTOMER_ID,
            json.dumps([SEED_RESTAURANT_ID]),
            now_iso,
        ),
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO customer_addresses (id, user_id, label, line1, landmark, area, city, pincode, lat, lng, is_default, created_at)
        VALUES (?, ?, 'Home', '42, 6th Cross, HAL 2nd Stage', 'Near Metro Pillar 54', 'Indiranagar', 'Bengaluru', '560038', 12.9716, 77.6412, 1, ?)
        """,
        ("addr-demo-home", DEMO_CUSTOMER_ID, now_iso),
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO customer_addresses (id, user_id, label, line1, landmark, area, city, pincode, lat, lng, is_default, created_at)
        VALUES (?, ?, 'Work', 'WeWork Prestige Central, Infantry Rd', 'Opposite Commercial St', 'Shivajinagar', 'Bengaluru', '560001', 12.9815, 77.6050, 0, ?)
        """,
        ("addr-demo-work", DEMO_CUSTOMER_ID, now_iso),
    )


def _seed_restaurant_staff(conn, now_iso: str, demo_pw: str) -> None:
    staff_users = (
        (DEMO_OWNER_ID, DEMO_OWNER_EMAIL, "Raghavendra Rao", "+91 98450 11001", "OWNER", "Owner · Full Kitchen"),
        (DEMO_HANDLER_1_ID, DEMO_HANDLER_1_EMAIL, "Kiran Shetty", "+91 98450 11002", "HANDLER", "Dosa & Hot Tawa Line"),
        (DEMO_HANDLER_2_ID, DEMO_HANDLER_2_EMAIL, "Divya Menon", "+91 98450 11003", "HANDLER", "Packing & Dispatch Counter"),
    )
    for uid, email, name, phone, role, station in staff_users:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO users (id, email, full_name, phone, password_hash, account_type, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'RESTAURANT', 1, ?, ?)
                """,
                (uid, email, name, phone, hash_password(demo_pw), now_iso, now_iso),
            )
        conn.execute(
            """
            INSERT OR IGNORE INTO restaurant_memberships (
                id, user_id, restaurant_id, membership_role, station_label,
                is_active, created_by_user_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)
            """,
            (f"mem-seed-{uid[-12:]}", uid, SEED_RESTAURANT_ID, role, station, DEMO_OWNER_ID, now_iso, now_iso),
        )


def _seed_delivery_partners(conn, now_iso: str, demo_pw: str) -> None:
    for dp_id, uid, email, full_name, phone, vehicle, rating, rating_count, lat, lng in DELIVERY_PARTNER_ACCOUNTS:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO users (id, email, full_name, phone, password_hash, account_type, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'DELIVERY_PARTNER', 1, ?, ?)
                """,
                (uid, email, full_name, phone, hash_password(demo_pw), now_iso, now_iso),
            )
        conn.execute(
            """
            INSERT OR IGNORE INTO customer_profiles (
                user_id, diet_preference, allergens_json, allergen_ingredients_json,
                spice_level, default_budget, favourite_restaurant_ids_json, updated_at
            ) VALUES (?, 'ANY', '[]', '[]', 'MEDIUM', 450, '[]', ?)
            """,
            (uid, now_iso),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO customer_addresses (id, user_id, label, line1, landmark, area, city, pincode, lat, lng, is_default, created_at)
            VALUES (?, ?, 'Home', '100 Feet Road, Indiranagar', 'Near CMH Metro', 'Indiranagar', 'Bengaluru', '560038', ?, ?, 1, ?)
            """,
            (f"addr-seed-{dp_id}", uid, lat, lng, now_iso),
        )
        existing_dp = conn.execute(
            "SELECT id, user_id FROM delivery_partner_directory WHERE id = ?", (dp_id,)
        ).fetchone()
        if existing_dp is None:
            conn.execute(
                """
                INSERT INTO delivery_partner_directory (
                    id, user_id, display_name, vehicle_label, rating, rating_count,
                    availability_status, current_lat, current_lng, location_updated_at, is_active
                ) VALUES (?, ?, ?, ?, ?, ?, 'AVAILABLE', ?, ?, ?, 1)
                """,
                (dp_id, uid, full_name, vehicle, rating, rating_count, lat, lng, now_iso),
            )
        elif not existing_dp["user_id"]:
            conn.execute(
                """
                UPDATE delivery_partner_directory
                SET user_id = ?, rating = ?, rating_count = ?,
                    current_lat = ?, current_lng = ?,
                    location_updated_at = COALESCE(location_updated_at, ?)
                WHERE id = ?
                """,
                (uid, rating, rating_count, lat, lng, now_iso, dp_id),
            )


def _seed_admin_account(conn, now_iso: str, demo_pw: str) -> None:
    existing = conn.execute(
        "SELECT id FROM users WHERE email = ?", (DEMO_ADMIN_EMAIL,)
    ).fetchone()
    if existing is None:
        conn.execute(
            """
            INSERT INTO users (id, email, full_name, phone, password_hash, account_type, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'CUSTOMER', 1, ?, ?)
            """,
            (
                DEMO_ADMIN_ID,
                DEMO_ADMIN_EMAIL,
                "Priya Nair",
                "+91 98450 90001",
                hash_password(demo_pw),
                now_iso,
                now_iso,
            ),
        )
    conn.execute(
        """
        INSERT OR IGNORE INTO customer_profiles (
            user_id, diet_preference, allergens_json, allergen_ingredients_json,
            spice_level, default_budget, favourite_restaurant_ids_json, updated_at
        ) VALUES (?, 'ANY', '[]', '[]', 'MEDIUM', 450, '[]', ?)
        """,
        (DEMO_ADMIN_ID, now_iso),
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO customer_addresses (
            id, user_id, label, line1, landmark, area, city, pincode, lat, lng, is_default, created_at
        ) VALUES (?, ?, 'Office', '12, Residency Road, Ashok Nagar', 'Near Richmond Circle', 'Ashok Nagar', 'Bengaluru', '560025', 12.9719, 77.6012, 1, ?)
        """,
        ("addr-demo-admin", DEMO_ADMIN_ID, now_iso),
    )


def _seed_crm_accounts(conn, now_iso: str, demo_pw: str) -> None:
    crm_accounts = (
        (DEMO_CRM_MANAGER_ID, DEMO_CRM_MANAGER_EMAIL, "Ananya Rao", "+91 98450 88001", "CUSTOMER_RELATIONSHIP_MANAGER"),
        (DEMO_CRM_AGENT_1_ID, DEMO_CRM_AGENT_1_EMAIL, "Vikram Nair", "+91 98450 88002", "CUSTOMER_RELATIONSHIP_AGENT"),
        (DEMO_CRM_AGENT_2_ID, DEMO_CRM_AGENT_2_EMAIL, "Meenakshi Iyer", "+91 98450 88003", "CUSTOMER_RELATIONSHIP_AGENT"),
    )
    for uid, email, full_name, phone, acct_type in crm_accounts:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO users (
                    id, email, full_name, phone, password_hash, account_type,
                    is_active, auth_provider, avatar_url, email_verified, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, 'PASSWORD', '', 1, ?, ?)
                """,
                (uid, email, full_name, phone, hash_password(demo_pw), acct_type, now_iso, now_iso),
            )


def _sync_picker_demo_passwords(conn, now_iso: str) -> None:
    """Reset the 10 fixed demo-picker identities to the configured demo password."""
    accounts = (
        (DEMO_ADMIN_ID, DEMO_ADMIN_EMAIL, "CUSTOMER"),
        (DEMO_CUSTOMER_ID, DEMO_CUSTOMER_EMAIL, "CUSTOMER"),
        (DEMO_OWNER_ID, DEMO_OWNER_EMAIL, "RESTAURANT"),
        (DEMO_HANDLER_1_ID, DEMO_HANDLER_1_EMAIL, "RESTAURANT"),
        (DEMO_HANDLER_2_ID, DEMO_HANDLER_2_EMAIL, "RESTAURANT"),
        (DEMO_DELIVERY_PARTNER_1_ID, DEMO_DELIVERY_PARTNER_1_EMAIL, "DELIVERY_PARTNER"),
        (DEMO_DELIVERY_PARTNER_2_ID, DEMO_DELIVERY_PARTNER_2_EMAIL, "DELIVERY_PARTNER"),
        (DEMO_CRM_MANAGER_ID, DEMO_CRM_MANAGER_EMAIL, "CUSTOMER_RELATIONSHIP_MANAGER"),
        (DEMO_CRM_AGENT_1_ID, DEMO_CRM_AGENT_1_EMAIL, "CUSTOMER_RELATIONSHIP_AGENT"),
        (DEMO_CRM_AGENT_2_ID, DEMO_CRM_AGENT_2_EMAIL, "CUSTOMER_RELATIONSHIP_AGENT"),
    )
    password = get_demo_password()
    for user_id, email, account_type in accounts:
        user = conn.execute(
            "SELECT password_hash FROM users WHERE id = ? AND email = ? AND account_type = ?",
            (user_id, email, account_type),
        ).fetchone()
        if user is not None and not verify_password(password, user["password_hash"]):
            conn.execute(
                "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ? AND email = ? AND account_type = ?",
                (hash_password(password), now_iso, user_id, email, account_type),
            )
