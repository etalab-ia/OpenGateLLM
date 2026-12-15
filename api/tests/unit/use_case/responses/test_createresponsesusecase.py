import pytest

from api.domain.chat.entities import ChatCompletion
from api.domain.response.entities import CreateResponsesBody
from api.tests.unit.use_case.factories import AuthenticatedUserFactory, KeyFactory
from api.use_cases.responses import CreateResponsesCommand, CreateResponsesUseCase

MODEL_NAME = "chat-router"


@pytest.fixture
def use_case() -> CreateResponsesUseCase:
    return CreateResponsesUseCase()


@pytest.fixture
def admin_user():
    return AuthenticatedUserFactory(id=1, admin=True)


@pytest.fixture
def key():
    return KeyFactory()


@pytest.fixture
def command(admin_user, key):
    return CreateResponsesCommand(
        payload=CreateResponsesBody(model=MODEL_NAME, input=[{"role": "user", "content": "hello"}]),
        authenticated_user=admin_user,
        authenticated_key=key,
    )


@pytest.fixture
def sample_completion():
    return ChatCompletion(
        id="chat-1",
        model=MODEL_NAME,
        object="chat.completion",
        created=0,
        choices=[{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "hi there"}}],
    )
