from pydantic import BaseModel

from app.core.permissions import AccountType, RestaurantMembershipRole


class RestaurantMembershipSchema(BaseModel):
    user_id: str
    restaurant_id: str
    membership_role: RestaurantMembershipRole
    is_active: bool = True


def validate_membership_account_type(account_type: AccountType) -> None:
    if account_type != AccountType.RESTAURANT:
        raise ValueError("Only RESTAURANT accounts may receive restaurant memberships.")
