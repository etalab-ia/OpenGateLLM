from enum import StrEnum

from pydantic import ConfigDict

from api.domain import BaseModel

PLATFORM_ID = "api"


class AuthorizationObjectType(StrEnum):
    PLATFORM = "platform"
    ORGANIZATION = "organization"
    PROJECT = "project"
    USER = "user"


class PlatformRelation(StrEnum):
    ADMIN = "admin"

    CAN_CREATE_ORGANIZATION = "can_create_organization"
    CAN_READ_ORGANIZATION = "can_read_organization"
    CAN_UPDATE_ORGANIZATION = "can_update_organization"
    CAN_DELETE_ORGANIZATION = "can_delete_organization"

    CAN_READ_PROJECT = "can_read_project"
    CAN_UPDATE_PROJECT = "can_update_project"
    CAN_CREATE_PROJECT_USER = "can_create_project_user"
    CAN_UPDATE_PROJECT_USER = "can_update_project_user"
    CAN_DELETE_PROJECT_USER = "can_delete_project_user"
    CAN_DELETE_PROJECT = "can_delete_project"

    CAN_CREATE_USER = "can_create_user"
    CAN_READ_USER = "can_read_user"
    CAN_UPDATE_USER = "can_update_user"
    CAN_DELETE_USER = "can_delete_user"

    CAN_CREATE_ROUTER = "can_create_router"
    CAN_READ_ROUTER = "can_read_router"
    CAN_UPDATE_ROUTER = "can_update_router"
    CAN_DELETE_ROUTER = "can_delete_router"

    CAN_CREATE_ROLE = "can_create_role"
    CAN_READ_ROLE = "can_read_role"
    CAN_UPDATE_ROLE = "can_update_role"
    CAN_DELETE_ROLE = "can_delete_role"

    CAN_CREATE_PLAN = "can_create_plan"
    CAN_READ_PLAN = "can_read_plan"
    CAN_UPDATE_PLAN = "can_update_plan"
    CAN_DELETE_PLAN = "can_delete_plan"

    CAN_CREATE_KEY = "can_create_key"
    CAN_READ_KEY = "can_read_key"
    CAN_DELETE_KEY = "can_delete_key"

    CAN_READ_METRICS = "can_read_metrics"


class OrganizationRelation(StrEnum):
    PLATFORM = "platform"
    ADMIN = "admin"
    USER = "user"
    CAN_READ = "can_read"
    CAN_UPDATE = "can_update"
    CAN_DELETE = "can_delete"


class ProjectRelation(StrEnum):
    ORGANIZATION = "organization"
    ADMIN = "admin"
    USER = "user"
    CAN_READ = "can_read"
    CAN_UPDATE = "can_update"
    CAN_DELETE = "can_delete"
    CAN_CREATE_USER = "can_create_user"
    CAN_UPDATE_USER = "can_update_user"
    CAN_DELETE_USER = "can_delete_user"


type AuthorizationRelation = PlatformRelation | OrganizationRelation | ProjectRelation


class AuthorizationObject(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    type: AuthorizationObjectType
    id: str

    @classmethod
    def platform(cls) -> "AuthorizationObject":
        return cls(type=AuthorizationObjectType.PLATFORM, id=PLATFORM_ID)

    @classmethod
    def organization(cls, organization_id: int) -> "AuthorizationObject":
        return cls(type=AuthorizationObjectType.ORGANIZATION, id=str(organization_id))

    @classmethod
    def project(cls, project_id: int) -> "AuthorizationObject":
        return cls(type=AuthorizationObjectType.PROJECT, id=str(project_id))

    @classmethod
    def user(cls, user_id: int) -> "AuthorizationObject":
        return cls(type=AuthorizationObjectType.USER, id=str(user_id))

    def __str__(self) -> str:
        return f"{self.type.value}:{self.id}"


class RelationTuple(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    subject: AuthorizationObject
    relation: AuthorizationRelation
    object: AuthorizationObject
