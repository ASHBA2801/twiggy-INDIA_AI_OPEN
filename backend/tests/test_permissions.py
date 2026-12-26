import pytest
from pydantic import ValidationError

from app.core.permissions import (
    CUSTOMER_PERMISSIONS,
    DELIVERY_PARTNER_PERMISSIONS,
    RESTAURANT_HANDLER_PERMISSIONS,
    RESTAURANT_OWNER_ONLY_PERMISSIONS,
    RESTAURANT_PERMISSIONS,
    AccountType as A,
    RestaurantMembershipRole as R,
    has_permission,
)
from app.modules.auth.schemas import PublicRegisterRequest
from app.modules.rbac.service import ensure_mutually_exclusive_roles


@pytest.mark.parametrize("account", list(A))
def test_customer_permissions_by_account_type(account):
    if account in (A.CUSTOMER, A.DELIVERY_PARTNER):
        assert all(has_permission(account, p) for p in CUSTOMER_PERMISSIONS)
    else:
        assert not any(has_permission(account, p) for p in CUSTOMER_PERMISSIONS)


@pytest.mark.parametrize("account", [A.CUSTOMER, A.RESTAURANT, A.DELIVERY_PARTNER])
def test_no_restaurant_permission_without_membership_role(account):
    assert not any(has_permission(account, p) for p in RESTAURANT_PERMISSIONS)


def test_handler_boundaries():
    assert all(has_permission(A.RESTAURANT, p, R.HANDLER) for p in RESTAURANT_HANDLER_PERMISSIONS)
    assert not any(has_permission(A.RESTAURANT, p, R.HANDLER) for p in RESTAURANT_OWNER_ONLY_PERMISSIONS)


def test_owner_has_all_restaurant_permissions():
    assert all(has_permission(A.RESTAURANT, p, R.OWNER) for p in RESTAURANT_PERMISSIONS)


@pytest.mark.parametrize("account", [A.CUSTOMER, A.DELIVERY_PARTNER])
@pytest.mark.parametrize("role", list(R))
def test_non_restaurant_accounts_never_get_restaurant_perms(account, role):
    assert not any(has_permission(account, p, role) for p in RESTAURANT_PERMISSIONS)


def test_delivery_permissions_only_for_delivery_partner():
    assert all(has_permission(A.DELIVERY_PARTNER, p) for p in DELIVERY_PARTNER_PERMISSIONS)
    for account in (A.CUSTOMER, A.RESTAURANT):
        for role in (None, *R):
            assert not any(has_permission(account, p, role) for p in DELIVERY_PARTNER_PERMISSIONS)


def test_registration_cannot_set_account_type():
    with pytest.raises(ValidationError):
        PublicRegisterRequest(email="a@b.c", password="x", account_type="RESTAURANT")
    assert "account_type" not in PublicRegisterRequest.model_fields


def test_mutual_exclusion_invariants():
    with pytest.raises(ValueError):
        ensure_mutually_exclusive_roles(A.RESTAURANT, has_restaurant_membership=True, has_delivery_profile=True)
    with pytest.raises(ValueError):
        ensure_mutually_exclusive_roles(A.CUSTOMER, has_restaurant_membership=True, has_delivery_profile=False)
    with pytest.raises(ValueError):
        ensure_mutually_exclusive_roles(A.RESTAURANT, has_restaurant_membership=False, has_delivery_profile=True)
    ensure_mutually_exclusive_roles(A.RESTAURANT, has_restaurant_membership=True, has_delivery_profile=False)
    ensure_mutually_exclusive_roles(A.DELIVERY_PARTNER, has_restaurant_membership=False, has_delivery_profile=True)
