from dataclasses import dataclass

from api.domain import SortOrder
from api.domain.provider import ProviderAuthorization, ProviderRepository
from api.domain.provider.entities import ProviderPage, ProviderSortField
from api.domain.provider.errors import UserCannotReadProviderError


@dataclass
class GetProvidersCommand:
    authenticated_user_id: int
    router_id: int | None
    offset: int
    limit: int
    sort_by: ProviderSortField
    sort_order: SortOrder


@dataclass
class GetProvidersUseCaseSuccess:
    page: ProviderPage


type GetProvidersUseCaseResult = GetProvidersUseCaseSuccess | UserCannotReadProviderError


class GetProvidersUseCase:
    def __init__(self, provider_repository: ProviderRepository, provider_authorization: ProviderAuthorization):
        self.provider_repository = provider_repository
        self.provider_authorization = provider_authorization

    async def execute(self, command: GetProvidersCommand) -> GetProvidersUseCaseResult:
        if not await self.provider_authorization.can_read_provider(user_id=command.authenticated_user_id):
            return UserCannotReadProviderError(user_id=command.authenticated_user_id)

        providers_page = await self.provider_repository.get_providers_page(
            router_id=command.router_id, limit=command.limit, offset=command.offset, sort_by=command.sort_by, sort_order=command.sort_order
        )

        return GetProvidersUseCaseSuccess(page=providers_page)
