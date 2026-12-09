from api.domain import BaseModel, UtcDatetime


class Project(BaseModel):
    id: int
    name: str
    organization_id: int
    created: UtcDatetime
    updated: UtcDatetime
