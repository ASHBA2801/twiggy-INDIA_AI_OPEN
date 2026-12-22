"""MCP authorization policy.

Mandatory tools are customer-oriented. Every account type may use them, always within
its OWN personal customer context (own cart, own orders). Restaurant or delivery
privileges never widen MCP access. Admin/delivery tools are NOT exposed.

FUTURE: POST /api/eval/token creates a fresh CUSTOMER account with the requested
profile and returns a valid MCP bearer token (not implemented yet).
"""

from app.core.permissions import AccountType, Permission, has_permission

MANDATORY_MCP_TOOLS: tuple[str, ...] = (
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
)

EXTENDED_CUSTOMER_MCP_TOOLS: tuple[str, ...] = (
    "manage_cart_options",
    "clear_cart",
    "reorder_past_order",
    "submit_review",
    "report_order_issue",
    "update_profile_preferences",
)

ALL_CUSTOMER_MCP_TOOLS: tuple[str, ...] = (
    MANDATORY_MCP_TOOLS + EXTENDED_CUSTOMER_MCP_TOOLS
)

MCP_TOOL_PERMISSIONS: dict[str, Permission] = {
    "search_restaurants": Permission.CUSTOMER_BROWSE_RESTAURANTS,
    "get_menu": Permission.CUSTOMER_VIEW_MENU,
    "add_to_cart": Permission.CUSTOMER_MANAGE_CART,
    "view_cart": Permission.CUSTOMER_MANAGE_CART,
    "preview_order": Permission.CUSTOMER_PLACE_ORDER,
    "place_order": Permission.CUSTOMER_PLACE_ORDER,
    "track_order": Permission.CUSTOMER_TRACK_ORDER,
    "cancel_order": Permission.CUSTOMER_CANCEL_ORDER,
    "manage_cart_options": Permission.CUSTOMER_MANAGE_CART,
    "clear_cart": Permission.CUSTOMER_MANAGE_CART,
    "reorder_past_order": Permission.CUSTOMER_MANAGE_CART,
    "submit_review": Permission.CUSTOMER_VIEW_ORDER_HISTORY,
    "report_order_issue": Permission.CUSTOMER_VIEW_ORDER_HISTORY,
    "update_profile_preferences": Permission.CUSTOMER_MANAGE_PREFERENCES,
}


def can_invoke_mcp_tool(account_type: AccountType, tool_name: str) -> bool:
    permission = MCP_TOOL_PERMISSIONS.get(tool_name)
    if permission is None:
        return False
    return has_permission(account_type, permission)
