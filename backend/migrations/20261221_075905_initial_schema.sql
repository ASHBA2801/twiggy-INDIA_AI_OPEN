-- Twiggy PostgreSQL migration generated at 2026-12-21T07:59:05.906224+00:00
-- Name: initial_schema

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
    lat DOUBLE PRECISION NOT NULL,
    lng DOUBLE PRECISION NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS restaurants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    slug TEXT UNIQUE NOT NULL,
    cuisine_tags_json TEXT NOT NULL,
    rating DOUBLE PRECISION NOT NULL,
    rating_count INTEGER NOT NULL,
    delivery_time_mins INTEGER NOT NULL,
    cost_for_two INTEGER NOT NULL,
    distance_base_km DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    lng DOUBLE PRECISION NOT NULL,
    locality TEXT NOT NULL,
    offer_text TEXT NOT NULL DEFAULT '',
    is_pure_veg INTEGER NOT NULL DEFAULT 0,
    fssai_license TEXT NOT NULL,
    hero_theme TEXT NOT NULL,
    is_open INTEGER NOT NULL DEFAULT 1,
    credited_balance INTEGER NOT NULL DEFAULT 0,
    commission_rate_pct INTEGER NOT NULL DEFAULT 12,
    prep_sla_mins INTEGER NOT NULL DEFAULT 20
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
    rating DOUBLE PRECISION NOT NULL,
    rating_count INTEGER NOT NULL,
    ingredients_json TEXT NOT NULL,
    allergens_json TEXT NOT NULL,
    is_available INTEGER NOT NULL DEFAULT 1,
    food_cost_pct INTEGER NOT NULL DEFAULT 36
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
    status TEXT NOT NULL CHECK (status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY', 'PICKED_UP', 'ON_THE_WAY', 'DELIVERED', 'CANCELLED')),
    assigned_partner_id TEXT REFERENCES delivery_partner_directory(id),
    handled_by_user_id TEXT REFERENCES users(id),
    packed_at TEXT,
    ready_at TEXT,
    picked_up_at TEXT,
    delivered_at TEXT,
    settlement_status TEXT NOT NULL DEFAULT 'PENDING',
    placed_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS restaurant_memberships (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    membership_role TEXT NOT NULL CHECK (membership_role IN ('OWNER', 'HANDLER')),
    station_label TEXT NOT NULL DEFAULT 'General Kitchen',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_by_user_id TEXT REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (user_id, restaurant_id)
);

CREATE TABLE IF NOT EXISTS pickup_qr_keys (
    qr_key TEXT PRIMARY KEY CHECK (length(qr_key) = 6),
    order_id TEXT UNIQUE NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    qr_payload TEXT NOT NULL,
    qr_svg TEXT NOT NULL,
    label_pasted INTEGER NOT NULL DEFAULT 0,
    generated_by_user_id TEXT REFERENCES users(id),
    generated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS qr_key_recycle_pool (
    qr_key TEXT PRIMARY KEY CHECK (length(qr_key) = 6),
    last_order_id TEXT NOT NULL,
    release_reason TEXT NOT NULL,
    released_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS delivery_partner_notifications (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    assigned_partner_id TEXT REFERENCES delivery_partner_directory(id),
    status TEXT NOT NULL CHECK (status IN ('NOTIFIED', 'PICKED_UP', 'CANCELLED')),
    pickup_locality TEXT NOT NULL,
    drop_area TEXT NOT NULL,
    notified_at TEXT NOT NULL,
    picked_up_at TEXT
);

CREATE TABLE IF NOT EXISTS restaurant_business_days (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    business_date TEXT NOT NULL,
    early_claims_used INTEGER NOT NULL DEFAULT 0 CHECK (early_claims_used BETWEEN 0 AND 2),
    auto_credited_at TEXT,
    closed_at TEXT,
    UNIQUE (restaurant_id, business_date)
);

CREATE TABLE IF NOT EXISTS restaurant_settlement_batches (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    business_date TEXT NOT NULL,
    trigger_type TEXT NOT NULL CHECK (trigger_type IN ('EARLY_CLAIM', 'KITCHEN_CLOSED', 'END_OF_DAY')),
    claim_number INTEGER,
    order_count INTEGER NOT NULL,
    gross_total INTEGER NOT NULL,
    commission_total INTEGER NOT NULL,
    net_credited_amount INTEGER NOT NULL,
    initiated_by_user_id TEXT REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS restaurant_payment_cache (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    business_date TEXT NOT NULL,
    order_id TEXT UNIQUE NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    gross_amount INTEGER NOT NULL,
    commission_amount INTEGER NOT NULL,
    food_cost_amount INTEGER NOT NULL,
    net_amount INTEGER NOT NULL,
    profit_amount INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('CACHED', 'CREDITED')),
    settlement_batch_id TEXT REFERENCES restaurant_settlement_batches(id),
    cached_at TEXT NOT NULL,
    credited_at TEXT
);

CREATE TABLE IF NOT EXISTS restaurant_reviews (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    order_id TEXT,
    customer_name TEXT NOT NULL,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    dish_highlight TEXT NOT NULL DEFAULT '',
    comment TEXT NOT NULL,
    created_at TEXT NOT NULL
);
