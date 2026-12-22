"""FastAPI router for Twiggy Customer MCP Server & Personal MCP Access Tokens.

Endpoints:
- Streamable HTTP MCP transport:
    POST   /api/mcp
    GET    /api/mcp
    DELETE /api/mcp
- Legacy HTTP+SSE MCP transport:
    GET    /api/mcp/sse
    POST   /api/mcp/messages?session_id=...
- Personal revocable MCP access tokens (portal bearer auth required):
    GET    /api/customer/mcp/tokens
    POST   /api/customer/mcp/tokens
    DELETE /api/customer/mcp/tokens/{token_id}
"""

from __future__ import annotations

import asyncio
import json
import secrets
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from app.core.authorization import require_permission
from app.core.permissions import Permission
from app.core.security import AuthenticatedUser
from app.mcp.clients.base import InProcessMCPTransport, TwiggyMCPClientSession
from app.mcp.clients.claude_client import (
    ClaudeConfigError,
    ClaudeMCPAgentClient,
    build_claude_code_config,
    build_claude_desktop_config,
    get_claude_provider_status,
)
from app.mcp.clients.gemini_client import (
    GeminiMCPAgentClient,
    GeminiMCPConfigError,
    build_gemini_cli_config,
    get_gemini_provider_status,
)
from app.mcp.clients.openai_client import (
    OpenAIMCPAgentClient,
    OpenAIMCPConfigError,
    build_chatgpt_mcp_connector_config,
    build_openai_actions_openapi_schema,
    get_openai_provider_status,
)
from app.mcp.protocol import ERR_PARSE, jsonrpc_error, mcp_server
from app.mcp.tokens import (
    authenticate_mcp_request,
    create_mcp_access_token,
    list_mcp_access_tokens,
    revoke_mcp_access_token,
)
from app.mcp.tools import (
    MCP_TOOL_SPECS,
    MCPToolExecutionError,
    MCPToolUnauthorizedError,
    execute_mcp_tool,
)

router = APIRouter(tags=["mcp"])

# In-memory session registry scoped strictly to authenticated user ID.
# Maps session_id -> (owner_user_id, asyncio.Queue)
_HTTP_SESSIONS: dict[str, str] = {}
_SSE_SESSIONS: dict[str, tuple[str, asyncio.Queue[str]]] = {}


class CreateMcpTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    client_target: str = Field(
        default="ANY", pattern="^(ANY|CLAUDE|GEMINI|OPENAI)$"
    )
    expires_in_days: int | None = Field(default=90, ge=1, le=365)


class McpTokenMetadataResponse(BaseModel):
    id: str
    name: str
    client_target: str
    token_prefix: str
    created_at: str
    expires_at: str | None = None
    last_used_at: str | None = None
    revoked_at: str | None = None
    is_active: bool


class CreateMcpTokenResponse(McpTokenMetadataResponse):
    token: str


# --- Personal MCP Access Token CRUD ---


@router.get("/customer/mcp/tokens", response_model=list[McpTokenMetadataResponse])
def api_list_mcp_tokens(
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_USE_GENIE)),
) -> list[dict[str, Any]]:
    return list_mcp_access_tokens(str(user.id))


@router.post(
    "/customer/mcp/tokens",
    response_model=CreateMcpTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def api_create_mcp_token(
    payload: CreateMcpTokenRequest,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_USE_GENIE)),
) -> dict[str, Any]:
    raw_token, meta = create_mcp_access_token(
        user_id=str(user.id),
        name=payload.name,
        client_target=payload.client_target,
        expires_in_days=payload.expires_in_days,
    )
    return {**meta, "token": raw_token}


@router.delete(
    "/customer/mcp/tokens/{token_id}",
    response_model=McpTokenMetadataResponse,
)
def api_revoke_mcp_token(
    token_id: str,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_USE_GENIE)),
) -> dict[str, Any]:
    return revoke_mcp_access_token(user_id=str(user.id), token_id=token_id)


# --- Streamable HTTP MCP Transport (`/api/mcp`) ---


@router.post("/mcp")
async def mcp_streamable_http_post(
    request: Request,
    user: AuthenticatedUser = Depends(authenticate_mcp_request),
) -> Response:
    try:
        payload = await request.json()
    except (json.JSONDecodeError, ValueError):
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=jsonrpc_error(None, ERR_PARSE, "Invalid JSON request body."),
        )

    incoming_sid = request.headers.get("Mcp-Session-Id") or request.headers.get("mcp-session-id")
    if incoming_sid:
        owner = _HTTP_SESSIONS.get(incoming_sid)
        if owner is not None and owner != str(user.id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="MCP session belongs to another user.",
            )
        session_id = incoming_sid
        _HTTP_SESSIONS[session_id] = str(user.id)
    else:
        session_id = secrets.token_hex(16)
        _HTTP_SESSIONS[session_id] = str(user.id)

    response_payload = mcp_server.handle_payload(user, payload)
    headers = {"Mcp-Session-Id": session_id}

    if response_payload is None:
        return Response(status_code=status.HTTP_202_ACCEPTED, headers=headers)
    return JSONResponse(content=response_payload, headers=headers)


@router.get("/mcp")
async def mcp_streamable_http_get(
    user: AuthenticatedUser = Depends(authenticate_mcp_request),
) -> StreamingResponse:
    """Optional SSE stream for Streamable HTTP clients validating GET /api/mcp."""
    async def event_stream():
        yield ": twiggy-mcp-ready\n\n"
        try:
            for _ in range(12):
                await asyncio.sleep(15)
                yield ": ping\n\n"
        except asyncio.CancelledError:
            return

    _ = user
    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.delete("/mcp")
async def mcp_streamable_http_delete(
    request: Request,
    user: AuthenticatedUser = Depends(authenticate_mcp_request),
) -> Response:
    sid = request.headers.get("Mcp-Session-Id") or request.headers.get("mcp-session-id")
    if sid:
        owner = _HTTP_SESSIONS.get(sid)
        if owner is not None and owner != str(user.id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="MCP session belongs to another user.",
            )
        _HTTP_SESSIONS.pop(sid, None)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Legacy HTTP+SSE MCP Transport (`/api/mcp/sse` + `/api/mcp/messages`) ---


@router.get("/mcp/sse")
async def mcp_legacy_sse(
    request: Request,
    user: AuthenticatedUser = Depends(authenticate_mcp_request),
) -> StreamingResponse:
    session_id = secrets.token_hex(16)
    queue: asyncio.Queue[str] = asyncio.Queue()
    _SSE_SESSIONS[session_id] = (str(user.id), queue)

    # Emit relative messages endpoint so reverse proxies and localhost ports both work.
    endpoint_uri = f"/api/mcp/messages?session_id={session_id}"

    async def event_stream():
        try:
            yield f"event: endpoint\ndata: {endpoint_uri}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: message\ndata: {msg}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        except asyncio.CancelledError:
            return
        finally:
            _SSE_SESSIONS.pop(session_id, None)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/mcp/messages")
async def mcp_legacy_sse_messages(
    request: Request,
    session_id: str = Query(..., min_length=1),
    user: AuthenticatedUser = Depends(authenticate_mcp_request),
) -> Response:
    entry = _SSE_SESSIONS.get(session_id)
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="SSE session not found or expired.",
        )
    owner_user_id, queue = entry
    if owner_user_id != str(user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SSE session belongs to another user.",
        )

    try:
        payload = await request.json()
    except (json.JSONDecodeError, ValueError):
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=jsonrpc_error(None, ERR_PARSE, "Invalid JSON request body."),
        )

    response_payload = mcp_server.handle_payload(user, payload)
    if response_payload is not None:
        await queue.put(json.dumps(response_payload, ensure_ascii=False))
    return Response(status_code=status.HTTP_202_ACCEPTED)


# --- OpenAI / ChatGPT Custom GPT Actions OpenAPI 3.1 Bridge ---


@router.get("/mcp/openai/openapi.json")
def mcp_openai_actions_openapi(request: Request) -> dict[str, Any]:
    """Public OpenAPI 3.1.0 schema for ChatGPT Custom GPT Actions (execution requires Bearer auth)."""
    base_url = str(request.base_url).rstrip("/")
    return build_openai_actions_openapi_schema(base_url, list(MCP_TOOL_SPECS))


@router.post("/mcp/openai/actions/{tool_name}")
async def mcp_openai_action_execute(
    tool_name: str,
    request: Request,
    user: AuthenticatedUser = Depends(authenticate_mcp_request),
) -> JSONResponse:
    """Execute one Twiggy customer MCP tool from ChatGPT Custom GPT Actions."""
    raw_body = await request.body()
    if raw_body.strip():
        try:
            args = json.loads(raw_body)
        except (json.JSONDecodeError, ValueError):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Request body must be valid JSON.",
            )
        if not isinstance(args, dict):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Request body must be a JSON object.",
            )
    else:
        args = {}

    try:
        data = execute_mcp_tool(user, tool_name, args)
        return JSONResponse(
            content={"tool_name": tool_name, "is_error": False, "result": data}
        )
    except MCPToolUnauthorizedError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=exc.message,
        ) from exc
    except MCPToolExecutionError as exc:
        return JSONResponse(
            content={
                "tool_name": tool_name,
                "is_error": True,
                "result": {"error": exc.message, "code": exc.code},
            }
        )


# --- Customer MCP Client Configs & Built-in Interactive Test Runner ---


class McpClientHistoryItem(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=2000)


class McpClientChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=1500)
    history: list[McpClientHistoryItem] = Field(default_factory=list, max_length=16)


@router.get("/customer/mcp/clients/configs")
def api_get_mcp_client_configs(
    request: Request,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_USE_GENIE)),
) -> dict[str, Any]:
    """Return non-sensitive provider statuses and ready-to-copy MCP configs for Claude, Gemini, and OpenAI."""
    _ = user
    base_url = str(request.base_url).rstrip("/")
    repo_root = str(Path(__file__).resolve().parents[3])
    mcp_http_url = f"{base_url}/api/mcp"
    mcp_sse_url = f"{base_url}/api/mcp/sse"
    openapi_url = f"{base_url}/api/mcp/openai/openapi.json"
    token_placeholder = "YOUR_TWIGGY_MCP_TOKEN"

    return {
        "mcp_http_url": mcp_http_url,
        "mcp_sse_url": mcp_sse_url,
        "openai_openapi_url": openapi_url,
        "tool_count": len(MCP_TOOL_SPECS),
        "tools": [
            {
                "name": spec.name,
                "description": spec.description,
                "read_only": spec.read_only,
                "requires_confirmation": spec.requires_confirmation,
            }
            for spec in MCP_TOOL_SPECS
        ],
        "providers": {
            "claude": get_claude_provider_status(),
            "gemini": get_gemini_provider_status(),
            "openai": get_openai_provider_status(),
        },
        "configs": {
            "claude_desktop": build_claude_desktop_config(
                repo_root, token_placeholder, base_url
            ),
            "claude_code": build_claude_code_config(mcp_http_url, token_placeholder),
            "gemini_cli": build_gemini_cli_config(
                mcp_http_url, repo_root, token_placeholder
            ),
            "openai_chatgpt": build_chatgpt_mcp_connector_config(
                mcp_http_url, mcp_sse_url, openapi_url, token_placeholder
            ),
        },
        "cli_commands": {
            "claude": f"python backend/scripts/mcp_client.py --agent claude --transport http --mcp-url {mcp_http_url} --token {token_placeholder} --prompt \"Find top rated veg restaurants\"",
            "gemini": f"python backend/scripts/mcp_client.py --agent gemini --transport http --mcp-url {mcp_http_url} --token {token_placeholder} --prompt \"Show my cart and coupons\"",
            "openai": f"python backend/scripts/mcp_client.py --agent openai --transport http --mcp-url {mcp_http_url} --token {token_placeholder} --prompt \"Track my latest order\"",
        },
    }


@router.post("/customer/mcp/clients/{provider}/chat")
def api_run_mcp_client_chat(
    provider: str,
    payload: McpClientChatRequest,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_USE_GENIE)),
) -> dict[str, Any]:
    """Run Claude, Gemini, or OpenAI MCP client against the signed-in user's customer MCP server."""
    target = provider.strip().lower()
    if target not in ("claude", "gemini", "openai"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unsupported MCP client provider. Choose claude, gemini, or openai.",
        )

    history = [item.model_dump() for item in payload.history]
    transport = InProcessMCPTransport(user)
    with TwiggyMCPClientSession(
        transport, client_name=f"twiggy-web-{target}-mcp-client"
    ) as session:
        try:
            if target == "claude":
                result = ClaudeMCPAgentClient(session).run(
                    payload.message, history=history
                )
            elif target == "gemini":
                result = GeminiMCPAgentClient(session).run(
                    payload.message, history=history
                )
            else:
                result = OpenAIMCPAgentClient(session).run(
                    payload.message, history=history
                )
            return result.to_dict()
        except (ClaudeConfigError, GeminiMCPConfigError, OpenAIMCPConfigError) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            ) from exc
