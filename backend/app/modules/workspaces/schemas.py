from pydantic import BaseModel

from app.core.permissions import WorkspaceType


class WorkspaceListResponse(BaseModel):
    workspaces: list[WorkspaceType]


class ActiveWorkspaceResponse(BaseModel):
    active_workspace: WorkspaceType


class UpdateActiveWorkspaceRequest(BaseModel):
    workspace: WorkspaceType
