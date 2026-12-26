import pytest

from app.core.permissions import (
    AccountType,
    WorkspaceType,
    can_access_workspace,
    get_allowed_workspaces,
    validate_workspace_switch,
)
from app.modules.workspaces.service import WorkspaceService

A, W = AccountType, WorkspaceType

MATRIX = {
    (A.CUSTOMER, W.CUSTOMER): True,
    (A.CUSTOMER, W.RESTAURANT): False,
    (A.CUSTOMER, W.DELIVERY): False,
    (A.CUSTOMER, W.SUPPORT_AGENT): False,
    (A.CUSTOMER, W.SUPPORT_MANAGER): False,
    (A.RESTAURANT, W.CUSTOMER): False,
    (A.RESTAURANT, W.RESTAURANT): True,
    (A.RESTAURANT, W.DELIVERY): False,
    (A.RESTAURANT, W.SUPPORT_AGENT): False,
    (A.RESTAURANT, W.SUPPORT_MANAGER): False,
    (A.DELIVERY_PARTNER, W.CUSTOMER): True,
    (A.DELIVERY_PARTNER, W.RESTAURANT): False,
    (A.DELIVERY_PARTNER, W.DELIVERY): True,
    (A.DELIVERY_PARTNER, W.SUPPORT_AGENT): False,
    (A.DELIVERY_PARTNER, W.SUPPORT_MANAGER): False,
    (A.CUSTOMER_RELATIONSHIP_AGENT, W.CUSTOMER): False,
    (A.CUSTOMER_RELATIONSHIP_AGENT, W.RESTAURANT): False,
    (A.CUSTOMER_RELATIONSHIP_AGENT, W.DELIVERY): False,
    (A.CUSTOMER_RELATIONSHIP_AGENT, W.SUPPORT_AGENT): True,
    (A.CUSTOMER_RELATIONSHIP_AGENT, W.SUPPORT_MANAGER): False,
    (A.CUSTOMER_RELATIONSHIP_MANAGER, W.CUSTOMER): False,
    (A.CUSTOMER_RELATIONSHIP_MANAGER, W.RESTAURANT): False,
    (A.CUSTOMER_RELATIONSHIP_MANAGER, W.DELIVERY): False,
    (A.CUSTOMER_RELATIONSHIP_MANAGER, W.SUPPORT_AGENT): False,
    (A.CUSTOMER_RELATIONSHIP_MANAGER, W.SUPPORT_MANAGER): True,
}


def test_enum_values_are_exact():
    assert {a.value for a in A} == {
        "CUSTOMER",
        "RESTAURANT",
        "DELIVERY_PARTNER",
        "CUSTOMER_RELATIONSHIP_AGENT",
        "CUSTOMER_RELATIONSHIP_MANAGER",
    }
    assert {w.value for w in W} == {
        "CUSTOMER",
        "RESTAURANT",
        "DELIVERY",
        "SUPPORT_AGENT",
        "SUPPORT_MANAGER",
    }


@pytest.mark.parametrize("account,workspace", list(MATRIX))
def test_access_matrix(account, workspace):
    assert can_access_workspace(account, workspace) is MATRIX[(account, workspace)]


@pytest.mark.parametrize("account", list(A))
def test_customer_workspace_exclusivity(account):
    allowed = get_allowed_workspaces(account)
    if account == A.DELIVERY_PARTNER:
        assert allowed == frozenset({W.CUSTOMER, W.DELIVERY})
    elif account == A.CUSTOMER:
        assert allowed == frozenset({W.CUSTOMER})
    else:
        # Except delivery partners and customers, no other role has the customer portal.
        assert W.CUSTOMER not in allowed
    assert not {W.RESTAURANT, W.DELIVERY} <= allowed


def test_unknown_inputs_denied():
    assert get_allowed_workspaces("ADMIN") == frozenset()
    assert can_access_workspace(A.RESTAURANT, "ADMIN") is False


@pytest.mark.parametrize("account,workspace", list(MATRIX))
def test_switch_validation(account, workspace):
    if MATRIX[(account, workspace)]:
        assert validate_workspace_switch(account, workspace) == workspace
        assert WorkspaceService.resolve_active_workspace(account, workspace) == workspace
    else:
        with pytest.raises(PermissionError):
            validate_workspace_switch(account, workspace)
        with pytest.raises(PermissionError):
            WorkspaceService.resolve_active_workspace(account, workspace)


def test_switch_does_not_change_account_type():
    account = A.DELIVERY_PARTNER
    WorkspaceService.resolve_active_workspace(account, W.CUSTOMER)
    assert account == A.DELIVERY_PARTNER
