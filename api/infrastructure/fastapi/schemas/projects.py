from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from api.domain import BaseModel
from api.domain.project.entities import ProjectUserRole
from api.infrastructure.fastapi.schemas import UnixTimestamp


class UpdateProjectBody(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1), Field(..., description="Name of the project.", examples=["my-project"])]  # fmt: off


class CreateProjectUserBody(BaseModel):
    user_id: Annotated[int, Field(description="ID of the user to add to the project.")]
    role: Annotated[ProjectUserRole, Field(description="Role of the user in the project.")]


class UpdateProjectUserBody(BaseModel):
    role: Annotated[ProjectUserRole, Field(description="Role of the user in the project.")]


class ProjectResponse(BaseModel):
    object: Annotated[Literal["project"], Field(default="project", description="Type of the object.")]
    id: Annotated[int, Field(description="ID of the project.")]
    name: Annotated[str, Field(description="Name of the project.")]
    organization_id: Annotated[int, Field(description="ID of the organization the project belongs to.")]
    default: Annotated[bool, Field(description="Whether the project is the default project of its organization.")]
    created: Annotated[UnixTimestamp, Field(description="Time of creation, as Unix timestamp.")]
    updated: Annotated[UnixTimestamp, Field(description="Time of last update, as Unix timestamp.")]


class ProjectsResponse(BaseModel):
    object: Annotated[Literal["list"], Field(default="list", description="Type of the object.")]
    total: Annotated[int, Field(description="Total number of projects.")]
    offset: Annotated[int, Field(description="Offset of the projects list.")]
    limit: Annotated[int, Field(description="Limit of the projects list.")]
    data: Annotated[list[ProjectResponse], Field(description="List of projects.")]


class ProjectUserResponse(BaseModel):
    object: Annotated[Literal["project.user"], Field(default="project.user", description="Type of the object.")]
    project_id: Annotated[int, Field(description="ID of the project.")]
    user_id: Annotated[int, Field(description="ID of the user.")]
    role: Annotated[ProjectUserRole, Field(description="Role of the user in the project.")]
    created: Annotated[UnixTimestamp, Field(description="Time the user was added to the project, as Unix timestamp.")]


class ProjectUsersResponse(BaseModel):
    object: Annotated[Literal["list"], Field(default="list", description="Type of the object.")]
    total: Annotated[int, Field(description="Total number of users of the project.")]
    offset: Annotated[int, Field(description="Offset of the users list.")]
    limit: Annotated[int, Field(description="Limit of the users list.")]
    data: Annotated[list[ProjectUserResponse], Field(description="List of the users of the project.")]
