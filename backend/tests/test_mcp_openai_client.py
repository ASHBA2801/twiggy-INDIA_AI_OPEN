from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.permissions import AccountType
from app.core.security import AuthenticatedUser
from app.database.db import init_db
from app.database.seed import seed_db
from app.main import create_app
from app.mcp.authorization import ALL_CUSTOMER_MCP_TOOLS
from app.mcp.clients.base import InProcessMCPTransport, TwiggyMCPClientSession
from app.mcp.clients.openai_client import (
    OpenAIMCPAgentClient,
    OpenAIMCPConfig,
    OpenAIMCPConfigError,
    build_chatgpt_mcp_connector_config,
    mcp_tools_to_openai_chat_tools,
)


@pytest.fixture()
def openai_env(tmp_path, monkeypatch):
    db_path = tmp_path / "mcp_openai.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_path))
    monkeypatch.setenv("TWIGGY_SECRET_KEY", "test-mcp-secret-key-for-openai-suite-123456")
    monkeypatch.setattr(
        "app.core.security._require_secret_key",
        lambda: "test-mcp-secret-key-for-openai-suite-123456",
    )
    init_db()
    seed_db()
    app = create_app()
    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "openai.mcp@twiggy.local",
                "password": "SafePassword123!",
                "full_name": "OpenAI Tester",
            },
        )
        assert reg.status_code == 201
        login = client.post(
            "/api/auth/login",
            json={"email": "openai.mcp@twiggy.local", "password": "SafePassword123!"},
        )
        assert login.status_code == 200
        jwt_tok = login.json()["access_token"]
        user_dict = login.json()["user"]
        client.post(
            "/api/customer/addresses",
            headers={"Authorization": f"Bearer {jwt_tok}"},
            json={
                "label": "Home",
                "line1": "21, 5th Block, Koramangala",
                "area": "Koramangala",
                "city": "Bengaluru",
                "pincode": "560095",
                "is_default": True,
            },
        )
        mcp_tok = client.post(
            "/api/customer/mcp/tokens",
            headers={"Authorization": f"Bearer {jwt_tok}"},
            json={"name": "ChatGPT Token", "client_target": "OPENAI"},
        ).json()["token"]
        auth_user = AuthenticatedUser(
            id=user_dict["id"],
            email=user_dict["email"],
            account_type=AccountType(user_dict["account_type"]),
            is_active=True,
        )
        yield client, jwt_tok, mcp_tok, auth_user, db_path


def test_openai_mcp_client_tool_loop_and_malformed_args(openai_env):
    _, _, _, auth_user, _ = openai_env

    # Missing key raises OpenAIMCPConfigError
    no_key = OpenAIMCPAgentClient(
        TwiggyMCPClientSession(InProcessMCPTransport(auth_user)),
        config=OpenAIMCPConfig(
            api_key="",
            model="gpt-4o-mini",
            base_url="https://api.openai.com/v1",
            timeout_seconds=10.0,
        ),
    )
    with pytest.raises(OpenAIMCPConfigError):
        no_key.run("View my cart")

    step = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("Authorization") == "Bearer sk-openai-test"
        body = json.loads(request.content.decode("utf-8"))
        assert len(body["tools"]) == 14
        assert all(t["type"] == "function" for t in body["tools"])

        step["n"] += 1
        if step["n"] == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "add_to_cart",
                                            "arguments": json.dumps(
                                                {
                                                    "menu_item_id": "dish-ghee-podi-dosa",
                                                    "quantity": 1,
                                                }
                                            ),
                                        },
                                    },
                                    {
                                        "id": "call_bad",
                                        "type": "function",
                                        "function": {
                                            "name": "add_to_cart",
                                            "arguments": "{not-valid-json",
                                        },
                                    },
                                ],
                            }
                        }
                    ]
                },
            )
        if step["n"] == 2:
            # Verify both tool_call_ids received matching role="tool" messages
            tool_msgs = [m for m in body["messages"] if m.get("role") == "tool"]
            assert {m["tool_call_id"] for m in tool_msgs} == {"call_1", "call_bad"}
            bad_msg = next(m for m in tool_msgs if m["tool_call_id"] == "call_bad")
            assert "Malformed JSON" in bad_msg["content"]
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_2",
                                        "type": "function",
                                        "function": {
                                            "name": "preview_order",
                                            "arguments": "{}",
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Ready to place your dosa order once you confirm!",
                        }
                    }
                ]
            },
        )

    session = TwiggyMCPClientSession(
        InProcessMCPTransport(auth_user), client_name="test-openai-client"
    )
    chat_tools = mcp_tools_to_openai_chat_tools(session.list_tools())
    assert len(chat_tools) == 14

    agent = OpenAIMCPAgentClient(
        session,
        config=OpenAIMCPConfig(
            api_key="sk-openai-test",
            model="gpt-4o-mini",
            base_url="https://api.openai.com/v1",
            timeout_seconds=10.0,
        ),
        http_transport=httpx.MockTransport(handler),
    )
    result = agent.run("Add one dosa and preview the bill.")
    assert result.provider == "openai"
    assert result.model == "gpt-4o-mini"
    assert result.rounds == 3
    assert len(result.tool_calls) == 3
    assert result.tool_calls[1].is_error is True
    assert "confirm" in result.reply.lower()

    connector_cfg = build_chatgpt_mcp_connector_config(
        "http://127.0.0.1:8000/api/mcp",
        "http://127.0.0.1:8000/api/mcp/sse",
        "http://127.0.0.1:8000/api/mcp/openai/openapi.json",
        "twg_mcp_oai",
    )
    assert connector_cfg["openai_responses_api_tool"]["type"] == "mcp"
    assert connector_cfg["openai_responses_api_tool"]["headers"]["Authorization"] == "Bearer twg_mcp_oai"


def test_openai_actions_openapi_and_endpoints(openai_env):
    client, _, mcp_tok, _, _ = openai_env

    # OpenAPI 3.1.0 schema is public and covers all 14 customer tools
    schema_res = client.get("/api/mcp/openai/openapi.json")
    assert schema_res.status_code == 200
    schema = schema_res.json()
    assert schema["openapi"] == "3.1.0"
    assert "BearerAuth" in schema["components"]["securitySchemes"]
    op_ids = {
        path_item["post"]["operationId"]
        for path_item in schema["paths"].values()
    }
    assert op_ids == set(ALL_CUSTOMER_MCP_TOOLS)

    # Action execution fails closed without auth
    assert (
        client.post("/api/mcp/openai/actions/view_cart", json={}).status_code == 401
    )

    headers = {"Authorization": f"Bearer {mcp_tok}"}
    add_res = client.post(
        "/api/mcp/openai/actions/add_to_cart",
        headers=headers,
        json={"menu_item_id": "dish-ghee-podi-dosa", "quantity": 2},
    )
    assert add_res.status_code == 200
    assert add_res.json()["is_error"] is False
    assert add_res.json()["result"]["cart"]["item_count"] == 2

    # Safety gate enforced on Custom GPT Actions endpoint too
    gate_res = client.post(
        "/api/mcp/openai/actions/place_order",
        headers=headers,
        json={"payment_method": "UPI", "confirm": False},
    )
    assert gate_res.status_code == 200
    assert gate_res.json()["result"]["confirmation_required"] is True

    # Confirm=true places order
    ok_res = client.post(
        "/api/mcp/openai/actions/place_order",
        headers=headers,
        json={"payment_method": "UPI", "confirm": True},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["result"]["status"] == "order_placed"

    # Unknown tool returns 403 fail-closed
    bad_res = client.post(
        "/api/mcp/openai/actions/manage_staff",
        headers=headers,
        json={},
    )
    assert bad_res.status_code == 403


def test_mcp_client_configs_chat_endpoints_and_cli(openai_env, monkeypatch):
    client, jwt_tok, mcp_tok, _, db_path = openai_env
    auth_headers = {"Authorization": f"Bearer {jwt_tok}"}

    # Config endpoint exposes status & snippets without raw API keys
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    cfg_res = client.get("/api/customer/mcp/clients/configs", headers=auth_headers)
    assert cfg_res.status_code == 200
    cfg = cfg_res.json()
    assert cfg["tool_count"] == 14
    assert set(cfg["providers"].keys()) == {"claude", "gemini", "openai"}
    assert cfg["providers"]["claude"]["configured"] is False
    assert "claude_desktop" in cfg["configs"]
    assert "gemini_cli" in cfg["configs"]
    assert "openai_chatgpt" in cfg["configs"]

    # Chat endpoint honestly returns 503 when provider key is unset
    for prov in ("claude", "gemini", "openai"):
        unconf = client.post(
            f"/api/customer/mcp/clients/{prov}/chat",
            headers=auth_headers,
            json={"message": "Show my cart"},
        )
        assert unconf.status_code == 503, f"{prov}: {unconf.text}"

    # Mocked provider run returns 200 with tool trace
    def fake_run(self, message, history=None, system_prompt=None):
        _ = (message, history, system_prompt)
        from app.mcp.clients.base import MCPAgentRunResult

        return MCPAgentRunResult(
            provider="openai",
            model="gpt-4o-mini",
            reply="Mocked OpenAI reply!",
            rounds=1,
        )

    monkeypatch.setattr(OpenAIMCPAgentClient, "run", fake_run)
    ok_chat = client.post(
        "/api/customer/mcp/clients/openai/chat",
        headers=auth_headers,
        json={"message": "Hello"},
    )
    assert ok_chat.status_code == 200
    assert ok_chat.json()["provider"] == "openai"
    assert ok_chat.json()["reply"] == "Mocked OpenAI reply!"

    # Unified CLI --show-tools works cleanly in inprocess mode
    script_path = Path(__file__).resolve().parents[1] / "scripts" / "mcp_client.py"
    env = os.environ.copy()
    env["TWIGGY_DB_PATH"] = str(db_path)
    env["TWIGGY_SECRET_KEY"] = "test-mcp-secret-key-for-openai-suite-123456"
    proc = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--agent",
            "openai",
            "--transport",
            "inprocess",
            "--token",
            mcp_tok,
            "--show-tools",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    cli_out = json.loads(proc.stdout)
    assert cli_out["toolCount"] == 14


def test_openai_zero_header_custom_gpt_and_quick_connect_configs(openai_env, monkeypatch):
    client, jwt_tok, mcp_tok, _, _ = openai_env
    auth_headers = {"Authorization": f"Bearer {jwt_tok}"}

    # Zero-header OpenAPI schema rejects portal JWTs and unknown tokens
    assert client.get(f"/api/mcp/connect/{jwt_tok}/openai/openapi.json").status_code == 401
    assert client.get("/api/mcp/connect/twg_mcp_invalid/openai/openapi.json").status_code == 401

    # Valid personal token returns OpenAPI 3.1.0 schema with NO securitySchemes (Auth = None in Custom GPT)
    schema_res = client.get(
        f"/api/mcp/connect/{mcp_tok}/openai/openapi.json",
        headers={"x-forwarded-host": "twiggy-api-0ho2.onrender.com", "x-forwarded-proto": "https"},
    )
    assert schema_res.status_code == 200
    assert schema_res.headers.get("cache-control") == "no-store"
    assert schema_res.headers.get("referrer-policy") == "no-referrer"
    schema = schema_res.json()
    assert schema["openapi"] == "3.1.0"
    assert "components" not in schema
    assert "security" not in schema
    assert schema["servers"][0]["url"] == "https://twiggy-api-0ho2.onrender.com"
    assert f"/api/mcp/connect/{mcp_tok}/openai/actions/view_cart" in schema["paths"]
    assert len(schema["paths"]) == 14

    # Execute actions with zero Authorization header + safety gate preserved
    add_res = client.post(
        f"/api/mcp/connect/{mcp_tok}/openai/actions/add_to_cart",
        json={"menu_item_id": "dish-ghee-podi-dosa", "quantity": 1},
    )
    assert add_res.status_code == 200
    assert add_res.headers.get("cache-control") == "no-store"
    assert add_res.json()["is_error"] is False
    assert add_res.json()["result"]["cart"]["item_count"] == 1

    gate_res = client.post(
        f"/api/mcp/connect/{mcp_tok}/openai/actions/place_order",
        json={"payment_method": "UPI", "confirm": False},
    )
    assert gate_res.status_code == 200
    assert gate_res.json()["result"]["confirmation_required"] is True

    # quick_connect fields & x-forwarded-proto HTTPS detection on /clients/configs
    monkeypatch.delenv("TWIGGY_PUBLIC_URL", raising=False)
    cfg_res = client.get(
        "/api/customer/mcp/clients/configs",
        headers={
            **auth_headers,
            "x-forwarded-host": "twiggy-api-0ho2.onrender.com",
            "x-forwarded-proto": "https",
        },
    )
    assert cfg_res.status_code == 200
    qc = cfg_res.json()["quick_connect"]
    assert qc["is_local_url"] is False
    assert qc["personal_mcp_url_template"].startswith(
        "https://twiggy-api-0ho2.onrender.com/api/mcp/connect/"
    )
    assert qc["personal_openai_openapi_url_template"].endswith("/openai/openapi.json")
    assert qc["portable_configs"]["claude_desktop"]["mcpServers"]["twiggy"]["command"] == "npx"
    assert "httpUrl" in qc["portable_configs"]["gemini_cli"]["mcpServers"]["twiggy"]
    assert "claude mcp add" in qc["one_line_commands"]["claude"]
    assert "gemini mcp add" in qc["one_line_commands"]["gemini"]
    assert "codex mcp add" in qc["one_line_commands"]["openai"]

    # Localhost request sets is_local_url=True
    local_qc = client.get("/api/customer/mcp/clients/configs", headers=auth_headers).json()["quick_connect"]
    assert local_qc["is_local_url"] is True
