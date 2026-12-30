from fastapi import APIRouter, Body, Depends, HTTPException, Request, Security
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from api.dependencies import create_responses_use_case_factory
from api.domain.key.entities import Key
from api.domain.model.errors import StatusCodeModelError, TextNotTokenizableError, TooBusyModelError, UnknownModelError
from api.domain.provider.errors import (
    NoAvailableProviderError,
    ProviderAdapterValidationRequestError,
    ProviderAdapterValidationResponseError,
    UnsupportedProviderEndpointError,
)
from api.domain.router.errors import RouterHasNoProvidersError, RouterHasWrongTypeError, RouterNotFoundError, RouterRateLimitExceededError
from api.domain.user.errors import UserHasNoAccessToRouterError
from api.domain.user.views import AuthenticatedUserView
from api.infrastructure.fastapi._streamingresponsewithstatuscode import StreamingResponseWithStatusCode
from api.infrastructure.fastapi.accesscontroller import AccessController
from api.infrastructure.fastapi.decorators import cancel_on_disconnect
from api.infrastructure.fastapi.dependencies import get_authenticated_key, get_authenticated_user
from api.infrastructure.fastapi.documentation import get_documentation_responses
from api.infrastructure.fastapi.endpoints.exceptions import (
    ModelIsTooBusyExceptionHTTPException,
    ModelNotFoundHTTPException,
    RateLimitExceededHTTPException,
    TextNotTokenizableHTTPException,
    UnsupportedProviderEndpointHTTPException,
    WrongModelTypeHTTPException,
)
from api.infrastructure.fastapi.endpoints.streamutils import as_stream_chunks
from api.infrastructure.fastapi.routes import EndpointRoute, RouterName
from api.infrastructure.fastapi.schemas.responses import CreateResponsesBody, ResponsesResponse
from api.use_cases.responses import (
    CreateResponsesCommand,
    CreateResponsesStreamUseCaseSuccess,
    CreateResponsesUseCase,
    CreateResponsesUseCaseSuccess,
)

router = APIRouter(prefix="/v1", tags=[RouterName.RESPONSES.title()])


@router.post(
    path=EndpointRoute.RESPONSES,
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses(
        [
            ModelIsTooBusyExceptionHTTPException,
            ModelNotFoundHTTPException,
            RateLimitExceededHTTPException,
            TextNotTokenizableHTTPException,
            UnsupportedProviderEndpointHTTPException,
            WrongModelTypeHTTPException,
        ]
    ),
    response_model=ResponsesResponse,
)
@cancel_on_disconnect
async def create_responses(
    request: Request,
    body: CreateResponsesBody = Body(
        description="The response request. Fields not listed here are forwarded to the provider. store is always sent as false."
    ),
    create_responses_use_case: CreateResponsesUseCase = Depends(create_responses_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
    authenticated_key: Key = Depends(get_authenticated_key),
) -> JSONResponse | StreamingResponseWithStatusCode:
    """Creates a model response (OpenAI Responses API). With stream: true, events are sent as SSE and the last one (completed or incomplete) carries the billed usage."""
    command = CreateResponsesCommand(payload=body.model_dump(), authenticated_user=authenticated_user, authenticated_key=authenticated_key)
    result = await create_responses_use_case.execute(command)

    match result:
        case CreateResponsesStreamUseCaseSuccess(chunks=chunks, headers=headers):
            return StreamingResponseWithStatusCode(content=as_stream_chunks(chunks), media_type="text/event-stream", headers=headers)
        case CreateResponsesUseCaseSuccess(data=data, headers=headers):
            response = ResponsesResponse.model_validate(data, from_attributes=True)
            content = response.model_dump(mode="json", by_alias=True, exclude_unset=True)
            return JSONResponse(content=content, status_code=200, headers=headers)
        case NoAvailableProviderError(retry_after=retry_after):
            raise ModelIsTooBusyExceptionHTTPException(retry_after=retry_after)
        case ProviderAdapterValidationRequestError(errors=errors):
            raise HTTPException(status_code=422, detail=jsonable_encoder(errors))
        case ProviderAdapterValidationResponseError(errors=errors):
            raise HTTPException(status_code=422, detail=jsonable_encoder(errors))
        case UnsupportedProviderEndpointError(endpoint=endpoint, provider_type=provider_type):
            raise UnsupportedProviderEndpointHTTPException(endpoint=endpoint, provider_type=provider_type)
        case RouterRateLimitExceededError(id=_, limit_type=limit_type, headers=headers):
            raise RateLimitExceededHTTPException(limit_type=limit_type, headers=headers)
        case RouterNotFoundError():
            raise ModelNotFoundHTTPException(name=body.model)
        case RouterHasNoProvidersError():
            raise ModelNotFoundHTTPException(name=body.model)
        case RouterHasWrongTypeError(actual_type=actual_type, expected_type=expected_type):
            raise WrongModelTypeHTTPException(expected_type=expected_type, actual_type=actual_type)
        case UserHasNoAccessToRouterError():
            raise ModelNotFoundHTTPException(name=body.model)
        case TooBusyModelError():
            raise ModelIsTooBusyExceptionHTTPException()
        case TextNotTokenizableError():
            raise TextNotTokenizableHTTPException()
        case StatusCodeModelError(status_code=status_code, detail=detail):
            raise HTTPException(status_code=status_code, detail=detail)
        case UnknownModelError(detail=detail):
            raise HTTPException(status_code=500, detail=detail)
