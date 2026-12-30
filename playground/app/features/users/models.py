from app.shared.models.entities import Entity

# The values of PlatformPermission in the API, plus ADMIN_ONLY_PERMISSIONS, by resource then by action.
PLATFORM_PERMISSIONS: dict[str, dict[str, str]] = {
    "Organizations": {
        "Read": "can_read_organization",
        "Update": "can_update_organization",
        "Create": "can_create_organization",
        "Delete": "can_delete_organization",
    },
    "Projects": {
        "Read": "can_read_project",
        "Update": "can_update_project",
        "Delete": "can_delete_project",
    },
    "Project users": {
        "Update": "can_update_project_user",
        "Create": "can_create_project_user",
        "Delete": "can_delete_project_user",
    },
    "Users": {
        "Read": "can_read_user",
        "Update": "can_update_user",
        "Create": "can_create_user",
        "Delete": "can_delete_user",
    },
    "Routers": {
        "Read": "can_read_router",
        "Update": "can_update_router",
        "Create": "can_create_router",
        "Delete": "can_delete_router",
    },
    "Plans": {
        "Read": "can_read_plan",
        "Update": "can_update_plan",
        "Create": "can_create_plan",
        "Delete": "can_delete_plan",
    },
    "Keys": {
        "Read": "can_read_key",
        "Create": "can_create_key",
        "Delete": "can_delete_key",
    },
    "Metrics": {
        "Read": "can_read_metrics",
    },
}

# Shown in the form for information: the API rejects them in `permissions`, only an admin holds them.
ADMIN_ONLY_PERMISSIONS = frozenset({"can_create_key"})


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
