from dataclasses import dataclass

from api.domain import SortOrder
from api.domain.user import UserAuthorization, UserRepository
from api.domain.user.entities import PlatformAccess, UserSortField
from api.domain.user.errors import UserCannotReadUsersError
from api.domain.user.views import UserWithAccessView, UserWithAccessViewPage


@dataclass
class GetUsersCommand:
    authenticated_user_id: int
    plan_id: int | None
    organization_id: int | None
    email: str | None = None
    organization_name: str | None = None
    offset: int = 0
    limit: int = 10
    sort_by: UserSortField = UserSortField.ID
    sort_order: SortOrder = SortOrder.ASC


@dataclass
class GetUsersUseCaseSuccess:
    user_page: UserWithAccessViewPage


type GetUsersUseCaseResult = GetUsersUseCaseSuccess | UserCannotReadUsersError


class GetUsersUseCase:
    def __init__(self, user_repository: UserRepository, user_authorization: UserAuthorization):
        self.user_repository = user_repository
        self.user_authorization = user_authorization

    async def execute(self, command: GetUsersCommand) -> GetUsersUseCaseResult:
        is_authorized = await self.user_authorization.can_read_users(user_id=command.authenticated_user_id)

        if not is_authorized:
            return UserCannotReadUsersError(user_id=command.authenticated_user_id)

        user_page = await self.user_repository.get_users(
            plan_id=command.plan_id,
            organization_id=command.organization_id,
            email=command.email,
            organization_name=command.organization_name,
            offset=command.offset,
            limit=command.limit,
            sort_by=command.sort_by,
            sort_order=command.sort_order,
        )

        accesses = await self.user_authorization.get_platform_accesses()
        users = [UserWithAccessView.build(user=user, access=accesses.get(user.id, PlatformAccess())) for user in user_page.data]

        return GetUsersUseCaseSuccess(user_page=UserWithAccessViewPage(total=user_page.total, data=users))
