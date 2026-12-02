from unittest.mock import create_autospec

import pytest

from api.domain.provider import ProviderRepository
from api.domain.provider.errors import ProviderNotFoundError
from api.tests.unit.use_case.factories import ProviderFactory
from api.use_cases.admin.providers._getoneproviderusecase import GetOneProviderCommand, GetOneProviderUseCase, GetOneProviderUseCaseSuccess


@pytest.fixture
def provider_repository():
    return create_autospec(ProviderRepository, instance=True, spec_set=True)


@pytest.fixture
def use_case(provider_repository):
    return GetOneProviderUseCase(provider_repository=provider_repository)


@pytest.fixture
def sample_provider():
    return ProviderFactory(id=42, router_id=7, user_id=1)


class TestGetOneProviderUseCase:
    @pytest.mark.asyncio
    async def test_should_return_the_provider_when_it_exists(self, use_case, provider_repository, sample_provider):
        # Arrange
        provider_repository.get_one_provider.return_value = sample_provider

        # Act
        result = await use_case.execute(command=GetOneProviderCommand(provider_id=42))

        # Assert
        assert result == GetOneProviderUseCaseSuccess(provider=sample_provider)
        provider_repository.get_one_provider.assert_called_once_with(42)

    @pytest.mark.asyncio
    async def test_should_return_provider_not_found_error_when_the_provider_does_not_exist(self, use_case, provider_repository):
        # Arrange
        provider_repository.get_one_provider.return_value = ProviderNotFoundError(id=99)

        # Act
        result = await use_case.execute(command=GetOneProviderCommand(provider_id=99))

        # Assert
        assert result == ProviderNotFoundError(id=99)

    @pytest.mark.asyncio
    async def test_should_return_the_provider_when_it_belongs_to_the_expected_router(self, use_case, provider_repository, sample_provider):
        # Arrange
        provider_repository.get_one_provider.return_value = sample_provider

        # Act
        result = await use_case.execute(command=GetOneProviderCommand(provider_id=42, expected_router_id=7))

        # Assert
        assert result == GetOneProviderUseCaseSuccess(provider=sample_provider)

    @pytest.mark.asyncio
    async def test_should_return_provider_not_found_error_when_the_provider_belongs_to_another_router(
        self, use_case, provider_repository, sample_provider
    ):
        # Arrange
        provider_repository.get_one_provider.return_value = sample_provider

        # Act
        result = await use_case.execute(command=GetOneProviderCommand(provider_id=42, expected_router_id=8))

        # Assert
        assert result == ProviderNotFoundError(id=42)
