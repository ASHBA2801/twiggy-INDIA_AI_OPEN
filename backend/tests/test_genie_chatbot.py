from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent import llm_service
from app.database.db import init_db
from app.database.seed import seed_db
from app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "genie_test.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_path))
    # Clear LLM keys by default so tests are deterministic unless explicitly set
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    init_db()
    seed_db()
    app = create_app()
    with TestClient(app) as c:
        yield c


def _register(client: TestClient, email: str, full_name: str = "Ananya Rao") -> dict:
    res = client.post(
        "/api/auth/register",
        json={"email": email, "password": "SafePass123!", "full_name": full_name},
    )
    assert res.status_code == 201, res.text
    return res.json()


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_genie_requires_authentication(client):
    assert client.post("/api/customer/genie/chat", json={"message": "Find dosa"}).status_code == 401
    assert client.get("/api/customer/genie/recommendations").status_code == 401


def test_genie_gemini_primary_uses_header_and_strips_hallucinated_dishes(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key")

    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        assert "test-gemini-key" not in str(request.url)
        assert request.headers.get("x-goog-api-key") == "test-gemini-key"
        llm_json = {
            "tool": "search_restaurants",
            "filters": {"veg_only": True, "max_price": 220},
            "recommended_dish_ids": ["fake-hallucinated-dish", "dish-ghee-podi-dosa"],
            "reply": "Try Crispy Ghee Podi Roast Dosa for a crisp vegetarian pick under ₹220.",
        }
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(llm_json)}]}}
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    orig_fn = llm_service.generate_genie_llm_decision
    monkeypatch.setattr(
        "app.agent.router.generate_genie_llm_decision",
        lambda sys_p, usr_p: orig_fn(sys_p, usr_p, transport=transport),
    )

    reg = _register(client, "geminiprimary@example.com")
    res = client.post(
        "/api/customer/genie/chat",
        headers=_headers(reg["access_token"]),
        json={"message": "Find vegetarian food under ₹220"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(captured) == 1
    assert "gemini-3.1-flash-lite:generateContent" in str(captured[0].url)
    assert body["provider_used"] == "gemini"
    assert body["model_used"] == "gemini-3.1-flash-lite"
    assert body["fallback_triggered"] is False
    assert body["tool_used"] == "search_restaurants"
    assert body["recommendations"]
    rec_ids = [d["dish_id"] for d in body["recommendations"]]
    assert "fake-hallucinated-dish" not in rec_ids
    assert all(d["is_veg"] and d["price"] <= 220 for d in body["recommendations"])


def test_genie_gemini_404_retries_next_flash_lite_model(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.1-flash-lite")

    called_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        called_urls.append(str(request.url))
        if "gemini-3.1-flash-lite" in str(request.url):
            return httpx.Response(404, json={"error": {"message": "model not found"}})
        llm_json = {
            "tool": "search_restaurants",
            "filters": {"veg_only": True},
            "recommended_dish_ids": ["dish-ghee-podi-dosa"],
            "reply": "Crispy Ghee Podi Roast Dosa is a top vegetarian choice nearby.",
        }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(llm_json)}]}}]},
        )

    transport = httpx.MockTransport(handler)
    orig_fn = llm_service.generate_genie_llm_decision
    monkeypatch.setattr(
        "app.agent.router.generate_genie_llm_decision",
        lambda sys_p, usr_p: orig_fn(sys_p, usr_p, transport=transport),
    )

    reg = _register(client, "gemini404@example.com")
    res = client.post(
        "/api/customer/genie/chat",
        headers=_headers(reg["access_token"]),
        json={"message": "Recommend veg dishes"},
    )
    assert res.status_code == 200
    body = res.json()
    assert len(called_urls) == 2
    assert "gemini-2.5-flash-lite" in called_urls[1]
    assert body["provider_used"] == "gemini"
    assert body["model_used"] == "gemini-2.5-flash-lite"
    assert body["fallback_triggered"] is False


def test_genie_openrouter_failsafe_engages_when_gemini_fails(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-or-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemini-2.5-flash-lite")

    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        if request.url.host == "generativelanguage.googleapis.com":
            return httpx.Response(503, json={"error": "overloaded"})
        assert request.url.host == "openrouter.ai"
        assert request.headers.get("authorization") == "Bearer test-or-key"
        llm_json = {
            "tool": "search_restaurants",
            "filters": {"spice_level": "Mild"},
            "recommended_dish_ids": [],
            "reply": "OpenRouter backup recommends mild, comforting dishes available now.",
        }
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(llm_json)}}]},
        )

    transport = httpx.MockTransport(handler)
    orig_fn = llm_service.generate_genie_llm_decision
    monkeypatch.setattr(
        "app.agent.router.generate_genie_llm_decision",
        lambda sys_p, usr_p: orig_fn(sys_p, usr_p, transport=transport),
    )

    reg = _register(client, "failsafe@example.com")
    res = client.post(
        "/api/customer/genie/chat",
        headers=_headers(reg["access_token"]),
        json={"message": "Recommend mild food"},
    )
    assert res.status_code == 200
    body = res.json()
    assert hosts == ["generativelanguage.googleapis.com", "openrouter.ai"]
    assert body["provider_used"] == "openrouter"
    assert body["model_used"] == "google/gemini-2.5-flash-lite"
    assert body["fallback_triggered"] is True
    assert body["recommendations"]
    assert all(d["spice_level"].upper() == "MILD" for d in body["recommendations"])


def test_genie_local_fallback_when_both_providers_fail(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-or-key")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "down"})

    transport = httpx.MockTransport(handler)
    orig_fn = llm_service.generate_genie_llm_decision
    monkeypatch.setattr(
        "app.agent.router.generate_genie_llm_decision",
        lambda sys_p, usr_p: orig_fn(sys_p, usr_p, transport=transport),
    )

    reg = _register(client, "localfb@example.com")
    res = client.post(
        "/api/customer/genie/chat",
        headers=_headers(reg["access_token"]),
        json={"message": "Find veg food under ₹200"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["provider_used"] == "local_fallback"
    assert body["fallback_triggered"] is True
    assert body["recommendations"]
    assert all(d["is_veg"] and d["price"] <= 200 for d in body["recommendations"])


def test_genie_food_filters_allergens_multiturn_and_fast_delivery_routing(client):
    reg = _register(client, "filters@example.com")
    hdr = _headers(reg["access_token"])

    # Set profile allergen ingredient so /recommendations avoids it when possible
    patch_prof = client.patch(
        "/api/customer/profile",
        headers=hdr,
        json={"diet_preference": "VEG", "allergen_ingredients": ["Ghee"]},
    )
    assert patch_prof.status_code == 200

    overview = client.get("/api/customer/genie/recommendations", headers=hdr)
    assert overview.status_code == 200
    ov_body = overview.json()
    assert ov_body["profile_summary"]["diet_preference"] == "VEG"
    assert ov_body["profile_summary"]["allergens_count"] >= 1
    assert ov_body["recommendations"]
    assert all(not d["has_allergen_warning"] for d in ov_body["recommendations"])
    assert "gemini_configured" in ov_body["provider_status"]

    # High protein filter (matches dairy-free Green Moong Pesarattu on single seeded restaurant)
    hp_res = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Recommend high protein dishes"},
    )
    assert hp_res.status_code == 200
    hp_recs = hp_res.json()["recommendations"]
    assert hp_recs
    assert all(d["protein_g"] >= 16 for d in hp_recs)

    # Allergen exclusion filter ("without ghee")
    no_ghee = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Recommend South Indian dishes without ghee"},
    )
    assert no_ghee.status_code == 200
    for d in no_ghee.json()["recommendations"]:
        assert "ghee" not in d["dish_name"].lower()

    # Multi-turn refinement carry-over ("Find dosa" -> "Under ₹180")
    refined = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={
            "message": "Under ₹180",
            "history": [
                {"role": "user", "content": "Find dosa"},
                {"role": "assistant", "content": "Here are dosa picks near you."},
            ],
        },
    )
    assert refined.status_code == 200
    ref_body = refined.json()
    assert ref_body["recommendations"]
    assert all(d["price"] <= 180 for d in ref_body["recommendations"])
    assert any("dosa" in d["dish_name"].lower() for d in ref_body["recommendations"])

    # Fast delivery food query must route to search_restaurants, NOT track_order!
    fast_res = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Recommend fast delivery food under 25 mins"},
    )
    assert fast_res.status_code == 200
    fast_body = fast_res.json()
    assert fast_body["tool_used"] == "search_restaurants"
    assert fast_body["recommendations"]
    assert all(d["delivery_time_mins"] <= 25 for d in fast_body["recommendations"])


def test_genie_lactose_intolerance_context_memory_across_turns_excludes_all_milk_and_dairy(client):
    reg = _register(client, "lactose@example.com")
    hdr = _headers(reg["access_token"])

    # Helper to verify no dish contains Dairy allergen or real dairy ingredients
    from app.database.db import get_connection
    from app.modules.customers.allergens import match_dish_allergens

    def _assert_no_dairy(recs: list[dict], reply: str = "") -> None:
        with get_connection() as conn:
            for d in recs:
                row = conn.execute(
                    "SELECT ingredients_json, allergens_json FROM menu_items WHERE id = ?",
                    (d["dish_id"],),
                ).fetchone()
                assert row is not None
                hits = match_dish_allergens(
                    json.loads(row["ingredients_json"]),
                    json.loads(row["allergens_json"]),
                    [],
                    ["lactose"],
                )
                assert not hits, f"Dish {d['dish_name']} leaked dairy: {hits}"
        if reply:
            for dairy_dish in (
                "Chikmagalur Degree Filter Coffee",
                "Iranian Pistachio Saffron Tres Leches",
                "Alphonso Mango Basque Cheesecake",
                "Classic Espresso Mascarpone Tiramisu",
                "Saffron Double ka Meetha",
                "Burrata & San Marzano Margherita",
            ):
                assert dairy_dish.lower() not in reply.lower()

    # Turn 1: User declares lactose intolerance
    turn1 = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "I'm lactose intolerant"},
    )
    assert turn1.status_code == 200, turn1.text
    t1_body = turn1.json()
    assert "Lactose & Dairy-Free" in t1_body["remembered_preferences"]
    assert t1_body["recommendations"]
    _assert_no_dairy(t1_body["recommendations"], t1_body["reply"])

    # Turn 2: Next chat message WITH history asks generically for food items
    turn2 = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={
            "message": "Give me a list of food items",
            "history": [
                {"role": "user", "content": "I'm lactose intolerant"},
                {"role": "assistant", "content": t1_body["reply"]},
            ],
        },
    )
    assert turn2.status_code == 200, turn2.text
    t2_body = turn2.json()
    assert "Lactose & Dairy-Free" in t2_body["remembered_preferences"]
    assert t2_body["recommendations"]
    _assert_no_dairy(t2_body["recommendations"], t2_body["reply"])

    # Turn 3: Even with empty client history (simulating reload/sliding window),
    # server-side persistent memory MUST still exclude all milk/dairy items while allowing plant milks!
    turn3 = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Recommend dosas or vadas", "history": []},
    )
    assert turn3.status_code == 200, turn3.text
    t3_body = turn3.json()
    assert "Lactose & Dairy-Free" in t3_body["remembered_preferences"]
    assert t3_body["recommendations"]
    _assert_no_dairy(t3_body["recommendations"], t3_body["reply"])

    # Asking specifically for desserts/drinks when all seeded ones contain dairy must NOT leak dairy
    turn3_dairy = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Recommend desserts or drinks", "history": []},
    )
    assert turn3_dairy.status_code == 200, turn3_dairy.text
    _assert_no_dairy(turn3_dairy.json()["recommendations"], turn3_dairy.json()["reply"])

    # Plant-milk dishes remain safe for lactose-intolerant customers
    overview = client.get("/api/customer/genie/recommendations", headers=hdr)
    assert overview.status_code == 200
    ov_body = overview.json()
    assert "Lactose & Dairy-Free" in ov_body["remembered_preferences"]
    assert len(ov_body["saved_history"]) >= 4
    _assert_no_dairy(ov_body["recommendations"])

    # Verify plant milk matching specifically does NOT false-positive
    assert (
        match_dish_allergens(
            [{"name": "Barista Oat Milk"}],
            ["Gluten"],
            [],
            ["lactose"],
        )
        == []
    )
    assert (
        match_dish_allergens(
            [{"name": "First-Press Coconut Milk"}],
            [],
            [],
            ["milk"],
        )
        == []
    )

    # Clear memory via DELETE endpoint
    clr = client.delete("/api/customer/genie/memory", headers=hdr)
    assert clr.status_code == 200
    assert clr.json()["cleared"] is True

    overview_after = client.get("/api/customer/genie/recommendations", headers=hdr).json()
    assert overview_after["remembered_preferences"] == []
    assert overview_after["saved_history"] == []


def test_genie_llm_hallucinated_milk_reply_is_replaced_when_lactose_intolerant(
    client, monkeypatch
):
    reg = _register(client, "llmguard@example.com")
    hdr = _headers(reg["access_token"])

    # Turn 1 sets persistent lactose intolerance memory
    t1 = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "I am lactose intolerant"},
    )
    assert t1.status_code == 200
    assert "Lactose & Dairy-Free" in t1.json()["remembered_preferences"]

    # Turn 2: Simulate an LLM that forgets exclude_allergens and suggests milk dishes
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    captured_prompt: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        body_json = json.loads(request.content.decode("utf-8"))
        # Confirm multi-turn contents include the prior user turn and catalog excludes dairy
        assert len(body_json["contents"]) >= 2
        captured_prompt["last"] = body_json["contents"][-1]["parts"][0]["text"]
        unsafe_llm = {
            "tool": "search_restaurants",
            "filters": {},
            "recommended_dish_ids": ["dish-filter-coffee", "dish-mango-cheesecake"],
            "reply": "Try Chikmagalur Degree Filter Coffee and Alphonso Mango Basque Cheesecake!",
        }
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(unsafe_llm)}]}}
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    orig_fn = llm_service.generate_genie_llm_decision
    monkeypatch.setattr(
        "app.agent.router.generate_genie_llm_decision",
        lambda sys_p, usr_p: orig_fn(sys_p, usr_p, transport=transport),
    )

    t2 = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={
            "message": "What should I drink or eat next?",
            "history": [
                {"role": "user", "content": "I am lactose intolerant"},
                {"role": "assistant", "content": t1.json()["reply"]},
            ],
        },
    )
    assert t2.status_code == 200, t2.text
    t2_body = t2.json()

    # Pre-filtered catalog sent to Gemini must NOT contain dairy dishes
    assert "dish-filter-coffee" not in captured_prompt["last"]
    assert "dish-mango-cheesecake" not in captured_prompt["last"]

    # Response recommendations & reply must NOT contain milk/dairy dishes
    rec_ids = [d["dish_id"] for d in t2_body["recommendations"]]
    assert "dish-filter-coffee" not in rec_ids
    assert "dish-mango-cheesecake" not in rec_ids
    assert "filter coffee" not in t2_body["reply"].lower()
    assert "cheesecake" not in t2_body["reply"].lower()
    assert "Lactose & Dairy-Free" in t2_body["remembered_preferences"]


def test_genie_food_query_returns_dish_action_cards_and_restaurant_query_returns_restaurant_cards(
    client,
):
    reg = _register(client, "dishcards@example.com")
    hdr = _headers(reg["access_token"])

    food_res = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Find me some food."},
    )
    assert food_res.status_code == 200, food_res.text
    food_body = food_res.json()
    assert food_body["recommendations"]
    assert food_body["action_cards"]
    rec_ids = {d["dish_id"] for d in food_body["recommendations"]}
    assert all(card["type"] == "dish" for card in food_body["action_cards"])
    assert all(card["id"] in rec_ids for card in food_body["action_cards"])

    rest_res = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Show me top restaurants nearby"},
    )
    assert rest_res.status_code == 200, rest_res.text
    rest_body = rest_res.json()
    assert rest_body["action_cards"]
    assert all(card["type"] == "restaurant" for card in rest_body["action_cards"])


def test_genie_smart_order_spicy_budget_history_fastest_and_permission_gate(client):
    reg_a = _register(client, "smartorder_a@example.com", full_name="Riya Kapoor")
    hdr_a = _headers(reg_a["access_token"])
    reg_b = _register(client, "smartorder_b@example.com", full_name="Other User")
    hdr_b = _headers(reg_b["access_token"])

    # Ensure user A has a saved address near Indiranagar
    addrs = client.get("/api/customer/addresses", headers=hdr_a).json()
    if not addrs:
        c_addr = client.post(
            "/api/customer/addresses",
            headers=hdr_a,
            json={
                "label": "Home",
                "line1": "100 Feet Road, Indiranagar",
                "area": "Indiranagar",
                "city": "Bengaluru",
                "pincode": "560038",
                "lat": 12.9716,
                "lng": 77.6412,
                "is_default": True,
            },
        )
        assert c_addr.status_code == 201
        addr_id = c_addr.json()["id"]
    else:
        addr_id = addrs[0]["id"]

    # Seed user A's order history with Dakshin Heritage Tiffin's spicy uttapam
    assert (
        client.put(
            "/api/customer/cart/items",
            headers=hdr_a,
            json={"menu_item_id": "dish-guntur-podi-uttapam", "quantity": 1},
        ).status_code
        == 200
    )
    prior_order = client.post(
        "/api/customer/orders",
        headers=hdr_a,
        json={"address_id": addr_id, "payment_method": "UPI"},
    )
    assert prior_order.status_code == 201
    initial_order_count = len(client.get("/api/customer/orders", headers=hdr_a).json())

    # Ask Genie to order autonomously: spicy, ~Rs. 300, fast
    prop_res = client.post(
        "/api/customer/genie/chat",
        headers=hdr_a,
        json={"message": "Order me anything spicy for about Rs. 300, I want it fast"},
    )
    assert prop_res.status_code == 200, prop_res.text
    prop = prop_res.json()
    assert prop["tool_used"] == "place_order"
    assert prop["requires_confirmation"] is True
    assert prop["order_placed"] is False
    pending = prop["pending_action"]
    assert pending is not None
    assert pending["action_type"] == "place_smart_order"
    assert pending["status"] == "PENDING"
    assert any("Fastest" in r or "fast" in r.lower() for r in pending["selection_reasons"])
    assert any("Ordered" in r or "Spicy" in r for r in pending["selection_reasons"])

    detail_map = {d["label"]: d["value"] for d in pending["details"]}
    assert "Dakshin Heritage Tiffin" in detail_map["Restaurant"]
    assert "Guntur Chilli Podi Uttapam" in detail_map["Items"]

    # Zero new orders placed before approval!
    assert len(client.get("/api/customer/orders", headers=hdr_a).json()) == initial_order_count

    # Cross-user authorization: User B CANNOT approve User A's pending action
    cross = client.post(
        f"/api/customer/genie/actions/{pending['action_id']}/confirm",
        headers=hdr_b,
        json={"decision": "APPROVE"},
    )
    assert cross.status_code == 403

    # User A approves -> order is placed!
    ok = client.post(
        f"/api/customer/genie/actions/{pending['action_id']}/confirm",
        headers=hdr_a,
        json={"decision": "APPROVE"},
    )
    assert ok.status_code == 200, ok.text
    ok_body = ok.json()
    assert ok_body["order_placed"] is True
    assert ok_body["resolved_action_status"] == "APPROVED"
    assert len(client.get("/api/customer/orders", headers=hdr_a).json()) == initial_order_count + 1

    # Re-approving the same action returns 409 Conflict
    dup = client.post(
        f"/api/customer/genie/actions/{pending['action_id']}/confirm",
        headers=hdr_a,
        json={"decision": "APPROVE"},
    )
    assert dup.status_code == 409

    # Rejecting a smart order via conversational "No, cancel" leaves order count unchanged
    prop2 = client.post(
        "/api/customer/genie/chat",
        headers=hdr_a,
        json={"message": "Order me anything spicy for about Rs. 300, I want it fast"},
    ).json()
    assert prop2["requires_confirmation"] is True
    rej = client.post(
        "/api/customer/genie/chat",
        headers=hdr_a,
        json={"message": "No, cancel"},
    )
    assert rej.status_code == 200
    assert rej.json()["resolved_action_status"] == "REJECTED"
    assert len(client.get("/api/customer/orders", headers=hdr_a).json()) == initial_order_count + 1


def test_genie_food_review_enhancement_and_permission_gate(client, monkeypatch):
    reg = _register(client, "reviewer@example.com", full_name="Devansh Mehta")
    hdr = _headers(reg["access_token"])

    # Place an order first so the user has an actual meal to review
    addrs = client.get("/api/customer/addresses", headers=hdr).json()
    addr_id = (
        addrs[0]["id"]
        if addrs
        else client.post(
            "/api/customer/addresses",
            headers=hdr,
            json={
                "label": "Home",
                "line1": "CMH Road, Indiranagar",
                "area": "Indiranagar",
                "city": "Bengaluru",
                "pincode": "560038",
                "lat": 12.9716,
                "lng": 77.6412,
                "is_default": True,
            },
        ).json()["id"]
    )
    assert (
        client.put(
            "/api/customer/cart/items",
            headers=hdr,
            json={"menu_item_id": "dish-ghee-podi-dosa", "quantity": 1},
        ).status_code
        == 200
    )
    order = client.post(
        "/api/customer/orders",
        headers=hdr,
        json={"address_id": addr_id, "payment_method": "UPI"},
    ).json()

    rest_before = client.get(
        "/api/customer/restaurants/rest-vidyarthi-tiffin", headers=hdr
    ).json()
    count_before = rest_before["rating_count"]
    reviews_before = len(rest_before.get("reviews", []))

    # User reports bad/spoilt food
    rev_prop = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "The food I ordered is spoilt or tastes bad"},
    )
    assert rev_prop.status_code == 200, rev_prop.text
    body = rev_prop.json()
    assert body["tool_used"] == "submit_review"
    assert body["requires_confirmation"] is True
    assert body["review_submitted"] is False
    pending = body["pending_action"]
    assert pending is not None
    assert pending["action_type"] == "submit_review"
    editable = pending["editable_review"]
    assert editable["rating"] <= 2
    assert editable["original_comment"] == "The food I ordered is spoilt or tastes bad"
    assert "Crispy Ghee Podi Roast Dosa" in editable["enhanced_comment"]
    assert "Dakshin Heritage Tiffin" in editable["enhanced_comment"]

    # Nothing written to DB before user approval
    rest_mid = client.get(
        "/api/customer/restaurants/rest-vidyarthi-tiffin", headers=hdr
    ).json()
    assert rest_mid["rating_count"] == count_before

    # Approve via conversational confirmation ("Yes, go ahead")
    approve = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Yes, go ahead"},
    )
    assert approve.status_code == 200, approve.text
    app_body = approve.json()
    assert app_body["review_submitted"] is True
    assert app_body["resolved_action_status"] == "APPROVED"
    assert "Report order issue for refund support" in app_body["follow_up_suggestions"]

    # Verify restaurant detail endpoint exposes the enhanced review & updated rating_count
    rest_after = client.get(
        "/api/customer/restaurants/rest-vidyarthi-tiffin", headers=hdr
    ).json()
    assert rest_after["rating_count"] == count_before + 1
    assert len(rest_after["reviews"]) >= reviews_before
    assert any(
        "Crispy Ghee Podi Roast Dosa" in r["comment"] and r["customer_name"] == "Devansh Mehta"
        for r in rest_after["reviews"]
    )

    # Also verify LLM-backed enhancement path with mocked Gemini response
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")

    def handler(request: httpx.Request) -> httpx.Response:
        llm_json = {
            "rating": 1,
            "enhanced_comment": "The Crispy Ghee Podi Roast Dosa arrived spoilt and tasted unpleasant; please inspect freshness urgently.",
        }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(llm_json)}]}}]},
        )

    transport = httpx.MockTransport(handler)
    orig_fn = llm_service.generate_genie_llm_decision
    monkeypatch.setattr(
        "app.agent.action_service.generate_genie_llm_decision",
        lambda sys_p, usr_p: orig_fn(sys_p, usr_p, transport=transport),
    )
    llm_rev = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "The food I ordered is spoilt"},
    ).json()
    assert llm_rev["provider_used"] == "gemini"
    assert "arrived spoilt and tasted unpleasant" in llm_rev["pending_action"]["editable_review"]["enhanced_comment"]
    assert order["id"] in llm_rev["pending_action"]["details"][0]["value"]


def test_genie_permission_gated_coupon_reorder_cancel_ticket_and_profile_actions(client):
    reg = _register(client, "actions@example.com", full_name="Kiran Patel")
    hdr = _headers(reg["access_token"])

    # Create an order so reorder, cancel, and ticket all have real data
    addrs = client.get("/api/customer/addresses", headers=hdr).json()
    addr_id = (
        addrs[0]["id"]
        if addrs
        else client.post(
            "/api/customer/addresses",
            headers=hdr,
            json={
                "label": "Home",
                "line1": "12th Main, Indiranagar",
                "area": "Indiranagar",
                "city": "Bengaluru",
                "pincode": "560038",
                "lat": 12.9716,
                "lng": 77.6412,
                "is_default": True,
            },
        ).json()["id"]
    )
    assert (
        client.put(
            "/api/customer/cart/items",
            headers=hdr,
            json={"menu_item_id": "dish-ghee-podi-dosa", "quantity": 2},
        ).status_code
        == 200
    )

    # 1. Manage cart options (apply best coupon)
    coup = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Apply best coupon"},
    ).json()
    assert coup["requires_confirmation"] is True
    assert coup["pending_action"]["action_type"] == "manage_cart_options"
    assert client.get("/api/customer/cart", headers=hdr).json()["coupon_code"] is None
    client.post(
        f"/api/customer/genie/actions/{coup['pending_action']['action_id']}/confirm",
        headers=hdr,
        json={"decision": "APPROVE"},
    )
    assert client.get("/api/customer/cart", headers=hdr).json()["coupon_code"] is not None

    # Place order directly so we can test ticket, reorder & cancel
    order = client.post(
        "/api/customer/orders",
        headers=hdr,
        json={"address_id": addr_id, "payment_method": "UPI"},
    ).json()

    # 2. Report order issue -> creates order_support_tickets row only on approval
    tkt_prop = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Report order issue for refund support"},
    ).json()
    assert tkt_prop["requires_confirmation"] is True
    assert tkt_prop["pending_action"]["action_type"] == "report_order_issue"
    from app.database.db import get_connection
    with get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) AS c FROM order_support_tickets WHERE order_id = ?", (order["id"],)).fetchone()["c"] == 0
    tkt_ok = client.post(
        f"/api/customer/genie/actions/{tkt_prop['pending_action']['action_id']}/confirm",
        headers=hdr,
        json={"decision": "APPROVE"},
    )
    assert tkt_ok.status_code == 200
    with get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) AS c FROM order_support_tickets WHERE order_id = ?", (order["id"],)).fetchone()["c"] == 1

    # 3. Reorder past order
    re_prop = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Reorder my last order"},
    ).json()
    assert re_prop["requires_confirmation"] is True
    assert re_prop["pending_action"]["action_type"] == "reorder_past_order"
    assert client.get("/api/customer/cart", headers=hdr).json()["item_count"] == 0
    client.post(
        f"/api/customer/genie/actions/{re_prop['pending_action']['action_id']}/confirm",
        headers=hdr,
        json={"decision": "APPROVE"},
    )
    assert client.get("/api/customer/cart", headers=hdr).json()["item_count"] == 2

    # 4. Update profile preferences (budget)
    prof_prop = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Update my profile budget to Rs 350"},
    ).json()
    assert prof_prop["requires_confirmation"] is True
    assert prof_prop["pending_action"]["action_type"] == "update_profile_preferences"
    client.post(
        f"/api/customer/genie/actions/{prof_prop['pending_action']['action_id']}/confirm",
        headers=hdr,
        json={"decision": "APPROVE"},
    )
    assert client.get("/api/customer/profile", headers=hdr).json()["default_budget"] == 350

    # 5. Cancel order (permission-gated)
    can_prop = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Cancel my order"},
    ).json()
    assert can_prop["requires_confirmation"] is True
    assert can_prop["pending_action"]["action_type"] == "cancel_order"
    assert client.get(f"/api/customer/orders/{order['id']}", headers=hdr).json()["status"] == "CONFIRMED"
    client.post(
        f"/api/customer/genie/actions/{can_prop['pending_action']['action_id']}/confirm",
        headers=hdr,
        json={"decision": "APPROVE"},
    )
    assert client.get(f"/api/customer/orders/{order['id']}", headers=hdr).json()["status"] == "CANCELLED"


def test_genie_smart_order_high_protein_overrides_low_protein_order_history_and_stale_turns(client):
    reg = _register(client, "highprot@example.com", full_name="Arjun Test")
    hdr = _headers(reg["access_token"])

    # Mark Dakshin Heritage Tiffin as favourite restaurant
    client.patch(
        "/api/customer/profile",
        headers=hdr,
        json={"toggle_favourite_restaurant_id": "rest-vidyarthi-tiffin"},
    )
    addrs = client.get("/api/customer/addresses", headers=hdr).json()
    addr_id = (
        addrs[0]["id"]
        if addrs
        else client.post(
            "/api/customer/addresses",
            headers=hdr,
            json={
                "label": "Home",
                "line1": "42, 6th Cross, HAL 2nd Stage",
                "area": "Indiranagar",
                "city": "Bengaluru",
                "pincode": "560038",
                "lat": 12.9716,
                "lng": 77.6412,
                "is_default": True,
            },
        ).json()["id"]
    )

    # Seed 4 prior orders of Crispy Ghee Podi Roast Dosa (9g protein) at Dakshin Heritage Tiffin
    for _ in range(4):
        assert (
            client.put(
                "/api/customer/cart/items",
                headers=hdr,
                json={"menu_item_id": "dish-ghee-podi-dosa", "quantity": 1, "replace_restaurant": True},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/customer/orders",
                headers=hdr,
                json={"address_id": addr_id, "payment_method": "UPI"},
            ).status_code
            == 201
        )

    # Inject stale dosa turns into Genie memory
    client.post("/api/customer/genie/chat", headers=hdr, json={"message": "Find dosa"})
    client.post("/api/customer/genie/chat", headers=hdr, json={"message": "Add crispy ghee podi dosa"})

    # Request high-protein smart order
    res = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Order some food for me, anything with high protein"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["requires_confirmation"] is True
    pending = body["pending_action"]
    assert pending["action_type"] == "place_smart_order"

    detail_map = {d["label"]: d["value"] for d in pending["details"]}
    assert "Crispy Ghee Podi Roast Dosa" not in detail_map["Items"]
    assert "Pesarattu" in detail_map["Items"]
    assert "Nutrition" in detail_map
    protein_val = int(detail_map["Nutrition"].split("g protein")[0])
    assert protein_val >= 20
    assert any("High protein" in r for r in pending["selection_reasons"])

    # Also verify sticky lactose-intolerance safety still applies during smart orders
    client.post("/api/customer/genie/chat", headers=hdr, json={"message": "I'm lactose intolerant"})
    res_df = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Order some food for me, anything with high protein"},
    )
    assert res_df.status_code == 200, res_df.text
    pending_df = res_df.json()["pending_action"]
    df_details = {d["label"]: d["value"] for d in pending_df["details"]}
    assert "Dairy" not in df_details["Items"]
    assert "Paneer" not in df_details["Items"]
    assert "Butter" not in df_details["Items"]
    df_protein = int(df_details["Nutrition"].split("g protein")[0])
    assert df_protein >= 20


def test_genie_natural_language_order_tracking_routes_to_track_order(client, monkeypatch):
    from app.agent.llm_service import LLMDecisionResult
    from app.agent.recommendation_service import GenieFoodFilters, merge_llm_filters

    # Disable external LLM calls so natural-language routing is verified deterministically.
    monkeypatch.setattr(
        "app.agent.router.generate_genie_llm_decision",
        lambda *_args, **_kwargs: (None, False, []),
    )

    # Unit checks for LLM non-dish search_query meta-term guard.
    assert merge_llm_filters(GenieFoodFilters(), {"search_query": "order status"}).search_query is None
    assert merge_llm_filters(GenieFoodFilters(), {"search_query": "paneer tikka"}).search_query == "paneer tikka"

    reg = _register(client, "trackme@example.com", full_name="Priya Track")
    hdr = _headers(reg["access_token"])

    # Before any order exists, "where's my food?" must route to track_order.
    empty_res = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "where's my food?"},
    )
    assert empty_res.status_code == 200, empty_res.text
    empty_body = empty_res.json()
    assert empty_body["tool_used"] == "track_order"
    assert "don't have any active orders" in empty_body["reply"].lower()
    assert empty_body["applied_filters"] == []

    # Place a smart order via Genie and confirm with "Yes, go ahead".
    client.post(
        "/api/customer/addresses",
        headers=hdr,
        json={
            "label": "Home",
            "line1": "42, 6th Cross, HAL 2nd Stage",
            "area": "Indiranagar",
            "city": "Bengaluru",
            "pincode": "560038",
            "lat": 12.9716,
            "lng": 77.6412,
            "is_default": True,
        },
    )
    propose_res = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Order me some High protein food"},
    )
    assert propose_res.status_code == 200, propose_res.text
    assert propose_res.json()["requires_confirmation"] is True

    confirm_res = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "Yes, go ahead"},
    )
    assert confirm_res.status_code == 200, confirm_res.text
    confirm_body = confirm_res.json()
    assert confirm_body["order_placed"] is True
    order_id = confirm_body["action_cards"][0]["id"]

    # Every natural-language tracking prompt must route to track_order with empty applied_filters.
    for prompt in (
        "where's my food?",
        "Where is my food",
        "when will my order arrive?",
        "is my food on the way?",
        "how long for my order?",
        "where's my rider?",
        "where is it?",
    ):
        res = client.post(
            "/api/customer/genie/chat",
            headers=hdr,
            json={"message": prompt},
        )
        assert res.status_code == 200, f"{prompt}: {res.text}"
        body = res.json()
        assert body["tool_used"] == "track_order", f"{prompt} -> {body}"
        assert body["applied_filters"] == [], f"{prompt} -> {body['applied_filters']}"
        assert order_id in body["reply"], f"{prompt} -> {body['reply']}"
        assert body["action_cards"] and body["action_cards"][0]["id"] == order_id

    # Stale discovery history passed from the client must still route to track_order.
    hist_res = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={
            "message": "where's my food?",
            "history": [
                {"role": "user", "content": "Order me some High protein food"},
                {"role": "user", "content": "Yes, go ahead"},
            ],
        },
    )
    assert hist_res.status_code == 200, hist_res.text
    assert hist_res.json()["tool_used"] == "track_order"
    assert order_id in hist_res.json()["reply"]

    # Negative checks: food discovery queries must NOT route to track_order.
    for discovery_prompt in ("fast delivery food under 25 mins", "high protein food"):
        d_res = client.post(
            "/api/customer/genie/chat",
            headers=hdr,
            json={"message": discovery_prompt},
        )
        assert d_res.status_code == 200, d_res.text
        assert d_res.json()["tool_used"] != "track_order", discovery_prompt

    # LLM safety net: ambiguous tracking phrasing classified by LLM as track_order.
    monkeypatch.setattr(
        "app.agent.router.generate_genie_llm_decision",
        lambda *_args, **_kwargs: (
            LLMDecisionResult(
                provider="gemini",
                model="gemini-2.5-flash-lite",
                payload={"tool": "track_order", "filters": {}, "recommended_dish_ids": [], "reply": ""},
            ),
            False,
            [],
        ),
    )
    amb_res = client.post(
        "/api/customer/genie/chat",
        headers=hdr,
        json={"message": "any news on my stuff from earlier"},
    )
    assert amb_res.status_code == 200, amb_res.text
    assert amb_res.json()["tool_used"] == "track_order"
    assert order_id in amb_res.json()["reply"]


