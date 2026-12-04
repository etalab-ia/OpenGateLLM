from dataclasses import dataclass

from api.domain.provider import ProviderAuthorization, ProviderRepository
from api.domain.provider.entities import Provider
from api.domain.provider.errors import ProviderNotFoundError, UserCannotReadProviderError


@dataclass
class GetOneProviderCommand:
    authenticated_user_id: int
    provider_id: int
    # None on the deprecated /v1/admin/providers routes, which take the provider in any router
    router_id: int | None


@dataclass
class GetOneProviderUseCaseSuccess:
    provider: Provider


type GetOneProviderUseCaseResult = GetOneProviderUseCaseSuccess | ProviderNotFoundError | UserCannotReadProviderError


class GetOneProviderUseCase:
    def __init__(self, provider_repository: ProviderRepository, provider_authorization: ProviderAuthorization):
        self.provider_repository = provider_repository
        self.provider_authorization = provider_authorization

    async def execute(self, command: GetOneProviderCommand) -> GetOneProviderUseCaseResult:
        if not await self.provider_authorization.can_read_provider(user_id=command.authenticated_user_id):
            return UserCannotReadProviderError(user_id=command.authenticated_user_id)

        match await self.provider_repository.get_one_provider(command.provider_id):
            case ProviderNotFoundError() as error:
                return error
            case Provider() as provider:
                pass

        if not provider.belongs_to(command.router_id):
            return ProviderNotFoundError(id=command.provider_id)

        return GetOneProviderUseCaseSuccess(provider=provider)
