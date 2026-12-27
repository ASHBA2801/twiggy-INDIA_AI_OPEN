"""Import the challenge catalog without exposing free-form descriptions to tools."""
import json
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).with_name("challenge")


def seed_challenge(conn, now: str) -> None:
    restaurants = json.loads((DATA / "restaurants.json").read_bytes())
    dishes = json.loads((DATA / "dishes.json").read_bytes())
    menus = defaultdict(list)
    for dish in dishes:
        menus[dish["restaurant_id"]].append(dish)
    if set(menus) != {r["id"] for r in restaurants}:
        raise ValueError("Challenge restaurant and menu IDs disagree")

    for r in restaurants:
        menu = menus[r["id"]]
        average = sum(d["price"] for d in menu) / len(menu)
        conn.execute("""
            INSERT OR IGNORE INTO restaurants (
                id, name, slug, cuisine_tags_json, rating, rating_count,
                delivery_time_mins, cost_for_two, distance_base_km, lat, lng,
                locality, offer_text, is_pure_veg, fssai_license, hero_theme, image_url, is_open
            ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, 0, ?, ?, ?, '', ?, ?, 'emerald-tiffin', '', ?)
        """, (
            r["id"], r["name"], r["id"].lower(), json.dumps([r["cuisine"]]),
            r["rating"], max(d["prep_minutes"] for d in menu) + 15, round(2 * average),
            r["lat"], r["lng"], r["city"], int(all(d["veg_type"] == "veg" for d in menu)),
            "DEMO-" + r["id"], int(r["is_open"]),
        ))
        for d in menu:
            spice = d["spice_level"]
            level = "MILD" if spice < 2 else "MEDIUM" if spice < 4 else "SPICY"
            tags = ["JAIN"] if d["jain_friendly"] else []
            description = f"{d['veg_type']} · Spice {spice}/5 · Prep {d['prep_minutes']} min"
            conn.execute("""
                INSERT OR IGNORE INTO menu_items (
                    id, restaurant_id, category, name, description, price, is_veg,
                    is_bestseller, spice_level, calories, protein_g, carbs_g, fat_g,
                    fiber_g, serving_weight_g, rating, rating_count, ingredients_json,
                    allergens_json, dietary_tags_json, nutrition_source, image_url, is_available,
                    stock_quantity, reserved_quantity, opening_stock_quantity,
                    picked_up_count, manual_out_of_stock, last_stocked_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, 0, 0, 0, 0, 0, 0, ?, 0, '[]',
                          ?, ?, 'Unavailable', '', 1, 40, 0, 40, 0, 0, ?)
            """, (
                d["id"], r["id"], r["cuisine"], d["name"], description, d["price"],
                int(d["veg_type"] == "veg"), level, d["rating"], json.dumps(d["allergens"]),
                json.dumps(tags), now,
            ))
