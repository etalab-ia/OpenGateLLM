from dataclasses import dataclass

from api.domain.provider import ProviderRepository
from api.domain.provider.entities import Provider
from api.domain.provider.errors import ProviderNotFoundError


@dataclass
class GetOneProviderCommand:
    provider_id: int
    # the router the provider must belong to; None on the deprecated /v1/admin/providers routes, which take any router
    expected_router_id: int | None = None


@dataclass
class GetOneProviderUseCaseSuccess:
    provider: Provider


type GetOneProviderUseCaseResult = GetOneProviderUseCaseSuccess | ProviderNotFoundError


class GetOneProviderUseCase:
    def __init__(self, provider_repository: ProviderRepository):
        self.provider_repository = provider_repository

    async def execute(self, command: GetOneProviderCommand) -> GetOneProviderUseCaseResult:
        match await self.provider_repository.get_one_provider(command.provider_id):
            case ProviderNotFoundError() as error:
                return error
            case Provider() as provider:
                pass

        if not provider.belongs_to(command.expected_router_id):
            return ProviderNotFoundError(id=command.provider_id)

        return GetOneProviderUseCaseSuccess(provider=provider)
