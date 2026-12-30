from dataclasses import dataclass

from api.domain.organization import OrganizationAuthorization
from api.domain.user import UserAuthorization, UserRepository
from api.domain.user.entities import PlatformAccess, User
from api.domain.user.errors import UserCannotDeleteUserError, UserHasProvidersError, UserHasRoutersError, UserNotFoundError
from api.domain.user.views import UserWithAccessView


@dataclass
class DeleteUserCommand:
    authenticated_user_id: int
    user_id: int


@dataclass
class DeleteUserUseCaseSuccess:
    user: UserWithAccessView


type DeleteUserUseCaseResult = DeleteUserUseCaseSuccess | UserNotFoundError | UserHasRoutersError | UserHasProvidersError | UserCannotDeleteUserError


class DeleteUserUseCase:
    def __init__(self, user_repository: UserRepository, user_authorization: UserAuthorization, organization_authorization: OrganizationAuthorization):
        self.user_repository = user_repository
        self.user_authorization = user_authorization
        self.organization_authorization = organization_authorization

    async def execute(self, command: DeleteUserCommand) -> DeleteUserUseCaseResult:
        is_authorized = await self.user_authorization.can_delete_user(user_id=command.authenticated_user_id, target_user_id=command.user_id)

        if not is_authorized:
            return UserCannotDeleteUserError(user_id=command.authenticated_user_id)

        result = await self.user_repository.delete_user(user_id=command.user_id)

        match result:
            case User() as user:
                access = await self.user_authorization.get_platform_access(user_id=user.id)
                await self.user_authorization.change_platform_access(user_id=user.id, access=PlatformAccess())
                await self.organization_authorization.remove_organization_user(organization_id=user.organization_id, user_id=user.id)
                return DeleteUserUseCaseSuccess(user=UserWithAccessView.build(user=user, access=access))
            case UserHasRoutersError() as error:
                return error
            case UserHasProvidersError() as error:
                return error
            case UserNotFoundError(id=user_id):
                return UserNotFoundError(id=user_id)
