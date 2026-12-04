from api.domain.provider.entities import ProviderModel, ProviderModels, ProviderRequest, ProviderResponse
from api.domain.router.entities import RouterType
from api.infrastructure.http._httpproviderresponse import HttpProviderResponse
from api.infrastructure.http.adapters.models import ModelsAdapter


class EdenaiModelsAdapter(ModelsAdapter):
    TARGET_ENDPOINT_ROUTE = "/v3/models?view=models"

    def to_provider_response(
        self,
        http_response: HttpProviderResponse,
        request: ProviderRequest,
    ) -> ProviderResponse:
        return ProviderResponse(
            data=ProviderModels(
                data=[
                    ProviderModel(
                        id=model["id"],
                        aliases=model.get("aliases", []),
                        created=model.get("created", 0),
                        owned_by=model.get("owned_by", "unknown"),
                        max_context_length=model.get("context_length"),
                        type=RouterType.TEXT_GENERATION,  # dummy value, not used
                    )
                    for model in http_response.data["data"]
                ]
            ),
        )
