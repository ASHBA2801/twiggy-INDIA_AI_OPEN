from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.permissions import AccountType
from app.core.security import AuthenticatedUser
from app.database.db import init_db
from app.database.seed import seed_db
from app.main import create_app
from app.mcp.authorization import ALL_CUSTOMER_MCP_TOOLS
from app.mcp.clients.base import (
    InProcessMCPTransport,
    StreamableHTTPMCPTransport,
    TwiggyMCPClientSession,
)
from app.mcp.clients.claude_client import (
    ClaudeConfigError,
    ClaudeMCPAgentClient,
    ClaudeMCPConfig,
    build_claude_code_config,
    build_claude_desktop_config,
    mcp_tools_to_anthropic_tools,
)


@pytest.fixture()
def mcp_env(tmp_path, monkeypatch):
    db_path = tmp_path / "mcp_claude.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_path))
    monkeypatch.setenv("TWIGGY_SECRET_KEY", "test-mcp-secret-key-for-claude-suite-123456")
    monkeypatch.setattr(
        "app.core.security._require_secret_key",
        lambda: "test-mcp-secret-key-for-claude-suite-123456",
    )
    init_db()
    seed_db()
    app = create_app()
    with TestClient(app) as client:
        yield client, db_path


def _register_and_login(client: TestClient, email: str, name: str = "MCP Tester") -> tuple[str, dict]:
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": "SafePassword123!", "full_name": name},
    )
    assert reg.status_code == 201, reg.text
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "SafePassword123!"},
    )
    assert login.status_code == 200, login.text
    data = login.json()
    token = data["access_token"]
    # Add default address for order previews/placements
    addr = client.post(
        "/api/customer/addresses",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "label": "Home",
            "line1": "10, 12th Main, Indiranagar",
            "area": "Indiranagar",
            "city": "Bengaluru",
            "pincode": "560038",
            "is_default": True,
        },
    )
    assert addr.status_code == 201, addr.text
    return token, data["user"]


def test_mcp_token_lifecycle_and_strict_scope_isolation(mcp_env):
    client, _ = mcp_env
    alice_jwt, _ = _register_and_login(client, "alice.mcp@twiggy.local", "Alice")
    bob_jwt, _ = _register_and_login(client, "bob.mcp@twiggy.local", "Bob")

    # 1. Create personal MCP token
    create_res = client.post(
        "/api/customer/mcp/tokens",
        headers={"Authorization": f"Bearer {alice_jwt}"},
        json={"name": "Alice Claude Desktop", "client_target": "CLAUDE", "expires_in_days": 30},
    )
    assert create_res.status_code == 201, create_res.text
    created = create_res.json()
    raw_token = created["token"]
    token_id = created["id"]
    assert raw_token.startswith("twg_mcp_")
    assert created["is_active"] is True
    assert created["token_prefix"] == raw_token[:16]

    # 2. Listing never returns raw token or hash
    list_res = client.get(
        "/api/customer/mcp/tokens",
        headers={"Authorization": f"Bearer {alice_jwt}"},
    )
    assert list_res.status_code == 200
    items = list_res.json()
    assert len(items) == 1
    assert "token" not in items[0]
    assert "token_hash" not in items[0]

    # 3. Security invariant: twg_mcp_* token is REJECTED by non-MCP portal endpoints
    assert (
        client.get(
            "/api/restaurant/memberships",
            headers={"Authorization": f"Bearer {raw_token}"},
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/api/delivery/dashboard",
            headers={"Authorization": f"Bearer {raw_token}"},
        ).status_code
        == 401
    )

    # 4. Cross-user token revocation is denied (403)
    cross_revoke = client.delete(
        f"/api/customer/mcp/tokens/{token_id}",
        headers={"Authorization": f"Bearer {bob_jwt}"},
    )
    assert cross_revoke.status_code == 403

    # 5. Valid token works on POST /api/mcp
    init_res = client.post(
        "/api/mcp",
        headers={"Authorization": f"Bearer {raw_token}"},
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "test"}},
        },
    )
    assert init_res.status_code == 200
    assert init_res.headers.get("Mcp-Session-Id")
    assert init_res.json()["result"]["protocolVersion"] == "2025-03-26"

    # 6. Revoke token -> immediately rejected (401) on /api/mcp
    revoke_res = client.delete(
        f"/api/customer/mcp/tokens/{token_id}",
        headers={"Authorization": f"Bearer {alice_jwt}"},
    )
    assert revoke_res.status_code == 200
    assert revoke_res.json()["is_active"] is False

    after_revoke = client.post(
        "/api/mcp",
        headers={"Authorization": f"Bearer {raw_token}"},
        json={"jsonrpc": "2.0", "id": 2, "method": "ping"},
    )
    assert after_revoke.status_code == 401


def test_mcp_streamable_http_tools_resources_prompts_and_safety_gates(mcp_env):
    client, _ = mcp_env
    alice_jwt, _ = _register_and_login(client, "alice.tools@twiggy.local", "Alice")
    bob_jwt, _ = _register_and_login(client, "bob.tools@twiggy.local", "Bob")

    alice_tok = client.post(
        "/api/customer/mcp/tokens",
        headers={"Authorization": f"Bearer {alice_jwt}"},
        json={"name": "Alice HTTP"},
    ).json()["token"]
    bob_tok = client.post(
        "/api/customer/mcp/tokens",
        headers={"Authorization": f"Bearer {bob_jwt}"},
        json={"name": "Bob HTTP"},
    ).json()["token"]

    # Verify StreamableHTTPMCPTransport handshake & call works directly against TestClient
    alice_transport = StreamableHTTPMCPTransport(
        "http://testserver/api/mcp", alice_tok, http_client=client
    )
    with TwiggyMCPClientSession(alice_transport, client_name="pytest-http") as http_session:
        init_result = http_session.initialize()
        assert init_result["protocolVersion"] == "2025-03-26"
        assert alice_transport.session_id
        assert len(http_session.list_tools()) == 14

    headers = {"Authorization": f"Bearer {alice_tok}"}

    # Notification returns 202 Accepted
    notif = client.post(
        "/api/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
    )
    assert notif.status_code == 202

    # List all 14 tools
    tools_res = client.post(
        "/api/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert tools_res.status_code == 200
    tool_names = [t["name"] for t in tools_res.json()["result"]["tools"]]
    assert set(tool_names) == set(ALL_CUSTOMER_MCP_TOOLS)
    assert len(tool_names) == 14

    # Resources & Prompts
    res_list = client.post(
        "/api/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 2, "method": "resources/list"}
    ).json()["result"]["resources"]
    assert len(res_list) == 3

    res_templates = client.post(
        "/api/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 20, "method": "resources/templates/list"},
    )
    assert res_templates.status_code == 200
    assert res_templates.json()["result"] == {"resourceTemplates": []}

    coupons_read = client.post(
        "/api/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 3, "method": "resources/read", "params": {"uri": "twiggy://customer/coupons"}},
    ).json()["result"]["contents"][0]["text"]
    assert "TWIGGY50" in coupons_read

    prompts_list = client.post(
        "/api/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 4, "method": "prompts/list"}
    ).json()["result"]["prompts"]
    assert len(prompts_list) == 2

    prompt_get = client.post(
        "/api/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 5, "method": "prompts/get", "params": {"name": "track_my_delivery"}},
    ).json()["result"]
    assert prompt_get["messages"][0]["role"] == "user"

    def call_tool(tok: str, name: str, args: dict) -> dict:
        r = client.post(
            "/api/mcp",
            headers={"Authorization": f"Bearer {tok}"},
            json={
                "jsonrpc": "2.0",
                "id": 99,
                "method": "tools/call",
                "params": {"name": name, "arguments": args},
            },
        )
        assert r.status_code == 200
        return r.json()["result"]

    # Add dosa x2, apply coupon, preview order
    add_res = call_tool(alice_tok, "add_to_cart", {"menu_item_id": "dish-ghee-podi-dosa", "quantity": 2})
    assert add_res["isError"] is False
    assert add_res["structuredContent"]["cart"]["item_count"] == 2

    opt_res = call_tool(alice_tok, "manage_cart_options", {"coupon_code": "TWIGGY50", "opt_out_cutlery": True})
    assert opt_res["isError"] is False
    assert opt_res["structuredContent"]["cart"]["coupon_code"] == "TWIGGY50"

    # Safety gate: place_order without confirm=true does NOT place order
    gate_res = call_tool(alice_tok, "place_order", {"payment_method": "UPI"})
    assert gate_res["isError"] is False
    assert gate_res["structuredContent"]["confirmation_required"] is True
    assert gate_res["structuredContent"]["status"] == "confirmation_required"
    assert call_tool(alice_tok, "view_cart", {})["structuredContent"]["cart"]["item_count"] == 2

    # Confirm=true places the order cleanly
    placed_res = call_tool(alice_tok, "place_order", {"payment_method": "UPI", "confirm": True})
    assert placed_res["isError"] is False
    assert placed_res["structuredContent"]["status"] == "order_placed"
    order = placed_res["structuredContent"]["order"]
    order_id = order["id"]
    assert "delivery_partner_id" not in order

    # Cross-user isolation on track_order and cancel_order
    bob_track = call_tool(bob_tok, "track_order", {"order_id": order_id})
    assert bob_track["isError"] is True
    assert bob_track["structuredContent"]["error"] == "I'm sorry, I can't access other user's data."

    bob_cancel = call_tool(bob_tok, "cancel_order", {"order_id": order_id, "confirm": True})
    assert bob_cancel["isError"] is True
    assert bob_cancel["structuredContent"]["error"] == "I'm sorry, I can't access other user's data."

    # Safety gate on cancel_order
    cancel_gate = call_tool(alice_tok, "cancel_order", {"order_id": order_id})
    assert cancel_gate["isError"] is False
    assert cancel_gate["structuredContent"]["confirmation_required"] is True

    # Confirm cancel=true cancels the order
    cancel_ok = call_tool(alice_tok, "cancel_order", {"order_id": order_id, "confirm": True})
    assert cancel_ok["isError"] is False
    assert cancel_ok["structuredContent"]["order"]["status"] == "CANCELLED"

    # Reorder past order reloads items into cart
    reorder_ok = call_tool(alice_tok, "reorder_past_order", {"order_id": order_id})
    assert reorder_ok["isError"] is False
    assert reorder_ok["structuredContent"]["cart"]["item_count"] == 2

    # Submit review & report support ticket
    rev_ok = call_tool(
        alice_tok,
        "submit_review",
        {"order_id": order_id, "rating": 5, "comment": "Crispy dosa and great chutney!", "dish_highlight": "Ghee Podi Dosa"},
    )
    assert rev_ok["isError"] is False
    assert rev_ok["structuredContent"]["rating"] == 5

    ticket_ok = call_tool(
        alice_tok,
        "report_order_issue",
        {
            "order_id": order_id,
            "issue_category": "OTHER",
            "requested_resolution": "QUALITY_AUDIT",
            "description": "Testing support ticket creation via MCP.",
        },
    )
    assert ticket_ok["isError"] is False
    assert ticket_ok["structuredContent"]["ticket_id"].startswith("TKT-")

    # Update profile preferences
    prof_ok = call_tool(
        alice_tok,
        "update_profile_preferences",
        {"diet_preference": "VEG", "default_budget": 600, "allergen_ingredients": ["Ghee"]},
    )
    assert prof_ok["isError"] is False
    assert prof_ok["structuredContent"]["diet_preference"] == "VEG"


def test_mcp_stdio_bridge_roundtrip(mcp_env):
    client, db_path = mcp_env
    alice_jwt, _ = _register_and_login(client, "stdio.user@twiggy.local", "Stdio User")
    tok = client.post(
        "/api/customer/mcp/tokens",
        headers={"Authorization": f"Bearer {alice_jwt}"},
        json={"name": "Stdio Bridge", "client_target": "CLAUDE"},
    ).json()["token"]

    script_path = Path(__file__).resolve().parents[1] / "scripts" / "mcp_stdio.py"
    env = os.environ.copy()
    env["TWIGGY_DB_PATH"] = str(db_path)
    env["TWIGGY_SECRET_KEY"] = "test-mcp-secret-key-for-claude-suite-123456"
    env["TWIGGY_MCP_TOKEN"] = tok

    requests_text = "\n".join(
        [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "search_restaurants", "arguments": {"veg_only": True}}}),
        ]
    ) + "\n"

    proc = subprocess.run(
        [sys.executable, str(script_path)],
        input=requests_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    lines = [json.loads(line) for line in proc.stdout.strip().splitlines() if line.strip()]
    assert len(lines) == 3  # notification produces no response line
    assert lines[0]["result"]["protocolVersion"] == "2024-11-05"
    assert len(lines[1]["result"]["tools"]) == 14
    assert lines[2]["result"]["structuredContent"]["count"] >= 1


def test_claude_mcp_client_multi_tool_loop_and_configs(mcp_env):
    client, _ = mcp_env
    _, user_dict = _register_and_login(client, "claude.agent@twiggy.local", "Claude User")
    auth_user = AuthenticatedUser(
        id=user_dict["id"],
        email=user_dict["email"],
        account_type=AccountType(user_dict["account_type"]),
        is_active=True,
    )

    # Missing API key raises ClaudeConfigError cleanly
    no_key_client = ClaudeMCPAgentClient(
        TwiggyMCPClientSession(InProcessMCPTransport(auth_user)),
        config=ClaudeMCPConfig(
            api_key="",
            model="claude-sonnet-4-20250514",
            api_url="https://api.anthropic.com/v1/messages",
            timeout_seconds=10.0,
        ),
    )
    with pytest.raises(ClaudeConfigError):
        no_key_client.run("Find me vegetarian food")

    # Multi-round tool loop over real InProcessMCPTransport with mocked Anthropic HTTP API
    seen_requests: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-api-key") == "sk-ant-test-key"
        assert request.headers.get("anthropic-version") == "2023-06-01"
        body = json.loads(request.content.decode("utf-8"))
        seen_requests.append(body)

        turn = len(seen_requests)
        if turn == 1:
            # Verify Anthropic tool schema uses `input_schema`
            assert all("input_schema" in t for t in body["tools"])
            return httpx.Response(
                200,
                json={
                    "role": "assistant",
                    "stop_reason": "tool_use",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "toolu_1",
                            "name": "search_restaurants",
                            "input": {"veg_only": True, "sort_by": "rating"},
                        },
                        {
                            "type": "tool_use",
                            "id": "toolu_2",
                            "name": "add_to_cart",
                            "input": {"menu_item_id": "dish-ghee-podi-dosa", "quantity": 2},
                        },
                    ],
                },
            )
        if turn == 2:
            # All tool_result blocks from turn 1 MUST be grouped inside a single user message
            last_msg = body["messages"][-1]
            assert last_msg["role"] == "user"
            assert isinstance(last_msg["content"], list)
            assert len(last_msg["content"]) == 2
            assert {b["tool_use_id"] for b in last_msg["content"]} == {"toolu_1", "toolu_2"}
            return httpx.Response(
                200,
                json={
                    "role": "assistant",
                    "stop_reason": "tool_use",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "toolu_3",
                            "name": "place_order",
                            "input": {"payment_method": "UPI", "confirm": False},
                        }
                    ],
                },
            )
        if turn == 3:
            last_tool_result = json.loads(body["messages"][-1]["content"][0]["content"])
            assert last_tool_result["confirmation_required"] is True
            return httpx.Response(
                200,
                json={
                    "role": "assistant",
                    "stop_reason": "tool_use",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "toolu_4",
                            "name": "place_order",
                            "input": {"payment_method": "UPI", "confirm": True},
                        }
                    ],
                },
            )
        last_tool_result = json.loads(body["messages"][-1]["content"][0]["content"])
        assert last_tool_result["status"] == "order_placed"
        order_id = last_tool_result["order"]["id"]
        return httpx.Response(
            200,
            json={
                "role": "assistant",
                "stop_reason": "end_turn",
                "content": [
                    {"type": "text", "text": f"Your order {order_id} has been placed!"}
                ],
            },
        )

    session = TwiggyMCPClientSession(
        InProcessMCPTransport(auth_user), client_name="test-claude-client"
    )
    specs = session.list_tools()
    anthropic_tools = mcp_tools_to_anthropic_tools(specs)
    assert len(anthropic_tools) == 14
    assert all("input_schema" in t and "inputSchema" not in t for t in anthropic_tools)

    agent = ClaudeMCPAgentClient(
        session,
        config=ClaudeMCPConfig(
            api_key="sk-ant-test-key",
            model="claude-sonnet-4-20250514",
            api_url="https://api.anthropic.com/v1/messages",
            timeout_seconds=10.0,
        ),
        http_transport=httpx.MockTransport(handler),
    )
    result = agent.run(
        "Find top pure-veg place, add 2 ghee podi dosas, and order via UPI.",
        history=[
            {"role": "assistant", "content": "Hello!"},  # dropped so first msg is user
            {"role": "user", "content": "Hi"},
            {"role": "user", "content": "I am hungry"},  # coalesced with previous user turn
        ],
    )
    assert result.provider == "claude"
    assert result.rounds == 4
    assert len(result.tool_calls) == 4
    assert [tc.tool_name for tc in result.tool_calls] == [
        "search_restaurants",
        "add_to_cart",
        "place_order",
        "place_order",
    ]
    assert "TWG-" in result.reply

    # Config builders
    desktop_cfg = build_claude_desktop_config("D:\\Twiggy", "twg_mcp_demo", "http://127.0.0.1:8000")
    assert desktop_cfg["mcpServers"]["twiggy"]["env"]["TWIGGY_MCP_TOKEN"] == "twg_mcp_demo"
    code_cfg = build_claude_code_config("http://127.0.0.1:8000/api/mcp", "twg_mcp_demo")
    assert code_cfg["mcpServers"]["twiggy"]["type"] == "http"
    assert code_cfg["mcpServers"]["twiggy"]["headers"]["Authorization"] == "Bearer twg_mcp_demo"


def test_mcp_zero_header_connect_url_security_and_transports(mcp_env):
    client, _ = mcp_env
    alice_jwt, _ = _register_and_login(client, "alice.connect@twiggy.local", "Alice Connect")
    bob_jwt, _ = _register_and_login(client, "bob.connect@twiggy.local", "Bob Connect")

    created = client.post(
        "/api/customer/mcp/tokens",
        headers={"Authorization": f"Bearer {alice_jwt}"},
        json={"name": "Alice Quick Connect", "client_target": "CLAUDE", "expires_in_days": 90},
    )
    assert created.status_code == 201
    alice_tok = created.json()["token"]
    token_id = created.json()["id"]

    bob_tok = client.post(
        "/api/customer/mcp/tokens",
        headers={"Authorization": f"Bearer {bob_jwt}"},
        json={"name": "Bob Quick Connect", "client_target": "ANY"},
    ).json()["token"]

    # 1. Fail-closed: Portal JWT is strictly rejected on URL-token routes
    jwt_res = client.post(
        f"/api/mcp/connect/{alice_jwt}",
        json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
    )
    assert jwt_res.status_code == 401

    # 2. Fail-closed: Unknown token rejected
    assert (
        client.post(
            "/api/mcp/connect/twg_mcp_doesnotexist12345",
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        ).status_code
        == 401
    )

    # 3. Fail-closed: Conflicting Authorization header rejected
    conflict_res = client.post(
        f"/api/mcp/connect/{alice_tok}",
        headers={"Authorization": f"Bearer {bob_tok}"},
        json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
    )
    assert conflict_res.status_code == 401

    # 4. Security invariant: twg_mcp_* still rejected on portal endpoints
    assert (
        client.get(
            "/api/restaurant/memberships",
            headers={"Authorization": f"Bearer {alice_tok}"},
        ).status_code
        == 401
    )

    # 5. Streamable HTTP POST works with NO Authorization header and emits no-store headers
    init_res = client.post(
        f"/api/mcp/connect/{alice_tok}",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "citizen"}},
        },
    )
    assert init_res.status_code == 200
    assert init_res.headers.get("cache-control") == "no-store"
    assert init_res.headers.get("referrer-policy") == "no-referrer"
    sid = init_res.headers.get("Mcp-Session-Id")
    assert sid

    # Tool listing (14 tools)
    list_res = client.post(
        f"/api/mcp/connect/{alice_tok}",
        headers={"Mcp-Session-Id": sid},
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    )
    assert list_res.status_code == 200
    assert len(list_res.json()["result"]["tools"]) == 14

    # Cross-user session hijack rejected (403)
    hijack = client.post(
        f"/api/mcp/connect/{bob_tok}",
        headers={"Mcp-Session-Id": sid},
        json={"jsonrpc": "2.0", "id": 3, "method": "ping"},
    )
    assert hijack.status_code == 403

    # Add item and verify confirm=true safety gate on place_order
    client.post(
        f"/api/mcp/connect/{alice_tok}",
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "add_to_cart", "arguments": {"menu_item_id": "dish-ghee-podi-dosa", "quantity": 1}},
        },
    )
    gate_res = client.post(
        f"/api/mcp/connect/{alice_tok}",
        json={
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "place_order", "arguments": {"payment_method": "UPI"}},
        },
    )
    assert gate_res.status_code == 200
    assert gate_res.json()["result"]["structuredContent"]["confirmation_required"] is True

    # DELETE session works cleanly with no-store header
    del_res = client.delete(
        f"/api/mcp/connect/{alice_tok}",
        headers={"Mcp-Session-Id": sid},
    )
    assert del_res.status_code == 204
    assert del_res.headers.get("cache-control") == "no-store"

    # Legacy SSE endpoint check using _SSE_SESSIONS directly (without blocking on infinite stream)
    import asyncio
    from app.mcp import router as mcp_router

    sse_sid = "test_sse_connect_sid"
    queue: asyncio.Queue[str] = asyncio.Queue()
    alice_user_id = client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {alice_jwt}"}
    ).json()["id"]
    mcp_router._SSE_SESSIONS[sse_sid] = (str(alice_user_id), queue)
    try:
        # Cross-user SSE message post rejected
        assert (
            client.post(
                f"/api/mcp/connect/{bob_tok}/messages?session_id={sse_sid}",
                json={"jsonrpc": "2.0", "id": 10, "method": "ping"},
            ).status_code
            == 403
        )
        # Owner SSE message post accepted
        sse_ok = client.post(
            f"/api/mcp/connect/{alice_tok}/messages?session_id={sse_sid}",
            json={"jsonrpc": "2.0", "id": 11, "method": "ping"},
        )
        assert sse_ok.status_code == 202
        assert sse_ok.headers.get("cache-control") == "no-store"
        queued_msg = json.loads(queue.get_nowait())
        assert queued_msg["id"] == 11
    finally:
        mcp_router._SSE_SESSIONS.pop(sse_sid, None)

    # 6. Revoking token immediately blocks zero-header connect URL (401)
    assert (
        client.delete(
            f"/api/customer/mcp/tokens/{token_id}",
            headers={"Authorization": f"Bearer {alice_jwt}"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/mcp/connect/{alice_tok}",
            json={"jsonrpc": "2.0", "id": 12, "method": "ping"},
        ).status_code
        == 401
    )
