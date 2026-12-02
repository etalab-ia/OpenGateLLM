import factory
from faker import Faker

fake = Faker()


# Response factories
class EdenaiModelResponseFactory(factory.DictFactory):
    class Meta:
        exclude = ["model_id"]

    _status_code = 200

    # parameters
    model_id = factory.Faker("bothify", text="model-????-####")

    # body
    id = factory.LazyAttribute(lambda self: self.model_id)
    object = "model"
    created = factory.LazyFunction(lambda: int(fake.unix_time()))
    owned_by = factory.Faker("bothify", text="provider-????")
    mode = "chat"
    context_length = factory.Faker("random_int", min=8192, max=1000000)
    max_input_tokens = factory.Faker("random_int", min=8192, max=1000000)
    max_output_tokens = factory.Faker("random_int", min=1024, max=128000)


class EdenaiModelsResponseFactory(factory.DictFactory):
    class Meta:
        exclude = ["count"]

    _status_code = 200

    # parameters
    count: int = 1

    # body
    object = "list"
    data = factory.LazyAttribute(lambda self: [EdenaiModelResponseFactory() for _ in range(self.count)])
