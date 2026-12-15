from http import HTTPMethod

from api.domain.provider.entities import ProviderEndpoint, ProviderRequest
from api.domain.provider.errors import ProviderAdapterValidationRequestError
from api.domain.response.entities import Response
from api.infrastructure.http._httpproviderrequest import HttpProviderRequest
from api.infrastructure.http.adapters import HttpProviderAdapter


class ResponsesAdapter(HttpProviderAdapter):
    SOURCE_ENDPOINT = ProviderEndpoint.RESPONSES
    TARGET_ENDPOINT_ROUTE = "/v1/responses"
    TARGET_ENDPOINT_METHOD = HTTPMethod.POST
    RESPONSE_TYPE = Response

    def to_http_request(self, request: ProviderRequest) -> HttpProviderRequest | ProviderAdapterValidationRequestError:
        match super().to_http_request(request):
            case HttpProviderRequest() as http_request:
                pass
            case error:
                return error

        # the gateway keeps no state between requests, and a router can serve the next one from another provider:
        # nothing is worth being stored on the provider side
        http_request.body["store"] = False

        return http_request
