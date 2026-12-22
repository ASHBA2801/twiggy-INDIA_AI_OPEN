CREATE TABLE IF NOT EXISTS genie_user_memory (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    exclude_allergens_json TEXT NOT NULL DEFAULT '[]',
    dietary_tags_json TEXT NOT NULL DEFAULT '[]',
    veg_only INTEGER,
    pure_veg_kitchen_only INTEGER NOT NULL DEFAULT 0,
    spice_level TEXT,
    recent_turns_json TEXT NOT NULL DEFAULT '[]',
    last_recommended_dish_ids_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);
