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
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail=str(exc) or "Invalid or expired authentication token.",
            headers={
                "WWW-Authenticate": "Bearer",
                "X-Session-Status": getattr(exc, "reason", "invalid"),
                "Cache-Control": "no-store",
            },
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
        restaurant_id = request.path_params.get(restaurant_id_param)
        if not restaurant_id:
            raise _forbidden("Restaurant identifier is required.")

        from app.database.db import get_connection

        with get_connection() as conn:
            row = conn.execute(
                """
                SELECT membership_role, is_active
                FROM restaurant_memberships
                WHERE user_id = ? AND restaurant_id = ?
                """,
                (str(user.id), str(restaurant_id)),
            ).fetchone()

        if row is None or not row["is_active"]:
            raise _forbidden("Active restaurant membership required.")

        try:
            role = RestaurantMembershipRole(row["membership_role"])
        except ValueError:
            raise _forbidden("Invalid restaurant membership role.")

        if role not in allowed_roles:
            raise _forbidden("Insufficient restaurant role for this operation.")

        request.state.restaurant_membership_role = role
        return user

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
        assignment_id = request.path_params.get(assignment_id_param)
        if not assignment_id:
            raise _forbidden("Delivery assignment identifier is required.")

        from app.database.db import get_connection

        with get_connection() as conn:
            partner = conn.execute(
                """
                SELECT id, is_active
                FROM delivery_partner_directory
                WHERE user_id = ?
                """,
                (str(user.id),),
            ).fetchone()
            if partner is None or not partner["is_active"]:
                raise _forbidden("Active delivery partner profile required.")

            order = conn.execute(
                """
                SELECT assigned_partner_id
                FROM orders
                WHERE id = ?
                """,
                (str(assignment_id),),
            ).fetchone()
            if order is None or order["assigned_partner_id"] != partner["id"]:
                raise _forbidden("You are not assigned to this delivery order.")

        request.state.delivery_partner_id = str(partner["id"])
        return user

    return dependency


def require_crm_agent(*, allow_manager: bool = False) -> Callable[..., AuthenticatedUser]:
    allowed = (
        (
            AccountType.CUSTOMER_RELATIONSHIP_AGENT,
            AccountType.CUSTOMER_RELATIONSHIP_MANAGER,
        )
        if allow_manager
        else (AccountType.CUSTOMER_RELATIONSHIP_AGENT,)
    )

    def dependency(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        _active_user(user)
        if user.account_type not in allowed:
            raise _forbidden("Customer relationship agent account required.")
        return user

    return dependency


def require_crm_manager() -> Callable[..., AuthenticatedUser]:
    def dependency(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        _active_user(user)
        if user.account_type != AccountType.CUSTOMER_RELATIONSHIP_MANAGER:
            raise _forbidden("Customer relationship manager account required.")
        return user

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
