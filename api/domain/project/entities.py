from enum import StrEnum

from api.domain import BaseModel, EntitiesPage, UtcDatetime

DEFAULT_PROJECT_NAME: str = "Default project"


class ProjectSortField(StrEnum):
    ID = "id"
    NAME = "name"
    CREATED = "created"
    UPDATED = "updated"


class Project(BaseModel):
    id: int
    name: str
    organization_id: int
    default: bool
    created: UtcDatetime
    updated: UtcDatetime

    def with_name(self, name: str) -> "Project":
        return self.model_copy(update={"name": name})


ProjectPage = EntitiesPage["Project"]


class ProjectUserRole(StrEnum):
    ADMIN = "admin"
    USER = "user"


class ProjectUser(BaseModel):
    project_id: int
    user_id: int
    role: ProjectUserRole
    created: UtcDatetime

    def with_role(self, role: ProjectUserRole) -> "ProjectUser":
        return self.model_copy(update={"role": role})


ProjectUserPage = EntitiesPage["ProjectUser"]
