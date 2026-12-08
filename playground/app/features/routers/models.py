from app.shared.models.entities import Entity
from app.shared.utils.timestamps import format_datetime

# provider type of the API -> label shown in the playground
PROVIDER_TYPE_LABELS = {
    "albert": "Albert",
    "edenai": "EdenAI",
    "mistral": "Mistral",
    "openai": "OpenAI",
    "tei": "TEI",
    "vllm": "vLLM",
}
PROVIDER_TYPES_BY_LABEL = {label: provider_type for provider_type, label in PROVIDER_TYPE_LABELS.items()}


class Provider(Entity):
    """Provider model."""

    id: int | None = None
    router_id: int | None = None
    type: str | None = None
    url: str | None = None
    key: str | None = None
    timeout: int = 300
    qos_limit: int | None = None
    model_name: str | None = None
    model_hosting_zone: str = "WOR"
    model_total_params: int | None = 0
    model_active_params: int | None = 0
    created: str | None = None

    @classmethod
    def from_api(cls, provider: dict) -> "Provider":
        """Build a provider from the API response, which never returns its key."""
        return cls(
            id=provider["id"],
            router_id=provider["router_id"],
            type=PROVIDER_TYPE_LABELS.get(provider["type"], provider["type"]),
            url=provider["url"],
            timeout=provider["timeout"],
            qos_limit=provider["qos_limit"],
            model_name=provider["model_name"],
            model_hosting_zone=provider["model_hosting_zone"],
            model_total_params=provider["model_total_params"],
            model_active_params=provider["model_active_params"],
            created=format_datetime(provider["created"]),
        )


class Router(Entity):
    """Router model."""

    id: int | None = None
    name: str | None = None
    user: str | None = None
    type: str | None = None
    aliases: str | None = None
    qos_retries_before_reject: int | None = None
    cost_prompt_tokens: float | None = None
    cost_completion_tokens: float | None = None
    max_context_length: int | None = None
    vector_size: int | None = None
    providers: list[Provider] = []
    created: str | None = None
    updated: str | None = None
