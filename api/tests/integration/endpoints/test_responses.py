import json
from unittest.mock import MagicMock, create_autospec

from httpx import AsyncClient
from openai import AsyncOpenAI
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
from api.tests.integration.factories.vllmstreams import RESPONSES_STREAM_PROVIDER_ID, responses_stream_body
from api.tests.integration.globalcontext import override_global_context
from api.use_cases.responses import CreateResponsesUseCase

URL = f"/v1{EndpointRoute.RESPONSES}"

DEFAULT_MODEL_NAME = "responses-router"
WEATHER_TOOL = {
    "type": "function",
    "name": "get_weather",
    "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
    "strict": False,
}
SAMPLE_VALIDATION_ERRORS = [{"type": "missing", "loc": ["input"], "msg": "Field required", "input": {}}]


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


@pytest.fixture
def mock_create_responses_use_case(app):
    mock_use_case = create_autospec(CreateResponsesUseCase, instance=True, spec_set=True)
    app.dependency_overrides[create_responses_use_case_factory] = lambda: mock_use_case
    return mock_use_case


@pytest_asyncio.fixture
async def user_key(db_session):
    return await create_key(db_session, name="user_key", user=UserSQLFactory())


@pytest.mark.asyncio(loop_scope="session")
class TestCreateResponses:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session, grant_platform_admin, test_redis_pool):
        self.user = UserSQLFactory(name="Alice", email="alice@example.com")
        self.key = await create_key(db_session, name="user_key", user=self.user)
        self.router_owner = UserSQLFactory(name="Bob", email="bob@example.com", admin_user=True)
        await db_session.flush()
        await grant_platform_admin(self.router_owner.id)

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
            providers__model_hosting_zone=HostingZone.FRA,  # pin to an ecologits-resolvable zone
            **overrides,
        )
        await db_session.flush()
        return router

    @respx.mock
    async def test_should_return_the_provider_response_with_the_billed_usage_when_not_streamed(self, client: AsyncClient, db_session):
        # Arrange
        admin_key = await create_key(db_session, name="admin_responses_key", user=self.router_owner)
        await self._create_router(db_session)
        mock_responses_responses(
            respx_mock=respx,
            provider_type=ProviderType.VLLM,
            body=VllmResponsesResponseFactory(),
            status_code=VllmResponsesResponseFactory._status_code,
        )

        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {admin_key.value}"}, json=_valid_body())

        # Assert
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("application/json")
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
    async def test_should_return_the_output_items_as_the_provider_sent_them(self, client: AsyncClient, db_session):
        # Arrange
        admin_key = await create_key(db_session, name="admin_responses_output_key", user=self.router_owner)
        await self._create_router(db_session)
        output = [
            {"id": "rs_1", "type": "reasoning", "summary": [], "encrypted_content": "abc"},
            {"id": "fc_1", "type": "function_call", "call_id": "1", "name": "get_weather", "arguments": "{}", "status": "completed"},
        ]
        mock_responses_responses(respx_mock=respx, provider_type=ProviderType.VLLM, body=VllmResponsesResponseFactory(output=output), status_code=200)

        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {admin_key.value}"}, json=_valid_body())

        # Assert
        assert response.status_code == 200, response.text
        assert response.json()["output"] == output

    @respx.mock
    async def test_should_let_the_openai_sdk_complete_a_function_call(self, client: AsyncClient, db_session):
        # Arrange
        admin_key = await create_key(db_session, name="admin_responses_function_call_key", user=self.router_owner)
        await self._create_router(db_session)
        openai_client = AsyncOpenAI(base_url="http://test/v1", api_key=admin_key.value, http_client=client, max_retries=0)
        call_items = [
            {"id": "rs_1", "type": "reasoning", "summary": [], "encrypted_content": "abc"},
            {"id": "fc_1", "type": "function_call", "call_id": "call_1", "name": "get_weather", "arguments": '{"city": "Paris"}'},
        ]
        answer = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "status": "completed",
            "content": [{"type": "output_text", "text": "It is sunny in Paris.", "annotations": []}],
        }
        question = {"role": "user", "content": "What is the weather in Paris?"}

        # Act: the model calls the function, then answers with its result
        call_route = mock_responses_responses(
            respx_mock=respx, provider_type=ProviderType.VLLM, body=VllmResponsesResponseFactory(output=call_items), status_code=200
        )
        call_response = await openai_client.responses.create(model=DEFAULT_MODEL_NAME, input=[question], tools=[WEATHER_TOOL])
        call_payload = json.loads(call_route.calls.last.request.content)
        function_call = call_response.output[1]
        tool_result = {"type": "function_call_output", "call_id": function_call.call_id, "output": "sunny"}
        answer_route = mock_responses_responses(
            respx_mock=respx, provider_type=ProviderType.VLLM, body=VllmResponsesResponseFactory(output=[answer]), status_code=200
        )
        answer_response = await openai_client.responses.create(
            model=DEFAULT_MODEL_NAME, input=[question, *call_response.output, tool_result], tools=[WEATHER_TOOL]
        )
        answer_payload = json.loads(answer_route.calls.last.request.content)

        # Assert
        assert call_payload["tools"] == [WEATHER_TOOL]
        assert (function_call.name, json.loads(function_call.arguments)) == ("get_weather", {"city": "Paris"})
        assert answer_payload["input"] == [question, *call_items, tool_result], "the provider gets its own items back, unchanged"
        assert answer_response.output_text == "It is sunny in Paris."

    @respx.mock
    async def test_should_relay_the_items_and_tools_of_a_type_the_sdk_does_not_know(self, client: AsyncClient, db_session):
        # Arrange
        admin_key = await create_key(db_session, name="admin_responses_unknown_type_key", user=self.router_owner)
        await self._create_router(db_session)
        output = [{"id": "new_1", "type": "brand_new_call", "status": "completed", "result": {"value": 1}}]
        tools = [{"type": "brand_new_tool", "option": True}]
        body = VllmResponsesResponseFactory(output=output, tools=tools)
        mock_responses_responses(respx_mock=respx, provider_type=ProviderType.VLLM, body=body, status_code=200)

        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {admin_key.value}"}, json=_valid_body(tools=tools))

        # Assert
        assert response.status_code == 200, response.text
        assert response.json()["output"] == output
        assert response.json()["tools"] == tools
        assert response.json()["usage"]["output_tokens"] == 56

    @respx.mock
    async def test_should_relay_valid_openai_events_ending_with_the_billed_usage_when_streamed(self, client: AsyncClient, db_session):
        # Arrange
        admin_key = await create_key(db_session, name="admin_responses_stream_key", user=self.router_owner)
        await self._create_router(db_session)
        mock_responses_stream(respx_mock=respx, provider_type=ProviderType.VLLM, body=responses_stream_body())

        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {admin_key.value}"}, json=_valid_body(stream=True))

        # Assert
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/event-stream")
        events = _parse_sse(response.text)
        for _, data in events:
            TypeAdapter(ResponseStreamEvent).validate_python(data)
        assert [name for name, _ in events][:2] == ["response.created", "response.in_progress"]
        assert all(name == data["type"] for name, data in events), "the `event:` line repeats the `type` of its data"
        assert events[-1][0] == "response.completed"
        assert [data["sequence_number"] for _, data in events] == sorted(data["sequence_number"] for _, data in events)
        deltas = "".join(data["delta"] for name, data in events if name == "response.output_text.delta")
        assert deltas == "Bonjour !"
        identities = {(data["response"]["id"], data["response"]["model"]) for _, data in events if "response" in data}
        assert len(identities) == 1, "every event carries the same gateway response id and router model"
        response_id, model = identities.pop()
        assert model == DEFAULT_MODEL_NAME
        assert len(response_id) == 32
        assert response_id != RESPONSES_STREAM_PROVIDER_ID
        usage = events[-1][1]["response"]["usage"]
        assert usage["input_tokens"] == usage["prompt_tokens"] == 32
        assert usage["output_tokens"] == usage["completion_tokens"] == 12
        assert "cost" in usage and "impacts" in usage

    @respx.mock
    async def test_should_charge_the_router_limits_when_a_streamed_request_succeeds(self, client: AsyncClient, db_session, router_rate_limiter):
        # Arrange
        limits = {LimitType.RPM: 100, LimitType.RPD: 200, LimitType.TPM: 1000, LimitType.TPD: 2000}
        router = await self._create_router(db_session)
        PlanPolicySQLFactory(plan=self.user.plan, router=router, **{limit_type.value: limits.get(limit_type) for limit_type in LimitType})
        await db_session.flush()
        router_policy = PlanPolicy(router_id=router.id, **{limit_type.value: value for limit_type, value in limits.items()})
        user_id = self.user.id  # read before the request expires the ORM objects
        uncached_usage = {"input_tokens": 32, "output_tokens": 12, "total_tokens": 44}  # cached tokens are discounted by the limiter
        mock_responses_stream(respx_mock=respx, provider_type=ProviderType.VLLM, body=responses_stream_body(usage=uncached_usage))

        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.value}"}, json=_valid_body(stream=True))

        # Assert
        assert response.status_code == 200, response.text
        total_tokens = _parse_sse(response.text)[-1][1]["response"]["usage"]["total_tokens"]
        state = await router_rate_limiter.get_rate_limit_state(user_id=user_id, router_policy=router_policy)
        assert state.rpm.remaining == limits[LimitType.RPM] - 1
        assert state.tpm.remaining == limits[LimitType.TPM] - total_tokens

    @respx.mock
    async def test_should_not_charge_the_router_limits_when_a_streamed_request_is_rate_limited(
        self, client: AsyncClient, db_session, router_rate_limiter
    ):
        # Arrange
        limits = {LimitType.RPM: 1, LimitType.RPD: 200}
        router = await self._create_router(db_session)
        PlanPolicySQLFactory(plan=self.user.plan, router=router, **{limit_type.value: limits.get(limit_type) for limit_type in LimitType})
        await db_session.flush()
        router_policy = PlanPolicy(router_id=router.id, **{limit_type.value: value for limit_type, value in limits.items()})
        user_id = self.user.id  # read before the requests expire the ORM objects
        mock_responses_stream(respx_mock=respx, provider_type=ProviderType.VLLM, body=responses_stream_body())
        allowed_response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.value}"}, json=_valid_body(stream=True))
        assert allowed_response.status_code == 200, allowed_response.text

        # Act
        rate_limited_response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.value}"}, json=_valid_body(stream=True))

        # Assert
        assert rate_limited_response.status_code == 429, rate_limited_response.text
        state = await router_rate_limiter.get_rate_limit_state(user_id=user_id, router_policy=router_policy)
        assert state.rpd.remaining == limits[LimitType.RPD] - 1

    @respx.mock
    async def test_should_forward_the_provider_status_when_the_stream_cannot_be_opened(self, client: AsyncClient, db_session):
        # Arrange
        admin_key = await create_key(db_session, name="admin_responses_stream_error_key", user=self.router_owner)
        await self._create_router(db_session)
        mock_responses_stream(respx_mock=respx, provider_type=ProviderType.VLLM, body='{"detail": "bad request"}', status_code=400)

        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {admin_key.value}"}, json=_valid_body(stream=True))

        # Assert
        assert response.status_code == 400, response.text

    @respx.mock
    async def test_should_answer_json_when_stream_is_null(self, client: AsyncClient, db_session):
        # Arrange
        admin_key = await create_key(db_session, name="admin_responses_null_stream_key", user=self.router_owner)
        await self._create_router(db_session)
        mock_responses_responses(
            respx_mock=respx,
            provider_type=ProviderType.VLLM,
            body=VllmResponsesResponseFactory(),
            status_code=VllmResponsesResponseFactory._status_code,
        )

        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {admin_key.value}"}, json=_valid_body(stream=None))

        # Assert
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("application/json")

    @pytest.mark.parametrize("invalid_input", [["Hello, how are you?"], 42, None], ids=["list-of-strings", "number", "null"])
    async def test_should_return_422_when_the_input_is_malformed(self, client: AsyncClient, invalid_input):
        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.value}"}, json=_valid_body(input=invalid_input))

        # Assert
        assert response.status_code == 422, response.text

    @pytest.mark.parametrize(
        "headers,expected_status,expected_detail",
        [
            ({}, 401, "Not authenticated"),
            ({"Authorization": "Bearer malformed-token"}, 401, "Invalid API key."),
            ({"Authorization": f"Bearer {INVALID_API_KEY}"}, 401, "Invalid API key."),
        ],
    )
    async def test_auth(self, client: AsyncClient, headers, expected_status, expected_detail):
        # Act
        response = await client.post(url=URL, headers=headers, json=_valid_body())

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail


@pytest.mark.asyncio(loop_scope="session")
class TestCreateResponsesErrorMapping:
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
            (ProviderAdapterValidationRequestError(provider_type=ProviderType.VLLM, errors=SAMPLE_VALIDATION_ERRORS), 422, SAMPLE_VALIDATION_ERRORS),
            (ProviderAdapterValidationResponseError(provider_type=ProviderType.VLLM, errors=SAMPLE_VALIDATION_ERRORS), 422, SAMPLE_VALIDATION_ERRORS),
        ],
    )
    async def test_error_maps_to_correct_http_status(
        self, client: AsyncClient, user_key, mock_create_responses_use_case, use_case_result, expected_status, expected_detail
    ):
        # Arrange
        mock_create_responses_use_case.execute.return_value = use_case_result

        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {user_key.value}"}, json=_valid_body())

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
