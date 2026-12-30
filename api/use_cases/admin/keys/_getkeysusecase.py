from dataclasses import dataclass

from api.domain import SortField, SortOrder
from api.domain.key import KeyAuthorization, KeyRepository
from api.domain.key.entities import KeyPage, KeyStatus
from api.domain.key.errors import UserCannotReadKeysError


@dataclass
class GetKeysCommand:
    authenticated_user_id: int
    user_id: int | None
    offset: int
    limit: int
    sort_by: SortField
    sort_order: SortOrder
    status: KeyStatus | None = None


@dataclass
class GetKeysUseCaseSuccess:
    key_page: KeyPage


type GetKeysUseCaseResult = GetKeysUseCaseSuccess | UserCannotReadKeysError


class GetKeysUseCase:
    def __init__(self, key_repository: KeyRepository, key_authorization: KeyAuthorization):
        self.key_repository = key_repository
        self.key_authorization = key_authorization

    async def execute(self, command: GetKeysCommand) -> GetKeysUseCaseResult:
        if command.user_id != command.authenticated_user_id:
            is_authorized = await self.key_authorization.can_read_keys(user_id=command.authenticated_user_id)
            if not is_authorized:
                return UserCannotReadKeysError(user_id=command.authenticated_user_id)

        key_page = await self.key_repository.get_keys_page(
            user_id=command.user_id,
            limit=command.limit,
            offset=command.offset,
            sort_by=command.sort_by,
            sort_order=command.sort_order,
            status=command.status,
        )

        return GetKeysUseCaseSuccess(key_page=key_page)
