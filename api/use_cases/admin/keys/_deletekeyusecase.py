from dataclasses import dataclass

from api.domain.key import KeyAuthorization, KeyRepository
from api.domain.key.entities import Key
from api.domain.key.errors import KeyNotFoundError, UserCannotDeleteKeyError


@dataclass
class DeleteKeyCommand:
    authenticated_user_id: int
    key_id: int
    user_id: int | None = None


@dataclass
class DeleteKeyUseCaseSuccess:
    key: Key


type DeleteKeyUseCaseResult = DeleteKeyUseCaseSuccess | KeyNotFoundError | UserCannotDeleteKeyError


class DeleteKeyUseCase:
    def __init__(self, key_repository: KeyRepository, key_authorization: KeyAuthorization):
        self.key_repository = key_repository
        self.key_authorization = key_authorization

    async def execute(self, command: DeleteKeyCommand) -> DeleteKeyUseCaseResult:
        if command.user_id != command.authenticated_user_id:
            is_authorized = await self.key_authorization.can_delete_key(user_id=command.authenticated_user_id, key_id=command.key_id)
            if not is_authorized:
                return UserCannotDeleteKeyError(user_id=command.authenticated_user_id)

        result = await self.key_repository.delete_key(key_id=command.key_id, user_id=command.user_id)
        match result:
            case Key() as key:
                return DeleteKeyUseCaseSuccess(key=key)
            case error:
                return error
