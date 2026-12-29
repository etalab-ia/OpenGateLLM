import json
from unittest.mock import MagicMock, create_autospec

from httpx import AsyncClient
from openai import AsyncOpenAI
import pytest
import pytest_asyncio
import respx

from api.dependencies import create_responses_use_case_factory
from api.domain.model.errors import StatusCodeModelError, TextNotTokenizableError, TooBusyModelError, UnknownModelError
from api.domain.plan.entities import LimitType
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
from api.tests.integration.endpoints.utils import DEFAULT_PROVIDER_URL, mock_responses_responses
from api.tests.integration.factories.sql import RouterSQLFactory, UserSQLFactory
from api.tests.integration.factories.vllm import VllmResponsesResponseFactory
from api.tests.integration.globalcontext import override_global_context
from api.use_cases.responses._createresponsesusecase import CreateResponsesUseCase

URL = f"/v1{EndpointRoute.RESPONSES}"

DEFAULT_MODEL_NAME = "responses-router"
WEATHER_TOOL = {
    "type": "function",
    "name": "get_weather",
    "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
    "strict": False,
}
SAMPLE_VALIDATION_ERRORS = [{"type": "missing", "loc": ["input"], "msg": "Field required", "input": {}}]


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
