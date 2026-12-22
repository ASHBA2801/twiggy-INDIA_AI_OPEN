from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.permissions import AccountType
from app.core.security import AuthenticatedUser
from app.database.db import init_db
from app.database.seed import seed_db
from app.main import create_app
from app.mcp.clients.base import InProcessMCPTransport, TwiggyMCPClientSession
from app.mcp.clients.gemini_client import (
    GeminiMCPAgentClient,
    GeminiMCPConfig,
    GeminiMCPConfigError,
    _sanitize_schema_for_gemini,
    build_gemini_cli_config,
    mcp_tools_to_gemini_tools,
)
from app.mcp.tools import MCP_TOOL_SPECS


@pytest.fixture()
def gemini_env(tmp_path, monkeypatch):
    db_path = tmp_path / "mcp_gemini.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_path))
    monkeypatch.setenv("TWIGGY_SECRET_KEY", "test-mcp-secret-key-for-gemini-suite-123456")
    monkeypatch.setattr(
        "app.core.security._require_secret_key",
        lambda: "test-mcp-secret-key-for-gemini-suite-123456",
    )
    init_db()
    seed_db()
    app = create_app()
    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "gemini.mcp@twiggy.local",
                "password": "SafePassword123!",
                "full_name": "Gemini Tester",
            },
        )
        assert reg.status_code == 201
        login = client.post(
            "/api/auth/login",
            json={"email": "gemini.mcp@twiggy.local", "password": "SafePassword123!"},
        )
        assert login.status_code == 200
        tok = login.json()["access_token"]
        user_dict = login.json()["user"]
        client.post(
            "/api/customer/addresses",
            headers={"Authorization": f"Bearer {tok}"},
            json={
                "label": "Work",
                "line1": "88, MG Road",
                "area": "MG Road",
                "city": "Bengaluru",
                "pincode": "560001",
                "is_default": True,
            },
        )
        yield AuthenticatedUser(
            id=user_dict["id"],
            email=user_dict["email"],
            account_type=AccountType(user_dict["account_type"]),
            is_active=True,
        )


def _assert_no_forbidden_keys(node) -> None:
    if isinstance(node, dict):
        assert "$schema" not in node
        assert "additionalProperties" not in node
        for v in node.values():
            _assert_no_forbidden_keys(v)
    elif isinstance(node, list):
        for item in node:
            _assert_no_forbidden_keys(item)


def test_gemini_schema_sanitization_and_cli_config():
    wrapped = mcp_tools_to_gemini_tools(list(MCP_TOOL_SPECS))
    assert len(wrapped) == 1
    decls = wrapped[0]["functionDeclarations"]
    assert len(decls) == 14
    _assert_no_forbidden_keys(decls)

    nullable_sanitized = _sanitize_schema_for_gemini(
        {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "note": {"type": ["string", "null"], "description": "Optional note"},
                "count": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
            },
        }
    )
    _assert_no_forbidden_keys(nullable_sanitized)
    assert nullable_sanitized["properties"]["note"]["nullable"] is True
    assert nullable_sanitized["properties"]["note"]["type"] == "string"
    assert nullable_sanitized["properties"]["count"]["nullable"] is True
    assert nullable_sanitized["properties"]["count"]["type"] == "integer"

    cli_cfg = build_gemini_cli_config(
        "http://127.0.0.1:8000/api/mcp", "D:\\Twiggy", "twg_mcp_gem"
    )
    assert cli_cfg["mcpServers"]["twiggy"]["httpUrl"] == "http://127.0.0.1:8000/api/mcp"
    assert (
        cli_cfg["mcpServers"]["twiggy"]["headers"]["Authorization"]
        == "Bearer twg_mcp_gem"
    )
    assert cli_cfg["mcpServers"]["twiggy-stdio"]["env"]["TWIGGY_MCP_TOKEN"] == "twg_mcp_gem"


def test_gemini_mcp_client_fallback_thought_signature_and_tool_loop(gemini_env):
    auth_user = gemini_env

    # Missing key raises GeminiMCPConfigError
    no_key = GeminiMCPAgentClient(
        TwiggyMCPClientSession(InProcessMCPTransport(auth_user)),
        config=GeminiMCPConfig(
            api_key="",
            model="gemini-2.5-flash",
            fallback_models=("gemini-2.5-flash-lite",),
            timeout_seconds=10.0,
        ),
    )
    with pytest.raises(GeminiMCPConfigError):
        no_key.run("Show my cart")

    seen_urls: list[str] = []
    turn_counter = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        # API key MUST be in header, never query string
        assert request.headers.get("x-goog-api-key") == "gem-test-key"
        assert "key=" not in str(request.url)
        url_str = str(request.url)
        seen_urls.append(url_str)

        body = json.loads(request.content.decode("utf-8"))
        assert "functionDeclarations" in body["tools"][0]
        _assert_no_forbidden_keys(body["tools"])

        # Simulate 404 on primary model to verify fallback
        if "gemini-missing-model:" in url_str:
            return httpx.Response(404, json={"error": {"message": "Model not found"}})

        turn_counter["n"] += 1
        t = turn_counter["n"]
        if t == 1:
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "role": "model",
                                "parts": [
                                    {"text": "Checking cart...", "thought": True},
                                    {
                                        "functionCall": {
                                            "name": "add_to_cart",
                                            "args": {
                                                "menu_item_id": "dish-ghee-podi-dosa",
                                                "quantity": 2,
                                            },
                                        },
                                        "thoughtSignature": "sig-abc-123",
                                    },
                                    {
                                        "functionCall": {
                                            "name": "manage_cart_options",
                                            "args": {"coupon_code": "TWIGGY50"},
                                        }
                                    },
                                ],
                            }
                        }
                    ]
                },
            )
        if t == 2:
            # Verify thoughtSignature was preserved verbatim on the model turn
            model_turn = body["contents"][-2]
            assert model_turn["role"] == "model"
            assert model_turn["parts"][1]["thoughtSignature"] == "sig-abc-123"
            # Verify both functionResponses are grouped into one user turn
            fn_resp_turn = body["contents"][-1]
            assert fn_resp_turn["role"] == "user"
            assert len(fn_resp_turn["parts"]) == 2
            names = {p["functionResponse"]["name"] for p in fn_resp_turn["parts"]}
            assert names == {"add_to_cart", "manage_cart_options"}
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "role": "model",
                                "parts": [
                                    {
                                        "functionCall": {
                                            "name": "place_order",
                                            "args": {"payment_method": "UPI", "confirm": False},
                                        }
                                    }
                                ],
                            }
                        }
                    ]
                },
            )
        last_resp = body["contents"][-1]["parts"][0]["functionResponse"]["response"]["result"]
        assert last_resp["confirmation_required"] is True
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {
                                    "text": "I added 2 dosas with TWIGGY50. Please confirm so I can place your order."
                                }
                            ],
                        }
                    }
                ]
            },
        )

    session = TwiggyMCPClientSession(
        InProcessMCPTransport(auth_user), client_name="test-gemini-client"
    )
    agent = GeminiMCPAgentClient(
        session,
        config=GeminiMCPConfig(
            api_key="gem-test-key",
            model="gemini-missing-model",
            fallback_models=("gemini-2.5-flash",),
            timeout_seconds=10.0,
        ),
        http_transport=httpx.MockTransport(handler),
    )
    result = agent.run("Add 2 ghee podi dosas with TWIGGY50 and preview checkout.")
    assert result.provider == "gemini"
    assert result.model == "gemini-2.5-flash"
    assert result.rounds == 3
    assert [tc.tool_name for tc in result.tool_calls] == [
        "add_to_cart",
        "manage_cart_options",
        "place_order",
    ]
    assert "confirm" in result.reply.lower()
    assert any("gemini-missing-model:" in u for u in seen_urls)
    assert any("gemini-2.5-flash:" in u for u in seen_urls)
