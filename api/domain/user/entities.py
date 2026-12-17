from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, RootModel, SecretStr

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


class User(BaseModel):
    id: int
    email: str
    name: str | None
    sub: str | None
    iss: str | None
    claims: dict[str, Any] | None
    role_id: int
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
