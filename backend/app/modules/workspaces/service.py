from app.core.permissions import AccountType, WorkspaceType, validate_workspace_switch


class WorkspaceService:
    @staticmethod
    def resolve_active_workspace(
        account_type: AccountType, requested_workspace: WorkspaceType
    ) -> WorkspaceType:
        """Validate a switch against server-known account type. Raises PermissionError.

        Pure: never changes account type, identity or permissions."""
        return validate_workspace_switch(account_type, requested_workspace)
