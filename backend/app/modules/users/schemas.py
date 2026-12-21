from pydantic import BaseModel

from app.core.permissions import AccountType


class UserSummary(BaseModel):
    id: str
    email: str
    account_type: AccountType
    is_active: bool
