from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.models import UserRole


class AdminUserOut(BaseModel):
    """Utilisateur vu par l'administration (sans données sensibles)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    username: str
    role: UserRole
    is_blocked: bool
    created_at: datetime
    level: str | None = None


class AdminUserList(BaseModel):
    total: int
    items: list[AdminUserOut]


class RoleChange(BaseModel):
    role: UserRole