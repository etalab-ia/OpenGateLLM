from unittest.mock import create_autospec

import pytest

from api.domain import EntitiesPage, SortField, SortOrder
from api.domain.plan import PlanAuthorization, PlanRepository
from api.domain.plan.entities import Plan, PlanPolicy
from api.domain.plan.errors import UserCannotReadPlansError
from api.use_cases.admin.plans import GetPlansCommand, GetPlansUseCase, GetPlansUseCaseSuccess


@pytest.fixture
def mock_plan_repository():
    return create_autospec(PlanRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_plan_authorization():
    authorization = create_autospec(PlanAuthorization, instance=True, spec_set=True)
    authorization.can_read_plans.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_plan_repository, mock_plan_authorization):
    return GetPlansUseCase(plan_repository=mock_plan_repository, plan_authorization=mock_plan_authorization)


class TestGetPlansUseCase:
    @pytest.mark.asyncio
    async def test_should_return_an_error_without_reading_anything_when_the_user_is_not_allowed(
        self, use_case, mock_plan_repository, mock_plan_authorization
    ):
        # Arrange
        mock_plan_authorization.can_read_plans.return_value = False
        command = GetPlansCommand(authenticated_user_id=1)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == UserCannotReadPlansError(user_id=1)
        mock_plan_authorization.can_read_plans.assert_awaited_once_with(user_id=1)
        mock_plan_repository.get_plans_page.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_an_empty_page_when_there_is_no_plan(self, use_case, mock_plan_repository):
        # Arrange
        mock_plan_repository.get_plans_page.return_value = EntitiesPage(total=0, data=[])
        command = GetPlansCommand(authenticated_user_id=1)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, GetPlansUseCaseSuccess)
        assert result.plan_page.total == 0
        assert result.plan_page.data == []

    @pytest.mark.asyncio
    async def test_should_return_the_page_when_the_user_is_allowed(self, use_case, mock_plan_repository):
        # Arrange
        plan_1 = Plan(id=1, name="plan-1", policies=[PlanPolicy(router_id=1, tpm=100)])
        plan_2 = Plan(id=2, name="plan-2", policies=[])
        page = EntitiesPage(total=2, data=[plan_1, plan_2])
        mock_plan_repository.get_plans_page.return_value = page
        command = GetPlansCommand(authenticated_user_id=1)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, GetPlansUseCaseSuccess)
        assert result.plan_page == page
        mock_plan_repository.get_plans_page.assert_awaited_once_with(limit=10, offset=0, sort_by=SortField.ID, sort_order=SortOrder.ASC)
