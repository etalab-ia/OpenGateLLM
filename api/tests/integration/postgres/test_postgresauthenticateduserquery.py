import pytest

from api.domain.role.entities import LimitType, PermissionType
from api.domain.user.errors import UserNotFoundError
from api.domain.user.views import AuthenticatedUserView
from api.infrastructure.postgres import PostgresAuthenticatedUserQuery
from api.tests.integration.factories.sql import (
    LimitSQLFactory,
    PermissionSQLFactory,
    PlanPolicySQLFactory,
    PlanSQLFactory,
    RoleSQLFactory,
    RouterSQLFactory,
    UserSQLFactory,
)


@pytest.fixture
def query(db_session):
    return PostgresAuthenticatedUserQuery(postgres_session=db_session)


def _limits_as_set(view: AuthenticatedUserView) -> set:
    return {(limit.router_id, limit.type, limit.value) for limit in view.limits}


@pytest.mark.asyncio(loop_scope="session")
class TestGetAuthenticatedUserById:
    async def test_should_return_user_when_user_exists(self, query, db_session):
        # Arrange
        role = RoleSQLFactory()
        PermissionSQLFactory(role=role, permission=PermissionType.ADMIN)
        PermissionSQLFactory(role=role, permission=PermissionType.READ_METRIC)
        router = RouterSQLFactory()
        plan = PlanSQLFactory()
        PlanPolicySQLFactory(plan=plan, router=router, tpm=100, tpd=None, rpm=10, rpd=0)

        user = UserSQLFactory(role=role, plan=plan, name="Alice", priority=5)
        await db_session.flush()

        # Act
        result = await query.get_user_by_id(user_id=user.id)

        # Assert
        assert isinstance(result, AuthenticatedUserView)
        assert result.id == user.id
        assert result.email == user.email
        assert result.name == "Alice"
        assert result.organization_id == user.organization_id
        assert set(result.permissions) == {PermissionType.ADMIN, PermissionType.READ_METRIC}
        assert _limits_as_set(result) == {
            (router.id, LimitType.TPM, 100),
            (router.id, LimitType.TPD, None),
            (router.id, LimitType.RPM, 10),
            (router.id, LimitType.RPD, 0),
        }

    async def test_should_ignore_role_limits_when_plan_has_no_policy(self, query, db_session):
        # Arrange
        role = RoleSQLFactory()
        router = RouterSQLFactory()
        LimitSQLFactory(role=role, router=router, type=LimitType.TPM, value=100)
        user = UserSQLFactory(role=role)
        await db_session.flush()

        # Act
        result = await query.get_user_by_id(user_id=user.id)

        # Assert
        assert result.limits == []
        assert result.can_access_router(router.id) is False

    async def test_should_return_different_limits_when_same_role_different_plans(self, query, db_session):
        # Arrange
        role = RoleSQLFactory()
        router = RouterSQLFactory()
        plan_a = PlanSQLFactory()
        plan_b = PlanSQLFactory()
        PlanPolicySQLFactory(plan=plan_a, router=router, tpm=100, tpd=100, rpm=100, rpd=100)
        PlanPolicySQLFactory(plan=plan_b, router=router, tpm=200, tpd=200, rpm=200, rpd=200)
        user_a = UserSQLFactory(role=role, plan=plan_a)
        user_b = UserSQLFactory(role=role, plan=plan_b)
        await db_session.flush()

        # Act
        result_a = await query.get_user_by_id(user_id=user_a.id)
        result_b = await query.get_user_by_id(user_id=user_b.id)

        # Assert
        assert {value for _, _, value in _limits_as_set(result_a)} == {100}
        assert {value for _, _, value in _limits_as_set(result_b)} == {200}

    async def test_should_return_null_limits_when_policy_columns_are_null(self, query, db_session):
        # Arrange
        router = RouterSQLFactory()
        plan = PlanSQLFactory()
        PlanPolicySQLFactory(plan=plan, router=router, tpm=None, tpd=None, rpm=None, rpd=None)
        user = UserSQLFactory(plan=plan)
        await db_session.flush()

        # Act
        result = await query.get_user_by_id(user_id=user.id)

        # Assert
        assert len(result.limits) == 4
        assert all(limit.value is None for limit in result.limits)
        assert result.can_access_router(router.id) is True

    async def test_should_block_router_when_policy_has_zero_value(self, query, db_session):
        # Arrange
        router = RouterSQLFactory()
        plan = PlanSQLFactory()
        PlanPolicySQLFactory(plan=plan, router=router, tpm=100, tpd=100, rpm=0, rpd=100)
        user = UserSQLFactory(plan=plan)
        await db_session.flush()

        # Act
        result = await query.get_user_by_id(user_id=user.id)

        # Assert
        assert result.can_access_router(router.id) is False

    async def test_should_return_limits_for_every_router_when_plan_has_several_policies(self, query, db_session):
        # Arrange
        router_a = RouterSQLFactory()
        router_b = RouterSQLFactory()
        plan = PlanSQLFactory()
        PlanPolicySQLFactory(plan=plan, router=router_a, tpm=1, tpd=2, rpm=3, rpd=4)
        PlanPolicySQLFactory(plan=plan, router=router_b, tpm=5, tpd=6, rpm=7, rpd=8)
        user = UserSQLFactory(plan=plan)
        await db_session.flush()

        # Act
        result = await query.get_user_by_id(user_id=user.id)

        # Assert
        assert len(result.limits) == 8
        assert len([limit for limit in result.limits if limit.router_id == router_a.id]) == 4
        assert len([limit for limit in result.limits if limit.router_id == router_b.id]) == 4

    async def test_should_return_admin_true_when_user_has_admin_permission(self, query, db_session):
        # Arrange
        user = UserSQLFactory(admin_user=True)
        await db_session.flush()

        # Act
        result = await query.get_user_by_id(user_id=user.id)

        # Assert
        assert isinstance(result, AuthenticatedUserView)
        assert result.is_admin is True

    async def test_should_return_user_not_found_when_id_does_not_exist(self, query, db_session):
        # Act
        result = await query.get_user_by_id(user_id=999999)

        # Assert
        assert isinstance(result, UserNotFoundError)
        assert result.id == 999999


@pytest.mark.asyncio(loop_scope="session")
class TestGetAuthenticatedUserByEmail:
    async def test_should_return_user_when_email_matches(self, query, db_session):
        # Arrange
        role = RoleSQLFactory()
        PermissionSQLFactory(role=role, permission=PermissionType.READ_METRIC)
        user = UserSQLFactory(role=role, email="found@example.com")
        await db_session.flush()

        # Act
        result = await query.get_user_by_email(email="found@example.com")

        # Assert
        assert isinstance(result, AuthenticatedUserView)
        assert result.id == user.id
        assert result.email == "found@example.com"
        assert result.permissions == [PermissionType.READ_METRIC]

    async def test_should_return_user_not_found_when_email_does_not_exist(self, query, db_session):
        # Act
        result = await query.get_user_by_email(email="missing@example.com")

        # Assert
        assert isinstance(result, UserNotFoundError)
        assert result.email == "missing@example.com"

    async def test_should_match_email_exactly(self, query, db_session):
        # Arrange
        UserSQLFactory(email="exact@example.com")
        await db_session.flush()

        # Act
        result = await query.get_user_by_email(email="EXACT@example.com")

        # Assert
        assert isinstance(result, UserNotFoundError)
