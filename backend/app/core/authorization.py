"""Centralized FastAPI authorization dependencies.

All dependencies are deny-by-default. Where required data sources (database) do not
exist yet, they FAIL CLOSED with HTTP 501 rather than pretending to authorize.
"""

from collections.abc import Callable
from typing import Any, Protocol
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.permissions import (
    AccountType,
    Permission,
    RestaurantMembershipRole,
    WorkspaceType,
    can_access_workspace,
    has_permission,
)
from app.core.security import AuthenticatedUser, InvalidTokenError, verify_access_token

bearer_scheme = HTTPBearer(auto_error=False)


class RestaurantMembershipRepository(Protocol):
    """Future DI interface (data-model phase)."""

    def get_active_role(
        self, user_id: UUID, restaurant_id: str
    ) -> RestaurantMembershipRole | None: ...


class DeliveryAssignmentRepository(Protocol):
    """Future DI interface (data-model phase)."""

    def is_assigned(self, delivery_partner_user_id: UUID, assignment_id: str) -> bool: ...


def _forbidden(detail: str = "You do not have permission to perform this action.") -> HTTPException:
    return HTTPException(status_code=403, detail=detail)


def _not_implemented(detail: str) -> HTTPException:
    return HTTPException(status_code=501, detail=detail)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=401,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return verify_access_token(credentials.credentials)
    except InvalidTokenError:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except NotImplementedError:
        raise _not_implemented(
            "Authentication verification is not implemented in the initial scaffolding phase."
        )


def _active_user(user: AuthenticatedUser) -> AuthenticatedUser:
    if not user.is_active:
        raise _forbidden("Account is inactive.")
    return user


def require_account_type(*allowed_types: AccountType) -> Callable[..., AuthenticatedUser]:
    def dependency(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        _active_user(user)
        if user.account_type not in allowed_types:
            raise _forbidden("Account type is not permitted for this operation.")
        return user

    return dependency


def require_workspace_access(workspace: WorkspaceType) -> Callable[..., AuthenticatedUser]:
    def dependency(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        _active_user(user)
        if not can_access_workspace(user.account_type, workspace):
            raise _forbidden("Workspace access denied.")
        return user

    return dependency


def require_permission(permission: Permission) -> Callable[..., AuthenticatedUser]:
    """Account-level permission check. Restaurant-scoped permissions are always
    denied here; use require_restaurant_membership / require_restaurant_owner."""

    def dependency(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        _active_user(user)
        if not has_permission(user.account_type, permission):
            raise _forbidden()
        return user

    return dependency


def require_restaurant_membership(
    restaurant_id_param: str = "restaurant_id",
    allowed_roles: tuple[RestaurantMembershipRole, ...] = (
        RestaurantMembershipRole.OWNER,
        RestaurantMembershipRole.HANDLER,
    ),
) -> Callable[..., AuthenticatedUser]:
    def dependency(
        request: Request, user: AuthenticatedUser = Depends(get_current_user)
    ) -> AuthenticatedUser:
        _active_user(user)
        if user.account_type != AccountType.RESTAURANT:
            raise _forbidden("Restaurant account required.")
        # FUTURE: look up active membership of user for request.path_params[restaurant_id_param]
        # and require its role to be in allowed_roles.
        raise _not_implemented(
            "Restaurant membership lookup requires database integration (planned phase)."
        )

    return dependency


def require_restaurant_owner(
    restaurant_id_param: str = "restaurant_id",
) -> Callable[..., AuthenticatedUser]:
    return require_restaurant_membership(
        restaurant_id_param, allowed_roles=(RestaurantMembershipRole.OWNER,)
    )


def require_delivery_assignment(
    assignment_id_param: str = "assignment_id",
) -> Callable[..., AuthenticatedUser]:
    def dependency(
        request: Request, user: AuthenticatedUser = Depends(get_current_user)
    ) -> AuthenticatedUser:
        _active_user(user)
        if user.account_type != AccountType.DELIVERY_PARTNER:
            raise _forbidden("Delivery partner account required.")
        # FUTURE: verify the assignment belongs to this delivery partner.
        raise _not_implemented(
            "Delivery assignment verification requires database integration (planned phase)."
        )

    return dependency


def require_resource_ownership(
    resource_type: str,
    owner_id_resolver: Callable[[Request], Any] | None = None,
) -> Callable[..., AuthenticatedUser]:
    def dependency(
        request: Request, user: AuthenticatedUser = Depends(get_current_user)
    ) -> AuthenticatedUser:
        _active_user(user)
        if owner_id_resolver is None:
            raise _not_implemented(
                f"Ownership resolution for '{resource_type}' is not implemented (planned phase)."
            )
        owner_id = owner_id_resolver(request)
        if owner_id is None or owner_id != user.id:
            raise _forbidden("You do not own this resource.")
        return user

    return dependency
