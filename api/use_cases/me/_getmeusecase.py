from dataclasses import dataclass

from api.domain.user import UserAuthorization
from api.domain.user.views import AuthenticatedUserView, MeView


@dataclass
class GetMeCommand:
    authenticated_user: AuthenticatedUserView


@dataclass
class GetMeUseCaseSuccess:
    me: MeView


type GetMeUseCaseResult = GetMeUseCaseSuccess


class GetMeUseCase:
    def __init__(self, user_authorization: UserAuthorization):
        self.user_authorization = user_authorization

    async def execute(self, command: GetMeCommand) -> GetMeUseCaseResult:
        user = command.authenticated_user
        access = await self.user_authorization.get_platform_access(user_id=user.id)

        return GetMeUseCaseSuccess(
            me=MeView(
                id=user.id,
                email=user.email,
                name=user.name,
                organization_id=user.organization_id,
                is_admin=access.is_admin,
                permissions=access.permissions,
                expires=user.expires,
            )
        )
