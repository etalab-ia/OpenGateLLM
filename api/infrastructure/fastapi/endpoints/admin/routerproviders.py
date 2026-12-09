from fastapi import Body, Depends, HTTPException, Path, Query, Security

from api.dependencies import (
    create_provider_use_case_factory,
    delete_provider_use_case_factory,
    get_one_provider_use_case_factory,
    get_providers_use_case_factory,
    update_provider_use_case_factory,
    update_router_providers_use_case_factory,
)
from api.domain import SortOrder
from api.domain.model.errors import (
    InconsistentModelMaxContextLengthError,
    InconsistentModelQosLimitError,
    InconsistentModelVectorSizeError,
    ModelNotFoundError,
)
from api.domain.provider.entities import KeyChange, ProviderSortField, QosLimit
from api.domain.provider.errors import (
    InvalidProviderTypeError,
    ProviderAlreadyExistsError,
    ProviderInvalidResponseError,
    ProviderNotFoundError,
    ProviderNotReachableError,
    ProvidersUpdateRejectedError,
    ProviderUpdateRejectionCause,
    UserCannotReadProviderError,
    UserCannotUpdateProviderError,
)
from api.domain.router.errors import RouterNotFoundError
from api.domain.user.views import AuthenticatedUserView
from api.infrastructure.fastapi.accesscontroller import AccessController
from api.infrastructure.fastapi.dependencies import get_authenticated_user
from api.infrastructure.fastapi.documentation import get_documentation_responses
from api.infrastructure.fastapi.endpoints.admin import router
from api.infrastructure.fastapi.endpoints.exceptions import (
    InconsistentModelMaxContextLengthHTTPException,
    InconsistentModelQosLimitHTTPException,
    InconsistentModelVectorSizeHTTPException,
    InvalidProviderTypeHTTPException,
    ModelNotFoundHTTPException,
    ProviderAlreadyExistsHTTPException,
    ProviderInvalidResponseHTTPException,
    ProviderNotFoundHTTPException,
    ProviderNotReachableHTTPException,
    ProvidersUpdateRejectedHTTPException,
    RouterNotFoundHTTPException,
    UnauthorizedActionHTTPException,
)
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.fastapi.schemas.admin.providers import (
    CreateProviderResponse,
    CreateRouterProviderBody,
    ProviderResponse,
    ProvidersResponse,
    UpdateRouterProviderBody,
    UpdateRouterProvidersBody,
)
from api.infrastructure.fastapi.schemas.admin.routers import RouterResponse
from api.use_cases.admin.providers import (
    CreateProviderCommand,
    CreateProviderUseCase,
    CreateProviderUseCaseSuccess,
    DeleteProviderCommand,
    DeleteProviderUseCase,
    DeleteProviderUseCaseSuccess,
    GetOneProviderCommand,
    GetOneProviderUseCase,
    GetOneProviderUseCaseSuccess,
    GetProvidersCommand,
    GetProvidersUseCase,
    GetProvidersUseCaseSuccess,
    ProviderUpdate,
    UpdateProviderCommand,
    UpdateProviderUseCase,
    UpdateProviderUseCaseSuccess,
    UpdateRouterProvidersCommand,
    UpdateRouterProvidersUseCase,
    UpdateRouterProvidersUseCaseSuccess,
)


@router.post(
    path=EndpointRoute.ADMIN_ROUTER_PROVIDERS,
    dependencies=[Security(dependency=AccessController())],
    status_code=201,
    responses=get_documentation_responses(
        exceptions=[
            InconsistentModelMaxContextLengthHTTPException,
            InconsistentModelQosLimitHTTPException,
            InconsistentModelVectorSizeHTTPException,
            InvalidProviderTypeHTTPException,
            ProviderNotReachableHTTPException,
            ProviderInvalidResponseHTTPException,
            ModelNotFoundHTTPException,
            ProviderAlreadyExistsHTTPException,
            RouterNotFoundHTTPException,
            UnauthorizedActionHTTPException,
        ]
    ),
)
async def create_router_provider(
    body: CreateRouterProviderBody,
    router_id: int = Path(description="The ID of the router to create the provider for."),
    create_provider_use_case: CreateProviderUseCase = Depends(create_provider_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> CreateProviderResponse:
    command = CreateProviderCommand(
        authenticated_user_id=authenticated_user.id,
        router_id=router_id,
        provider_type=body.type,
        url=body.url,
        key=body.key,
        qos_limit=QosLimit(body.qos_limit),
        timeout=body.timeout,
        model_name=body.model_name,
        model_hosting_zone=body.model_hosting_zone,
        model_total_params=body.model_total_params,
        model_active_params=body.model_active_params,
    )
    result = await create_provider_use_case.execute(command)

    match result:
        case CreateProviderUseCaseSuccess(created_provider):
            return CreateProviderResponse.model_validate(created_provider, from_attributes=True)

        case UserCannotUpdateProviderError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)

        case InconsistentModelMaxContextLengthError(expected_max_context_length=expected_max_context_length, actual_max_context_length=actual_max_context_length, router_name=router_name):  # fmt: off
            raise InconsistentModelMaxContextLengthHTTPException(input_max_context_length=actual_max_context_length, model_max_context_length=expected_max_context_length, model_name=router_name)  # fmt: off

        case InconsistentModelVectorSizeError(expected_vector_size=expected_vector_size, actual_vector_size=actual_vector_size, router_name=router_name):  # fmt: off
            raise InconsistentModelVectorSizeHTTPException(input_vector_size=actual_vector_size, model_vector_size=expected_vector_size, model_name=router_name)  # fmt: off

        case InconsistentModelQosLimitError(router_id=inconsistent_router_id):
            raise InconsistentModelQosLimitHTTPException(router_id=inconsistent_router_id)

        case InvalidProviderTypeError(provider_type=provider_type, router_type=router_type):
            raise InvalidProviderTypeHTTPException(incorrect_provider_type=provider_type, router_type=router_type)

        case ProviderNotReachableError() as error:
            raise ProviderNotReachableHTTPException(name=error.model_name, status_code=error.status_code, detail=error.detail)

        case ModelNotFoundError(name=model_name):
            raise ModelNotFoundHTTPException(name=model_name)

        case ProviderInvalidResponseError(model_name=model_name, detail=detail):
            raise ProviderInvalidResponseHTTPException(name=model_name, detail=detail)

        case ProviderAlreadyExistsError(model_name=model_name, url=url, router_id=existing_router_id):
            raise ProviderAlreadyExistsHTTPException(model_name=model_name, url=url, router_id=existing_router_id)

        case RouterNotFoundError(id=not_found_router_id):
            raise RouterNotFoundHTTPException(router_id=not_found_router_id)


@router.get(
    path=EndpointRoute.ADMIN_ROUTER_PROVIDERS,
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    response_model=ProvidersResponse,
    responses=get_documentation_responses([UnauthorizedActionHTTPException]),
)
async def get_router_providers(
    router_id: int = Path(description="The ID of the router whose providers to list."),
    offset: int = Query(default=0, ge=0, description="Number of providers to skip."),
    limit: int = Query(default=10, ge=1, le=100, description="Maximum number of providers to return."),
    sort_by: ProviderSortField = Query(default=ProviderSortField.ID, description="Field to sort by."),
    sort_order: SortOrder = Query(default=SortOrder.ASC, description="Sort order."),
    get_providers_use_case: GetProvidersUseCase = Depends(get_providers_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProvidersResponse:
    command = GetProvidersCommand(
        authenticated_user_id=authenticated_user.id, router_id=router_id, offset=offset, limit=limit, sort_by=sort_by, sort_order=sort_order
    )
    result = await get_providers_use_case.execute(command)
    match result:
        case GetProvidersUseCaseSuccess(page=providers_page):
            return ProvidersResponse(
                total=providers_page.total,
                offset=offset,
                limit=limit,
                data=[ProviderResponse.model_validate(provider, from_attributes=True) for provider in providers_page.data],
            )

        case UserCannotReadProviderError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.get(
    path=EndpointRoute.ADMIN_ROUTER_PROVIDERS + "/{provider_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([UnauthorizedActionHTTPException, ProviderNotFoundHTTPException]),
)
async def get_router_provider(
    router_id: int = Path(description="The ID of the router the provider belongs to."),
    provider_id: int = Path(description="The ID of the provider to get."),
    get_one_provider_use_case: GetOneProviderUseCase = Depends(get_one_provider_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProviderResponse:
    command = GetOneProviderCommand(authenticated_user_id=authenticated_user.id, provider_id=provider_id, router_id=router_id)
    result = await get_one_provider_use_case.execute(command)
    match result:
        case GetOneProviderUseCaseSuccess(provider):
            return ProviderResponse.model_validate(provider, from_attributes=True)

        case UserCannotReadProviderError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)

        case ProviderNotFoundError(id=not_found_id):
            raise ProviderNotFoundHTTPException(provider_id=not_found_id)


@router.patch(
    path=EndpointRoute.ADMIN_ROUTER_PROVIDERS + "/{provider_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses(
        [
            InconsistentModelMaxContextLengthHTTPException,
            InconsistentModelQosLimitHTTPException,
            InconsistentModelVectorSizeHTTPException,
            ProviderNotReachableHTTPException,
            ProviderInvalidResponseHTTPException,
            ModelNotFoundHTTPException,
            ProviderAlreadyExistsHTTPException,
            RouterNotFoundHTTPException,
            UnauthorizedActionHTTPException,
            ProviderNotFoundHTTPException,
        ]
    ),
)
async def update_router_provider(
    router_id: int = Path(description="The ID of the router the provider belongs to."),
    provider_id: int = Path(description="The ID of the provider to update."),
    body: UpdateRouterProviderBody = Body(description="The provider update request."),
    update_provider_use_case: UpdateProviderUseCase = Depends(update_provider_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProviderResponse:
    command = UpdateProviderCommand(
        authenticated_user_id=authenticated_user.id,
        provider_id=provider_id,
        router_id=router_id,
        timeout=body.timeout,
        model_hosting_zone=body.model_hosting_zone,
        model_total_params=body.model_total_params,
        model_active_params=body.model_active_params,
        qos_limit=QosLimit(body.qos_limit),
        key_change=_key_change(body),
        current_router_id=router_id,
    )
    result = await update_provider_use_case.execute(command)

    match result:
        case UpdateProviderUseCaseSuccess(updated_provider):
            return ProviderResponse.model_validate(updated_provider, from_attributes=True)

        case UserCannotUpdateProviderError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)

        case RouterNotFoundError(id=not_found_router_id):
            raise RouterNotFoundHTTPException(router_id=not_found_router_id)

        case InvalidProviderTypeError(provider_type=provider_type, router_type=router_type):
            raise InvalidProviderTypeHTTPException(incorrect_provider_type=provider_type, router_type=router_type)

        case (
            ProviderNotFoundError()
            | InconsistentModelMaxContextLengthError()
            | InconsistentModelVectorSizeError()
            | InconsistentModelQosLimitError()
            | ProviderNotReachableError()
            | ModelNotFoundError()
            | ProviderInvalidResponseError()
            | ProviderAlreadyExistsError()
        ) as error:
            raise _provider_update_http_exception(error)


def _provider_update_http_exception(cause: ProviderUpdateRejectionCause) -> HTTPException:
    match cause:
        case ProviderNotFoundError(id=not_found_id):
            return ProviderNotFoundHTTPException(provider_id=not_found_id)

        case InconsistentModelMaxContextLengthError(expected_max_context_length=expected_max_context_length, actual_max_context_length=actual_max_context_length, router_name=router_name):  # fmt: off
            return InconsistentModelMaxContextLengthHTTPException(input_max_context_length=actual_max_context_length, model_max_context_length=expected_max_context_length, model_name=router_name)  # fmt: off

        case InconsistentModelVectorSizeError(expected_vector_size=expected_vector_size, actual_vector_size=actual_vector_size, router_name=router_name):  # fmt: off
            return InconsistentModelVectorSizeHTTPException(input_vector_size=actual_vector_size, model_vector_size=expected_vector_size, model_name=router_name)  # fmt: off

        case InconsistentModelQosLimitError(router_id=inconsistent_router_id):
            return InconsistentModelQosLimitHTTPException(router_id=inconsistent_router_id)

        case ProviderNotReachableError() as error:
            return ProviderNotReachableHTTPException(name=error.model_name, status_code=error.status_code, detail=error.detail)

        case ModelNotFoundError(name=model_name):
            return ModelNotFoundHTTPException(name=model_name)

        case ProviderInvalidResponseError(model_name=model_name, detail=detail):
            return ProviderInvalidResponseHTTPException(name=model_name, detail=detail)

        case ProviderAlreadyExistsError(model_name=model_name, url=url, router_id=existing_router_id):
            return ProviderAlreadyExistsHTTPException(model_name=model_name, url=url, router_id=existing_router_id)


def _key_change(body: UpdateRouterProviderBody) -> KeyChange:
    if "key" not in body.model_fields_set:
        return KeyChange.unchanged()
    if body.key is None:
        return KeyChange.removed()
    return KeyChange.replaced_by(body.key)


@router.patch(
    path=EndpointRoute.ADMIN_ROUTER_PROVIDERS,
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    description=(
        "Update several providers of the router, all or nothing. Each item replaces the fields of one provider, like the update of a single "
        "provider, and the providers left out are not changed. Every provider is checked: when some are refused, none is updated, and the "
        "400 error lists each refusal in `detail`."
    ),
    responses=get_documentation_responses([ProvidersUpdateRejectedHTTPException, RouterNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def update_router_providers(
    router_id: int = Path(description="The ID of the router whose providers are updated."),
    body: UpdateRouterProvidersBody = Body(description="The providers update request."),
    update_router_providers_use_case: UpdateRouterProvidersUseCase = Depends(update_router_providers_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> RouterResponse:
    command = UpdateRouterProvidersCommand(
        authenticated_user_id=authenticated_user.id,
        router_id=router_id,
        provider_updates=[
            ProviderUpdate(
                provider_id=item.id,
                timeout=item.timeout,
                model_hosting_zone=item.model_hosting_zone,
                model_total_params=item.model_total_params,
                model_active_params=item.model_active_params,
                qos_limit=QosLimit(item.qos_limit),
                key_change=_key_change(item),
            )
            for item in body.providers
        ],
    )
    result = await update_router_providers_use_case.execute(command)

    match result:
        case UpdateRouterProvidersUseCaseSuccess(updated_router):
            return RouterResponse.model_validate(updated_router, from_attributes=True)

        case UserCannotUpdateProviderError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)

        case RouterNotFoundError(id=not_found_router_id):
            raise RouterNotFoundHTTPException(router_id=not_found_router_id)

        case ProvidersUpdateRejectedError(rejections=rejections):
            raise ProvidersUpdateRejectedHTTPException(
                rejections=[(rejection.provider_id, rejection.field, _provider_update_http_exception(rejection.cause)) for rejection in rejections]
            )


@router.delete(
    path=EndpointRoute.ADMIN_ROUTER_PROVIDERS + "/{provider_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses(exceptions=[ProviderNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def delete_router_provider(
    router_id: int = Path(description="The ID of the router the provider belongs to."),
    provider_id: int = Path(description="The ID of the provider to delete."),
    delete_provider_use_case: DeleteProviderUseCase = Depends(delete_provider_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProviderResponse:
    command = DeleteProviderCommand(authenticated_user_id=authenticated_user.id, provider_id=provider_id, router_id=router_id)
    result = await delete_provider_use_case.execute(command)

    match result:
        case DeleteProviderUseCaseSuccess(deleted_provider):
            return ProviderResponse.model_validate(deleted_provider, from_attributes=True)

        case UserCannotUpdateProviderError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)

        case ProviderNotFoundError(id=not_found_id):
            raise ProviderNotFoundHTTPException(provider_id=not_found_id)
