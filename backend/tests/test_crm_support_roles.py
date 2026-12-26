"""End-to-end tests for Customer Relationship Agent & Manager roles, AI-first escalation,
order investigation, formal complaints, legal assistance, separate MCP servers/tokens,
and built-in Genie assistants.
"""

from __future__ import annotations

import os
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.permissions import AccountType
from app.database.db import init_db
from app.database.seed import (
    DEMO_ADMIN_EMAIL,
    DEMO_ADMIN_ID,
    DEMO_CRM_AGENT_1_EMAIL,
    DEMO_CRM_MANAGER_EMAIL,
    DEMO_CUSTOMER_EMAIL,
    DEMO_CUSTOMER_PASSWORD,
    DEMO_HANDLER_1_EMAIL,
    DEMO_OWNER_EMAIL,
    seed_db,
)
from app.main import create_app


def _setup_client(tmp_path, monkeypatch) -> TestClient:
    db_file = tmp_path / f"crm_{uuid4().hex[:8]}.db"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_file))
    monkeypatch.setenv("TWIGGY_SECRET_KEY", "test-secret-key-crm-1234567890")
    monkeypatch.setenv("TWIGGY_ADMIN_USER_IDS", DEMO_ADMIN_ID)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    init_db()
    seed_db()
    return TestClient(create_app())


def _login(client: TestClient, email: str, password: str = DEMO_CUSTOMER_PASSWORD) -> str:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_crm_roles_no_customer_portal_and_strict_hierarchy(tmp_path, monkeypatch):
    client = _setup_client(tmp_path, monkeypatch)
    cust_tok = _login(client, DEMO_CUSTOMER_EMAIL)
    agent_tok = _login(client, DEMO_CRM_AGENT_1_EMAIL)
    mgr_tok = _login(client, DEMO_CRM_MANAGER_EMAIL)
    admin_tok = _login(client, DEMO_ADMIN_EMAIL)
    owner_tok = _login(client, DEMO_OWNER_EMAIL)
    handler_tok = _login(client, DEMO_HANDLER_1_EMAIL)

    # CRM roles and Restaurant roles cannot access the customer portal.
    for tok in (agent_tok, mgr_tok, owner_tok, handler_tok):
        assert client.get("/api/customer/restaurants", headers=_headers(tok)).status_code == 403
        assert client.get("/api/customer/cart", headers=_headers(tok)).status_code == 403
        assert client.get("/api/customer/support/tickets", headers=_headers(tok)).status_code == 403

    # Customers cannot access CRM portals.
    assert client.get("/api/crm/agent/overview", headers=_headers(cust_tok)).status_code == 403
    assert client.get("/api/crm/manager/overview", headers=_headers(cust_tok)).status_code == 403

    # Agents cannot access Manager-only endpoints.
    assert client.get("/api/crm/manager/overview", headers=_headers(agent_tok)).status_code == 403
    assert client.post(
        "/api/crm/manager/agents",
        headers=_headers(agent_tok),
        json={"full_name": "Unauthorized", "email": "no@twiggy.local"},
    ).status_code == 403

    # Only Platform Admin can create CRM Managers; verify via /api/admin/users.
    new_mgr = client.post(
        "/api/admin/users",
        headers=_headers(admin_tok),
        json={
            "email": "new.manager@twiggy.local",
            "full_name": "Kavita Rao",
            "account_type": AccountType.CUSTOMER_RELATIONSHIP_MANAGER.value,
        },
    )
    assert new_mgr.status_code == 201, new_mgr.text
    assert new_mgr.json()["user"]["account_type"] == "CUSTOMER_RELATIONSHIP_MANAGER"

    # Both Manager and Admin can create CRM Agents.
    mgr_agent = client.post(
        "/api/crm/manager/agents",
        headers=_headers(mgr_tok),
        json={"full_name": "Ramesh Kumar", "email": "ramesh.agent@twiggy.local"},
    )
    assert mgr_agent.status_code == 201, mgr_agent.text
    temp_pw = mgr_agent.json()["temporary_password"]
    assert _login(client, "ramesh.agent@twiggy.local", temp_pw)

    admin_agent = client.post(
        "/api/admin/users",
        headers=_headers(admin_tok),
        json={
            "email": "sita.agent@twiggy.local",
            "full_name": "Sita Devi",
            "account_type": AccountType.CUSTOMER_RELATIONSHIP_AGENT.value,
        },
    )
    assert admin_agent.status_code == 201, admin_agent.text

    # Public registration still forces CUSTOMER only.
    bad_reg = client.post(
        "/api/auth/register",
        json={
            "email": "bad@twiggy.local",
            "full_name": "Bad",
            "password": "Password123!",
            "account_type": "CUSTOMER_RELATIONSHIP_MANAGER",
        },
    )
    assert bad_reg.status_code == 422


def test_ai_first_escalation_agent_order_track_formal_complaint_and_manager_legal(tmp_path, monkeypatch):
    client = _setup_client(tmp_path, monkeypatch)
    cust_tok = _login(client, DEMO_CUSTOMER_EMAIL)
    agent_tok = _login(client, DEMO_CRM_AGENT_1_EMAIL)
    mgr_tok = _login(client, DEMO_CRM_MANAGER_EMAIL)

    # 1. Escalation by asking for Customer Support multiple times.
    conv = client.post(
        "/api/customer/support/conversations",
        headers=_headers(cust_tok),
        json={"subject": "Need help with order"},
    )
    assert conv.status_code == 201, conv.text
    cid = conv.json()["id"]
    assert conv.json()["status"] == "AI_ACTIVE"

    m1 = client.post(
        f"/api/customer/support/conversations/{cid}/messages",
        headers=_headers(cust_tok),
        json={"content": "Please let me speak with customer support"},
    )
    assert m1.status_code == 200
    assert m1.json()["status"] == "AI_ACTIVE"
    assert m1.json()["human_request_count"] == 1

    m2 = client.post(
        f"/api/customer/support/conversations/{cid}/messages",
        headers=_headers(cust_tok),
        json={"content": "Connect me to a human support agent right now"},
    )
    assert m2.status_code == 200
    assert m2.json()["status"] in ("AGENT_ACTIVE", "WAITING_AGENT")
    assert m2.json()["escalation_reason"] == "CUSTOMER_REQUESTED_MULTIPLE_TIMES"

    # 2. Escalation immediately when AI cannot understand.
    conv2 = client.post(
        "/api/customer/support/conversations",
        headers=_headers(cust_tok),
        json={"subject": "Weird issue"},
    )
    cid2 = conv2.json()["id"]
    confused = client.post(
        f"/api/customer/support/conversations/{cid2}/messages",
        headers=_headers(cust_tok),
        json={"content": "zxqwkjplmnbv"},
    )
    assert confused.status_code == 200
    assert confused.json()["status"] in ("AGENT_ACTIVE", "WAITING_AGENT")
    assert confused.json()["escalation_reason"] == "AI_UNABLE_TO_UNDERSTAND"

    # 3. Internal agent notes stay hidden from customers.
    client.post(
        f"/api/crm/agent/conversations/{cid}/messages",
        headers=_headers(agent_tok),
        json={"content": "Internal check: partner GPS stopped.", "is_internal": True},
    )
    cust_view = client.get(f"/api/customer/support/conversations/{cid}", headers=_headers(cust_tok))
    assert all("Internal check" not in m["content"] for m in cust_view.json()["messages"])

    # 4. Place an order as customer, then agent tracks orders & registers a formal complaint.
    addrs = client.get("/api/customer/addresses", headers=_headers(cust_tok)).json()
    assert client.put(
        "/api/customer/cart/items",
        headers=_headers(cust_tok),
        json={"menu_item_id": "dish-ghee-podi-dosa", "quantity": 1},
    ).status_code == 200
    placed = client.post(
        "/api/customer/orders",
        headers=_headers(cust_tok),
        json={"address_id": addrs[0]["id"], "payment_method": "UPI"},
    )
    assert placed.status_code == 201, placed.text

    orders = client.get("/api/crm/agent/orders/track", headers=_headers(agent_tok))
    assert orders.status_code == 200
    assert len(orders.json()) >= 1
    first_order = orders.json()[0]["order_id"]

    formal = client.post(
        "/api/crm/agent/complaints/formal",
        headers=_headers(agent_tok),
        json={
            "order_id": first_order,
            "conversation_id": cid,
            "target_type": "DELIVERY_PARTNER",
            "issue_category": "DELIVERY_PARTNER_BEHAVIOUR",
            "requested_resolution": "FORMAL_WARNING",
            "description": "Delivery partner spoke rudely and refused to hand over order at gate.",
        },
    )
    assert formal.status_code == 201, formal.text
    ticket_id = formal.json()["id"]

    # 5. Agent escalates to Manager; Manager finds legal counsel & creates legal referral.
    esc = client.post(
        f"/api/crm/agent/conversations/{cid}/escalate",
        headers=_headers(agent_tok),
        json={"reason": "Customer requested formal legal escalation.", "flag_legal_review": True},
    )
    assert esc.status_code == 200
    assert esc.json()["status"] == "ESCALATED_MANAGER"

    legal_dir = client.get(
        "/api/crm/manager/legal/directory?category=HARASSMENT_OR_MISCONDUCT",
        headers=_headers(mgr_tok),
    )
    assert legal_dir.status_code == 200
    assert len(legal_dir.json()) >= 1

    ref = client.post(
        "/api/crm/manager/legal/referrals",
        headers=_headers(mgr_tok),
        json={
            "conversation_id": cid,
            "ticket_id": ticket_id,
            "category": "HARASSMENT_OR_MISCONDUCT",
            "severity": "HIGH",
            "summary": "Reviewing delivery partner misconduct evidence with legal counsel.",
        },
    )
    assert ref.status_code == 201, ref.text
    assert ref.json()["status"] == "COUNSEL_NOTIFIED"

    mgr_conv = client.get(f"/api/crm/manager/conversations/{cid}", headers=_headers(mgr_tok))
    assert mgr_conv.json()["status"] == "LEGAL_ESCALATED"


def test_crm_separate_mcp_servers_tokens_and_genie(tmp_path, monkeypatch):
    client = _setup_client(tmp_path, monkeypatch)
    agent_tok = _login(client, DEMO_CRM_AGENT_1_EMAIL)
    mgr_tok = _login(client, DEMO_CRM_MANAGER_EMAIL)

    # Create separate tokens for Agent and Manager.
    a_tok_res = client.post(
        "/api/crm/agent/mcp/tokens",
        headers=_headers(agent_tok),
        json={"name": "Agent Desk"},
    )
    assert a_tok_res.status_code == 201
    a_mcp = a_tok_res.json()["token"]
    assert a_mcp.startswith("twg_cra_")

    m_tok_res = client.post(
        "/api/crm/manager/mcp/tokens",
        headers=_headers(mgr_tok),
        json={"name": "Manager Desk"},
    )
    assert m_tok_res.status_code == 201
    m_mcp = m_tok_res.json()["token"]
    assert m_mcp.startswith("twg_crm_")

    # Cross-role token isolation.
    assert client.post(
        "/api/mcp/crm/manager",
        headers=_headers(a_mcp),
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    ).status_code == 401
    assert client.post(
        "/api/mcp/crm/agent",
        headers=_headers(m_mcp),
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    ).status_code == 401
    # CRM tokens cannot hit portal routes.
    assert client.get("/api/crm/agent/overview", headers=_headers(a_mcp)).status_code == 401

    # List tools on each separate MCP server.
    a_list = client.post(
        f"/api/mcp/crm/agent/connect/{a_mcp}",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert a_list.status_code == 200
    a_tools = {t["name"] for t in a_list.json()["result"]["tools"]}
    assert "track_missing_or_cancelled_order" in a_tools
    assert "register_formal_behaviour_complaint" in a_tools
    assert "create_legal_assistance_referral" not in a_tools

    m_list = client.post(
        f"/api/mcp/crm/manager/connect/{m_mcp}",
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    )
    assert m_list.status_code == 200
    m_tools = {t["name"] for t in m_list.json()["result"]["tools"]}
    assert "find_legal_assistance_options" in m_tools
    assert "create_crm_agent" in m_tools

    # Confirm-gate enforced on mutating MCP tool.
    no_confirm = client.post(
        "/api/mcp/crm/manager",
        headers=_headers(m_mcp),
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "create_crm_agent",
                "arguments": {"full_name": "Test Agent", "email": "ta@twiggy.local", "confirm": False},
            },
        },
    )
    assert no_confirm.json()["result"]["isError"] is True

    # Built-in Genie assistants for both roles.
    ag_ov = client.get("/api/crm/agent/genie/overview", headers=_headers(agent_tok))
    assert ag_ov.status_code == 200
    ag_chat = client.post(
        "/api/crm/agent/genie/chat",
        headers=_headers(agent_tok),
        json={"message": "Track missing or cancelled orders"},
    )
    assert ag_chat.status_code == 200
    assert ag_chat.json()["tool_used"] == "track_missing_or_cancelled_order"

    mg_ov = client.get("/api/crm/manager/genie/overview", headers=_headers(mgr_tok))
    assert mg_ov.status_code == 200
    mg_chat = client.post(
        "/api/crm/manager/genie/chat",
        headers=_headers(mgr_tok),
        json={"message": "Find legal assistance for food safety"},
    )
    assert mg_chat.status_code == 200
    assert mg_chat.json()["tool_used"] == "find_legal_assistance_options"

    # Cross-role Genie isolation.
    assert client.get("/api/crm/manager/genie/overview", headers=_headers(agent_tok)).status_code == 403
