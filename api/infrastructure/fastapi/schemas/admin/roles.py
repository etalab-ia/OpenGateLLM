from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from api.domain import BaseModel
from api.infrastructure.fastapi.schemas import UnixTimestamp


class PermissionType(StrEnum):
    ADMIN = "admin"
    READ_METRIC = "read_metric"
    PROVIDE_MODELS = "provide_models"


class LimitType(StrEnum):
    TPM = "tpm"
    TPD = "tpd"
    RPM = "rpm"
    RPD = "rpd"


class CreateRoleBody(BaseModel):
    name: Annotated[str | None, StringConstraints(strip_whitespace=True, min_length=1), Field(default=None, description="Name of the role.", examples=["my-role"])]  # fmt: off
    permissions: Annotated[list[PermissionType] | None, Field(default=None, description="List of permissions.")]


class UpdateRoleBody(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1), Field(..., description="Name of the role.", examples=["my-role"])]  # fmt: off
    permissions: Annotated[list[PermissionType], Field(..., description="List of permissions replacing the current ones. An empty list removes all the permissions.")]  # fmt: off


class RoleResponse(BaseModel):
    object: Annotated[Literal["role"], Field("role", description="Type of the object.")]
    id: Annotated[int, Field(..., description="ID of the role.")]
    name: Annotated[str, Field(..., description="Name of the role.")]
    permissions: Annotated[list[PermissionType], Field(..., description="List of permissions.")]
    users: Annotated[int, Field(..., description="Number of users assigned to the role.")]
    created: Annotated[UnixTimestamp, Field(..., description="Time of creation, as Unix timestamp.")]
    updated: Annotated[UnixTimestamp, Field(..., description="Time of last update, as Unix timestamp.")]


class RolesResponse(BaseModel):
    object: Annotated[Literal["list"], Field(default="list", description="Type of the object.")]
    total: Annotated[int, Field(description="Total number of roles.")]
    offset: Annotated[int, Field(description="Offset of the roles list.")]
    limit: Annotated[int, Field(description="Limit of the roles list.")]
    data: Annotated[list[RoleResponse], Field(description="List of roles.")]
