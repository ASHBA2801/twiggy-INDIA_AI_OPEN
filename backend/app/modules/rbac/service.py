from app.core.permissions import (
    AccountType,
    Permission,
    RestaurantMembershipRole,
    WorkspaceType,
    can_access_workspace,
    has_permission,
)


def evaluate_workspace_access(account_type: AccountType, workspace: WorkspaceType) -> bool:
    return can_access_workspace(account_type, workspace)


def evaluate_permission(
    account_type: AccountType,
    permission: Permission,
    restaurant_role: RestaurantMembershipRole | None = None,
) -> bool:
    return has_permission(account_type, permission, restaurant_role)


def ensure_mutually_exclusive_roles(
    account_type: AccountType, *, has_restaurant_membership: bool, has_delivery_profile: bool
) -> None:
    """Service-level invariant (to be enforced transactionally with DB constraints later).

    RESTAURANT and DELIVERY_PARTNER privileges can never coexist, and each is only
    valid for its matching account type.
    """
    if has_restaurant_membership and has_delivery_profile:
        raise ValueError("Restaurant and delivery privileges cannot coexist.")
    if has_restaurant_membership and account_type != AccountType.RESTAURANT:
        raise ValueError("Restaurant memberships require the RESTAURANT account type.")
    if has_delivery_profile and account_type != AccountType.DELIVERY_PARTNER:
        raise ValueError("Delivery partner profiles require the DELIVERY_PARTNER account type.")
