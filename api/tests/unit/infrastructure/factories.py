import random

import factory
from faker import Faker
from openai.types import Embedding

from api.domain.chat.entities import CreateChatCompletionsBody
from api.domain.embeddings.entities import CreateEmbeddingsBody, Embeddings
from api.domain.provider.entities import ProviderEndpoint, ProviderModel, ProviderModels, ProviderRequest, ProviderResponse
from api.domain.rerank.entities import CreateRerankBody, Rerank, RerankResult
from api.domain.response.entities import CreateResponsesBody
from api.domain.router.entities import RouterType

fake = Faker()


def _random_embeddings_input() -> list[int] | list[list[int]] | str | list[str]:
    return random.choice(
        [
            fake.sentences(nb=random.randint(1, 10)),
            fake.sentence(),
            fake.pylist(value_types=[int], variable_nb_elements=True),
            [fake.pylist(value_types=[int], variable_nb_elements=True) for _ in range(random.randint(1, 3))],
        ]
    )


class ProviderRequestFactory(factory.Factory):
    class Meta:
        model = ProviderRequest

    id = factory.Faker("md5")
    endpoint = factory.Faker("random_element", elements=list(ProviderEndpoint))
    payload = None

    class Params:
        chat_completions = factory.Trait(
            endpoint=ProviderEndpoint.CHAT_COMPLETIONS,
            payload=factory.LazyAttribute(
                lambda self: CreateChatCompletionsBody(model="openweight-chat", messages=[{"role": "user", "content": fake.sentence()}])
            ),
        )
        embeddings = factory.Trait(
            endpoint=ProviderEndpoint.EMBEDDINGS,
            payload=factory.LazyAttribute(
                lambda self: CreateEmbeddingsBody(
                    model="openweight-embeddings",
                    input=_random_embeddings_input(),
                    dimensions=1536,
                    encoding_format="float",
                )
            ),
        )
        models = factory.Trait(endpoint=ProviderEndpoint.MODELS)
        responses = factory.Trait(
            endpoint=ProviderEndpoint.RESPONSES,
            payload=factory.LazyAttribute(
                lambda self: CreateResponsesBody(model="openweight-chat", input=[{"role": "user", "content": fake.sentence()}])
            ),
        )
        rerank = factory.Trait(
            endpoint=ProviderEndpoint.RERANK,
            payload=factory.LazyAttribute(
                lambda self: CreateRerankBody(
                    model="openweight-rerank",
                    query=fake.sentence(),
                    documents=fake.sentences(nb=3),
                    top_n=2,
                )
            ),
        )


class ProviderEmbeddingsFormattedResponseFactory(factory.Factory):
    class Meta:
        model = ProviderResponse

    dimensions = factory.Faker("random_int", min=1, max=1024)

    data = factory.LazyAttribute(
        lambda self: Embeddings(
            id=f"request-{fake.uuid4().replace('-', '')}",
            model="openweight-embeddings",
            data=[
                Embedding(
                    embedding=[fake.pyfloat(min_value=-1, max_value=1, right_digits=6) for _ in range(self.dimensions)],
                    index=0,
                    object="embedding",
                )
            ],
        )
    )


class ProviderModelResponseFactory(factory.Factory):
    class Meta:
        model = ProviderModel

    id = factory.Faker("bothify", text="model-????-####")
    created = factory.Faker("unix_time")
    owned_by = factory.Faker("company")
    max_context_length = factory.Faker("random_int", min=64000, max=245600)
    aliases = factory.LazyFunction(lambda: [fake.bothify(text="model-????-latest")])
    type = factory.Faker("random_element", elements=list(RouterType))


class ProviderModelsFormattedResponseFactory(factory.Factory):
    class Meta:
        model = ProviderResponse
        exclude = ["count"]

    count: int = 1

    data = factory.LazyAttribute(lambda self: ProviderModels(data=[ProviderModelResponseFactory() for _ in range(self.count)]))


class ProviderRerankFormattedResponseFactory(factory.Factory):
    class Meta:
        model = ProviderResponse

    data = factory.LazyAttribute(
        lambda self: Rerank(
            id=f"request-{fake.uuid4().replace('-', '')}",
            model="openweight-rerank",
            results=[
                RerankResult(index=index, relevance_score=score)
                for index, score in zip(
                    fake.pylist(value_types=[int], variable_nb_elements=True), fake.pylist(value_types=[float], variable_nb_elements=True)
                )
            ],
        )
    )
