-- Twiggy PostgreSQL migration generated for AI Nutrition & Menu Stock Lifecycle
-- Name: menu_nutrition_and_stock

ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS fiber_g INTEGER NOT NULL DEFAULT 3;
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS serving_weight_g INTEGER NOT NULL DEFAULT 250;
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS dietary_tags_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS nutrition_source TEXT NOT NULL DEFAULT 'AI Agent · IFCT & USDA Culinary Reference';
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS stock_quantity INTEGER NOT NULL DEFAULT 35;
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS reserved_quantity INTEGER NOT NULL DEFAULT 0;
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS opening_stock_quantity INTEGER NOT NULL DEFAULT 35;
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS picked_up_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS manual_out_of_stock INTEGER NOT NULL DEFAULT 0;
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS last_stocked_at TEXT;

ALTER TABLE orders ADD COLUMN IF NOT EXISTS stock_state TEXT NOT NULL DEFAULT 'NONE';

ALTER TABLE restaurant_business_days ADD COLUMN IF NOT EXISTS opening_stock_recorded_at TEXT;
ALTER TABLE restaurant_business_days ADD COLUMN IF NOT EXISTS opening_stock_by_user_id TEXT REFERENCES users(id);
