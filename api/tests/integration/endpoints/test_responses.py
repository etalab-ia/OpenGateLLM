import json
from unittest.mock import AsyncMock, MagicMock

from httpx import AsyncClient
from openai.types.responses import ResponseStreamEvent
from pydantic import TypeAdapter
import pytest
import pytest_asyncio
import respx

from api.dependencies import create_responses_use_case_factory
from api.domain.model.errors import StatusCodeModelError, TextNotTokenizableError, TooBusyModelError, UnknownModelError
from api.domain.plan.entities import LimitType, PlanPolicy
from api.domain.provider.entities import HostingZone, ProviderEndpoint, ProviderType
from api.domain.provider.errors import (
    NoAvailableProviderError,
    ProviderAdapterValidationRequestError,
    ProviderAdapterValidationResponseError,
    UnsupportedProviderEndpointError,
)
from api.domain.router.entities import RouterType
from api.domain.router.errors import RouterHasNoProvidersError, RouterHasWrongTypeError, RouterNotFoundError, RouterRateLimitExceededError
from api.domain.user.errors import UserHasNoAccessToRouterError
from api.infrastructure.fastapi.endpoints.exceptions import TextNotTokenizableHTTPException
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.endpoints.utils import DEFAULT_PROVIDER_URL, mock_responses_responses, mock_responses_stream
from api.tests.integration.factories.sql import PlanPolicySQLFactory, RouterSQLFactory, UserSQLFactory
from api.tests.integration.factories.vllm import VllmResponsesResponseFactory
from api.tests.integration.factories.vllmstreams import responses_stream_body
from api.tests.integration.globalcontext import override_global_context

URL = f"/v1{EndpointRoute.RESPONSES}"

DEFAULT_MODEL_NAME = "responses-router"
SAMPLE_VALIDATION_ERRORS = [{"type": "missing", "loc": ["messages"], "msg": "Field required", "input": {}}]


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    """The events of an SSE body: the `event:` name and the decoded `data:` of each block."""
    events = []
    for block in (block for block in text.split("\n\n") if block.strip()):
        event_line, data_line = block.split("\n")
        events.append((event_line.removeprefix("event: "), json.loads(data_line.removeprefix("data: "))))
    return events


def _valid_body(**overrides) -> dict:
    body = {
        "model": DEFAULT_MODEL_NAME,
        "input": "Hello, how are you?",
    }
    body.update(overrides)
    return body


@pytest.mark.asyncio(loop_scope="session")
class TestCreateResponses:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session, test_redis_pool):
        self.user = UserSQLFactory(name="Alice", email="alice@example.com")
        self.key = await create_key(db_session, name="user_key", user=self.user)
        self.router_owner = UserSQLFactory(name="Bob", email="bob@example.com", admin_user=True)

        mock_tokenizer = MagicMock()
        mock_tokenizer.encode.return_value = [0] * 10
        with override_global_context(redis_pool=test_redis_pool, tokenizer=mock_tokenizer):
            yield

    async def _create_router(self, db_session, **overrides):
        router = RouterSQLFactory(
            user=self.router_owner,
            name=DEFAULT_MODEL_NAME,
            type=RouterType.TEXT_GENERATION,
            providers=1,
            providers__type=ProviderType.VLLM,
            providers__url=DEFAULT_PROVIDER_URL,
            providers__model_hosting_zone=HostingZone.FRA,  # pin to an ecologits-resolvable zone (chat always has completion tokens)
            **overrides,
        )
        await db_session.flush()
        return router

    @respx.mock
    async def test_happy_path(self, client: AsyncClient, db_session):
        admin_key = await create_key(db_session, name="admin_responses_key", user=self.router_owner)
        await self._create_router(db_session)
        mock_responses_responses(
            respx_mock=respx,
            provider_type=ProviderType.VLLM,
            body=VllmResponsesResponseFactory(),
            status_code=VllmResponsesResponseFactory._status_code,
        )

        response = await client.post(url=URL, headers={"Authorization": f"Bearer {admin_key.value}"}, json=_valid_body())

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "response"
        assert data["model"] == DEFAULT_MODEL_NAME
        assert [item["type"] for item in data["output"]] == ["reasoning", "message"]
        message = data["output"][1]
        assert message["role"] == "assistant"
        assert message["content"][0]["type"] == "output_text"
        assert message["content"][0]["text"]
        usage = data["usage"]
        assert usage["input_tokens"] == usage["prompt_tokens"] == 9
        assert usage["output_tokens"] == usage["completion_tokens"] == 56
        assert usage["total_tokens"] == usage["input_tokens"] + usage["output_tokens"]
        assert "cost" in usage
        assert "impacts" in usage

    @respx.mock
    async def test_streamed_happy_path_ends_with_a_terminal_event_carrying_the_usage(self, client: AsyncClient, db_session):
        admin_key = await create_key(db_session, name="admin_responses_stream_key", user=self.router_owner)
        await self._create_router(db_session)
        mock_responses_stream(respx_mock=respx, provider_type=ProviderType.VLLM, body=responses_stream_body())

        response = await client.post(url=URL, headers={"Authorization": f"Bearer {admin_key.value}"}, json=_valid_body(stream=True))

        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/event-stream")
        events = _parse_sse(response.text)
        assert [name for name, _ in events][:2] == ["response.created", "response.in_progress"]
        assert all(name == data["type"] for name, data in events), "the `event:` line repeats the `type` of its data"
        assert events[-1][0] == "response.completed"
        assert [data["sequence_number"] for _, data in events] == sorted(data["sequence_number"] for _, data in events)
        deltas = "".join(data["delta"] for name, data in events if name == "response.output_text.delta")
        assert deltas == "Bonjour !"
        usage = events[-1][1]["response"]["usage"]
        assert usage["input_tokens"] == usage["prompt_tokens"] == 32
        assert usage["output_tokens"] == usage["completion_tokens"] == 12
        assert "cost" in usage and "impacts" in usage

    @respx.mock
    async def test_streamed_events_are_accepted_by_the_openai_client(self, client: AsyncClient, db_session):
        admin_key = await create_key(db_session, name="admin_responses_sdk_key", user=self.router_owner)
        await self._create_router(db_session)
        mock_responses_stream(respx_mock=respx, provider_type=ProviderType.VLLM, body=responses_stream_body())

        response = await client.post(url=URL, headers={"Authorization": f"Bearer {admin_key.value}"}, json=_valid_body(stream=True))

        events = _parse_sse(response.text)
        assert events
        for name, data in events:
            TypeAdapter(ResponseStreamEvent).validate_python(data)

    @respx.mock
    async def test_streamed_response_has_the_same_identity_as_the_non_streamed_one(self, client: AsyncClient, db_session):
        admin_key = await create_key(db_session, name="admin_responses_identity_key", user=self.router_owner)
        await self._create_router(db_session)
        headers = {"Authorization": f"Bearer {admin_key.value}"}
        mock_responses_stream(respx_mock=respx, provider_type=ProviderType.VLLM, body=responses_stream_body())

        response = await client.post(url=URL, headers=headers, json=_valid_body(stream=True))

        events = _parse_sse(response.text)
        identities = {(data["response"]["id"], data["response"]["model"]) for _, data in events if "response" in data}
        assert len(identities) == 1
        response_id, model = identities.pop()
        assert model == DEFAULT_MODEL_NAME
        assert len(response_id) == 32
        assert response_id != "resp_provider0001"

    @respx.mock
    async def test_streamed_request_charges_the_router_limits(self, client: AsyncClient, db_session, router_rate_limiter):
        limits = {LimitType.RPM: 100, LimitType.RPD: 200, LimitType.TPM: 1000, LimitType.TPD: 2000}
        router = await self._create_router(db_session)
        PlanPolicySQLFactory(plan=self.user.plan, router=router, **{limit_type.value: limits.get(limit_type) for limit_type in LimitType})
        await db_session.flush()
        uncached_usage = {"input_tokens": 32, "output_tokens": 12, "total_tokens": 44}  # cached tokens are discounted by the limiter
        mock_responses_stream(respx_mock=respx, provider_type=ProviderType.VLLM, body=responses_stream_body(usage=uncached_usage))

        response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.value}"}, json=_valid_body(stream=True))

        assert response.status_code == 200, response.text
        total_tokens = _parse_sse(response.text)[-1][1]["response"]["usage"]["total_tokens"]
        state = await router_rate_limiter.get_rate_limit_state(
            user_id=self.user.id,
            router_policy=PlanPolicy(router_id=router.id, **{limit_type.value: value for limit_type, value in limits.items()}),
        )
        assert state.rpm.remaining == limits[LimitType.RPM] - 1
        assert state.tpm.remaining == limits[LimitType.TPM] - total_tokens

    @respx.mock
    async def test_rate_limited_streamed_request_does_not_charge_the_router_limits(self, client: AsyncClient, db_session, router_rate_limiter):
        limits = {LimitType.RPM: 1, LimitType.RPD: 200}
        router = await self._create_router(db_session)
        PlanPolicySQLFactory(plan=self.user.plan, router=router, **{limit_type.value: limits.get(limit_type) for limit_type in LimitType})
        await db_session.flush()
        router_policy = PlanPolicy(router_id=router.id, **{limit_type.value: value for limit_type, value in limits.items()})
        user_id = self.user.id  # read before the requests expire the ORM objects
        mock_responses_stream(respx_mock=respx, provider_type=ProviderType.VLLM, body=responses_stream_body())
        allowed_response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.value}"}, json=_valid_body(stream=True))
        assert allowed_response.status_code == 200, allowed_response.text

        rate_limited_response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.value}"}, json=_valid_body(stream=True))

        assert rate_limited_response.status_code == 429, rate_limited_response.text
        state = await router_rate_limiter.get_rate_limit_state(user_id=user_id, router_policy=router_policy)
        assert state.rpd.remaining == limits[LimitType.RPD] - 1

    @pytest.mark.parametrize("invalid_input", [["Hello, how are you?"], 42, None], ids=["list-of-strings", "number", "null"])
    async def test_malformed_input_returns_422(self, client: AsyncClient, invalid_input):
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.value}"}, json=_valid_body(input=invalid_input))

        assert response.status_code == 422, response.text

    @respx.mock
    async def test_streamed_provider_error_is_forwarded_with_its_status(self, client: AsyncClient, db_session):
        admin_key = await create_key(db_session, name="admin_responses_stream_error_key", user=self.router_owner)
        await self._create_router(db_session)
        mock_responses_stream(respx_mock=respx, provider_type=ProviderType.VLLM, body='{"detail": "bad request"}', status_code=400)

        response = await client.post(url=URL, headers={"Authorization": f"Bearer {admin_key.value}"}, json=_valid_body(stream=True))

        assert response.status_code == 400, response.text

    async def test_null_stream_is_treated_as_non_streamed(self, client: AsyncClient, db_session):
        admin_key = await create_key(db_session, name="admin_responses_null_stream_key", user=self.router_owner)
        await self._create_router(db_session)

        with respx.mock:
            mock_responses_responses(
                respx_mock=respx,
                provider_type=ProviderType.VLLM,
                body=VllmResponsesResponseFactory(),
                status_code=VllmResponsesResponseFactory._status_code,
            )
            response = await client.post(url=URL, headers={"Authorization": f"Bearer {admin_key.value}"}, json=_valid_body(stream=None))

        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("application/json")

    @pytest.mark.parametrize(
        "headers,expected_status,expected_detail",
        [
            ({}, 401, "Not authenticated"),
            ({"Authorization": "Bearer malformed-token"}, 401, "Invalid API key."),
            ({"Authorization": f"Bearer {INVALID_API_KEY}"}, 401, "Invalid API key."),
        ],
    )
    async def test_auth(self, client: AsyncClient, headers, expected_status, expected_detail):
        response = await client.post(url=URL, headers=headers, json=_valid_body())

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (RouterNotFoundError(name=DEFAULT_MODEL_NAME), 404, f"Model {DEFAULT_MODEL_NAME} not found."),
            (RouterHasNoProvidersError(id=1), 404, f"Model {DEFAULT_MODEL_NAME} not found."),
            (UserHasNoAccessToRouterError(id=1), 404, f"Model {DEFAULT_MODEL_NAME} not found."),
            (
                RouterHasWrongTypeError(id=1, actual_type=RouterType.TEXT_EMBEDDINGS_INFERENCE, expected_type=RouterType.TEXT_GENERATION),
                422,
                "Model has wrong type. Expected: text-generation. Actual: text-embeddings-inference.",
            ),
            (NoAvailableProviderError(router_id=1), 503, "Model is too busy, please try again later."),
            (TooBusyModelError(status_code=503, detail="provider busy"), 503, "Model is too busy, please try again later."),
            (RouterRateLimitExceededError(id=1, limit_type=LimitType.RPM, headers={}), 429, "Request limit per minute exceeded."),
            (StatusCodeModelError(status_code=400, detail="bad request"), 400, "bad request"),
            (UnknownModelError(status_code=500, detail="upstream failure"), 500, "upstream failure"),
            (TextNotTokenizableError(), 422, TextNotTokenizableHTTPException.detail),
            (
                UnsupportedProviderEndpointError(endpoint=ProviderEndpoint.RESPONSES, provider_type=ProviderType.TEI),
                500,
                "Model provider type tei does not support the /responses endpoint.",
            ),
        ],
    )
    async def test_error_maps_to_correct_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[create_responses_use_case_factory] = lambda: mock_use_case

        response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.value}"}, json=_valid_body())

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    @pytest.mark.parametrize(
        "use_case_result",
        [
            ProviderAdapterValidationRequestError(provider_type=ProviderType.VLLM, errors=SAMPLE_VALIDATION_ERRORS),
            ProviderAdapterValidationResponseError(provider_type=ProviderType.VLLM, errors=SAMPLE_VALIDATION_ERRORS),
        ],
    )
    async def test_validation_error_returns_422_with_errors(self, client: AsyncClient, app, use_case_result):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[create_responses_use_case_factory] = lambda: mock_use_case

        response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.value}"}, json=_valid_body())

        assert response.status_code == 422
        assert response.json().get("detail") == SAMPLE_VALIDATION_ERRORS
