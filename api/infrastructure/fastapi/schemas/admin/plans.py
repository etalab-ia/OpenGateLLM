from typing import Annotated, Literal

from pydantic import Field

from api.domain import BaseModel
from api.infrastructure.fastapi.schemas import UnixTimestamp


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
