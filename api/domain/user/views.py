from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict

from api.domain import UtcDatetime
from api.domain.plan.entities import PlanPolicy, PlanPolicyLimitType
from api.domain.role.entities import PermissionType


class AuthenticatedUserView(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: int
    email: str
    name: str | None
    organization_id: int
    permissions: list[PermissionType]
    policies: list[PlanPolicy]
    expires: UtcDatetime | None

    @property
    def is_admin(self) -> bool:
        return PermissionType.ADMIN in self.permissions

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

        return all(getattr(policy, limit_type.value) != 0 for limit_type in PlanPolicyLimitType)
