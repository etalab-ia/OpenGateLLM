from dataclasses import dataclass

from api.domain.provider import ProviderAuthorization, ProviderRepository
from api.domain.provider.entities import Provider
from api.domain.provider.errors import ProviderNotFoundError, UserCannotUpdateProviderError


@dataclass
class DeleteProviderCommand:
    authenticated_user_id: int
    provider_id: int
    # None on the deprecated /v1/admin/providers routes, which take the provider in any router
    router_id: int | None


@dataclass
class DeleteProviderUseCaseSuccess:
    deleted_provider: Provider


type DeleteProviderUseCaseResult = DeleteProviderUseCaseSuccess | ProviderNotFoundError | UserCannotUpdateProviderError


class DeleteProviderUseCase:
    def __init__(self, provider_repository: ProviderRepository, provider_authorization: ProviderAuthorization):
        self.provider_repository = provider_repository
        self.provider_authorization = provider_authorization

    async def execute(self, command: DeleteProviderCommand) -> DeleteProviderUseCaseResult:
        match await self.provider_repository.get_one_provider(command.provider_id):
            case ProviderNotFoundError() as error:
                return error
            case Provider() as provider:
                pass

        if not provider.belongs_to(command.router_id):
            return ProviderNotFoundError(id=command.provider_id)

        if not await self.provider_authorization.can_update_provider(user_id=command.authenticated_user_id, router_id=provider.router_id):
            return UserCannotUpdateProviderError(user_id=command.authenticated_user_id)

        match await self.provider_repository.delete_provider(command.provider_id):
            case Provider() as deleted_provider:
                return DeleteProviderUseCaseSuccess(deleted_provider=deleted_provider)
            case ProviderNotFoundError() as error:
                return error
