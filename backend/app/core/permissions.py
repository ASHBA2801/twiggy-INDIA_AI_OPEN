"""RBAC definitions: enums, permissions and pure, deny-by-default policy functions.

IMPLEMENTED (scaffolding): everything in this file.
The backend is the authoritative source; the frontend mirrors these rules for UX only.
"""

from enum import Enum


class AccountType(str, Enum):
    """Mutually exclusive account types. Every user has exactly one."""

    CUSTOMER = "CUSTOMER"
    RESTAURANT = "RESTAURANT"
    DELIVERY_PARTNER = "DELIVERY_PARTNER"
    CUSTOMER_RELATIONSHIP_AGENT = "CUSTOMER_RELATIONSHIP_AGENT"
    CUSTOMER_RELATIONSHIP_MANAGER = "CUSTOMER_RELATIONSHIP_MANAGER"


class WorkspaceType(str, Enum):
    CUSTOMER = "CUSTOMER"
    RESTAURANT = "RESTAURANT"
    DELIVERY = "DELIVERY"
    SUPPORT_AGENT = "SUPPORT_AGENT"
    SUPPORT_MANAGER = "SUPPORT_MANAGER"


class RestaurantMembershipRole(str, Enum):
    OWNER = "OWNER"
    HANDLER = "HANDLER"


class Permission(str, Enum):
    # Customer capabilities (inherited by every account type)
    CUSTOMER_BROWSE_RESTAURANTS = "customer:browse_restaurants"
    CUSTOMER_VIEW_MENU = "customer:view_menu"
    CUSTOMER_USE_GENIE = "customer:use_genie"
    CUSTOMER_MANAGE_CART = "customer:manage_cart"
    CUSTOMER_PLACE_ORDER = "customer:place_order"
    CUSTOMER_TRACK_ORDER = "customer:track_order"
    CUSTOMER_CANCEL_ORDER = "customer:cancel_order"
    CUSTOMER_VIEW_ORDER_HISTORY = "customer:view_order_history"
    CUSTOMER_MANAGE_PROFILE = "customer:manage_profile"
    CUSTOMER_MANAGE_ADDRESSES = "customer:manage_addresses"
    CUSTOMER_MANAGE_PREFERENCES = "customer:manage_preferences"

    # Restaurant operational (handler + owner), restaurant-scoped
    RESTAURANT_VIEW_DASHBOARD = "restaurant:view_dashboard"
    RESTAURANT_VIEW_ORDERS = "restaurant:view_orders"
    RESTAURANT_MANAGE_ORDERS = "restaurant:manage_orders"
    RESTAURANT_UPDATE_ORDER_STATUS = "restaurant:update_order_status"
    RESTAURANT_TOGGLE_DISH_AVAILABILITY = "restaurant:toggle_dish_availability"

    # Restaurant administrative (owner only), restaurant-scoped
    RESTAURANT_MANAGE_PROFILE = "restaurant:manage_profile"
    RESTAURANT_MANAGE_MENU = "restaurant:manage_menu"
    RESTAURANT_MANAGE_PRICING = "restaurant:manage_pricing"
    RESTAURANT_MANAGE_HOURS = "restaurant:manage_hours"
    RESTAURANT_VIEW_ANALYTICS = "restaurant:view_analytics"
    RESTAURANT_MANAGE_STAFF = "restaurant:manage_staff"
    RESTAURANT_MANAGE_SETTINGS = "restaurant:manage_settings"

    # Delivery partner, assignment-scoped
    DELIVERY_VIEW_DASHBOARD = "delivery:view_dashboard"
    DELIVERY_MANAGE_AVAILABILITY = "delivery:manage_availability"
    DELIVERY_VIEW_ASSIGNMENTS = "delivery:view_assignments"
    DELIVERY_ACCEPT_ASSIGNMENT = "delivery:accept_assignment"
    DELIVERY_CONFIRM_PICKUP = "delivery:confirm_pickup"
    DELIVERY_UPDATE_STATUS = "delivery:update_status"
    DELIVERY_COMPLETE_DELIVERY = "delivery:complete_delivery"
    DELIVERY_VIEW_HISTORY = "delivery:view_history"
    DELIVERY_VIEW_EARNINGS = "delivery:view_earnings"

    # Customer Relationship Agent (support_agent:*)
    SUPPORT_AGENT_VIEW_QUEUE = "support_agent:view_queue"
    SUPPORT_AGENT_CHAT = "support_agent:chat"
    SUPPORT_AGENT_TRACK_ORDERS = "support_agent:track_orders"
    SUPPORT_AGENT_FILE_FORMAL_COMPLAINT = "support_agent:file_formal_complaint"
    SUPPORT_AGENT_USE_GENIE = "support_agent:use_genie"
    SUPPORT_AGENT_MANAGE_MCP = "support_agent:manage_mcp"

    # Customer Relationship Manager (support_manager:*)
    SUPPORT_MANAGER_VIEW_ALL_QUERIES = "support_manager:view_all_queries"
    SUPPORT_MANAGER_MANAGE_AGENTS = "support_manager:manage_agents"
    SUPPORT_MANAGER_REASSIGN_QUERIES = "support_manager:reassign_queries"
    SUPPORT_MANAGER_LEGAL_ASSISTANCE = "support_manager:legal_assistance"
    SUPPORT_MANAGER_USE_GENIE = "support_manager:use_genie"
    SUPPORT_MANAGER_MANAGE_MCP = "support_manager:manage_mcp"


P = Permission

CUSTOMER_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        P.CUSTOMER_BROWSE_RESTAURANTS,
        P.CUSTOMER_VIEW_MENU,
        P.CUSTOMER_USE_GENIE,
        P.CUSTOMER_MANAGE_CART,
        P.CUSTOMER_PLACE_ORDER,
        P.CUSTOMER_TRACK_ORDER,
        P.CUSTOMER_CANCEL_ORDER,
        P.CUSTOMER_VIEW_ORDER_HISTORY,
        P.CUSTOMER_MANAGE_PROFILE,
        P.CUSTOMER_MANAGE_ADDRESSES,
        P.CUSTOMER_MANAGE_PREFERENCES,
    }
)

RESTAURANT_HANDLER_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        P.RESTAURANT_VIEW_DASHBOARD,
        P.RESTAURANT_VIEW_ORDERS,
        P.RESTAURANT_MANAGE_ORDERS,
        P.RESTAURANT_UPDATE_ORDER_STATUS,
        P.RESTAURANT_TOGGLE_DISH_AVAILABILITY,
    }
)

RESTAURANT_OWNER_ONLY_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        P.RESTAURANT_MANAGE_PROFILE,
        P.RESTAURANT_MANAGE_MENU,
        P.RESTAURANT_MANAGE_PRICING,
        P.RESTAURANT_MANAGE_HOURS,
        P.RESTAURANT_VIEW_ANALYTICS,
        P.RESTAURANT_MANAGE_STAFF,
        P.RESTAURANT_MANAGE_SETTINGS,
    }
)

RESTAURANT_OWNER_PERMISSIONS: frozenset[Permission] = (
    RESTAURANT_HANDLER_PERMISSIONS | RESTAURANT_OWNER_ONLY_PERMISSIONS
)

RESTAURANT_PERMISSIONS: frozenset[Permission] = RESTAURANT_OWNER_PERMISSIONS

RESTAURANT_ROLE_PERMISSIONS: dict[RestaurantMembershipRole, frozenset[Permission]] = {
    RestaurantMembershipRole.OWNER: RESTAURANT_OWNER_PERMISSIONS,
    RestaurantMembershipRole.HANDLER: RESTAURANT_HANDLER_PERMISSIONS,
}

DELIVERY_PARTNER_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        P.DELIVERY_VIEW_DASHBOARD,
        P.DELIVERY_MANAGE_AVAILABILITY,
        P.DELIVERY_VIEW_ASSIGNMENTS,
        P.DELIVERY_ACCEPT_ASSIGNMENT,
        P.DELIVERY_CONFIRM_PICKUP,
        P.DELIVERY_UPDATE_STATUS,
        P.DELIVERY_COMPLETE_DELIVERY,
        P.DELIVERY_VIEW_HISTORY,
        P.DELIVERY_VIEW_EARNINGS,
    }
)

SUPPORT_AGENT_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        P.SUPPORT_AGENT_VIEW_QUEUE,
        P.SUPPORT_AGENT_CHAT,
        P.SUPPORT_AGENT_TRACK_ORDERS,
        P.SUPPORT_AGENT_FILE_FORMAL_COMPLAINT,
        P.SUPPORT_AGENT_USE_GENIE,
        P.SUPPORT_AGENT_MANAGE_MCP,
    }
)

SUPPORT_MANAGER_ONLY_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        P.SUPPORT_MANAGER_VIEW_ALL_QUERIES,
        P.SUPPORT_MANAGER_MANAGE_AGENTS,
        P.SUPPORT_MANAGER_REASSIGN_QUERIES,
        P.SUPPORT_MANAGER_LEGAL_ASSISTANCE,
        P.SUPPORT_MANAGER_USE_GENIE,
        P.SUPPORT_MANAGER_MANAGE_MCP,
    }
)

SUPPORT_MANAGER_PERMISSIONS: frozenset[Permission] = (
    SUPPORT_AGENT_PERMISSIONS | SUPPORT_MANAGER_ONLY_PERMISSIONS
)

WORKSPACE_ACCESS_MATRIX: dict[AccountType, frozenset[WorkspaceType]] = {
    AccountType.CUSTOMER: frozenset({WorkspaceType.CUSTOMER}),
    AccountType.RESTAURANT: frozenset({WorkspaceType.RESTAURANT}),
    AccountType.DELIVERY_PARTNER: frozenset({WorkspaceType.CUSTOMER, WorkspaceType.DELIVERY}),
    AccountType.CUSTOMER_RELATIONSHIP_AGENT: frozenset({WorkspaceType.SUPPORT_AGENT}),
    AccountType.CUSTOMER_RELATIONSHIP_MANAGER: frozenset({WorkspaceType.SUPPORT_MANAGER}),
}


def get_allowed_workspaces(account_type: AccountType) -> frozenset[WorkspaceType]:
    """Deny by default: unknown account types get no workspaces."""
    try:
        return WORKSPACE_ACCESS_MATRIX.get(AccountType(account_type), frozenset())
    except ValueError:
        return frozenset()


def can_access_workspace(account_type: AccountType, workspace: WorkspaceType) -> bool:
    try:
        return WorkspaceType(workspace) in get_allowed_workspaces(account_type)
    except ValueError:
        return False


def validate_workspace_switch(
    account_type: AccountType, target_workspace: WorkspaceType
) -> WorkspaceType:
    """Return the target workspace if authorized; raise PermissionError otherwise.

    Switching a workspace never changes the account type or grants permissions.
    """
    if not can_access_workspace(account_type, target_workspace):
        raise PermissionError(
            f"Account type {account_type} cannot access workspace {target_workspace}."
        )
    return WorkspaceType(target_workspace)


def get_account_base_permissions(account_type: AccountType) -> frozenset[Permission]:
    """Account-level permissions. Restaurant permissions are NOT included: they
    require a restaurant-scoped membership."""
    if account_type == AccountType.CUSTOMER:
        return CUSTOMER_PERMISSIONS
    if account_type == AccountType.DELIVERY_PARTNER:
        return CUSTOMER_PERMISSIONS | DELIVERY_PARTNER_PERMISSIONS
    if account_type == AccountType.CUSTOMER_RELATIONSHIP_AGENT:
        return SUPPORT_AGENT_PERMISSIONS
    if account_type == AccountType.CUSTOMER_RELATIONSHIP_MANAGER:
        return SUPPORT_MANAGER_PERMISSIONS
    return frozenset()


def get_restaurant_role_permissions(role: RestaurantMembershipRole) -> frozenset[Permission]:
    return RESTAURANT_ROLE_PERMISSIONS.get(role, frozenset())


def has_permission(
    account_type: AccountType,
    permission: Permission,
    restaurant_role: RestaurantMembershipRole | None = None,
) -> bool:
    """Deny-by-default permission check.

    `restaurant_role` must come from a server-verified, restaurant-scoped membership.
    """
    if permission in RESTAURANT_PERMISSIONS:
        if account_type != AccountType.RESTAURANT or restaurant_role is None:
            return False
        return permission in get_restaurant_role_permissions(restaurant_role)
    return permission in get_account_base_permissions(account_type)
