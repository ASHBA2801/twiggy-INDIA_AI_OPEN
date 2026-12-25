import base64
import io
import wave

import httpx
import pytest
from fastapi.testclient import TestClient
from app.database.db import init_db
from app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TWIGGY_DB_PATH", str(tmp_path / "voice.db"))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    init_db()
    with TestClient(create_app()) as c:
        yield c


def test_voice_auth_controls_and_audio(client, monkeypatch):
    path = "/api/customer/genie/voice"
    assert client.post(path + "/speak", json={"text": "Hello"}).status_code == 401
    user = client.post("/api/auth/register", json={"email": "voice@example.com", "password": "SafePass123!", "full_name": "Voice User"}).json()
    headers = {"Authorization": "Bearer " + user["access_token"]}
    assert client.post(path + "/speak", headers=headers, json={"text": "Hello"}).status_code == 503
    assert client.post(path + "/transcribe", headers=headers, json={"audio": "bad!", "mime_type": "audio/webm"}).status_code == 400
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    calls = []
    def post(url, **kwargs):
        calls.append((url, kwargs))
        part = {"text": "order dosa"} if "preview-tts" not in url else {"inlineData": {"data": base64.b64encode(b"\x00\x00" * 20).decode()}}
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [part]}}]}, request=httpx.Request("POST", url))
    monkeypatch.setattr("app.agent.voice.httpx.post", post)
    response = client.post(path + "/transcribe", headers=headers, json={"audio": base64.b64encode(b"audio").decode(), "mime_type": "audio/webm;codecs=opus"})
    assert response.json() == {"text": "order dosa"}
    response = client.post(path + "/speak", headers=headers, json={"text": "Hello"})
    with wave.open(io.BytesIO(base64.b64decode(response.json()["audio"]))) as wav:
        assert wav.getframerate() == 24000 and wav.getnchannels() == 1
    assert all(call[1]["headers"]["x-goog-api-key"] == "test-key" and "test-key" not in call[0] for call in calls)
    from app.core.ai_runtime import set_provider_enabled
    set_provider_enabled("gemini", False)
    assert client.post(path + "/transcribe", headers=headers, json={"audio": base64.b64encode(b"audio").decode(), "mime_type": "audio/webm"}).status_code == 503
    set_provider_enabled("gemini", True)
    monkeypatch.setattr("app.agent.voice.is_agent_enabled", lambda _: False)
    assert client.post(path + "/speak", headers=headers, json={"text": "Hello"}).status_code == 503
    assert len(calls) == 2
