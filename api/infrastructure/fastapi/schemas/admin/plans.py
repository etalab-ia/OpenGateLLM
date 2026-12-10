from typing import Annotated, Literal

from pydantic import AfterValidator, ConfigDict, Field, StringConstraints

from api.domain import BaseModel
from api.infrastructure.fastapi.schemas import UnixTimestamp


class PlanPolicyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    router_id: Annotated[int, Field(description="The router ID.")]
    tpm: Annotated[int | None, Field(default=None, ge=0, description="Tokens per minute, unlimited when null.")]
    tpd: Annotated[int | None, Field(default=None, ge=0, description="Tokens per day, unlimited when null.")]
    rpm: Annotated[int | None, Field(default=None, ge=0, description="Requests per minute, unlimited when null.")]
    rpd: Annotated[int | None, Field(default=None, ge=0, description="Requests per day, unlimited when null.")]


def _reject_duplicate_routers(policies: list[PlanPolicyBody]) -> list[PlanPolicyBody]:
    router_ids = [policy.router_id for policy in policies]
    duplicated = sorted({router_id for router_id in router_ids if router_ids.count(router_id) > 1})
    if duplicated:
        raise ValueError(f"Several policies target the same router: {duplicated}.")
    return policies


PlanPolicies = Annotated[list[PlanPolicyBody], AfterValidator(_reject_duplicate_routers)]


class CreatePlanBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1), Field(description="Name of the plan.", examples=["my-plan"])]
    policies: Annotated[PlanPolicies, Field(default_factory=list, description="Limits of the plan, one policy per router.")]


class UpdatePlanBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1), Field(description="Name of the plan.", examples=["my-plan"])]
    policies: Annotated[PlanPolicies, Field(description="Limits of the plan, one policy per router. An empty list clears them.")]


class PlanPolicyResponse(BaseModel):
    router_id: Annotated[int, Field(description="The router ID.")]
    tpm: Annotated[int | None, Field(description="Tokens per minute, unlimited when null.")]
    tpd: Annotated[int | None, Field(description="Tokens per day, unlimited when null.")]
    rpm: Annotated[int | None, Field(description="Requests per minute, unlimited when null.")]
    rpd: Annotated[int | None, Field(description="Requests per day, unlimited when null.")]


class PlanResponse(BaseModel):
    object: Annotated[Literal["plan"], Field("plan", description="Type of the object.")]
    id: Annotated[int, Field(..., description="ID of the plan.")]
    name: Annotated[str, Field(..., description="Name of the plan.")]
    policies: Annotated[list[PlanPolicyResponse], Field(..., description="Limits of the plan, one policy per router.")]
    created: Annotated[UnixTimestamp, Field(..., description="Time of creation, as Unix timestamp.")]
    updated: Annotated[UnixTimestamp, Field(..., description="Time of last update, as Unix timestamp.")]


class PlansResponse(BaseModel):
    object: Annotated[Literal["list"], Field(default="list", description="Type of the object.")]
    total: Annotated[int, Field(description="Total number of plans.")]
    offset: Annotated[int, Field(description="Offset of the plans list.")]
    limit: Annotated[int, Field(description="Limit of the plans list.")]
    data: Annotated[list[PlanResponse], Field(description="List of plans.")]
