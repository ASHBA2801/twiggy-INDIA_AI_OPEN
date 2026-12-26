import pytest

from app.core.permissions import AccountType
from app.mcp.authorization import (
    EXTENDED_CUSTOMER_MCP_TOOLS,
    MANDATORY_MCP_TOOLS,
    can_invoke_mcp_tool,
)


def test_exact_mandatory_tools():
    assert set(MANDATORY_MCP_TOOLS) == {
        "search_restaurants", "get_menu", "add_to_cart", "view_cart",
        "preview_order", "place_order", "track_order", "cancel_order",
    }
    assert len(MANDATORY_MCP_TOOLS) == 8


@pytest.mark.parametrize("account", list(AccountType))
def test_customer_tools_by_account_type(account):
    if account in (AccountType.CUSTOMER, AccountType.DELIVERY_PARTNER):
        assert all(can_invoke_mcp_tool(account, t) for t in MANDATORY_MCP_TOOLS)
        assert all(can_invoke_mcp_tool(account, t) for t in EXTENDED_CUSTOMER_MCP_TOOLS)
    else:
        assert not any(can_invoke_mcp_tool(account, t) for t in MANDATORY_MCP_TOOLS)
        assert not any(can_invoke_mcp_tool(account, t) for t in EXTENDED_CUSTOMER_MCP_TOOLS)


@pytest.mark.parametrize("account", list(AccountType))
@pytest.mark.parametrize(
    "tool", ["update_menu", "manage_staff", "accept_delivery", "list_all_orders", "", "unknown"]
)
def test_other_tools_denied(account, tool):
    assert not can_invoke_mcp_tool(account, tool)
