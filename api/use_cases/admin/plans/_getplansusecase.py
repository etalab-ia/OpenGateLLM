from dataclasses import dataclass

from api.domain import SortField, SortOrder
from api.domain.plan import PlanAuthorization, PlanRepository
from api.domain.plan.entities import PlanPage
from api.domain.plan.errors import UserCannotReadPlansError


@dataclass
class GetPlansCommand:
    authenticated_user_id: int
    offset: int = 0
    limit: int = 10
    sort_by: SortField = SortField.ID
    sort_order: SortOrder = SortOrder.ASC


@dataclass
class GetPlansUseCaseSuccess:
    plan_page: PlanPage


type GetPlansUseCaseResult = GetPlansUseCaseSuccess | UserCannotReadPlansError


class GetPlansUseCase:
    def __init__(self, plan_repository: PlanRepository, plan_authorization: PlanAuthorization):
        self.plan_repository = plan_repository
        self.plan_authorization = plan_authorization

    async def execute(self, command: GetPlansCommand) -> GetPlansUseCaseResult:
        is_authorized = await self.plan_authorization.can_read_plans(user_id=command.authenticated_user_id)
        if not is_authorized:
            return UserCannotReadPlansError(user_id=command.authenticated_user_id)

        plan_page = await self.plan_repository.get_plans_page(
            limit=command.limit, offset=command.offset, sort_by=command.sort_by, sort_order=command.sort_order
        )
        return GetPlansUseCaseSuccess(plan_page=plan_page)
