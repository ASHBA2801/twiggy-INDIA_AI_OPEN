from app.database.challenge_seed import DATA, seed_challenge
import json


def test_challenge(tmp_path, monkeypatch):
    monkeypatch.setenv("TWIGGY_DB_PATH", str(tmp_path / "fixture.db"))
    from app.database.db import init_db, get_connection

    init_db()
    with get_connection() as conn:
        for _ in range(2):
            seed_challenge(conn, "2026-12-27T00:00:00Z")
        restaurants = json.loads((DATA / "restaurants.json").read_bytes())
        assert len(restaurants) == 120
        for r in restaurants:
            row = conn.execute("SELECT name, offer_text, is_open FROM restaurants WHERE id=?", (r["id"],)).fetchone()
            assert tuple(row) == (r["name"], "", int(r["is_open"]))
        dishes = json.loads((DATA / "dishes.json").read_bytes())
        assert len(dishes) == 3000
        for d in dishes:
            row = conn.execute("SELECT restaurant_id, price, is_veg, allergens_json FROM menu_items WHERE id=?", (d["id"],)).fetchone()
            assert tuple(row) == (d["restaurant_id"], d["price"], int(d["veg_type"] == "veg"), json.dumps(d["allergens"]))
        intents = json.loads((DATA / "intents.json").read_bytes())
        assert len(intents) == 40
        assert all(i["text"] and i["expect"] for i in intents)
