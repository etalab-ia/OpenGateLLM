from app.shared.models.entities import Entity


class User(Entity):
    """User model."""

    id: int | None = None
    email: str | None = None
    name: str | None = None
    password: str | None = None
    role_id: int | None = None
    role: str | None = None
    plan_id: int | None = None
    plan: str | None = None
    organization_id: int | None = None
    organization: str | None = None
    priority: int = 0
    expires: str | None = None
    created: str | None = None
    updated: str | None = None
