from unittest.mock import create_autospec

import pytest

from api.domain.model.errors import InconsistentModelMaxContextLengthError, InconsistentModelQosLimitError, InconsistentModelVectorSizeError
from api.domain.provider import ProviderAuthorization, ProviderRepository
from api.domain.provider.entities import HostingZone, KeyChange, ProviderCapabilities, ProviderType, QosLimit
from api.domain.provider.errors import (
    InvalidProviderTypeError,
    ProviderAlreadyExistsError,
    ProviderNotFoundError,
    ProviderNotReachableError,
    UserCannotUpdateProviderError,
)
from api.domain.router import RouterRepository
from api.domain.router.entities import RouterType
from api.domain.router.errors import RouterNotFoundError
from api.tests.unit.use_case.factories import ProviderFactory, RouterFactory
from api.use_cases.admin.providers._updateproviderusecase import (
    UpdateProviderCommand,
    UpdateProviderUseCase,
    UpdateProviderUseCaseSuccess,
)
from api.use_cases.services import ProviderCapabilitiesProbe


def stub_locked_routers(router_repository, *routers) -> None:
    routers_by_id = {router.id: router for router in routers}
    router_repository.lock_and_get_router_by_id.side_effect = lambda router_id: routers_by_id.get(router_id, RouterNotFoundError(id=router_id))


@pytest.fixture
def router_repository():
    repository = create_autospec(RouterRepository, instance=True, spec_set=True)
    stub_locked_routers(repository, RouterFactory(id=1, type=RouterType.TEXT_GENERATION))
    return repository


@pytest.fixture
def provider_repository():
    return create_autospec(ProviderRepository, instance=True, spec_set=True)


@pytest.fixture
def provider_authorization():
    authorization = create_autospec(ProviderAuthorization, instance=True, spec_set=True)
    authorization.can_read_provider.return_value = True
    authorization.can_update_provider.return_value = True
    return authorization


@pytest.fixture
def provider_capabilities_probe():
    return create_autospec(ProviderCapabilitiesProbe, instance=True, spec_set=True)


@pytest.fixture
def use_case(router_repository, provider_repository, provider_authorization, provider_capabilities_probe):
    return UpdateProviderUseCase(
        router_repository=router_repository,
        provider_repository=provider_repository,
        provider_authorization=provider_authorization,
        provider_capabilities_probe=provider_capabilities_probe,
    )


@pytest.fixture
def sample_provider():
    return ProviderFactory(id=10, router_id=1, user_id=1, type=ProviderType.VLLM, timeout=30)


def full_command(provider, **overrides) -> UpdateProviderCommand:
    """Command replacing every persisted field with the current provider values, unless overridden."""
    command = UpdateProviderCommand(
        authenticated_user_id=3,
        provider_id=provider.id,
        router_id=provider.router_id,
        timeout=provider.timeout,
        model_hosting_zone=provider.model_hosting_zone,
        model_total_params=provider.model_total_params,
        model_active_params=provider.model_active_params,
        qos_limit=provider.qos_limit,
        key_change=KeyChange.unchanged(),
        current_router_id=None,
    )
    for field, value in overrides.items():
        setattr(command, field, value)
    return command


def provider_after_command(provider, command: UpdateProviderCommand):
    """Provider state the use case persists for a full-replacement command."""
    return (
        provider.with_router_id(command.router_id)
        .with_timeout(command.timeout)
        .with_model_hosting_zone(command.model_hosting_zone)
        .with_model_total_params(command.model_total_params)
        .with_model_active_params(command.model_active_params)
        .with_qos_limit(command.qos_limit)
        .with_key(command.key_change.resulting_key(provider.key))
    )


@pytest.fixture
def unchanged_command(sample_provider):
    """Command replaying the current provider state: a full payload that changes nothing."""
    return full_command(sample_provider)


class TestUpdateProviderUseCase:
    @pytest.mark.asyncio
    async def test_should_return_provider_not_found_error_when_provider_does_not_exist(
        self,
        use_case,
        provider_repository,
        router_repository,
        unchanged_command,
    ):
        # Arrange
        provider_repository.get_one_provider.return_value = ProviderNotFoundError(id=10)

        # Act
        result = await use_case.execute(command=unchanged_command)

        # Assert
        assert isinstance(result, ProviderNotFoundError)
        assert result.id == 10
        router_repository.lock_and_get_router_by_id.assert_not_called()
        provider_repository.update_provider.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_return_provider_not_found_error_without_locking_when_the_provider_belongs_to_another_router(
        self, use_case, provider_repository, router_repository, sample_provider
    ):
        # Arrange
        provider_repository.get_one_provider.return_value = sample_provider

        # Act
        result = await use_case.execute(command=full_command(sample_provider, router_id=2, current_router_id=2))

        # Assert
        assert result == ProviderNotFoundError(id=sample_provider.id)
        router_repository.lock_and_get_router_by_id.assert_not_called()
        provider_repository.update_provider.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_return_router_not_found_error_when_new_router_does_not_exist(
        self,
        use_case,
        provider_repository,
        router_repository,
        sample_provider,
    ):
        # Arrange
        provider_repository.get_one_provider.return_value = sample_provider

        # Act
        result = await use_case.execute(command=full_command(sample_provider, router_id=99))

        # Assert
        assert isinstance(result, RouterNotFoundError)
        assert result.id == 99
        provider_repository.update_provider.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_return_invalid_provider_type_error_when_type_not_compatible_with_new_router(
        self,
        use_case,
        provider_repository,
        router_repository,
    ):
        # Arrange
        provider = ProviderFactory(id=10, router_id=1, user_id=1, type=ProviderType.OPENAI, timeout=30)
        new_router = RouterFactory(id=2, type=RouterType.TEXT_CLASSIFICATION, providers=[])
        provider_repository.get_one_provider.return_value = provider
        stub_locked_routers(router_repository, RouterFactory(id=1), new_router)

        # Act
        result = await use_case.execute(command=full_command(provider, router_id=2))

        # Assert
        assert isinstance(result, InvalidProviderTypeError)
        assert result.provider_type == ProviderType.OPENAI.value
        assert result.router_type == RouterType.TEXT_CLASSIFICATION.value
        provider_repository.update_provider.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_return_inconsistent_vector_size_error_when_new_router_provider_has_a_different_vector_size(
        self, use_case, provider_repository, router_repository
    ):
        # Arrange

        provider = ProviderFactory(id=10, router_id=1, user_id=1, type=ProviderType.TEI, vector_size=768)
        new_router = RouterFactory(
            id=2, name="other-router", type=RouterType.TEXT_EMBEDDINGS_INFERENCE, providers=[ProviderFactory(id=20, router_id=2, vector_size=384)]
        )
        provider_repository.get_one_provider.return_value = provider
        stub_locked_routers(router_repository, RouterFactory(id=1), new_router)

        # Act
        result = await use_case.execute(command=full_command(provider, router_id=2))

        # Assert
        assert isinstance(result, InconsistentModelVectorSizeError)
        assert result.actual_vector_size == 768
        assert result.expected_vector_size == 384
        assert result.router_name == new_router.name
        provider_repository.update_provider.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_return_inconsistent_max_context_length_error_when_new_router_provider_has_a_different_max_context_length(
        self, use_case, provider_repository, router_repository
    ):
        # Arrange

        provider = ProviderFactory(id=10, router_id=1, user_id=1, type=ProviderType.VLLM, max_context_length=4096)
        new_router = RouterFactory(
            id=2, name="other-router", type=RouterType.TEXT_GENERATION, providers=[ProviderFactory(id=20, router_id=2, max_context_length=8192)]
        )
        provider_repository.get_one_provider.return_value = provider
        stub_locked_routers(router_repository, RouterFactory(id=1), new_router)

        # Act
        result = await use_case.execute(command=full_command(provider, router_id=2))

        # Assert
        assert isinstance(result, InconsistentModelMaxContextLengthError)
        assert result.actual_max_context_length == 4096
        assert result.expected_max_context_length == 8192
        assert result.router_name == new_router.name
        provider_repository.update_provider.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_not_call_update_provider_when_no_fields_are_changed(
        self, use_case, provider_repository, sample_provider, unchanged_command
    ):
        # Arrange
        provider_repository.get_one_provider.return_value = sample_provider

        # Act
        result = await use_case.execute(command=unchanged_command)

        # Assert
        assert isinstance(result, UpdateProviderUseCaseSuccess)
        assert result.provider == sample_provider
        provider_repository.update_provider.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_replace_every_persisted_field_with_the_command_values(
        self, use_case, provider_repository, router_repository, sample_provider
    ):
        # Arrange
        command = full_command(
            sample_provider,
            timeout=60,
            model_hosting_zone=HostingZone.FRA,
            model_total_params=70,
            model_active_params=7,
            qos_limit=QosLimit(8),
        )
        updated_provider = provider_after_command(sample_provider, command)

        provider_repository.get_one_provider.return_value = sample_provider
        provider_repository.update_provider.return_value = updated_provider

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert isinstance(result, UpdateProviderUseCaseSuccess)
        assert result.provider == updated_provider
        provider_repository.update_provider.assert_called_once_with(updated_provider)
        router_repository.lock_and_get_router_by_id.assert_awaited_once_with(router_id=1)

    @pytest.mark.asyncio
    async def test_should_return_updated_provider_when_router_is_changed_and_has_provider(
        self, use_case, provider_repository, router_repository, sample_provider
    ):
        # Arrange
        new_router = RouterFactory(id=2, type=RouterType.TEXT_GENERATION, providers=[ProviderFactory(id=20, router_id=2)])
        command = full_command(sample_provider, router_id=new_router.id)
        updated_provider = provider_after_command(sample_provider, command)

        provider_repository.get_one_provider.return_value = sample_provider
        stub_locked_routers(router_repository, RouterFactory(id=1), new_router)
        provider_repository.update_provider.return_value = updated_provider

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert isinstance(result, UpdateProviderUseCaseSuccess)
        assert result.provider == updated_provider
        provider_repository.update_provider.assert_called_once_with(updated_provider)

    @pytest.mark.asyncio
    async def test_should_return_updated_provider_when_router_is_changed_and_has_no_provider(
        self, use_case, provider_repository, router_repository, sample_provider
    ):
        # Arrange
        new_router = RouterFactory(id=2, type=RouterType.TEXT_GENERATION, providers=[])
        command = full_command(sample_provider, router_id=new_router.id)
        updated_provider = provider_after_command(sample_provider, command)

        provider_repository.get_one_provider.return_value = sample_provider
        stub_locked_routers(router_repository, RouterFactory(id=1), new_router)
        provider_repository.update_provider.return_value = updated_provider

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert isinstance(result, UpdateProviderUseCaseSuccess)
        assert result.provider == updated_provider
        provider_repository.update_provider.assert_called_once_with(updated_provider)

    @pytest.mark.asyncio
    async def test_should_propagate_provider_already_exists_error_from_repository(self, use_case, provider_repository, sample_provider):
        # Arrange
        provider_repository.get_one_provider.return_value = sample_provider
        provider_repository.update_provider.return_value = ProviderAlreadyExistsError(
            model_name=sample_provider.model_name, url=sample_provider.url, router_id=sample_provider.router_id
        )

        # Act
        result = await use_case.execute(command=full_command(sample_provider, timeout=60))

        # Assert
        assert isinstance(result, ProviderAlreadyExistsError)
        assert result.model_name == sample_provider.model_name
        assert result.url == sample_provider.url
        assert result.router_id == sample_provider.router_id

    @pytest.mark.asyncio
    async def test_should_return_updated_provider_when_model_hosting_zone_is_changed(
        self, use_case, provider_repository, router_repository, sample_provider
    ):
        # Arrange
        new_zone = HostingZone.FRA
        command = full_command(sample_provider, model_hosting_zone=new_zone)
        updated_provider = provider_after_command(sample_provider, command)

        provider_repository.get_one_provider.return_value = sample_provider
        provider_repository.update_provider.return_value = updated_provider

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert isinstance(result, UpdateProviderUseCaseSuccess)
        assert result.provider == updated_provider
        provider_repository.update_provider.assert_called_once_with(updated_provider)
        router_repository.lock_and_get_router_by_id.assert_awaited_once_with(router_id=1)

    @pytest.mark.asyncio
    async def test_should_return_updated_provider_when_model_total_params_is_changed(
        self, use_case, provider_repository, router_repository, sample_provider
    ):
        # Arrange
        command = full_command(
            sample_provider,
            model_total_params=7,
            model_active_params=3,
        )
        updated_provider = provider_after_command(sample_provider, command)

        provider_repository.get_one_provider.return_value = sample_provider
        provider_repository.update_provider.return_value = updated_provider

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert isinstance(result, UpdateProviderUseCaseSuccess)
        assert result.provider == updated_provider
        provider_repository.update_provider.assert_called_once_with(updated_provider)
        router_repository.lock_and_get_router_by_id.assert_awaited_once_with(router_id=1)

    @pytest.mark.asyncio
    async def test_should_return_updated_provider_when_router_is_changed(self, use_case, provider_repository, router_repository, sample_provider):
        # Arrange
        new_router = RouterFactory(id=2, type=RouterType.TEXT_GENERATION, providers=[ProviderFactory(id=20, router_id=2)])
        command = full_command(sample_provider, router_id=new_router.id)
        updated_provider = provider_after_command(sample_provider, command)

        provider_repository.get_one_provider.return_value = sample_provider
        stub_locked_routers(router_repository, RouterFactory(id=1), new_router)
        provider_repository.update_provider.return_value = updated_provider

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert isinstance(result, UpdateProviderUseCaseSuccess)
        assert result.provider == updated_provider
        provider_repository.update_provider.assert_called_once_with(updated_provider)
        router_repository.lock_and_get_router_by_id.assert_awaited_once_with(router_id=2)

    @pytest.mark.asyncio
    async def test_should_return_inconsistent_qos_limit_error_when_the_update_removes_the_limit_of_one_of_several_open_providers(
        self, use_case, provider_repository, router_repository
    ):
        # Arrange
        provider = ProviderFactory(id=10, router_id=1, qos_limit=5)
        provider_repository.get_one_provider.return_value = provider
        stub_locked_routers(
            router_repository, RouterFactory(id=1, name="my-router", providers=[provider, ProviderFactory(id=20, router_id=1, qos_limit=5)])
        )

        # Act
        result = await use_case.execute(command=full_command(provider, qos_limit=QosLimit(None)))

        # Assert
        assert result == InconsistentModelQosLimitError(router_id=1, router_name="my-router")
        provider_repository.update_provider.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_accept_an_unchanged_provider_when_its_router_already_mixes_qos_limits(
        self, use_case, provider_repository, router_repository
    ):
        # Arrange
        provider = ProviderFactory(id=10, router_id=1, qos_limit=5)
        provider_repository.get_one_provider.return_value = provider
        stub_locked_routers(router_repository, RouterFactory(id=1, providers=[provider, ProviderFactory(id=20, router_id=1, qos_limit=None)]))

        # Act
        result = await use_case.execute(command=full_command(provider))

        # Assert
        assert result == UpdateProviderUseCaseSuccess(provider)
        provider_repository.update_provider.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_accept_closing_a_provider_when_its_router_already_mixes_qos_limits(self, use_case, provider_repository, router_repository):
        # Arrange
        provider = ProviderFactory(id=10, router_id=1, qos_limit=5)
        command = full_command(provider, qos_limit=QosLimit(0))
        closed_provider = provider_after_command(provider, command)
        provider_repository.get_one_provider.return_value = provider
        router = RouterFactory(
            id=1, providers=[provider, ProviderFactory(id=20, router_id=1, qos_limit=5), ProviderFactory(id=30, router_id=1, qos_limit=None)]
        )
        stub_locked_routers(router_repository, router)
        provider_repository.update_provider.return_value = closed_provider

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result == UpdateProviderUseCaseSuccess(provider=closed_provider)
        provider_repository.update_provider.assert_called_once_with(closed_provider)

    @pytest.mark.asyncio
    async def test_should_return_inconsistent_qos_limit_error_when_a_provider_with_a_limit_moves_to_a_router_whose_providers_have_none(
        self, use_case, provider_repository, router_repository
    ):
        # Arrange
        provider = ProviderFactory(id=10, router_id=1, type=ProviderType.VLLM, qos_limit=5)
        new_router = RouterFactory(id=2, type=RouterType.TEXT_GENERATION, providers=[ProviderFactory(id=20, router_id=2, qos_limit=None)])
        stub_locked_routers(router_repository, RouterFactory(id=1), new_router)
        provider_repository.get_one_provider.return_value = provider

        # Act
        result = await use_case.execute(command=full_command(provider, router_id=2))

        # Assert
        assert result == InconsistentModelQosLimitError(router_id=2, router_name=new_router.name)
        provider_repository.update_provider.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_refuse_the_update_when_the_user_cannot_update_the_router_of_the_provider(
        self, use_case, provider_repository, router_repository, provider_authorization, sample_provider
    ):
        # Arrange
        provider_repository.get_one_provider.return_value = sample_provider
        provider_authorization.can_update_provider.return_value = False

        # Act
        result = await use_case.execute(command=full_command(sample_provider, timeout=60, current_router_id=1))

        # Assert
        assert result == UserCannotUpdateProviderError(user_id=3)
        provider_authorization.can_update_provider.assert_awaited_once_with(user_id=3, router_id=1)
        router_repository.lock_and_get_router_by_id.assert_not_called()
        provider_repository.update_provider.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_refuse_the_move_when_the_user_cannot_update_the_target_router(
        self, use_case, provider_repository, router_repository, provider_authorization, sample_provider
    ):
        # Arrange
        provider_repository.get_one_provider.return_value = sample_provider
        provider_authorization.can_update_provider.side_effect = lambda user_id, router_id: router_id == 1

        # Act
        result = await use_case.execute(command=full_command(sample_provider, router_id=2))

        # Assert
        assert result == UserCannotUpdateProviderError(user_id=3)
        provider_authorization.can_update_provider.assert_awaited_with(user_id=3, router_id=2)
        router_repository.lock_and_get_router_by_id.assert_not_called()
        provider_repository.update_provider.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_keep_the_stored_key_without_probing_when_the_command_keeps_it(
        self, use_case, provider_repository, provider_capabilities_probe
    ):
        # Arrange
        provider = ProviderFactory(id=10, router_id=1, user_id=1, type=ProviderType.VLLM, key="stored-key", timeout=30)
        provider_repository.get_one_provider.return_value = provider
        provider_repository.update_provider.side_effect = lambda updated_provider: updated_provider

        # Act
        result = await use_case.execute(command=full_command(provider, timeout=60, key_change=KeyChange.unchanged()))

        # Assert
        assert isinstance(result, UpdateProviderUseCaseSuccess)
        assert provider_repository.update_provider.call_args.args[0].key == "stored-key"
        provider_capabilities_probe.get_capabilities.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_not_probe_nor_write_when_the_command_sets_the_stored_key_again(
        self, use_case, provider_repository, provider_capabilities_probe
    ):
        # Arrange
        provider = ProviderFactory(id=10, router_id=1, user_id=1, type=ProviderType.VLLM, key="stored-key")
        provider_repository.get_one_provider.return_value = provider

        # Act
        result = await use_case.execute(command=full_command(provider, key_change=KeyChange.replaced_by("stored-key")))

        # Assert
        assert result == UpdateProviderUseCaseSuccess(provider)
        provider_capabilities_probe.get_capabilities.assert_not_called()
        provider_repository.update_provider.assert_not_called()

    @pytest.mark.parametrize(("key_change", "new_key"), [(KeyChange.replaced_by("new-key"), "new-key"), (KeyChange.removed(), None)])
    @pytest.mark.asyncio
    async def test_should_probe_the_provider_with_the_new_key_then_write_it_when_the_key_changes(
        self, use_case, provider_repository, router_repository, provider_capabilities_probe, key_change, new_key
    ):
        # Arrange
        provider = ProviderFactory(
            id=10, router_id=1, user_id=1, type=ProviderType.VLLM, key="stored-key", timeout=30, max_context_length=4096, vector_size=None
        )
        provider_repository.get_one_provider.return_value = provider
        provider_repository.update_provider.side_effect = lambda updated_provider: updated_provider
        stub_locked_routers(router_repository, RouterFactory(id=1, type=RouterType.TEXT_GENERATION, providers=[provider]))
        provider_capabilities_probe.get_capabilities.return_value = ProviderCapabilities(max_context_length=4096, vector_size=None)

        # Act
        result = await use_case.execute(command=full_command(provider, key_change=key_change))

        # Assert
        assert isinstance(result, UpdateProviderUseCaseSuccess)
        provider_capabilities_probe.get_capabilities.assert_awaited_once_with(
            router_type=RouterType.TEXT_GENERATION,
            provider_type=ProviderType.VLLM,
            url=provider.url,
            key=new_key,
            timeout=30,
            model_name=provider.model_name,
        )
        assert provider_repository.update_provider.call_args.args[0].key == new_key

    @pytest.mark.asyncio
    async def test_should_return_the_probe_error_without_writing_when_the_provider_refuses_the_new_key(
        self, use_case, provider_repository, router_repository, provider_capabilities_probe
    ):
        # Arrange
        provider = ProviderFactory(id=10, router_id=1, user_id=1, type=ProviderType.VLLM, key="stored-key")
        provider_repository.get_one_provider.return_value = provider
        stub_locked_routers(router_repository, RouterFactory(id=1, type=RouterType.TEXT_GENERATION, providers=[provider]))
        probe_error = ProviderNotReachableError(model_name=provider.model_name, status_code=401, detail="invalid key")
        provider_capabilities_probe.get_capabilities.return_value = probe_error

        # Act
        result = await use_case.execute(command=full_command(provider, key_change=KeyChange.replaced_by("refused-key")))

        # Assert
        assert result == probe_error
        provider_repository.update_provider.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_refuse_the_new_key_without_writing_when_the_probed_capabilities_differ_from_the_stored_ones(
        self, use_case, provider_repository, router_repository, provider_capabilities_probe
    ):
        # Arrange
        provider = ProviderFactory(id=10, router_id=1, user_id=1, type=ProviderType.VLLM, key="stored-key", max_context_length=4096)
        router = RouterFactory(id=1, type=RouterType.TEXT_GENERATION, providers=[provider])
        provider_repository.get_one_provider.return_value = provider
        stub_locked_routers(router_repository, router)
        provider_capabilities_probe.get_capabilities.return_value = ProviderCapabilities(max_context_length=8192, vector_size=None)

        # Act
        result = await use_case.execute(command=full_command(provider, key_change=KeyChange.replaced_by("new-key")))

        # Assert
        assert result == InconsistentModelMaxContextLengthError(
            expected_max_context_length=4096, actual_max_context_length=8192, router_name=router.name
        )
        provider_repository.update_provider.assert_not_called()
