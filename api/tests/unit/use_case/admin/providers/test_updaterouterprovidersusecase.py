from unittest.mock import create_autospec

import pytest

from api.domain.model.errors import InconsistentModelMaxContextLengthError, InconsistentModelQosLimitError
from api.domain.provider import ProviderAuthorization, ProviderRepository
from api.domain.provider.entities import HostingZone, KeyChange, ProviderCapabilities, ProviderType, ProviderUpdateRejectionField, QosLimit
from api.domain.provider.errors import (
    ProviderAlreadyExistsError,
    ProviderNotFoundError,
    ProviderNotReachableError,
    ProvidersUpdateRejectedError,
    ProviderUpdateRejection,
    UserCannotUpdateProviderError,
)
from api.domain.router import RouterRepository
from api.domain.router.entities import RouterType
from api.domain.router.errors import RouterNotFoundError
from api.tests.unit.use_case.factories import ProviderFactory, RouterFactory
from api.use_cases.admin.providers import (
    ProviderUpdate,
    UpdateRouterProvidersCommand,
    UpdateRouterProvidersUseCase,
    UpdateRouterProvidersUseCaseSuccess,
)
from api.use_cases.services import ProviderCapabilitiesProbe

ROUTER_ID = 1


@pytest.fixture
def first_provider():
    return ProviderFactory(id=10, router_id=ROUTER_ID, type=ProviderType.VLLM, key="first-key", max_context_length=4096)


@pytest.fixture
def second_provider():
    return ProviderFactory(id=11, router_id=ROUTER_ID, type=ProviderType.VLLM, key="second-key", max_context_length=4096)


@pytest.fixture
def router(first_provider, second_provider):
    return RouterFactory(id=ROUTER_ID, type=RouterType.TEXT_GENERATION, providers=[first_provider, second_provider])


@pytest.fixture
def mock_router_repository(router):
    repository = create_autospec(RouterRepository, instance=True, spec_set=True)
    repository.lock_and_get_router_by_id.return_value = router
    return repository


@pytest.fixture
def mock_provider_repository():
    repository = create_autospec(ProviderRepository, instance=True, spec_set=True)
    repository.update_provider.side_effect = lambda provider: provider
    return repository


@pytest.fixture
def mock_provider_authorization():
    authorization = create_autospec(ProviderAuthorization, instance=True, spec_set=True)
    authorization.can_update_provider.return_value = True
    return authorization


@pytest.fixture
def mock_provider_capabilities_probe():
    return create_autospec(ProviderCapabilitiesProbe, instance=True, spec_set=True)


@pytest.fixture
def use_case(mock_router_repository, mock_provider_repository, mock_provider_authorization, mock_provider_capabilities_probe):
    return UpdateRouterProvidersUseCase(
        router_repository=mock_router_repository,
        provider_repository=mock_provider_repository,
        provider_authorization=mock_provider_authorization,
        provider_capabilities_probe=mock_provider_capabilities_probe,
    )


def provider_update(provider, **overrides) -> ProviderUpdate:
    """An update replaying the current provider state, unless overridden."""
    update = ProviderUpdate(
        provider_id=provider.id,
        timeout=provider.timeout,
        model_hosting_zone=provider.model_hosting_zone,
        model_total_params=provider.model_total_params,
        model_active_params=provider.model_active_params,
        qos_limit=provider.qos_limit,
        key_change=KeyChange.unchanged(),
    )
    for field, value in overrides.items():
        setattr(update, field, value)
    return update


def command(*provider_updates: ProviderUpdate) -> UpdateRouterProvidersCommand:
    return UpdateRouterProvidersCommand(authenticated_user_id=3, router_id=ROUTER_ID, provider_updates=list(provider_updates))


class TestUpdateRouterProvidersUseCase:
    @pytest.mark.asyncio
    async def test_should_write_every_changed_provider_and_return_the_router_when_all_are_valid(
        self, use_case, mock_provider_repository, router, first_provider, second_provider
    ):
        # Act
        result = await use_case.execute(
            command(
                provider_update(first_provider, timeout=120),
                provider_update(second_provider, model_hosting_zone=HostingZone.FRA),
            )
        )

        # Assert
        assert result == UpdateRouterProvidersUseCaseSuccess(
            router=router.with_updated_providers([first_provider.with_timeout(120), second_provider.with_model_hosting_zone(HostingZone.FRA)])
        )
        assert mock_provider_repository.update_provider.await_count == 2

    @pytest.mark.asyncio
    async def test_should_leave_unchanged_a_provider_when_it_is_left_out_of_the_command(
        self, use_case, mock_provider_repository, first_provider, second_provider
    ):
        # Act
        result = await use_case.execute(command(provider_update(first_provider, timeout=120)))

        # Assert
        assert isinstance(result, UpdateRouterProvidersUseCaseSuccess)
        mock_provider_repository.update_provider.assert_awaited_once()
        assert mock_provider_repository.update_provider.await_args.args[0].id == first_provider.id
        assert result.router.providers.get_provider(second_provider.id) == second_provider

    @pytest.mark.asyncio
    async def test_should_write_nothing_when_no_provider_changes(self, use_case, mock_provider_repository, first_provider):
        # Act
        result = await use_case.execute(command(provider_update(first_provider)))

        # Assert
        assert isinstance(result, UpdateRouterProvidersUseCaseSuccess)
        mock_provider_repository.update_provider.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_user_cannot_update_provider_error_when_the_user_may_not_update_the_providers_of_the_router(
        self, use_case, mock_provider_authorization, mock_router_repository, first_provider
    ):
        # Arrange
        mock_provider_authorization.can_update_provider.return_value = False

        # Act
        result = await use_case.execute(command(provider_update(first_provider, timeout=120)))

        # Assert
        assert result == UserCannotUpdateProviderError(user_id=3)
        mock_provider_authorization.can_update_provider.assert_awaited_once_with(user_id=3, router_id=ROUTER_ID)
        mock_router_repository.lock_and_get_router_by_id.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_router_not_found_error_when_the_router_does_not_exist(self, use_case, mock_router_repository, first_provider):
        # Arrange
        mock_router_repository.lock_and_get_router_by_id.return_value = RouterNotFoundError(id=ROUTER_ID)

        # Act
        result = await use_case.execute(command(provider_update(first_provider, timeout=120)))

        # Assert
        assert result == RouterNotFoundError(id=ROUTER_ID)

    @pytest.mark.asyncio
    async def test_should_reject_the_provider_and_write_nothing_when_it_is_not_a_provider_of_the_router(
        self, use_case, mock_provider_repository, first_provider
    ):
        # Arrange
        provider_of_another_router = ProviderFactory(id=99, router_id=2)

        # Act
        result = await use_case.execute(command(provider_update(first_provider, timeout=120), provider_update(provider_of_another_router)))

        # Assert
        assert result == ProvidersUpdateRejectedError(
            rejections=[ProviderUpdateRejection(provider_id=99, field=ProviderUpdateRejectionField.ID, cause=ProviderNotFoundError(id=99))]
        )
        mock_provider_repository.update_provider.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_reject_the_provider_and_write_nothing_when_its_qos_limit_mode_differs_from_the_other_providers(
        self, use_case, mock_provider_repository, router, first_provider
    ):
        # Act
        result = await use_case.execute(command(provider_update(first_provider, qos_limit=QosLimit(5))))

        # Assert
        assert result == ProvidersUpdateRejectedError(
            rejections=[
                ProviderUpdateRejection(
                    provider_id=first_provider.id,
                    field=ProviderUpdateRejectionField.QOS_LIMIT,
                    cause=InconsistentModelQosLimitError(router_id=ROUTER_ID, router_name=router.name),
                )
            ]
        )
        mock_provider_repository.update_provider.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_every_rejection_and_write_nothing_when_several_providers_are_refused(
        self, use_case, mock_provider_capabilities_probe, mock_provider_repository, first_provider, second_provider
    ):
        # Arrange
        not_reachable = ProviderNotReachableError(model_name=second_provider.model_name, status_code=401, detail="invalid key")
        mock_provider_capabilities_probe.get_capabilities.return_value = not_reachable

        # Act
        result = await use_case.execute(
            command(
                provider_update(ProviderFactory(id=99, router_id=2)),
                provider_update(first_provider, timeout=120),
                provider_update(second_provider, key_change=KeyChange.replaced_by("bad-key")),
                provider_update(ProviderFactory(id=98, router_id=2)),
            )
        )

        # Assert
        assert result == ProvidersUpdateRejectedError(
            rejections=[
                ProviderUpdateRejection(provider_id=99, field=ProviderUpdateRejectionField.ID, cause=ProviderNotFoundError(id=99)),
                ProviderUpdateRejection(provider_id=98, field=ProviderUpdateRejectionField.ID, cause=ProviderNotFoundError(id=98)),
                ProviderUpdateRejection(provider_id=second_provider.id, field=ProviderUpdateRejectionField.KEY, cause=not_reachable),
            ]
        )
        mock_provider_repository.update_provider.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_reject_only_the_provider_whose_qos_limit_changes_when_another_provider_changes_another_field(
        self, use_case, mock_provider_repository, router, first_provider, second_provider
    ):
        # Act
        result = await use_case.execute(
            command(provider_update(first_provider, qos_limit=QosLimit(5)), provider_update(second_provider, timeout=120))
        )

        # Assert
        assert result == ProvidersUpdateRejectedError(
            rejections=[
                ProviderUpdateRejection(
                    provider_id=first_provider.id,
                    field=ProviderUpdateRejectionField.QOS_LIMIT,
                    cause=InconsistentModelQosLimitError(router_id=ROUTER_ID, router_name=router.name),
                )
            ]
        )
        mock_provider_repository.update_provider.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_switch_the_qos_limit_mode_when_every_provider_switches_at_once(
        self, use_case, mock_provider_repository, first_provider, second_provider
    ):
        # Act
        result = await use_case.execute(
            command(provider_update(first_provider, qos_limit=QosLimit(5)), provider_update(second_provider, qos_limit=QosLimit(3)))
        )

        # Assert
        assert isinstance(result, UpdateRouterProvidersUseCaseSuccess)
        assert [provider.qos_limit for provider in result.router.providers] == [QosLimit(5), QosLimit(3)]

    @pytest.mark.asyncio
    async def test_should_probe_only_the_providers_whose_key_changes(
        self, use_case, mock_provider_capabilities_probe, mock_provider_repository, first_provider, second_provider
    ):
        # Arrange
        mock_provider_capabilities_probe.get_capabilities.return_value = ProviderCapabilities(max_context_length=4096)

        # Act
        result = await use_case.execute(
            command(provider_update(first_provider, key_change=KeyChange.replaced_by("new-key")), provider_update(second_provider, timeout=120))
        )

        # Assert
        assert isinstance(result, UpdateRouterProvidersUseCaseSuccess)
        mock_provider_capabilities_probe.get_capabilities.assert_awaited_once()
        assert mock_provider_capabilities_probe.get_capabilities.await_args.kwargs["key"] == "new-key"
        assert result.router.providers.get_provider(first_provider.id).key == "new-key"

    @pytest.mark.asyncio
    async def test_should_reject_the_provider_and_write_nothing_when_it_refuses_its_new_key(
        self, use_case, mock_provider_capabilities_probe, mock_provider_repository, first_provider, second_provider
    ):
        # Arrange
        not_reachable = ProviderNotReachableError(model_name=second_provider.model_name, status_code=401, detail="invalid key")
        mock_provider_capabilities_probe.get_capabilities.return_value = not_reachable

        # Act
        result = await use_case.execute(
            command(provider_update(first_provider, timeout=120), provider_update(second_provider, key_change=KeyChange.replaced_by("bad-key")))
        )

        # Assert
        assert result == ProvidersUpdateRejectedError(
            rejections=[ProviderUpdateRejection(provider_id=second_provider.id, field=ProviderUpdateRejectionField.KEY, cause=not_reachable)]
        )
        mock_provider_repository.update_provider.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_reject_the_provider_and_write_nothing_when_its_new_key_probes_other_capabilities(
        self, use_case, mock_provider_capabilities_probe, mock_provider_repository, router, first_provider
    ):
        # Arrange
        mock_provider_capabilities_probe.get_capabilities.return_value = ProviderCapabilities(max_context_length=2048)

        # Act
        result = await use_case.execute(command(provider_update(first_provider, key_change=KeyChange.removed())))

        # Assert
        assert result == ProvidersUpdateRejectedError(
            rejections=[
                ProviderUpdateRejection(
                    provider_id=first_provider.id,
                    field=ProviderUpdateRejectionField.KEY,
                    cause=InconsistentModelMaxContextLengthError(
                        expected_max_context_length=4096, actual_max_context_length=2048, router_name=router.name
                    ),
                )
            ]
        )
        mock_provider_repository.update_provider.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_reject_the_provider_when_the_repository_refuses_it(self, use_case, mock_provider_repository, first_provider):
        # Arrange
        already_exists = ProviderAlreadyExistsError(model_name=first_provider.model_name, url=first_provider.url, router_id=ROUTER_ID)
        mock_provider_repository.update_provider.side_effect = None
        mock_provider_repository.update_provider.return_value = already_exists

        # Act
        result = await use_case.execute(command(provider_update(first_provider, timeout=120)))

        # Assert
        assert result == ProvidersUpdateRejectedError(
            rejections=[ProviderUpdateRejection(provider_id=first_provider.id, field=None, cause=already_exists)]
        )
