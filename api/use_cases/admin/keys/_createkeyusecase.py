from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from pydantic import FutureDatetime

from api.domain.key import KeyAuthorization, KeyRepository
from api.domain.key.entities import SYSTEM_PLAYGROUND_KEY_NAME, Key
from api.domain.key.errors import KeyExpirationInvalidError, KeyNameReservedError, UserCannotCreateKeyError
from api.domain.user.errors import UserNotFoundError


@dataclass
class CreateKeyCommand:
    authenticated_user_id: int
    user_id: int
    name: str
    expire: FutureDatetime | None


@dataclass
class CreateKeyUseCaseSuccess:
    key: Key


type CreateKeyUseCaseResult = (
    CreateKeyUseCaseSuccess | KeyExpirationInvalidError | KeyNameReservedError | UserCannotCreateKeyError | UserNotFoundError
)


class CreateKeyUseCase:
    def __init__(self, key_repository: KeyRepository, key_authorization: KeyAuthorization, key_max_expiration_days: int | None = None):
        self.key_repository = key_repository
        self.key_authorization = key_authorization
        self.key_max_expiration_days = key_max_expiration_days

    async def execute(self, command: CreateKeyCommand) -> CreateKeyUseCaseResult:
        if command.user_id != command.authenticated_user_id:
            is_authorized = await self.key_authorization.can_create_key(user_id=command.authenticated_user_id)
            if not is_authorized:
                return UserCannotCreateKeyError(user_id=command.authenticated_user_id)

        if command.name == SYSTEM_PLAYGROUND_KEY_NAME:
            return KeyNameReservedError(name=command.name)

        expire = command.expire
        if self.key_max_expiration_days:
            max_expires = datetime.now(tz=UTC) + timedelta(days=self.key_max_expiration_days)
            if expire is None:
                expire = max_expires
            elif expire > max_expires:
                return KeyExpirationInvalidError(max_expiration_days=self.key_max_expiration_days)

        result = await self.key_repository.create_key(user_id=command.user_id, name=command.name, expire=expire)
        match result:
            case Key() as key:
                return CreateKeyUseCaseSuccess(key=key)
            case error:
                return error
