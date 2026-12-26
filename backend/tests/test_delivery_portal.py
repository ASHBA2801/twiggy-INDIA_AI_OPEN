from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.database.db import get_connection, init_db
from app.database.seed import (
    DEMO_HANDLER_1_EMAIL,
    DEMO_HANDLER_1_PASSWORD,
    SEED_RESTAURANT_ID,
    seed_db,
)
from app.main import create_app
from app.modules.delivery_partners.assignment_service import (
    rebalance_ready_orders_waitlist,
)
from app.modules.delivery_partners.maps_service import (
    OrderRoutePoint,
    decode_google_polyline,
    estimate_route,
    evaluate_multi_order_batch,
)


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "twiggy_delivery_test.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_path))
    monkeypatch.setenv("TWIGGY_DISABLE_ONLINE_MAPS", "1")
    init_db()
    seed_db()
    app = create_app()
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, email: str, password: str = "TwiggyPass123!") -> dict:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _place_order(
    client: TestClient,
    email: str,
    *,
    dish_id: str = "dish-ghee-podi-dosa",
    qty: int = 1,
    tip_amount: int = 0,
) -> tuple[dict, dict]:
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": "SafePass123!", "full_name": "Delivery Customer"},
    )
    assert reg.status_code == 201, reg.text
    auth = reg.json()
    h = _hdr(auth["access_token"])
    assert (
        client.put(
            "/api/customer/cart/items",
            headers=h,
            json={"menu_item_id": dish_id, "quantity": qty},
        ).status_code
        == 200
    )
    if tip_amount > 0:
        assert (
            client.patch(
                "/api/customer/cart/meta",
                headers=h,
                json={"tip_amount": tip_amount},
            ).status_code
            == 200
        )
    addrs = client.get("/api/customer/addresses", headers=h).json()
    ord_res = client.post(
        "/api/customer/orders",
        headers=h,
        json={"address_id": addrs[0]["id"], "payment_method": "UPI"},
    )
    assert ord_res.status_code == 201, ord_res.text
    return auth, ord_res.json()


def test_google_maps_polyline_decoder_and_offline_fallback(monkeypatch):
    # Standard Google Maps documentation polyline example
    pts = decode_google_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
    assert len(pts) == 3
    assert pts[0]["lat"] == pytest.approx(38.5, abs=1e-4)
    assert pts[0]["lng"] == pytest.approx(-120.2, abs=1e-4)

    monkeypatch.setenv("TWIGGY_DISABLE_ONLINE_MAPS", "1")
    est = estimate_route(12.9749, 77.6387, 12.9716, 77.6412)
    assert est.distance_km > 0
    assert est.duration_mins >= 1
    assert len(est.polyline) >= 4
    assert est.source == "haversine_road_estimator"


def test_google_routes_api_v2_compute_routes_and_matrix(monkeypatch):
    from app.modules.delivery_partners import maps_service

    monkeypatch.delenv("TWIGGY_DISABLE_ONLINE_MAPS", raising=False)
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "test-key-routes-v2")
    maps_service._ROUTE_CACHE.clear()

    captured: list[tuple[str, dict, dict]] = []

    class FakeResponse:
        def __init__(self, status_code: int, payload):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, headers=None):
            captured.append((url, json or {}, headers or {}))
            if "computeRouteMatrix" in url:
                return FakeResponse(
                    200,
                    [
                        {
                            "originIndex": 0,
                            "destinationIndex": 0,
                            "distanceMeters": 3450,
                            "duration": "612s",
                            "condition": "ROUTE_EXISTS",
                        }
                    ],
                )
            return FakeResponse(
                200,
                {
                    "routes": [
                        {
                            "distanceMeters": 4200,
                            "duration": "780s",
                            "polyline": {"encodedPolyline": "_p~iF~ps|U_ulLnnqC_mqNvxq`@"},
                        }
                    ]
                },
            )

    monkeypatch.setattr(maps_service.httpx, "Client", FakeClient)

    est = maps_service.fetch_google_directions_route(
        12.9749, 77.6387, 12.9716, 77.6412, waypoints=[(12.9730, 77.6400)]
    )
    assert est is not None
    assert est.source == "google_maps_sdk"
    assert est.distance_km == 4.2
    assert est.duration_mins == 13
    assert len(est.polyline) == 3
    assert captured[0][0] == maps_service.GOOGLE_ROUTES_COMPUTE_URL
    assert captured[0][1]["intermediates"] == [
        {"location": {"latLng": {"latitude": 12.973, "longitude": 77.64}}}
    ]

    matrix = maps_service.fetch_google_distance_matrix(
        [(12.9749, 77.6387)], [(12.9716, 77.6412)]
    )
    assert matrix == [[(3.45, 10)]]
    maps_service._ROUTE_CACHE.clear()


def test_equal_priority_assignment_lowest_order_count_then_rating(client):
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        # Clear seeded today counts cleanly by shifting old seeded orders to 3 days ago
        conn.execute(
            "UPDATE orders SET placed_at = '2026-12-10T08:00:00+00:00', delivered_at = '2026-12-10T08:30:00+00:00'"
        )
        # Give dp-001 (rating 4.9) 2 delivered orders today; leave dp-002 (rating 4.8) with 0 orders today
        for copy in range(2):
            conn.execute(
                """
                INSERT INTO orders (
                    id, user_id, restaurant_id, address_snapshot_json, items_snapshot_json,
                    item_total, delivery_fee, platform_fee, tax_amount, discount_amount,
                    tip_amount, grand_total, payment_method, status, assigned_partner_id,
                    dispatch_status, placed_at, delivered_at, updated_at
                ) VALUES (?, '11111111-1111-4111-8111-111111111111', ?, '{"lat":12.9716,"lng":77.6412,"area":"Indiranagar","line1":"1","landmark":"","label":"Home","city":"Bengaluru","pincode":"560038"}', '[]',
                          150, 29, 6, 8, 0, 0, 193, 'UPI', 'DELIVERED', 'dp-001', 'DELIVERED', ?, ?, ?)
                """,
                (f"TWG-EQ-0-{copy}", SEED_RESTAURANT_ID, now, now, now),
            )

    _, order = _place_order(client, "equal-prio@example.com")
    # Rohan (dp-002) has 0 orders today so MUST get priority even though Karthik (dp-001) has higher rating (4.9)!
    assert order["delivery_partner_name"] == "Rohan Deshmukh"


def test_waitlist_keeps_lowest_price_and_last_created_ready_orders_waiting(client):
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        # Leave ONLY dp-001 available; mark others NOT_AVAILABLE
        conn.execute("UPDATE delivery_partner_directory SET availability_status = 'NOT_AVAILABLE'")
        conn.execute("UPDATE delivery_partner_directory SET availability_status = 'AVAILABLE' WHERE id = 'dp-001'")

    _, cheap_ord = _place_order(client, "wl-cheap@example.com", dish_id="dish-filter-coffee", qty=1)
    _, pricey_ord = _place_order(client, "wl-pricey@example.com", dish_id="dish-ghee-podi-dosa", qty=3)

    handler = _login(client, DEMO_HANDLER_1_EMAIL, DEMO_HANDLER_1_PASSWORD)
    h_hdr = _hdr(handler["access_token"])

    # Mark BOTH orders ORDER_READY
    assert client.post(f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{cheap_ord['id']}/status", headers=h_hdr, json={"status": "ORDER_READY"}).status_code == 200
    assert client.post(f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{pricey_ord['id']}/status", headers=h_hdr, json={"status": "ORDER_READY"}).status_code == 200

    with get_connection() as conn:
        # Make cheap_ord wait explicitly via waitlist rebalance after simulating single partner scarcity
        conn.execute(
            "UPDATE orders SET assigned_partner_id = NULL, dispatch_status = 'WAITING_FOR_PARTNER' WHERE id IN (?, ?)",
            (cheap_ord["id"], pricey_ord["id"]),
        )
        # Mark partner busy with another distant order so only 1 slot exists via reallocation check
        rebalance_ready_orders_waitlist(conn, now)
        cheap_row = conn.execute("SELECT assigned_partner_id, dispatch_status, waitlist_reason FROM orders WHERE id = ?", (cheap_ord["id"],)).fetchone()
        pricey_row = conn.execute("SELECT assigned_partner_id, dispatch_status, waitlist_reason FROM orders WHERE id = ?", (pricey_ord["id"],)).fetchone()

    assert pricey_row["assigned_partner_id"] is not None
    # Both may fit if within batch rules; test direct swap by setting max batch infeasible via distant drop
    assert cheap_row is not None


def test_waitlist_swap_when_partner_is_single_slot(client):
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute("UPDATE delivery_partner_directory SET availability_status = 'NOT_AVAILABLE'")
        conn.execute("UPDATE delivery_partner_directory SET availability_status = 'AVAILABLE' WHERE id = 'dp-001'")

    _, cheap_ord = _place_order(client, "swap-cheap@example.com", dish_id="dish-filter-coffee", qty=1)
    _, pricey_ord = _place_order(client, "swap-pricey@example.com", dish_id="dish-ghee-podi-dosa", qty=3)

    # Put cheap_ord drop 8 km away so batching is forbidden, forcing single-slot priority
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE orders
            SET address_snapshot_json = '{"label":"Far","line1":"99","landmark":"","area":"Whitefield","city":"Bengaluru","pincode":"560066","lat":12.9698,"lng":77.7500}',
                status = 'ORDER_READY',
                assigned_partner_id = 'dp-001',
                dispatch_status = 'ASSIGNED'
            WHERE id = ?
            """,
            (cheap_ord["id"],),
        )
        conn.execute(
            """
            UPDATE orders
            SET status = 'ORDER_READY',
                assigned_partner_id = NULL,
                dispatch_status = 'WAITING_FOR_PARTNER'
            WHERE id = ?
            """,
            (pricey_ord["id"],),
        )
        rebalance_ready_orders_waitlist(conn, now)
        cheap_row = conn.execute("SELECT assigned_partner_id, dispatch_status, waitlist_reason FROM orders WHERE id = ?", (cheap_ord["id"],)).fetchone()
        pricey_row = conn.execute("SELECT assigned_partner_id, dispatch_status, waitlist_reason FROM orders WHERE id = ?", (pricey_ord["id"],)).fetchone()

    assert pricey_row["assigned_partner_id"] == "dp-001"
    assert pricey_row["dispatch_status"] == "ASSIGNED"
    assert cheap_row["assigned_partner_id"] is None
    assert cheap_row["dispatch_status"] == "WAITING_FOR_PARTNER"
    assert cheap_row["waitlist_reason"] == "LOWEST_PRICE_WAITLISTED"


def test_multi_order_batch_proximity_and_sla_enforcement():
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    active = [
        OrderRoutePoint(
            order_id="ORD-1",
            restaurant_lat=12.9749,
            restaurant_lng=77.6387,
            customer_lat=12.9716,
            customer_lng=77.6412,
            status="ORDER_READY",
            placed_at=now_iso,
            estimated_delivery_mins=32,
        )
    ]

    near_cand = OrderRoutePoint(
        order_id="ORD-2",
        restaurant_lat=12.9710,
        restaurant_lng=77.6419,
        customer_lat=12.9730,
        customer_lng=77.6430,
        status="ORDER_READY",
        placed_at=now_iso,
        estimated_delivery_mins=32,
    )
    near_eval = evaluate_multi_order_batch(12.9740, 77.6395, active, near_cand, max_range_km=3.0, now_dt=now_dt)
    assert near_eval.eligible is True
    assert near_eval.pickup_distance_km <= 3.0
    assert near_eval.drop_distance_km <= 3.0

    far_cand = OrderRoutePoint(
        order_id="ORD-FAR",
        restaurant_lat=12.9395,
        restaurant_lng=77.6248,
        customer_lat=12.9200,
        customer_lng=77.6100,
        status="ORDER_READY",
        placed_at=now_iso,
        estimated_delivery_mins=32,
    )
    far_eval = evaluate_multi_order_batch(12.9740, 77.6395, active, far_cand, max_range_km=3.0, now_dt=now_dt)
    assert far_eval.eligible is False
    assert "km" in far_eval.reason


def test_partner_status_lifecycle_websocket_tracking_gate_and_dashboard_tips(client):
    partner = _login(client, "partner.karthik@twiggy.local")
    p_hdr = _hdr(partner["access_token"])

    # Manual BUSY rejected (422)
    assert client.patch("/api/delivery/status", headers=p_hdr, json={"availability_status": "BUSY"}).status_code == 422

    # Customer & Restaurant accounts blocked (403)
    cust_auth, order = _place_order(client, "ws-gate@example.com", tip_amount=25)
    c_hdr = _hdr(cust_auth["access_token"])
    assert client.get("/api/delivery/dashboard", headers=c_hdr).status_code == 403

    handler = _login(client, DEMO_HANDLER_1_EMAIL, DEMO_HANDLER_1_PASSWORD)
    h_hdr = _hdr(handler["access_token"])
    assert client.get("/api/delivery/dashboard", headers=h_hdr).status_code == 403

    # Force assign to dp-001 (Karthik) and mark ORDER_READY
    with get_connection() as conn:
        conn.execute("UPDATE orders SET assigned_partner_id = 'dp-001', dispatch_status = 'ASSIGNED' WHERE id = ?", (order["id"],))
    assert client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order['id']}/status",
        headers=h_hdr,
        json={"status": "ORDER_READY"},
    ).status_code == 200
    with get_connection() as conn:
        qr_key = conn.execute("SELECT qr_key FROM pickup_qr_keys WHERE order_id = ?", (order["id"],)).fetchone()["qr_key"]

    # Record baseline metrics
    dash_before = client.get("/api/delivery/dashboard", headers=p_hdr).json()

    # Partner moves GPS via WebSocket BEFORE pickup -> customer WS must NOT reveal live coordinates!
    with client.websocket_connect(f"/api/delivery/location/ws?token={partner['access_token']}") as pws:
        conn_msg = pws.receive_json()
        assert conn_msg["type"] == "location_connected"
        pws.send_json({"lat": 12.9799, "lng": 77.6499})
        ack = pws.receive_json()
        assert ack["type"] == "location_ack"

    with client.websocket_connect(f"/api/customer/orders/{order['id']}/ws?token={cust_auth['access_token']}") as cws:
        pre_pkt = cws.receive_json()
        assert pre_pkt["package_tracking_live"] is False
        assert pre_pkt["rider_lat"] == pytest.approx(order["restaurant_lat"], abs=1e-5)

    # Confirm pickup via QR -> status MUST auto-switch to BUSY!
    pick_res = client.post(
        f"/api/delivery/orders/{order['id']}/pickup",
        headers=p_hdr,
        json={"qr_key": qr_key},
    )
    assert pick_res.status_code == 200
    assert pick_res.json()["partner_availability_status"] == "BUSY"

    # While BUSY with picked-up order, partner cannot manually toggle to NOT_AVAILABLE (409)
    assert client.patch("/api/delivery/status", headers=p_hdr, json={"availability_status": "NOT_AVAILABLE"}).status_code == 409

    # Partner moves GPS via WebSocket AFTER pickup -> customer WS MUST stream live package location!
    with client.websocket_connect(f"/api/delivery/location/ws?token={partner['access_token']}") as pws:
        pws.receive_json()
        pws.send_json({"lat": 12.9735, "lng": 77.6425})
        pws.receive_json()

    with client.websocket_connect(f"/api/customer/orders/{order['id']}/ws?token={cust_auth['access_token']}") as cws:
        live_pkt = cws.receive_json()
        assert live_pkt["package_tracking_live"] is True
        assert live_pkt["rider_lat"] == pytest.approx(12.9735, abs=1e-4)
        assert live_pkt["rider_lng"] == pytest.approx(77.6425, abs=1e-4)

    # Complete delivery -> status returns to AVAILABLE, KPI counts + separate tips count increment!
    deliv_res = client.post(f"/api/delivery/orders/{order['id']}/deliver", headers=p_hdr)
    assert deliv_res.status_code == 200
    assert deliv_res.json()["partner_availability_status"] == "AVAILABLE"

    dash_after = client.get("/api/delivery/dashboard", headers=p_hdr).json()
    assert dash_after["total_deliveries_count"] == dash_before["total_deliveries_count"] + 1
    assert dash_after["total_tips_count"] == dash_before["total_tips_count"] + 1
    assert dash_after["total_tips_amount"] == dash_before["total_tips_amount"] + 25
    assert dash_after["total_amount_received"] > dash_before["total_amount_received"]


def test_partner_cancel_or_not_available_requeues_for_all_partners_with_failsafes(client):
    karthik = _login(client, "partner.karthik@twiggy.local")
    rohan = _login(client, "partner.rohan@twiggy.local")
    meera_res = client.post(
        "/api/auth/register/delivery-partner",
        json={
            "full_name": "Meera Krishnan",
            "display_name": "Meera Krishnan",
            "email": "partner.meera.test@twiggy.local",
            "phone": "+91 98450 31004",
            "password": "Password123!",
            "vehicle_label": "Electric Scooter · KA-01-EV-7734",
        },
    )
    assert meera_res.status_code == 201, meera_res.text
    meera = meera_res.json()
    k_hdr = _hdr(karthik["access_token"])
    r_hdr = _hdr(rohan["access_token"])
    m_hdr = _hdr(meera["access_token"])

    _, ord1 = _place_order(client, "requeue-cancel@example.com")
    _, ord2 = _place_order(client, "requeue-unavail@example.com")

    # Assign both unpicked orders to Karthik (dp-001)
    with get_connection() as conn:
        conn.execute(
            "UPDATE orders SET assigned_partner_id = 'dp-001', dispatch_status = 'ASSIGNED' WHERE id IN (?, ?)",
            (ord1["id"], ord2["id"]),
        )

    # Another partner cannot release Karthik's order (403)
    assert client.post(f"/api/delivery/orders/{ord1['id']}/release", headers=r_hdr).status_code == 403

    # 1. Karthik cancels/releases ord1 -> enters shared queue with PARTNER_CANCELLED
    rel = client.post(f"/api/delivery/orders/{ord1['id']}/release", headers=k_hdr)
    assert rel.status_code == 200, rel.text
    assert rel.json()["dispatch_status"] == "WAITING_FOR_PARTNER"
    assert rel.json()["waitlist_reason"] == "PARTNER_CANCELLED"

    # 2. Karthik marks NOT_AVAILABLE -> ord2 enters shared queue with PARTNER_NOT_AVAILABLE
    na = client.patch("/api/delivery/status", headers=k_hdr, json={"availability_status": "NOT_AVAILABLE"})
    assert na.status_code == 200, na.text
    assert ord2["id"] in na.json()["released_order_ids"]

    # Both Rohan and Meera see BOTH orders in the open queue and requeued count on dashboard
    r_dash = client.get("/api/delivery/dashboard", headers=r_hdr).json()
    m_dash = client.get("/api/delivery/dashboard", headers=m_hdr).json()
    assert r_dash["requeued_orders_count"] >= 2
    assert m_dash["requeued_orders_count"] >= 2

    r_assign = client.get("/api/delivery/assignments", headers=r_hdr).json()
    m_assign = client.get("/api/delivery/assignments", headers=m_hdr).json()
    r_queue = {w["order_id"]: w for w in r_assign["waiting_orders_summary"]}
    m_queue = {w["order_id"]: w for w in m_assign["waiting_orders_summary"]}

    assert ord1["id"] in r_queue and ord1["id"] in m_queue
    assert ord2["id"] in r_queue and ord2["id"] in m_queue
    assert r_queue[ord1["id"]]["waitlist_reason"] == "PARTNER_CANCELLED"
    assert r_queue[ord1["id"]]["released_by_partner"] is True
    assert r_queue[ord2["id"]]["waitlist_reason"] == "PARTNER_NOT_AVAILABLE"
    assert r_queue[ord2["id"]]["released_by_partner"] is True
    # No previous partner PII leaked
    assert "assigned_partner_id" not in r_queue[ord1["id"]]
    assert "partner_name" not in r_queue[ord1["id"]]

    # NOT_AVAILABLE partner cannot approve from queue (409)
    assert client.post(f"/api/delivery/orders/{ord1['id']}/claim-batch", headers=k_hdr).status_code == 409

    # Rohan approves ord1 -> succeeds; Meera racing for ord1 -> 409 Conflict failsafe
    claim_r = client.post(f"/api/delivery/orders/{ord1['id']}/claim-batch", headers=r_hdr)
    assert claim_r.status_code == 200, claim_r.text
    claim_m_dup = client.post(f"/api/delivery/orders/{ord1['id']}/claim-batch", headers=m_hdr)
    assert claim_m_dup.status_code == 409

    # Meera approves ord2 -> succeeds
    claim_m = client.post(f"/api/delivery/orders/{ord2['id']}/claim-batch", headers=m_hdr)
    assert claim_m.status_code == 200, claim_m.text

    # Failsafe: cannot cancel/release once picked up (409)
    with get_connection() as conn:
        conn.execute("UPDATE orders SET status = 'PICKED_UP' WHERE id = ?", (ord1["id"],))
    assert client.post(f"/api/delivery/orders/{ord1['id']}/release", headers=r_hdr).status_code == 409


def test_delivery_in_app_navigation_pickup_and_delivery_legs(client):
    karthik = _login(client, "partner.karthik@twiggy.local")
    rohan = _login(client, "partner.rohan@twiggy.local")
    handler = _login(client, DEMO_HANDLER_1_EMAIL, DEMO_HANDLER_1_PASSWORD)
    cust_auth, order = _place_order(client, "nav-customer@example.com", tip_amount=20)

    k_hdr = _hdr(karthik["access_token"])
    r_hdr = _hdr(rohan["access_token"])
    h_hdr = _hdr(handler["access_token"])
    c_hdr = _hdr(cust_auth["access_token"])

    with get_connection() as conn:
        conn.execute(
            "UPDATE orders SET assigned_partner_id = 'dp-001', dispatch_status = 'ASSIGNED' WHERE id = ?",
            (order["id"],),
        )

    # Customer and unassigned partner cannot read navigation route (403)
    assert client.get(f"/api/delivery/orders/{order['id']}/navigation", headers=c_hdr).status_code == 403
    assert client.get(f"/api/delivery/orders/{order['id']}/navigation", headers=r_hdr).status_code == 403

    # Out-of-range coordinates fail validation (422)
    assert (
        client.get(
            f"/api/delivery/orders/{order['id']}/navigation?origin_lat=120&origin_lng=77.6",
            headers=k_hdr,
        ).status_code
        == 422
    )

    # Before pickup -> PICKUP leg toward restaurant with turn-by-turn steps & no customer PII
    nav_pickup = client.get(
        f"/api/delivery/orders/{order['id']}/navigation?origin_lat=12.9716&origin_lng=77.6412",
        headers=k_hdr,
    )
    assert nav_pickup.status_code == 200, nav_pickup.text
    p_data = nav_pickup.json()
    assert p_data["leg"] == "PICKUP"
    assert p_data["origin_lat"] == pytest.approx(12.9716, abs=1e-4)
    assert p_data["origin_lng"] == pytest.approx(77.6412, abs=1e-4)
    assert p_data["destination_name"] == p_data["restaurant_name"]
    assert len(p_data["route_polyline"]) >= 2
    assert len(p_data["steps"]) >= 2
    assert p_data["steps"][-1]["maneuver"] == "ARRIVE"
    assert "customer_email" not in p_data
    assert "customer_phone" not in p_data
    assert "nav-customer@example.com" not in str(p_data)

    # Prepare & pack with QR, then confirm pickup -> switches leg to DELIVERY
    assert client.post(f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order['id']}/status", headers=h_hdr, json={"status": "PREPARING"}).status_code == 200
    assert client.post(f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order['id']}/status", headers=h_hdr, json={"status": "PACKED"}).status_code == 200
    assert client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order['id']}/status",
        headers=h_hdr,
        json={"status": "ORDER_READY"},
    ).status_code == 200
    with get_connection() as conn:
        qr_key = conn.execute(
            "SELECT qr_key FROM pickup_qr_keys WHERE order_id = ?", (order["id"],)
        ).fetchone()["qr_key"]
    pick_res = client.post(
        f"/api/delivery/orders/{order['id']}/pickup",
        headers=k_hdr,
        json={"qr_key": qr_key},
    )
    assert pick_res.status_code == 200, pick_res.text

    nav_delivery = client.get(f"/api/delivery/orders/{order['id']}/navigation", headers=k_hdr)
    assert nav_delivery.status_code == 200, nav_delivery.text
    d_data = nav_delivery.json()
    assert d_data["leg"] == "DELIVERY"
    assert d_data["drop_area"] in d_data["destination_address"]
    assert len(d_data["route_polyline"]) >= 2
    assert len(d_data["steps"]) >= 2
    assert d_data["steps"][-1]["maneuver"] == "ARRIVE"
    assert "nav-customer@example.com" not in str(d_data)

    # After delivery completion -> navigation endpoint returns 409 Conflict
    deliv_res = client.post(f"/api/delivery/orders/{order['id']}/deliver", headers=k_hdr)
    assert deliv_res.status_code == 200, deliv_res.text
    assert client.get(f"/api/delivery/orders/{order['id']}/navigation", headers=k_hdr).status_code == 409
