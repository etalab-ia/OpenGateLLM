from unittest.mock import create_autospec

import pytest

from api.domain.provider import ProviderAuthorization, ProviderRepository
from api.domain.provider.errors import ProviderNotFoundError, UserCannotReadProviderError
from api.tests.unit.use_case.factories import ProviderFactory
from api.use_cases.admin.providers._getoneproviderusecase import GetOneProviderCommand, GetOneProviderUseCase, GetOneProviderUseCaseSuccess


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
def use_case(provider_repository, provider_authorization):
    return GetOneProviderUseCase(provider_repository=provider_repository, provider_authorization=provider_authorization)


@pytest.fixture
def sample_provider():
    return ProviderFactory(id=42, router_id=7, user_id=1)


class TestGetOneProviderUseCase:
    @pytest.mark.asyncio
    async def test_should_return_the_provider_when_it_exists(self, use_case, provider_repository, sample_provider):
        # Arrange
        provider_repository.get_one_provider.return_value = sample_provider

        # Act
        result = await use_case.execute(command=GetOneProviderCommand(authenticated_user_id=3, provider_id=42, router_id=None))

        # Assert
        assert result == GetOneProviderUseCaseSuccess(provider=sample_provider)
        provider_repository.get_one_provider.assert_called_once_with(42)

    @pytest.mark.asyncio
    async def test_should_return_provider_not_found_error_when_the_provider_does_not_exist(self, use_case, provider_repository):
        # Arrange
        provider_repository.get_one_provider.return_value = ProviderNotFoundError(id=99)

        # Act
        result = await use_case.execute(command=GetOneProviderCommand(authenticated_user_id=3, provider_id=99, router_id=None))

        # Assert
        assert result == ProviderNotFoundError(id=99)

    @pytest.mark.asyncio
    async def test_should_return_the_provider_when_it_belongs_to_the_router_of_the_command(self, use_case, provider_repository, sample_provider):
        # Arrange
        provider_repository.get_one_provider.return_value = sample_provider

        # Act
        result = await use_case.execute(command=GetOneProviderCommand(authenticated_user_id=3, provider_id=42, router_id=7))

        # Assert
        assert result == GetOneProviderUseCaseSuccess(provider=sample_provider)

    @pytest.mark.asyncio
    async def test_should_return_provider_not_found_error_when_the_provider_belongs_to_another_router(
        self, use_case, provider_repository, sample_provider
    ):
        # Arrange
        provider_repository.get_one_provider.return_value = sample_provider

        # Act
        result = await use_case.execute(command=GetOneProviderCommand(authenticated_user_id=3, provider_id=42, router_id=8))

        # Assert
        assert result == ProviderNotFoundError(id=42)

    @pytest.mark.asyncio
    async def test_should_refuse_the_read_when_the_user_cannot_read_providers(self, use_case, provider_repository, provider_authorization):
        # Arrange
        provider_authorization.can_read_provider.return_value = False

        # Act
        result = await use_case.execute(command=GetOneProviderCommand(authenticated_user_id=3, provider_id=42, router_id=7))

        # Assert
        assert result == UserCannotReadProviderError(user_id=3)
        provider_authorization.can_read_provider.assert_awaited_once_with(user_id=3)
        provider_repository.get_one_provider.assert_not_called()
