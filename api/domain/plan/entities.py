from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated

from pydantic import Field, field_validator

from api.domain import BaseModel, EntitiesPage, UtcDatetime


class PlanPolicyLimitType(StrEnum):
    TPM = "tpm"
    TPD = "tpd"
    RPM = "rpm"
    RPD = "rpd"


class PlanPolicy(BaseModel):
    router_id: Annotated[int, Field(description="The router ID.")]
    tpm: Annotated[int | None, Field(default=None, ge=0, description="Tokens per minute, unlimited when null.")]
    tpd: Annotated[int | None, Field(default=None, ge=0, description="Tokens per day, unlimited when null.")]
    rpm: Annotated[int | None, Field(default=None, ge=0, description="Requests per minute, unlimited when null.")]
    rpd: Annotated[int | None, Field(default=None, ge=0, description="Requests per day, unlimited when null.")]


class Plan(BaseModel):
    id: int
    name: str
    policies: list[PlanPolicy]
    created: Annotated[UtcDatetime, Field(default_factory=lambda: datetime.now(tz=UTC))]
    updated: Annotated[UtcDatetime, Field(default_factory=lambda: datetime.now(tz=UTC))]

    @field_validator("policies")
    @classmethod
    def unique_policies(cls, policies: list[PlanPolicy]) -> list[PlanPolicy]:
        return list({policy.router_id: policy for policy in policies}.values())

    def with_name(self, name: str) -> "Plan":
        return self.model_copy(update={"name": name})

    def with_policies(self, policies: list[PlanPolicy]) -> "Plan":
        return self.model_copy(update={"policies": policies})


PlanPage = EntitiesPage["Plan"]
