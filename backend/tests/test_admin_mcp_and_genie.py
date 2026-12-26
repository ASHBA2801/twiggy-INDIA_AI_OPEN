from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.core.config import _parse_admin_user_ids, settings
from app.database.db import get_connection
from app.main import create_app


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _account(client: TestClient, name: str) -> tuple[dict, dict[str, str]]:
    res = client.post(
        "/api/auth/register",
        json={"email": f"{name}@example.test", "full_name": name, "password": "SafePass123!"},
    )
    assert res.status_code == 201, res.text
    return res.json()["user"], _bearer(res.json()["access_token"])


@pytest.fixture
def admin_mcp_env(tmp_path, monkeypatch):
    monkeypatch.setenv("TWIGGY_DB_PATH", str(tmp_path / "admin_mcp.sqlite3"))
    monkeypatch.setattr("app.agent.admin_router.resolve_llm_config", lambda: type("Cfg", (), {
        "gemini_api_key": "",
        "openrouter_api_key": "",
    })())
    with TestClient(create_app()) as client:
        admin, admin_headers = _account(client, "adminops")
        customer, customer_headers = _account(client, "regularcust")
        monkeypatch.setattr(
            "app.modules.admin.authorization.settings",
            replace(settings, admin_user_ids=_parse_admin_user_ids(admin["id"])),
        )
        yield client, admin, admin_headers, customer, customer_headers, monkeypatch


def _rpc(client: TestClient, path: str, method: str, params: dict | None = None, headers: dict | None = None):
    payload = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        payload["params"] = params
    return client.post(path, json=payload, headers=headers or {})


def test_admin_mcp_token_lifecycle_and_isolation(admin_mcp_env):
    client, admin, admin_headers, customer, customer_headers, monkeypatch = admin_mcp_env

    assert client.get("/api/admin/mcp/tokens").status_code == 401
    assert client.get("/api/admin/mcp/tokens", headers=customer_headers).status_code == 403
    assert client.post(
        "/api/admin/mcp/tokens",
        headers=customer_headers,
        json={"name": "Sneaky"},
    ).status_code == 403

    created = client.post(
        "/api/admin/mcp/tokens",
        headers=admin_headers,
        json={"name": "Ops Desktop", "expires_in_days": 30},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    raw_token = body["token"]
    assert raw_token.startswith("twg_amcp_")
    assert body["is_active"] is True

    listing = client.get("/api/admin/mcp/tokens", headers=admin_headers)
    assert listing.status_code == 200
    assert len(listing.json()) == 1
    assert "token" not in listing.json()[0]

    # Strict token isolation: admin MCP token must NEVER work on portal routes or customer MCP
    assert client.get("/api/auth/me", headers=_bearer(raw_token)).status_code == 401
    assert _rpc(client, "/api/mcp", "initialize", {}, headers=_bearer(raw_token)).status_code == 401

    # Conflicting Authorization header on URL-token route rejected
    assert _rpc(
        client,
        f"/api/mcp/admin/connect/{raw_token}",
        "ping",
        headers=_bearer("twg_amcp_wrongtoken"),
    ).status_code == 401

    # Both Bearer and zero-header URL routes work
    init_res = _rpc(client, "/api/mcp/admin", "initialize", {"protocolVersion": "2025-03-26"}, headers=_bearer(raw_token))
    assert init_res.status_code == 200
    assert init_res.json()["result"]["serverInfo"]["name"] == "twiggy-admin-mcp"

    tools_res = _rpc(client, f"/api/mcp/admin/connect/{raw_token}", "tools/list")
    assert tools_res.status_code == 200
    tool_names = {t["name"] for t in tools_res.json()["result"]["tools"]}
    assert len(tool_names) == 14
    assert {
        "get_platform_health",
        "get_platform_statistics",
        "list_admin_orders",
        "get_admin_order_tracking",
        "get_admin_order_detail",
        "cancel_admin_order",
        "list_admin_restaurants",
        "list_admin_delivery_partners",
        "list_admin_users",
        "toggle_user_active_status",
        "list_admin_complaints",
        "update_admin_complaint",
        "get_ai_controls_status",
        "set_ai_agent_status",
    } == tool_names

    # Revoking immediately kills access
    revoked = client.delete(f"/api/admin/mcp/tokens/{body['id']}", headers=admin_headers)
    assert revoked.status_code == 200
    assert revoked.json()["is_active"] is False
    assert _rpc(client, "/api/mcp/admin", "ping", headers=_bearer(raw_token)).status_code == 401

    # Removing from allowlist also immediately invalidates active admin MCP tokens
    second = client.post(
        "/api/admin/mcp/tokens",
        headers=admin_headers,
        json={"name": "Second Ops"},
    ).json()["token"]
    assert _rpc(client, "/api/mcp/admin", "ping", headers=_bearer(second)).status_code == 200
    monkeypatch.setattr(
        "app.modules.admin.authorization.settings",
        replace(settings, admin_user_ids=frozenset()),
    )
    assert _rpc(client, "/api/mcp/admin", "ping", headers=_bearer(second)).status_code == 401


def test_admin_mcp_tools_execution_and_confirm_gates(admin_mcp_env):
    client, admin, admin_headers, customer, customer_headers, _ = admin_mcp_env
    token = client.post(
        "/api/admin/mcp/tokens",
        headers=admin_headers,
        json={"name": "Tool Runner"},
    ).json()["token"]
    headers = _bearer(token)

    health = _rpc(client, "/api/mcp/admin", "tools/call", {"name": "get_platform_health", "arguments": {}}, headers=headers)
    assert health.status_code == 200
    assert health.json()["result"]["isError"] is False
    assert health.json()["result"]["structuredContent"]["status"] == "ok"

    tracking = _rpc(client, "/api/mcp/admin", "tools/call", {"name": "get_admin_order_tracking", "arguments": {"stage": "ALL_ACTIVE"}}, headers=headers)
    assert tracking.status_code == 200
    assert "summary" in tracking.json()["result"]["structuredContent"]

    orders = _rpc(client, "/api/mcp/admin", "tools/call", {"name": "list_admin_orders", "arguments": {"limit": 5}}, headers=headers)
    assert orders.status_code == 200
    assert "orders" in orders.json()["result"]["structuredContent"]

    ai_status = _rpc(client, "/api/mcp/admin", "tools/call", {"name": "get_ai_controls_status", "arguments": {}}, headers=headers)
    assert ai_status.status_code == 200
    assert "agents" in ai_status.json()["result"]["structuredContent"]

    # Confirm gate blocks mutation without confirm=true
    blocked_toggle = _rpc(
        client,
        "/api/mcp/admin",
        "tools/call",
        {
            "name": "toggle_user_active_status",
            "arguments": {"user_id": customer["id"], "is_active": False, "confirm": False},
        },
        headers=headers,
    )
    assert blocked_toggle.status_code == 200
    assert blocked_toggle.json()["result"]["isError"] is True
    assert blocked_toggle.json()["result"]["structuredContent"]["code"] == "confirmation_required"

    # With confirm=true it executes cleanly
    confirmed_toggle = _rpc(
        client,
        "/api/mcp/admin",
        "tools/call",
        {
            "name": "toggle_user_active_status",
            "arguments": {"user_id": customer["id"], "is_active": False, "confirm": True},
        },
        headers=headers,
    )
    assert confirmed_toggle.status_code == 200
    assert confirmed_toggle.json()["result"]["isError"] is False
    assert confirmed_toggle.json()["result"]["structuredContent"]["is_active"] is False


def test_admin_genie_rbac_routing_confirmation_and_kill_switch(admin_mcp_env):
    client, admin, admin_headers, customer, customer_headers, _ = admin_mcp_env

    assert client.get("/api/admin/genie/overview").status_code == 401
    assert client.get("/api/admin/genie/overview", headers=customer_headers).status_code == 403
    assert client.post("/api/admin/genie/chat", headers=customer_headers, json={"message": "health"}).status_code == 403

    ov = client.get("/api/admin/genie/overview", headers=admin_headers)
    assert ov.status_code == 200
    assert ov.json()["genie_enabled"] is True
    assert "active_orders" in ov.json()["live_snapshot"]

    health_chat = client.post("/api/admin/genie/chat", headers=admin_headers, json={"message": "Show system health"})
    assert health_chat.status_code == 200
    assert health_chat.json()["tool_used"] == "get_platform_health"
    assert len(health_chat.json()["cards"]) >= 1

    track_chat = client.post("/api/admin/genie/chat", headers=admin_headers, json={"message": "Track live & delayed orders"})
    assert track_chat.status_code == 200
    assert track_chat.json()["tool_used"] == "get_admin_order_tracking"

    stats_chat = client.post("/api/admin/genie/chat", headers=admin_headers, json={"message": "Show today's business statistics"})
    assert stats_chat.status_code == 200
    assert stats_chat.json()["tool_used"] == "get_platform_statistics"

    ai_chat = client.post("/api/admin/genie/chat", headers=admin_headers, json={"message": "Show AI provider & agent status"})
    assert ai_chat.status_code == 200
    assert ai_chat.json()["tool_used"] == "get_ai_controls_status"

    # Mutating Genie prompt without explicit confirm word MUST NOT mutate
    no_confirm = client.post(
        "/api/admin/genie/chat",
        headers=admin_headers,
        json={"message": "cancel order TWG-FAKE-123"},
    )
    assert no_confirm.status_code == 200
    assert no_confirm.json()["action_performed"] is False
    assert "Confirmation required" in no_confirm.json()["reply"]

    # Admin kill switch disables Admin Genie with HTTP 503
    disable = client.patch("/api/admin/ai/agents/genie", headers=admin_headers, json={"enabled": False})
    assert disable.status_code == 200
    disabled_chat = client.post("/api/admin/genie/chat", headers=admin_headers, json={"message": "Show system health"})
    assert disabled_chat.status_code == 503

    # Re-enable
    assert client.patch("/api/admin/ai/agents/genie", headers=admin_headers, json={"enabled": True}).status_code == 200
