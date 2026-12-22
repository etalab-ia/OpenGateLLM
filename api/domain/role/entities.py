from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field, field_validator

from api.domain import EntitiesPage, UtcDatetime


class PermissionType(StrEnum):
    ADMIN = "admin"
    READ_METRIC = "read_metric"
    PROVIDE_MODELS = "provide_models"


class Role(BaseModel):
    id: int
    name: str
    permissions: list[PermissionType]
    users: int = 0
    created: Annotated[UtcDatetime, Field(default_factory=lambda: datetime.now(tz=UTC))]
    updated: Annotated[UtcDatetime, Field(default_factory=lambda: datetime.now(tz=UTC))]

    @field_validator("permissions")
    @classmethod
    def unique_permissions(cls, permissions: list[PermissionType]) -> list[PermissionType]:
        return list(dict.fromkeys(permissions))

    def with_name(self, name: str) -> "Role":
        return self.model_copy(update={"name": name})

    def with_permissions(self, permissions: list["PermissionType"]) -> "Role":
        return self.model_copy(update={"permissions": permissions})


RolePage = EntitiesPage["Role"]
