from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict

from api.domain import EntitiesPage, UtcDatetime
from api.domain.plan.entities import LimitType, PlanPolicy
from api.domain.user.entities import PlatformAccess, PlatformPermission, User, UserPriority

UserViewPage = EntitiesPage["UserView"]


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


class UserView(User):
    model_config = ConfigDict(frozen=True)

    is_admin: bool
    permissions: frozenset[PlatformPermission]

    @classmethod
    def build(cls, user: User, access: PlatformAccess) -> "UserView":
        return cls(**dict(user), is_admin=access.is_admin, permissions=access.permissions)
