from __future__ import annotations

from dataclasses import replace

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.core.ai_runtime import MASTER_KEY_ENV, resolve_provider_api_key
from app.core.config import settings
from app.database.db import get_connection
from app.main import create_app

AI = "/api/admin/ai"
PROVIDERS = f"{AI}/providers"
AGENTS = f"{AI}/agents"
GENIE = "/api/customer/genie"
MCP = "/api/customer/mcp/clients"
ENV_KEY = "test-existing-environment-key"
MANAGED_KEY = "test-managed-gemini-key"
ROTATED_KEY = "test-rotated-gemini-key"


@pytest.fixture
def ai_env(tmp_path, monkeypatch):
    monkeypatch.setenv("TWIGGY_DB_PATH", str(tmp_path / "admin_ai.sqlite"))
    monkeypatch.setattr(
        "app.core.security.settings", replace(settings, secret_key="admin-ai-test-only")
    )
    monkeypatch.setenv("GEMINI_API_KEY", ENV_KEY)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv(MASTER_KEY_ENV, raising=False)

    def register(client: TestClient, email: str):
        response = client.post(
            "/api/auth/register",
            json={"email": email, "full_name": "Test User", "password": "GoodPass123!"},
        )
        assert response.status_code == 201
        body = response.json()
        return body["user"]["id"], {"Authorization": f"Bearer {body['access_token']}"}

    with TestClient(create_app()) as client:
        user_id, admin = register(client, "test-admin@example.net")
        _, customer = register(client, "test-customer@example.net")
        monkeypatch.setattr(
            "app.modules.admin.authorization.settings",
            replace(settings, admin_user_ids=frozenset({user_id})),
        )
        yield client, admin, customer


def test_provider_key_lifecycle_is_encrypted_and_fail_closed(ai_env, monkeypatch, caplog):
    client, admin, customer = ai_env
    provider = f"{PROVIDERS}/gemini"
    key_path = f"{provider}/key"

    assert client.get(PROVIDERS).status_code == 401
    assert client.put(key_path, headers=customer, json={"api_key": MANAGED_KEY}).status_code == 403
    response = client.get(PROVIDERS, headers=admin)
    assert "no-store" in response.headers["cache-control"]
    assert response.json()["key_management_available"] is False
    gemini = response.json()["providers"][0]
    assert gemini == {
        "provider": "gemini", "enabled": True, "configured": True,
        "key_source": "environment", "updated_at": None, "agents": ["genie", "mcp"],
    }
    assert ENV_KEY not in response.text
    response = client.put(key_path, headers=admin, json={"api_key": MANAGED_KEY})
    assert response.status_code == 503
    assert MANAGED_KEY not in response.text
    assert resolve_provider_api_key("gemini") == ENV_KEY

    master = Fernet.generate_key().decode()
    monkeypatch.setenv(MASTER_KEY_ENV, master)
    for body in (
        {"api_key": [MANAGED_KEY]},
        {"api_key": MANAGED_KEY, "unknown": MANAGED_KEY},
        {"api_key": f"{MANAGED_KEY}\ninvalid"},
    ):
        response = client.put(key_path, headers=admin, json=body)
        assert response.status_code == 422
        assert MANAGED_KEY not in response.text
    response = client.put(
        key_path, headers={**admin, "Content-Type": "application/json"},
        content='{"api_key":"' + MANAGED_KEY,
    )
    assert response.status_code == 422
    assert MANAGED_KEY not in response.text

    response = client.put(key_path, headers=admin, json={"api_key": MANAGED_KEY})
    assert response.status_code == 200
    assert response.json()["key_source"] == "managed"
    assert response.json()["configured"] is True
    assert MANAGED_KEY not in response.text
    with get_connection() as conn:
        ciphertext = conn.execute(
            "SELECT encrypted_key FROM admin_ai_provider_config WHERE provider = 'gemini'"
        ).fetchone()["encrypted_key"]
    assert MANAGED_KEY not in ciphertext
    assert resolve_provider_api_key("gemini") == MANAGED_KEY

    monkeypatch.setenv(MASTER_KEY_ENV, Fernet.generate_key().decode())
    assert resolve_provider_api_key("gemini") == ""
    status = client.get(PROVIDERS, headers=admin).json()["providers"][0]
    assert status["key_source"] == "managed"
    assert status["configured"] is False
    monkeypatch.setenv(MASTER_KEY_ENV, "invalid-master-key")
    assert resolve_provider_api_key("gemini") == ""
    response = client.put(key_path, headers=admin, json={"api_key": ROTATED_KEY})
    assert response.status_code == 503
    assert ROTATED_KEY not in response.text
    monkeypatch.delenv(MASTER_KEY_ENV)
    assert resolve_provider_api_key("gemini") == ""
    monkeypatch.setenv(MASTER_KEY_ENV, master)

    with TestClient(create_app()) as restarted:
        assert restarted.get(PROVIDERS, headers=admin).json()["providers"][0]["key_source"] == "managed"
        assert resolve_provider_api_key("gemini") == MANAGED_KEY
        assert restarted.patch(provider, headers=admin, json={"enabled": False}).json()["enabled"] is False
        response = restarted.put(key_path, headers=admin, json={"api_key": ROTATED_KEY})
        assert response.json()["enabled"] is False
        assert ROTATED_KEY not in response.text
        assert resolve_provider_api_key("gemini") == ""
        restarted.patch(provider, headers=admin, json={"enabled": True}).raise_for_status()
        assert resolve_provider_api_key("gemini") == ROTATED_KEY

    response = client.delete(key_path, headers=admin)
    assert response.json()["key_source"] == "removed"
    assert response.json()["configured"] is False
    assert resolve_provider_api_key("gemini") == ""
    with get_connection() as conn:
        assert conn.execute(
            "SELECT encrypted_key FROM admin_ai_provider_config WHERE provider = 'gemini'"
        ).fetchone()["encrypted_key"] is None

    response = client.post(f"{key_path}/reset", headers=admin)
    assert response.json()["key_source"] == "environment"
    assert resolve_provider_api_key("gemini") == ENV_KEY
    for secret in (ENV_KEY, MANAGED_KEY, ROTATED_KEY, master):
        assert secret not in caplog.text


def test_live_provider_and_agent_switches(ai_env, monkeypatch):
    client, admin, customer = ai_env
    monkeypatch.setenv(MASTER_KEY_ENV, Fernet.generate_key().decode())
    key_path = f"{PROVIDERS}/gemini/key"
    client.put(key_path, headers=admin, json={"api_key": MANAGED_KEY}).raise_for_status()

    captured = []
    original_send = httpx.Client.send

    def capture_provider(self, request, *args, **kwargs):
        if request.url.host != "generativelanguage.googleapis.com":
            return original_send(self, request, *args, **kwargs)
        captured.append(request)
        return httpx.Response(403, request=request, text=MANAGED_KEY)

    monkeypatch.setattr(httpx.Client, "send", capture_provider)
    genie_chat = f"{GENIE}/chat"
    mcp_chat = f"{MCP}/gemini/chat"
    message = {"message": "Find me vegetarian dosa"}
    assert client.post(genie_chat, headers=customer, json=message).status_code == 200
    response = client.post(mcp_chat, headers=customer, json=message)
    assert response.status_code == 502
    assert MANAGED_KEY not in response.text
    assert len(captured) == 2
    assert all(request.headers["x-goog-api-key"] == MANAGED_KEY for request in captured)
    assert all(MANAGED_KEY not in str(request.url) for request in captured)
    for status_endpoint in (f"{MCP}/configs", f"{GENIE}/recommendations"):
        text = client.get(status_endpoint, headers=customer).text
        assert MANAGED_KEY not in text
        assert ENV_KEY not in text

    gemini = f"{PROVIDERS}/gemini"
    client.patch(gemini, headers=admin, json={"enabled": False}).raise_for_status()
    assert client.post(mcp_chat, headers=customer, json=message).status_code == 503
    assert client.post(genie_chat, headers=customer, json=message).status_code == 200
    assert len(captured) == 2
    client.patch(gemini, headers=admin, json={"enabled": True}).raise_for_status()

    assert client.patch(f"{AGENTS}/genie", headers=customer, json={"enabled": False}).status_code == 403
    client.patch(f"{AGENTS}/genie", headers=admin, json={"enabled": False}).raise_for_status()
    assert client.post(genie_chat, headers=customer, json=message).status_code == 503
    assert client.get(f"{GENIE}/recommendations", headers=customer).status_code == 503
    assert client.post(
        f"{GENIE}/actions/pending-test/confirm", headers=customer, json={"decision": "APPROVE"}
    ).status_code == 503
    assert client.delete(f"{GENIE}/memory", headers=customer).status_code == 200
    assert client.post(mcp_chat, headers=customer, json=message).status_code == 502
    client.patch(f"{AGENTS}/mcp", headers=admin, json={"enabled": False}).raise_for_status()
    assert client.post(mcp_chat, headers=customer, json=message).status_code == 503
    assert client.get(f"{MCP}/configs", headers=customer).json()["agent_enabled"] is False
    assert len(captured) == 3

    with TestClient(create_app()) as restarted:
        response = restarted.get(AGENTS, headers=admin)
        assert response.status_code == 200
        assert [agent["enabled"] for agent in response.json()["agents"]] == [False, False]
