import random
from unittest.mock import create_autospec

from pydantic import ValidationError
import pytest

from api.domain.provider.entities import (
    KeyChange,
    ProviderEndpoint,
    ProviderLoads,
    ProviderRequest,
    ProviderResponse,
    Providers,
    ProviderType,
    QosLimit,
)
from api.domain.rerank.entities import Rerank
from api.domain.router.entities import RouterType
from api.domain.usage.entities import Usage
from api.tests.unit.use_case.factories import ProviderFactory


class TestProviderKey:
    def test_should_not_appear_in_the_representation(self):
        # Arrange
        provider = ProviderFactory(key="secret-key")

        # Act & Assert
        assert "secret-key" not in repr(provider)


class TestProviderTypeIsCompatibleWith:
    @pytest.mark.parametrize(
        ("router_type", "expected"),
        [
            (RouterType.TEXT_GENERATION, True),
            (RouterType.TEXT_EMBEDDINGS_INFERENCE, False),
            (RouterType.TEXT_CLASSIFICATION, False),
            (RouterType.IMAGE_TO_TEXT, False),
            (RouterType.AUTOMATIC_SPEECH_RECOGNITION, False),
        ],
    )
    def test_should_accept_edenai_only_on_a_text_generation_router(self, router_type, expected):
        # Act & Assert
        assert ProviderType.EDENAI.is_compatible_with(router_type=router_type) is expected


class TestKeyChange:
    @pytest.mark.parametrize(
        ("key_change", "expected_key"),
        [(KeyChange.unchanged(), "stored-key"), (KeyChange.replaced_by("new-key"), "new-key"), (KeyChange.removed(), None)],
    )
    def test_should_leave_change_or_remove_the_stored_key(self, key_change, expected_key):
        # Act & Assert
        assert key_change.resulting_key("stored-key") == expected_key

    def test_should_refuse_a_new_key_when_the_key_is_unchanged(self):
        # Act & Assert
        with pytest.raises(ValidationError):
            KeyChange(is_unchanged=True, new_key="new-key")

    def test_should_not_show_the_new_key_in_the_representation(self):
        # Act & Assert
        assert "new-key" not in repr(KeyChange.replaced_by("new-key"))


class TestQosLimit:
    @pytest.mark.parametrize(
        ("max_concurrent_requests", "is_unlimited", "is_closed"),
        [(None, True, False), (0, False, True), (5, False, False)],
    )
    def test_should_tell_unlimited_closed_and_limited_apart(self, max_concurrent_requests, is_unlimited, is_closed):
        # Arrange
        qos_limit = QosLimit(max_concurrent_requests)

        # Act & Assert
        assert (qos_limit.is_unlimited, qos_limit.is_closed, qos_limit.max_concurrent_requests) == (is_unlimited, is_closed, max_concurrent_requests)

    @pytest.mark.parametrize(("first", "second", "expected"), [(None, None, True), (5, 10, True), (5, None, False), (None, 5, False)])
    def test_should_be_in_the_same_mode_only_when_both_are_limited_or_both_unlimited(self, first, second, expected):
        # Act & Assert
        assert QosLimit(first).has_same_mode_as(QosLimit(second)) is expected

    def test_should_refuse_a_negative_limit(self):
        # Act & Assert
        with pytest.raises(ValidationError):
            QosLimit(-1)


class TestProviderQoSLimit:
    def test_should_replace_qos_limit(self):
        provider = ProviderFactory(qos_limit=None)

        updated_provider = provider.with_qos_limit(QosLimit(4))

        assert updated_provider.qos_limit == QosLimit(4)
        assert provider.qos_limit.is_unlimited


class TestProvidersOpenProviders:
    def test_should_leave_out_a_provider_when_it_is_closed(self):
        # Arrange
        open_provider = ProviderFactory(qos_limit=10)
        providers = Providers([ProviderFactory(qos_limit=0), open_provider])

        # Act & Assert
        assert providers.open_providers == [open_provider]


class TestProvidersLimitedOpenProviders:
    def test_should_leave_out_a_provider_when_it_is_closed_or_unlimited(self):
        # Arrange
        limited_provider = ProviderFactory(qos_limit=10)
        providers = Providers([ProviderFactory(qos_limit=0), ProviderFactory(qos_limit=None), limited_provider])

        # Act & Assert
        assert providers.limited_open_providers == [limited_provider]


class TestProvidersGetProvider:
    def test_should_return_the_provider_when_its_id_is_in_the_collection(self):
        # Arrange
        provider = ProviderFactory(id=2)
        providers = Providers([ProviderFactory(id=1), provider])

        # Act & Assert
        assert providers.get_provider(2) == provider

    def test_should_return_none_when_its_id_is_not_in_the_collection(self):
        # Arrange
        providers = Providers([ProviderFactory(id=1)])

        # Act & Assert
        assert providers.get_provider(2) is None


class TestProvidersWhoseKeyChangesIn:
    def test_should_keep_only_the_providers_whose_key_differs_from_the_stored_one(self):
        # Arrange
        same_key, new_key, removed_key = ProviderFactory(id=1, key="a"), ProviderFactory(id=2, key="b"), ProviderFactory(id=3, key="c")
        providers = Providers([same_key, new_key, removed_key])

        # Act
        providers_with_new_key = providers.whose_key_changes_in([same_key.with_timeout(120), new_key.with_key("new"), removed_key.with_key(None)])

        # Assert
        assert [provider.id for provider in providers_with_new_key] == [2, 3]


class TestProvidersWhoseQosLimitChangesIn:
    def test_should_keep_only_the_providers_whose_qos_limit_differs_from_the_stored_one(self):
        # Arrange
        same_limit, new_limit, removed_limit = (
            ProviderFactory(id=1, qos_limit=5),
            ProviderFactory(id=2, qos_limit=5),
            ProviderFactory(id=3, qos_limit=5),
        )
        providers = Providers([same_limit, new_limit, removed_limit])

        # Act
        providers_with_new_qos_limit = providers.whose_qos_limit_changes_in(
            [same_limit.with_timeout(120), new_limit.with_qos_limit(QosLimit(8)), removed_limit.with_qos_limit(QosLimit(None))]
        )

        # Assert
        assert [provider.id for provider in providers_with_new_qos_limit] == [2, 3]


class TestProvidersWithUpdatedProviders:
    def test_should_replace_the_providers_with_the_same_id_and_keep_the_order_and_the_others(self):
        # Arrange
        first, second, third = ProviderFactory(id=1), ProviderFactory(id=2), ProviderFactory(id=3)
        updated_third, updated_first = third.with_timeout(120), first.with_timeout(60)

        # Act
        providers = Providers([first, second, third]).with_updated_providers([updated_third, updated_first])

        # Assert
        assert list(providers) == [updated_first, second, updated_third]


class TestProvidersAreRankedByLoadRate:
    @pytest.mark.parametrize(
        ("qos_limits", "expected"),
        [([10, 20], True), ([None, None], False), ([10, None], False), ([10, 0], True), ([None, 0], False), ([0], False), ([], False)],
    )
    def test_should_be_true_only_when_there_are_open_providers_and_all_have_a_limit(self, qos_limits, expected):
        # Arrange
        providers = Providers([ProviderFactory(qos_limit=qos_limit) for qos_limit in qos_limits])

        # Act & Assert
        assert providers.are_ranked_by_load_rate is expected


class TestProvidersAreCompatibleWithQosLimit:
    @pytest.mark.parametrize(("existing", "qos_limit"), [([5], None), ([None], 5), ([5, 10], None), ([5, None], 5), ([5, None], None)])
    def test_should_refuse_a_limit_when_it_mixes_open_providers_with_and_without_one(self, existing, qos_limit):
        # Arrange
        providers = Providers([ProviderFactory(qos_limit=limit) for limit in existing])

        # Act & Assert
        assert not providers.are_compatible_with_qos_limit(QosLimit(qos_limit))

    @pytest.mark.parametrize(("existing", "qos_limit"), [([], 5), ([], None), ([5], 10), ([None], None), ([0], None), ([0], 5), ([5, 0], 10)])
    def test_should_accept_a_limit_when_it_matches_the_open_providers(self, existing, qos_limit):
        # Arrange
        providers = Providers([ProviderFactory(qos_limit=limit) for limit in existing])

        # Act & Assert
        assert providers.are_compatible_with_qos_limit(QosLimit(qos_limit))

    def test_should_accept_a_closed_provider_when_the_others_already_mix_their_limits(self):
        # Arrange
        providers = Providers([ProviderFactory(qos_limit=5), ProviderFactory(qos_limit=None)])

        # Act & Assert
        assert providers.are_compatible_with_qos_limit(QosLimit(0))


class TestProviderLoads:
    @pytest.fixture
    def mock_random_generator(self):
        random_generator = create_autospec(random.Random, instance=True, spec_set=True)
        random_generator.random.return_value = 0.5
        return random_generator

    def test_should_put_the_lowest_load_rate_provider_first_when_the_other_one_has_more_free_slots(self, mock_random_generator):
        large_provider = ProviderFactory(id=1, qos_limit=100)
        small_provider = ProviderFactory(id=2, qos_limit=10)
        loads = ProviderLoads(load_by_provider_id={1: 80, 2: 0})

        sorted_providers = loads.sort_by_load_rate([large_provider, small_provider], mock_random_generator)

        assert sorted_providers == [small_provider, large_provider]

    def test_should_put_the_provider_with_more_free_slots_first_when_both_have_the_same_load_rate(self, mock_random_generator):
        small_provider = ProviderFactory(id=1, qos_limit=10)
        large_provider = ProviderFactory(id=2, qos_limit=100)
        loads = ProviderLoads(load_by_provider_id={1: 5, 2: 50})

        sorted_providers = loads.sort_by_load_rate([small_provider, large_provider], mock_random_generator)

        assert sorted_providers == [large_provider, small_provider]

    def test_should_put_the_provider_with_the_lowest_draw_first_when_both_have_the_same_load_rate_and_free_slots(self, mock_random_generator):
        other_provider = ProviderFactory(id=1, qos_limit=5)
        drawn_provider = ProviderFactory(id=2, qos_limit=5)
        loads = ProviderLoads(load_by_provider_id={1: 2, 2: 2})
        mock_random_generator.random.side_effect = [0.9, 0.1]

        sorted_providers = loads.sort_by_load_rate([other_provider, drawn_provider], mock_random_generator)

        assert sorted_providers == [drawn_provider, other_provider]

    def test_should_return_the_load_counted_for_the_provider(self):
        loads = ProviderLoads(load_by_provider_id={1: 3})

        assert loads.load_of(ProviderFactory(id=1)) == 3


class TestProviderRequest:
    def test_should_generate_request_id_when_omitted(self):
        request = ProviderRequest(endpoint=ProviderEndpoint.MODELS)

        assert len(request.id) == 32
        assert request.id != ProviderRequest(endpoint=ProviderEndpoint.MODELS).id

    def test_should_keep_explicit_request_id(self):
        request = ProviderRequest(endpoint=ProviderEndpoint.MODELS, id="req-1")

        assert request.id == "req-1"


class TestProviderResponse:
    def test_should_return_the_usage_the_provider_reported(self):
        response = ProviderResponse(
            data=Rerank.model_validate({"id": "rerank-1", "model": "rerank-router", "results": [], "usage": {"prompt_tokens": 7, "total_tokens": 7}})
        )

        assert response.get_usage().prompt_tokens == 7

    def test_should_return_no_usage_when_the_provider_reported_none(self):
        response = ProviderResponse(data=Rerank.model_validate({"id": "rerank-1", "model": "rerank-router", "results": []}))

        assert response.data.usage.prompt_tokens == 0, "the field still holds its zero default"
        assert response.get_usage() is None

    def test_should_return_no_usage_for_a_text_response(self):
        assert ProviderResponse(text="a transcription").get_usage() is None

    def test_should_replace_the_provider_usage_without_changing_the_original_response(self):
        response = ProviderResponse(
            data=Rerank.model_validate({"id": "rerank-1", "model": "rerank-router", "results": [], "usage": {"prompt_tokens": 7, "total_tokens": 7}})
        )

        enriched = response.with_usage(Usage(prompt_tokens=7, total_tokens=7, cost=0.5))

        assert enriched.data.usage.cost == 0.5
        assert response.data.usage.cost == 0.0

    def test_should_leave_a_text_response_unchanged(self):
        response = ProviderResponse(text="a transcription")

        assert response.with_usage(Usage(cost=0.5)) is response
