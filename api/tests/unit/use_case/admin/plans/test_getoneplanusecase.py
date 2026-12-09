from unittest.mock import create_autospec

import pytest

from api.domain.plan import PlanAuthorization, PlanRepository
from api.domain.plan.entities import Plan, PlanPolicy
from api.domain.plan.errors import PlanNotFoundError, UserCannotReadPlanError
from api.use_cases.admin.plans import GetOnePlanCommand, GetOnePlanUseCase, GetOnePlanUseCaseSuccess


@pytest.fixture
def mock_plan_repository():
    return create_autospec(PlanRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_plan_authorization():
    authorization = create_autospec(PlanAuthorization, instance=True, spec_set=True)
    authorization.can_read_plan.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_plan_repository, mock_plan_authorization):
    return GetOnePlanUseCase(plan_repository=mock_plan_repository, plan_authorization=mock_plan_authorization)


class TestGetOnePlanUseCase:
    @pytest.mark.asyncio
    async def test_should_return_the_plan_when_the_user_is_allowed_and_the_plan_exists(self, use_case, mock_plan_repository, mock_plan_authorization):
        # Arrange
        plan = Plan(id=42, name="my-plan", policies=[PlanPolicy(router_id=1, tpm=100)])
        mock_plan_repository.get_plan_by_id.return_value = plan
        command = GetOnePlanCommand(authenticated_user_id=1, plan_id=42)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, GetOnePlanUseCaseSuccess)
        assert result.plan == plan
        mock_plan_authorization.can_read_plan.assert_awaited_once_with(user_id=1, plan_id=42)
        mock_plan_repository.get_plan_by_id.assert_awaited_once_with(plan_id=42)

    @pytest.mark.asyncio
    async def test_should_return_an_error_without_reading_anything_when_the_user_is_not_allowed(
        self, use_case, mock_plan_repository, mock_plan_authorization
    ):
        # Arrange
        mock_plan_authorization.can_read_plan.return_value = False
        command = GetOnePlanCommand(authenticated_user_id=1, plan_id=42)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == UserCannotReadPlanError(user_id=1)
        mock_plan_repository.get_plan_by_id.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_plan_not_found_error_when_the_plan_does_not_exist(self, use_case, mock_plan_repository):
        # Arrange
        mock_plan_repository.get_plan_by_id.return_value = PlanNotFoundError(id=99)
        command = GetOnePlanCommand(authenticated_user_id=1, plan_id=99)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == PlanNotFoundError(id=99)
        mock_plan_repository.get_plan_by_id.assert_awaited_once_with(plan_id=99)
