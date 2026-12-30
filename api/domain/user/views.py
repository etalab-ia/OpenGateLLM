from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict

from api.domain import EntitiesPage, UtcDatetime
from api.domain.plan.entities import LimitType, PlanPolicy
from api.domain.user.entities import PlatformAccess, PlatformPermission, User, UserPriority

UserWithAccessViewPage = EntitiesPage["UserWithAccessView"]


class AuthenticatedUserView(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: int
    email: str
    name: str | None
    organization_id: int
    is_admin: bool = False
    policies: list[PlanPolicy]
    expires: UtcDatetime | None
    priority: UserPriority

    @property
    def has_expired(self) -> bool:
        return self.expires is not None and self.expires < datetime.now(tz=UTC)

    def policy_for(self, router_id: int) -> PlanPolicy | None:
        return next((policy for policy in self.policies if policy.router_id == router_id), None)

    def can_access_router(self, router_id: int) -> bool:
        if self.is_admin:
            return True

        policy = self.policy_for(router_id=router_id)
        if policy is None:
            return False

        return all(getattr(policy, limit_type.value) != 0 for limit_type in LimitType)


class MeView(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: int
    email: str
    name: str | None
    organization_id: int
    is_admin: bool
    permissions: frozenset[PlatformPermission]
    expires: UtcDatetime | None


class UserWithAccessView(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: int
    email: str
    name: str | None
    sub: str | None
    iss: str | None
    plan_id: int
    organization_id: int
    is_admin: bool
    permissions: frozenset[PlatformPermission]
    expires: UtcDatetime | None
    created: UtcDatetime
    updated: UtcDatetime
    priority: UserPriority

    @classmethod
    def build(cls, user: User, access: PlatformAccess) -> "UserWithAccessView":
        return cls(
            id=user.id,
            email=user.email,
            name=user.name,
            sub=user.sub,
            iss=user.iss,
            plan_id=user.plan_id,
            organization_id=user.organization_id,
            is_admin=access.is_admin,
            permissions=access.permissions,
            expires=user.expires,
            created=user.created,
            updated=user.updated,
            priority=user.priority,
        )
