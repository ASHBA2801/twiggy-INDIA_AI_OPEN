"""Administrative controls for server-run AI providers and agents."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, SecretStr, StrictBool

from app.core.ai_runtime import (
    AIControlUnavailable,
    AIKeyManagementUnavailable,
    AgentName,
    AgentStatus,
    ProviderName,
    ProviderStatus,
    key_management_available,
    list_agent_statuses,
    list_provider_statuses,
    set_agent_enabled,
    set_provider_enabled,
    set_provider_key,
)
from app.modules.admin.authorization import require_admin


class AdminAIRoute(APIRoute):
    """Replace validation and storage failures with safe messages."""

    def get_route_handler(self):
        route_handler = super().get_route_handler()

        async def handle(request: Request):
            try:
                return await route_handler(request)
            except RequestValidationError:
                raise HTTPException(422, "Invalid AI settings request.") from None
            except AIKeyManagementUnavailable:
                raise HTTPException(503, "AI key management is unavailable.") from None
            except AIControlUnavailable:
                raise HTTPException(503, "AI controls are unavailable.") from None

        return handle


router = APIRouter(
    prefix="/ai",
    tags=["admin-ai"],
    dependencies=[Depends(require_admin)],
    route_class=AdminAIRoute,
)


class ProviderList(BaseModel):
    providers: list[ProviderStatus]
    key_management_available: bool


class AgentList(BaseModel):
    agents: list[AgentStatus]


class ToggleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool


class KeyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: SecretStr


@router.get("/providers")
def get_providers() -> ProviderList:
    return ProviderList(
        providers=list_provider_statuses(),
        key_management_available=key_management_available(),
    )


@router.patch("/providers/{provider}")
def toggle_provider(provider: ProviderName, payload: ToggleRequest) -> ProviderStatus:
    return set_provider_enabled(provider, payload.enabled)


@router.put("/providers/{provider}/key")
def save_provider_key(provider: ProviderName, payload: KeyRequest) -> ProviderStatus:
    key = payload.api_key.get_secret_value().strip()
    if not 1 <= len(key) <= 4096 or any(not 33 <= ord(char) <= 126 for char in key):
        raise HTTPException(422, "Enter a valid API key.")
    return set_provider_key(provider, "managed", api_key=key)


@router.delete("/providers/{provider}/key")
def remove_provider_key(provider: ProviderName) -> ProviderStatus:
    return set_provider_key(provider, "removed")


@router.post("/providers/{provider}/key/reset")
def reset_provider_key(provider: ProviderName) -> ProviderStatus:
    return set_provider_key(provider, "environment")


@router.get("/agents")
def get_agents() -> AgentList:
    return AgentList(agents=list_agent_statuses())


@router.patch("/agents/{agent}")
def toggle_agent(agent: AgentName, payload: ToggleRequest) -> AgentStatus:
    return set_agent_enabled(agent, payload.enabled)
