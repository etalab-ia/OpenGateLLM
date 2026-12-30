from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, RootModel, SecretStr, ValidationInfo, field_validator

from api.domain import EntitiesPage, UtcDatetime


class UserSortField(StrEnum):
    ID = "id"
    EMAIL = "email"
    CREATED = "created"
    UPDATED = "updated"


UserPage = EntitiesPage["User"]

HIGHEST_USER_PRIORITY = 1
DEFAULT_USER_PRIORITY = 5
LOWEST_USER_PRIORITY = 10


class UserPriority(RootModel[int]):
    model_config = ConfigDict(frozen=True)

    root: int = Field(default=DEFAULT_USER_PRIORITY, ge=HIGHEST_USER_PRIORITY, le=LOWEST_USER_PRIORITY)

    @property
    def value(self) -> int:
        return self.root


class PlatformPermission(StrEnum):
    CAN_CREATE_ORGANIZATION = "can_create_organization"
    CAN_READ_ORGANIZATION = "can_read_organization"
    CAN_UPDATE_ORGANIZATION = "can_update_organization"
    CAN_DELETE_ORGANIZATION = "can_delete_organization"

    CAN_READ_PROJECT = "can_read_project"
    CAN_UPDATE_PROJECT = "can_update_project"
    CAN_DELETE_PROJECT = "can_delete_project"

    CAN_CREATE_PROJECT_USER = "can_create_project_user"
    CAN_UPDATE_PROJECT_USER = "can_update_project_user"
    CAN_DELETE_PROJECT_USER = "can_delete_project_user"

    CAN_CREATE_USER = "can_create_user"
    CAN_READ_USER = "can_read_user"
    CAN_UPDATE_USER = "can_update_user"
    CAN_DELETE_USER = "can_delete_user"

    CAN_CREATE_ROUTER = "can_create_router"
    CAN_READ_ROUTER = "can_read_router"
    CAN_UPDATE_ROUTER = "can_update_router"
    CAN_DELETE_ROUTER = "can_delete_router"

    CAN_CREATE_PLAN = "can_create_plan"
    CAN_READ_PLAN = "can_read_plan"
    CAN_UPDATE_PLAN = "can_update_plan"
    CAN_DELETE_PLAN = "can_delete_plan"

    CAN_READ_KEY = "can_read_key"
    CAN_DELETE_KEY = "can_delete_key"

    CAN_READ_METRICS = "can_read_metrics"


class PlatformAccess(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    is_admin: bool = False
    permissions: frozenset[PlatformPermission] = frozenset()

    @field_validator("permissions")
    @classmethod
    def _drop_permissions_of_an_admin(cls, permissions: frozenset[PlatformPermission], info: ValidationInfo) -> frozenset[PlatformPermission]:
        # an admin holds every permission through the admin relation, so no permission is stored on its own
        return frozenset() if info.data.get("is_admin") else permissions


class User(BaseModel):
    id: int
    email: str
    name: str | None
    sub: str | None
    iss: str | None
    claims: dict[str, Any] | None
    role_id: int | None
    plan_id: int
    organization_id: int
    expires: UtcDatetime | None
    created: UtcDatetime
    updated: UtcDatetime
    priority: UserPriority
    password: SecretStr | None

    def need_to_update(
        self,
        email: str,
        name: str | None,
        iss: str | None,
        sub: str | None,
        claims: dict[str, Any],
        organization_id: int,
        role_id: int | None,
        plan_id: int,
    ) -> bool:
        return (
            self.email != email
            or self.claims != claims
            or self.name != name
            or self.organization_id != organization_id
            or self.role_id != role_id
            or self.plan_id != plan_id
            or self.iss != iss
            or self.sub != sub
        )
