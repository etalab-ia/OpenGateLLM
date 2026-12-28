from dataclasses import dataclass

from api.domain.key import KeyAuthorization, KeyRepository
from api.domain.key.entities import Key
from api.domain.key.errors import KeyNotFoundError, UserCannotReadKeyError


@dataclass
class GetOneKeyCommand:
    authenticated_user_id: int
    key_id: int
    user_id: int | None = None


@dataclass
class GetOneKeyUseCaseSuccess:
    key: Key


type GetOneKeyUseCaseResult = GetOneKeyUseCaseSuccess | KeyNotFoundError | UserCannotReadKeyError


class GetOneKeyUseCase:
    def __init__(self, key_repository: KeyRepository, key_authorization: KeyAuthorization):
        self.key_repository = key_repository
        self.key_authorization = key_authorization

    async def execute(self, command: GetOneKeyCommand) -> GetOneKeyUseCaseResult:
        if command.user_id != command.authenticated_user_id:
            is_authorized = await self.key_authorization.can_read_key(user_id=command.authenticated_user_id, key_id=command.key_id)
            if not is_authorized:
                return UserCannotReadKeyError(user_id=command.authenticated_user_id)

        result = await self.key_repository.get_key_by_id(command.key_id)

        if isinstance(result, KeyNotFoundError):
            return result

        if command.user_id is not None and result.user_id != command.user_id:
            return KeyNotFoundError(id=command.key_id)

        return GetOneKeyUseCaseSuccess(key=result)
