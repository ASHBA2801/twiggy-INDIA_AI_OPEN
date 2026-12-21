from pydantic import BaseModel

from app.core.permissions import AccountType


class DeliveryPartnerProfileSchema(BaseModel):
    user_id: str
    availability_status: str = "OFFLINE"


def validate_delivery_profile_account_type(account_type: AccountType) -> None:
    if account_type != AccountType.DELIVERY_PARTNER:
        raise ValueError("Only DELIVERY_PARTNER accounts may hold a delivery partner profile.")
