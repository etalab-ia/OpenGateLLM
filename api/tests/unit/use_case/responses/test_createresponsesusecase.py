from api.domain.provider.entities import ProviderEndpoint
from api.domain.router.entities import RouterType
from api.use_cases.responses import CreateResponsesUseCase

MODEL_NAME = "responses-router"


class TestCreateResponsesUseCase:
    def test_should_use_text_generation_router_type(self):
        assert CreateResponsesUseCase.ROUTER_TYPE == RouterType.TEXT_GENERATION

    def test_should_use_responses_endpoint(self):
        assert CreateResponsesUseCase.ENDPOINT == ProviderEndpoint.RESPONSES
