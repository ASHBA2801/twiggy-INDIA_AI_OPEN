"""Server-side authorization for platform administration."""

from uuid import UUID

from fastapi import Depends, HTTPException

from app.core.authorization import get_current_user
from app.core.config import settings
from app.core.security import AuthenticatedUser


def is_admin_user_id(user_id: str | UUID) -> bool:
    return str(user_id) in settings.admin_user_ids


def require_active_portal_session(
    user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    if not user.session_id:
        raise HTTPException(
            status_code=401,
            detail="An active portal session is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is inactive.")
    return user


def require_admin(
    user: AuthenticatedUser = Depends(require_active_portal_session),
) -> AuthenticatedUser:
    if not is_admin_user_id(user.id):
        raise HTTPException(status_code=403, detail="Administrator access is required.")
    return user
