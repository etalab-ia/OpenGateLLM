import pytest

from api.domain.plan.entities import Plan, PlanPolicy
from api.domain.plan.errors import PlanAlreadyExistsError, PlanHasUsersError, PlanNotFoundError
from api.domain.router.errors import RouterNotFoundError
from api.infrastructure.postgres import PostgresPlanRepository
from api.tests.integration.factories.sql import PlanPolicySQLFactory, PlanSQLFactory, RouterSQLFactory, UserSQLFactory


@pytest.fixture
def repository(db_session):
    return PostgresPlanRepository(postgres_session=db_session)


@pytest.mark.asyncio(loop_scope="session")
class TestCreatePlan:
    async def test_creates_plan_with_policies_and_returns_plan_entity(self, repository, db_session):
        # Arrange
        router = RouterSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.create_plan(name="gold", policies=[PlanPolicy(router_id=router.id, tpm=500, rpd=0)])

        # Assert
        assert isinstance(result, Plan)
        assert result.name == "gold"
        assert result.policies == [PlanPolicy(router_id=router.id, tpm=500, tpd=None, rpm=None, rpd=0)]

    async def test_should_return_plan_already_exists_error_when_name_is_duplicate(self, repository):
        # Arrange
        await repository.create_plan(name="duplicate", policies=[])

        # Act
        result = await repository.create_plan(name="duplicate", policies=[])

        # Assert
        assert result == PlanAlreadyExistsError(name="duplicate")

    async def test_should_keep_first_policy_when_same_router_repeated(self, repository, db_session):
        # Arrange
        router = RouterSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.create_plan(
            name="dup-policies",
            policies=[PlanPolicy(router_id=router.id, rpm=1), PlanPolicy(router_id=router.id, rpm=2)],
        )

        # Assert
        assert result.policies == [PlanPolicy(router_id=router.id, rpm=1)]

    async def test_should_return_router_not_found_error_when_router_does_not_exist(self, repository, db_session):
        # Arrange
        router = RouterSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.create_plan(name="orphan", policies=[PlanPolicy(router_id=router.id, tpm=1), PlanPolicy(router_id=999999, tpm=1)])

        # Assert
        assert result == RouterNotFoundError(id=999999)
        assert await repository.get_plan_by_name(name="orphan") == PlanNotFoundError(name="orphan")


@pytest.mark.asyncio(loop_scope="session")
class TestGetPlanByName:
    async def test_returns_plan_when_name_exists(self, repository, db_session):
        # Arrange
        plan = PlanSQLFactory(name="by-name")
        await db_session.flush()

        # Act
        result = await repository.get_plan_by_name(name="by-name")

        # Assert
        assert isinstance(result, Plan)
        assert result.id == plan.id

    async def test_returns_plan_not_found_error_when_name_does_not_exist(self, repository):
        # Act
        result = await repository.get_plan_by_name(name="missing")

        # Assert
        assert result == PlanNotFoundError(name="missing")


@pytest.mark.asyncio(loop_scope="session")
class TestGetPlanById:
    async def test_returns_plan_with_policies_when_it_exists(self, repository, db_session):
        # Arrange
        plan = PlanSQLFactory(name="existing")
        router = RouterSQLFactory()
        PlanPolicySQLFactory(plan=plan, router=router, tpm=1, tpd=2, rpm=None, rpd=4)
        await db_session.flush()

        # Act
        result = await repository.get_plan_by_id(plan_id=plan.id)

        # Assert
        assert isinstance(result, Plan)
        assert result.name == "existing"
        assert result.policies == [PlanPolicy(router_id=router.id, tpm=1, tpd=2, rpm=None, rpd=4)]

    async def test_should_return_plan_not_found_when_plan_does_not_exist(self, repository):
        # Act
        result = await repository.get_plan_by_id(plan_id=999999)

        # Assert
        assert result == PlanNotFoundError(id=999999)


@pytest.mark.asyncio(loop_scope="session")
class TestUpdatePlan:
    async def test_replaces_name_and_policies(self, repository, db_session):
        # Arrange
        plan = PlanSQLFactory(name="old")
        old_router = RouterSQLFactory()
        new_router = RouterSQLFactory()
        PlanPolicySQLFactory(plan=plan, router=old_router, tpm=1)
        await db_session.flush()
        plan_id = plan.id
        current = await repository.get_plan_by_id(plan_id=plan_id)

        # Act
        result = await repository.update_plan(current.with_name("new").with_policies([PlanPolicy(router_id=new_router.id, rpm=9)]))

        # Assert
        assert isinstance(result, Plan)
        assert result.name == "new"
        assert result.policies == [PlanPolicy(router_id=new_router.id, rpm=9)]
        db_session.expire_all()
        assert (await repository.get_plan_by_id(plan_id=plan_id)).policies == result.policies

    async def test_should_clear_policies_when_empty_list_given(self, repository, db_session):
        # Arrange
        plan = PlanSQLFactory()
        PlanPolicySQLFactory(plan=plan, router=RouterSQLFactory())
        await db_session.flush()
        current = await repository.get_plan_by_id(plan_id=plan.id)

        # Act
        result = await repository.update_plan(current.with_policies([]))

        # Assert
        assert result.policies == []

    async def test_should_keep_own_name_without_conflict(self, repository):
        # Arrange
        plan = await repository.create_plan(name="same", policies=[])

        # Act
        result = await repository.update_plan(plan.with_policies([]))

        # Assert
        assert isinstance(result, Plan)
        assert result.name == "same"

    async def test_should_return_plan_already_exists_error_when_name_taken_by_another_plan(self, repository):
        # Arrange
        await repository.create_plan(name="taken", policies=[])
        plan = await repository.create_plan(name="other", policies=[])

        # Act
        result = await repository.update_plan(plan.with_name("taken"))

        # Assert
        assert result == PlanAlreadyExistsError(name="taken")

    async def test_should_keep_first_policy_when_same_router_repeated(self, repository, db_session):
        # Arrange
        router = RouterSQLFactory()
        plan = await repository.create_plan(name="dup-update", policies=[])
        await db_session.flush()

        # Act
        result = await repository.update_plan(plan.with_policies([PlanPolicy(router_id=router.id, rpm=1), PlanPolicy(router_id=router.id, rpm=2)]))

        # Assert
        assert result.policies == [PlanPolicy(router_id=router.id, rpm=1)]

    async def test_should_return_plan_not_found_and_write_no_policy_when_plan_does_not_exist(self, repository, db_session):
        # Arrange
        router = RouterSQLFactory()
        await db_session.flush()
        ghost = Plan(id=999999, name="ghost", policies=[PlanPolicy(router_id=router.id, tpm=1)])

        # Act
        result = await repository.update_plan(ghost)

        # Assert
        assert result == PlanNotFoundError(id=999999)
        assert await repository.get_plan_by_id(plan_id=999999) == PlanNotFoundError(id=999999)

    async def test_should_return_router_not_found_error_and_keep_the_plan_when_router_does_not_exist(self, repository, db_session):
        # Arrange
        router = RouterSQLFactory()
        plan = PlanSQLFactory(name="to-update")
        PlanPolicySQLFactory(plan=plan, router=router, tpm=1)
        await db_session.flush()
        plan_id = plan.id
        current = await repository.get_plan_by_id(plan_id=plan_id)

        # Act
        result = await repository.update_plan(current.with_name("renamed").with_policies([PlanPolicy(router_id=999999, tpm=1)]))

        # Assert
        assert result == RouterNotFoundError(id=999999)
        db_session.expire_all()
        assert await repository.get_plan_by_id(plan_id=plan_id) == current


@pytest.mark.asyncio(loop_scope="session")
class TestDeletePlan:
    async def test_deletes_plan_and_returns_it_with_its_policies(self, repository, db_session):
        # Arrange
        plan = PlanSQLFactory(name="to-delete")
        router = RouterSQLFactory()
        PlanPolicySQLFactory(plan=plan, router=router, tpm=3, tpd=None, rpm=None, rpd=None)
        await db_session.flush()

        # Act
        result = await repository.delete_plan(plan_id=plan.id)

        # Assert
        assert isinstance(result, Plan)
        assert result.policies == [PlanPolicy(router_id=router.id, tpm=3)]
        assert await repository.get_plan_by_id(plan_id=plan.id) == PlanNotFoundError(id=plan.id)

    async def test_should_return_plan_not_found_when_plan_does_not_exist(self, repository):
        # Act
        result = await repository.delete_plan(plan_id=999999)

        # Assert
        assert result == PlanNotFoundError(id=999999)

    async def test_should_return_plan_has_users_error_when_users_still_hold_the_plan(self, repository, db_session):
        # Arrange
        plan = PlanSQLFactory(name="plan-with-users")
        UserSQLFactory(plan=plan)
        await db_session.flush()

        # Act
        result = await repository.delete_plan(plan_id=plan.id)

        # Assert
        assert result == PlanHasUsersError(id=plan.id)


@pytest.mark.asyncio(loop_scope="session")
class TestGetPlansPage:
    async def test_returns_paginated_plans_with_total(self, repository, db_session):
        # Arrange
        PlanSQLFactory(name="page-a")
        PlanSQLFactory(name="page-b")
        PlanSQLFactory(name="page-c")
        await db_session.flush()

        # Act
        page = await repository.get_plans_page(limit=2, offset=0)

        # Assert
        assert page.total == 3
        assert len(page.data) == 2

    async def test_should_return_empty_data_and_total_when_offset_is_past_the_end(self, repository, db_session):
        # Arrange
        PlanSQLFactory(name="only")
        await db_session.flush()

        # Act
        page = await repository.get_plans_page(limit=10, offset=5)

        # Assert
        assert page.data == []
        assert page.total == 1
