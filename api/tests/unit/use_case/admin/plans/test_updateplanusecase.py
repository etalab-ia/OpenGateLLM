from unittest.mock import create_autospec

import pytest

from api.domain.plan import PlanAuthorization, PlanRepository
from api.domain.plan.entities import Plan, PlanPolicy
from api.domain.plan.errors import PlanAlreadyExistsError, PlanNotFoundError, UserCannotUpdatePlanError
from api.domain.router.errors import RouterNotFoundError
from api.use_cases.admin.plans import UpdatePlanCommand, UpdatePlanUseCase, UpdatePlanUseCaseSuccess


@pytest.fixture
def mock_plan_repository():
    return create_autospec(PlanRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_plan_authorization():
    authorization = create_autospec(PlanAuthorization, instance=True, spec_set=True)
    authorization.can_update_plan.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_plan_repository, mock_plan_authorization):
    return UpdatePlanUseCase(plan_repository=mock_plan_repository, plan_authorization=mock_plan_authorization)


class TestUpdatePlanUseCase:
    @pytest.mark.asyncio
    async def test_should_replace_name_and_policies_when_the_user_is_allowed(self, use_case, mock_plan_repository, mock_plan_authorization):
        # Arrange
        current = Plan(id=1, name="old", policies=[PlanPolicy(router_id=1, tpm=1)])
        updated = Plan(id=1, name="new", policies=[PlanPolicy(router_id=2, rpm=5)])
        mock_plan_repository.get_plan_by_id.return_value = current
        mock_plan_repository.update_plan.return_value = updated
        command = UpdatePlanCommand(authenticated_user_id=7, plan_id=1, name="new", policies=[PlanPolicy(router_id=2, rpm=5)])

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == UpdatePlanUseCaseSuccess(plan=updated)
        mock_plan_authorization.can_update_plan.assert_awaited_once_with(user_id=7, plan_id=1)
        sent = mock_plan_repository.update_plan.call_args.kwargs["plan"]
        assert (sent.id, sent.name, sent.policies) == (1, "new", [PlanPolicy(router_id=2, rpm=5)])

    @pytest.mark.asyncio
    async def test_should_clear_policies_when_the_command_has_none(self, use_case, mock_plan_repository):
        # Arrange
        mock_plan_repository.get_plan_by_id.return_value = Plan(id=1, name="old", policies=[PlanPolicy(router_id=1, tpm=1)])
        mock_plan_repository.update_plan.return_value = Plan(id=1, name="old", policies=[])
        command = UpdatePlanCommand(authenticated_user_id=7, plan_id=1, name="old", policies=[])

        # Act
        await use_case.execute(command)

        # Assert
        sent = mock_plan_repository.update_plan.call_args.kwargs["plan"]
        assert (sent.name, sent.policies) == ("old", [])

    @pytest.mark.asyncio
    async def test_should_return_error_without_any_lookup_when_the_user_is_not_allowed(self, use_case, mock_plan_repository, mock_plan_authorization):
        # Arrange
        mock_plan_authorization.can_update_plan.return_value = False
        command = UpdatePlanCommand(authenticated_user_id=7, plan_id=1, name="new", policies=[])

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == UserCannotUpdatePlanError(user_id=7)
        mock_plan_repository.get_plan_by_id.assert_not_awaited()
        mock_plan_repository.update_plan.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_error_without_updating_when_the_plan_does_not_exist(self, use_case, mock_plan_repository):
        # Arrange
        mock_plan_repository.get_plan_by_id.return_value = PlanNotFoundError(id=1)
        command = UpdatePlanCommand(authenticated_user_id=7, plan_id=1, name="new", policies=[])

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == PlanNotFoundError(id=1)
        mock_plan_repository.update_plan.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_error_when_the_new_name_is_taken(self, use_case, mock_plan_repository):
        # Arrange
        mock_plan_repository.get_plan_by_id.return_value = Plan(id=1, name="old", policies=[])
        mock_plan_repository.update_plan.return_value = PlanAlreadyExistsError(name="new")
        command = UpdatePlanCommand(authenticated_user_id=7, plan_id=1, name="new", policies=[])

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == PlanAlreadyExistsError(name="new")

    @pytest.mark.asyncio
    async def test_should_return_error_when_the_plan_is_deleted_before_the_update(self, use_case, mock_plan_repository):
        # Arrange
        mock_plan_repository.get_plan_by_id.return_value = Plan(id=1, name="old", policies=[])
        mock_plan_repository.update_plan.return_value = PlanNotFoundError(id=1)
        command = UpdatePlanCommand(authenticated_user_id=7, plan_id=1, name="new", policies=[])

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == PlanNotFoundError(id=1)

    @pytest.mark.asyncio
    async def test_should_return_error_when_a_policy_router_does_not_exist(self, use_case, mock_plan_repository):
        # Arrange
        mock_plan_repository.get_plan_by_id.return_value = Plan(id=1, name="old", policies=[])
        mock_plan_repository.update_plan.return_value = RouterNotFoundError(id=9)
        command = UpdatePlanCommand(authenticated_user_id=7, plan_id=1, name="new", policies=[PlanPolicy(router_id=9)])

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == RouterNotFoundError(id=9)
