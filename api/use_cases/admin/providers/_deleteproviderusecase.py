from dataclasses import dataclass

from api.domain.provider import ProviderRepository
from api.domain.provider.entities import Provider
from api.domain.provider.errors import ProviderNotFoundError


@dataclass
class DeleteProviderCommand:
    provider_id: int
    # the router the provider must belong to; None on the deprecated /v1/admin/providers routes, which take any router
    expected_router_id: int | None = None


@dataclass
class DeleteProviderUseCaseSuccess:
    deleted_provider: Provider


type DeleteProviderUseCaseResult = DeleteProviderUseCaseSuccess | ProviderNotFoundError


class DeleteProviderUseCase:
    def __init__(self, provider_repository: ProviderRepository):
        self.provider_repository = provider_repository

    async def execute(self, command: DeleteProviderCommand) -> DeleteProviderUseCaseResult:
        match await self.provider_repository.get_one_provider(command.provider_id):
            case ProviderNotFoundError() as error:
                return error
            case Provider() as provider:
                pass

        if not provider.belongs_to(command.expected_router_id):
            return ProviderNotFoundError(id=command.provider_id)

        match await self.provider_repository.delete_provider(command.provider_id):
            case Provider() as deleted_provider:
                return DeleteProviderUseCaseSuccess(deleted_provider=deleted_provider)
            case ProviderNotFoundError() as error:
                return error
