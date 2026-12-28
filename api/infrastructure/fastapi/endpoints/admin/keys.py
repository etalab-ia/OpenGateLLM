from fastapi import Body, Depends, Path, Query, Security

from api.dependencies import create_key_use_case_factory, delete_key_use_case_factory, get_keys_use_case_factory, get_one_key_use_case_factory
from api.domain import SortField, SortOrder
from api.domain.key.entities import KeyStatus
from api.domain.key.errors import (
    KeyExpirationInvalidError,
    KeyNameReservedError,
    KeyNotFoundError,
    UserCannotCreateKeyError,
    UserCannotDeleteKeyError,
    UserCannotReadKeyError,
    UserCannotReadKeysError,
)
from api.domain.user.errors import UserNotFoundError
from api.domain.user.views import AuthenticatedUserView
from api.infrastructure.fastapi.accesscontroller import AccessController
from api.infrastructure.fastapi.dependencies import get_authenticated_user
from api.infrastructure.fastapi.documentation import get_documentation_responses
from api.infrastructure.fastapi.endpoints.admin import router
from api.infrastructure.fastapi.endpoints.exceptions import (
    KeyExpirationInvalidHTTPException,
    KeyNameReservedHTTPException,
    KeyNotFoundHTTPException,
    UnauthorizedActionHTTPException,
    UserNotFoundHTTPException,
)
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.fastapi.schemas.admin.keys import CreateKeyBody, KeyResponse, KeysResponse
from api.use_cases.admin.keys import (
    CreateKeyCommand,
    CreateKeyUseCase,
    CreateKeyUseCaseSuccess,
    DeleteKeyCommand,
    DeleteKeyUseCase,
    DeleteKeyUseCaseSuccess,
    GetKeysCommand,
    GetKeysUseCase,
    GetKeysUseCaseSuccess,
    GetOneKeyCommand,
    GetOneKeyUseCase,
    GetOneKeyUseCaseSuccess,
)


@router.post(
    path=EndpointRoute.ADMIN_KEYS,
    dependencies=[Security(dependency=AccessController())],
    status_code=201,
    responses=get_documentation_responses([KeyExpirationInvalidHTTPException, UnauthorizedActionHTTPException, UserNotFoundHTTPException]),
)
async def create_key(
    body: CreateKeyBody = Body(description="The key creation request."),
    create_key_use_case: CreateKeyUseCase = Depends(create_key_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> KeyResponse:
    """
    Create a new key for a user.
    """

    command = CreateKeyCommand(authenticated_user_id=authenticated_user.id, user_id=body.user, name=body.name, expire=body.expires)
    result = await create_key_use_case.execute(command)

    match result:
        case CreateKeyUseCaseSuccess(key=key):
            return KeyResponse.model_validate(key, from_attributes=True)
        case KeyExpirationInvalidError(max_expiration_days=max_expiration_days):
            raise KeyExpirationInvalidHTTPException(max_expiration_days)
        case KeyNameReservedError(name=name):
            raise KeyNameReservedHTTPException(name)
        case UserNotFoundError(id=user_id):
            raise UserNotFoundHTTPException(user_id)
        case UserCannotCreateKeyError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.get(
    path=EndpointRoute.ADMIN_KEYS + "/{key_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([KeyNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def get_key(
    key_id: int = Path(description="The ID of the key to get."),
    get_one_key_use_case: GetOneKeyUseCase = Depends(get_one_key_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> KeyResponse:
    command = GetOneKeyCommand(authenticated_user_id=authenticated_user.id, key_id=key_id)
    result = await get_one_key_use_case.execute(command)

    match result:
        case GetOneKeyUseCaseSuccess(key=key):
            return KeyResponse.model_validate(key, from_attributes=True)
        case KeyNotFoundError(id=not_found_key_id):
            raise KeyNotFoundHTTPException(not_found_key_id)
        case UserCannotReadKeyError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.get(
    path=EndpointRoute.ADMIN_KEYS,
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([UnauthorizedActionHTTPException]),
)
async def get_keys(
    user: int | None = Query(default=None, description="The user ID to filter keys by."),
    offset: int = Query(default=0, ge=0, description="Number of keys to skip."),
    limit: int = Query(default=10, ge=1, le=100, description="Maximum number of keys to return."),
    sort_by: SortField = Query(default=SortField.ID, description="Field to sort by."),
    sort_order: SortOrder = Query(default=SortOrder.ASC, description="Sort order."),
    status: KeyStatus | None = Query(default=None, description="Filter by key status. Omit to return all keys."),
    get_keys_use_case: GetKeysUseCase = Depends(get_keys_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> KeysResponse:
    command = GetKeysCommand(
        authenticated_user_id=authenticated_user.id, user_id=user, offset=offset, limit=limit, sort_by=sort_by, sort_order=sort_order, status=status
    )
    result = await get_keys_use_case.execute(command)

    match result:
        case GetKeysUseCaseSuccess(key_page=key_page):
            return KeysResponse(
                total=key_page.total,
                offset=offset,
                limit=limit,
                data=[KeyResponse.model_validate(key, from_attributes=True) for key in key_page.data],
            )
        case UserCannotReadKeysError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.delete(
    path=EndpointRoute.ADMIN_KEYS + "/{key_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([KeyNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def delete_key(
    key_id: int = Path(description="The ID of the key to revoke."),
    delete_key_use_case: DeleteKeyUseCase = Depends(delete_key_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> KeyResponse:
    """
    Revoke an API key. A revoked key can no longer be used.
    """

    command = DeleteKeyCommand(authenticated_user_id=authenticated_user.id, key_id=key_id)
    result = await delete_key_use_case.execute(command)

    match result:
        case DeleteKeyUseCaseSuccess(key=key):
            return KeyResponse.model_validate(key, from_attributes=True)
        case KeyNotFoundError(id=not_found_key_id):
            raise KeyNotFoundHTTPException(not_found_key_id)
        case UserCannotDeleteKeyError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)
