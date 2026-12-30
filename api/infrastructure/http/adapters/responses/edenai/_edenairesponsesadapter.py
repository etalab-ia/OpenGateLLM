from api.infrastructure.http.adapters.responses import ResponsesAdapter


class EdenaiResponsesAdapter(ResponsesAdapter):
    TARGET_ENDPOINT_ROUTE = "/v3/responses"
