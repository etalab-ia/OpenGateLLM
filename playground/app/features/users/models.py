from app.shared.models.entities import Entity

# The values of PlatformPermission in the API.
PLATFORM_PERMISSIONS: list[str] = [
    "can_create_organization",
    "can_read_organization",
    "can_update_organization",
    "can_delete_organization",
    "can_read_project",
    "can_delete_project",
    "can_create_user",
    "can_read_user",
    "can_update_user",
    "can_delete_user",
    "can_create_router",
    "can_read_router",
    "can_update_router",
    "can_delete_router",
    "can_create_plan",
    "can_read_plan",
    "can_update_plan",
    "can_delete_plan",
    "can_read_metrics",
]


class User(Entity):
    """User model."""

    id: int | None = None
    email: str | None = None
    name: str | None = None
    password: str | None = None
    is_admin: bool = False
    permissions: list[str] = []
    plan_id: int | None = None
    plan: str | None = None
    organization_id: int | None = None
    organization: str | None = None
    priority: int = 5
    expires: str | None = None
    created: str | None = None
    updated: str | None = None
