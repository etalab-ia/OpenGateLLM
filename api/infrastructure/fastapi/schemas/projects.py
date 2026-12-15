from typing import Annotated, Literal

from pydantic import Field

from api.domain import BaseModel
from api.infrastructure.fastapi.schemas import UnixTimestamp


class ProjectResponse(BaseModel):
    object: Annotated[Literal["project"], Field(default="project", description="Type of the object.")]
    id: Annotated[int, Field(description="ID of the project.")]
    name: Annotated[str, Field(description="Name of the project.")]
    organization_id: Annotated[int, Field(description="ID of the organization the project belongs to.")]
    default: Annotated[bool, Field(description="Whether the project is the default project of its organization.")]
    created: Annotated[UnixTimestamp, Field(description="Time of creation, as Unix timestamp.")]
    updated: Annotated[UnixTimestamp, Field(description="Time of last update, as Unix timestamp.")]
