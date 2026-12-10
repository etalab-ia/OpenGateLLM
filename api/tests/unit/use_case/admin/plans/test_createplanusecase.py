from unittest.mock import create_autospec

import pytest

from api.domain.plan import PlanAuthorization, PlanRepository
from api.domain.plan.entities import Plan, PlanPolicy
from api.domain.plan.errors import PlanAlreadyExistsError, UserCannotCreatePlanError
from api.domain.router.errors import RouterNotFoundError
from api.use_cases.admin.plans import CreatePlanCommand, CreatePlanUseCase, CreatePlanUseCaseSuccess


@pytest.fixture
def mock_plan_repository():
    return create_autospec(PlanRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_plan_authorization():
    authorization = create_autospec(PlanAuthorization, instance=True, spec_set=True)
    authorization.can_create_plan.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_plan_repository, mock_plan_authorization):
    return CreatePlanUseCase(plan_repository=mock_plan_repository, plan_authorization=mock_plan_authorization)


class TestCreatePlanUseCase:
    @pytest.mark.asyncio
    async def test_should_create_plan_when_the_user_is_allowed_and_the_name_is_free(self, use_case, mock_plan_repository, mock_plan_authorization):
        # Arrange
        policies = [PlanPolicy(router_id=1, tpm=100)]
        created_plan = Plan(id=1, name="new", policies=policies)
        mock_plan_repository.create_plan.return_value = created_plan
        command = CreatePlanCommand(authenticated_user_id=1, name="new", policies=policies)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == CreatePlanUseCaseSuccess(plan=created_plan)
        mock_plan_authorization.can_create_plan.assert_awaited_once_with(user_id=1)
        mock_plan_repository.create_plan.assert_awaited_once_with(name="new", policies=policies)

    @pytest.mark.asyncio
    async def test_should_return_error_without_creating_when_the_user_is_not_allowed(self, use_case, mock_plan_repository, mock_plan_authorization):
        # Arrange
        mock_plan_authorization.can_create_plan.return_value = False
        command = CreatePlanCommand(authenticated_user_id=1, name="new", policies=[])

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == UserCannotCreatePlanError(user_id=1)
        mock_plan_repository.create_plan.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_error_when_the_plan_name_already_exists(self, use_case, mock_plan_repository):
        # Arrange
        mock_plan_repository.create_plan.return_value = PlanAlreadyExistsError(name="new")
        command = CreatePlanCommand(authenticated_user_id=1, name="new", policies=[])

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == PlanAlreadyExistsError(name="new")

    @pytest.mark.asyncio
    async def test_should_return_error_when_a_policy_router_does_not_exist(self, use_case, mock_plan_repository):
        # Arrange
        mock_plan_repository.create_plan.return_value = RouterNotFoundError(id=9)
        command = CreatePlanCommand(authenticated_user_id=1, name="new", policies=[PlanPolicy(router_id=9)])

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == RouterNotFoundError(id=9)
