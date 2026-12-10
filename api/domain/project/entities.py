from api.domain import BaseModel, UtcDatetime

DEFAULT_PROJECT_NAME: str = "Default project"


class Project(BaseModel):
    id: int
    name: str
    organization_id: int
    created: UtcDatetime
    updated: UtcDatetime
