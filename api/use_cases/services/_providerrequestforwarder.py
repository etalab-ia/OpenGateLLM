from dataclasses import dataclass

from api.domain import ForwardablePayload
from api.domain.model.errors import StatusCodeModelError, TooBusyModelError, UnknownModelError
from api.domain.provider import ProviderClient
from api.domain.provider.entities import ProviderEndpoint, ProviderRequest, ProviderResponse
from api.domain.provider.errors import (
    NoAvailableProviderError,
    ProviderAdapterValidationRequestError,
    ProviderAdapterValidationResponseError,
    UnsupportedProviderEndpointError,
)
from api.domain.router import ProviderReservation
from api.domain.router.entities import RouterType
from api.domain.usage import UsageContext
from api.domain.user.views import AuthenticatedUserView

from ._forwardingcommand import ForwardingCommand
from ._providerreserver import ProviderReserver
from ._requestadmitter import AdmittedRequest, RequestAdmissionError, RequestAdmitter
from ._usagebiller import UsageBiller


@dataclass
class ProviderRequestForwardingUseCaseSuccess[TData]:
    data: TData
    headers: dict[str, str]


type ProviderCallError = (
    NoAvailableProviderError
    | ProviderAdapterValidationRequestError
    | ProviderAdapterValidationResponseError
    | TooBusyModelError
    | StatusCodeModelError
    | UnknownModelError
    | UnsupportedProviderEndpointError
)
type ProviderRequestForwardingUseCaseError = RequestAdmissionError | ProviderCallError
type ProviderRequestForwardingUseCaseResult[TData] = ProviderRequestForwardingUseCaseSuccess[TData] | ProviderRequestForwardingUseCaseError


@dataclass
class ForwardedResponse:
    response: ProviderResponse
    headers: dict[str, str]


class ProviderRequestForwarder:
    def __init__(
        self,
        provider_client: ProviderClient,
        provider_reserver: ProviderReserver,
        request_admitter: RequestAdmitter,
        usage_biller: UsageBiller,
        usage_context: UsageContext,
    ) -> None:
        self.provider_client = provider_client
        self.provider_reserver = provider_reserver
        self.request_admitter = request_admitter
        self.usage_biller = usage_biller
        self.usage_context = usage_context

    async def forward(
        self, command: ForwardingCommand, router_type: RouterType, endpoint: ProviderEndpoint
    ) -> ForwardedResponse | ProviderRequestForwardingUseCaseError:
        result = await self.request_admitter.admit(command=command, router_type=router_type)
        match result:
            case AdmittedRequest() as admitted_request:
                pass
            case error:
                return error

        result = await self._forward_request_to_provider(
            authenticated_user=command.authenticated_user,
            admitted_request=admitted_request,
            endpoint=endpoint,
            payload=command.payload,
            request_id=self.usage_context.get_request_id(),
        )
        match result:
            case ProviderResponse() as provider_response:
                return ForwardedResponse(response=provider_response, headers=admitted_request.build_limit_headers())
            case error:
                return error

    async def _forward_request_to_provider(
        self,
        authenticated_user: AuthenticatedUserView,
        admitted_request: AdmittedRequest,
        endpoint: ProviderEndpoint,
        payload: ForwardablePayload,
        request_id: str,
    ) -> ProviderResponse | ProviderCallError:
        router = admitted_request.router
        request = ProviderRequest(id=request_id, endpoint=endpoint, payload=payload)

        result = await self.provider_reserver.reserve(router=router, request_id=request_id, priority=authenticated_user.priority)
        match result:
            case ProviderReservation() as reservation:
                provider = reservation.provider
            case error:
                return error

        try:
            self.usage_context.record_provider(provider_id=provider.id, provider_model_name=provider.model_name)
            result = await self.provider_client.forward(provider=provider, request=request)
            latency = self.usage_context.elapsed_ms()
        finally:
            await self.provider_reserver.release(reservation=reservation)

        match result:
            case ProviderResponse() as provider_response:
                usage = self.usage_biller.bill(
                    authenticated_user=authenticated_user,
                    router=router,
                    provider=provider,
                    estimated_prompt_tokens=admitted_request.estimated_prompt_tokens,
                    completions=provider_response.get_completions(),
                    provider_usage=provider_response.get_usage(),
                    latency=latency,
                )
                return provider_response.with_usage(usage)
            case error:
                return error
