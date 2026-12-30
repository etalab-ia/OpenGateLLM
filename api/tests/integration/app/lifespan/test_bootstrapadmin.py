from collections.abc import Iterator
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import func, select

from api.infrastructure.configuration import Configuration, Dependencies, Settings
from api.infrastructure.openfga import OpenFgaAuthorizationClient, OpenFgaBootstrapAuthorization
from api.infrastructure.postgres.models import Role as RoleTable
from api.infrastructure.postgres.models import User as UserTable
from api.lifespan import bootstrap_admin
from api.tests.integration.factories.sql import UserSQLFactory
from api.tests.integration.globalcontext import override_global_context
from api.use_cases.admin import BootstrapAdminCommand, BootstrapAdminUseCaseSkipped, BootstrapAdminUseCaseSuccess

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "s3cr3t"


@pytest.fixture
def bootstrap_configuration() -> Configuration:
    return Configuration.model_construct(
        settings=Settings.model_construct(
            auth_bootsrap_admin_username=ADMIN_USERNAME,
            auth_bootsrap_admin_password=ADMIN_PASSWORD,
        ),
        dependencies=Dependencies.model_construct(sentry=None),
    )


@pytest.fixture
def postgres_session():
    return AsyncMock()


class TestBootstrapAdmin:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "use_case_result,expected_user_id",
        [
            (BootstrapAdminUseCaseSuccess(user_id=10, email=ADMIN_USERNAME), 10),
            (BootstrapAdminUseCaseSkipped(user_id=7, email=ADMIN_USERNAME), 7),
        ],
    )
    async def test_happy_path(self, bootstrap_configuration, postgres_session, use_case_result, expected_user_id):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result

        with patch("api.lifespan.BootstrapAdminUseCase", return_value=mock_use_case):
            result = await bootstrap_admin(
                configuration=bootstrap_configuration,
                postgres_session=postgres_session,
            )

        assert result == expected_user_id
        mock_use_case.execute.assert_awaited_once_with(
            BootstrapAdminCommand(email=ADMIN_USERNAME, password=ADMIN_PASSWORD),
        )


@pytest.fixture
def bootstrap_authorization(openfga_client) -> Iterator[OpenFgaBootstrapAuthorization]:
    with override_global_context(openfga_client=openfga_client):
        yield OpenFgaBootstrapAuthorization(openfga_client=OpenFgaAuthorizationClient(client=openfga_client))


@pytest.mark.asyncio(loop_scope="session")
class TestBootstrapAdminOnDatabaseAndStore:
    async def test_should_create_the_admin_without_any_role_when_database_and_store_are_empty(
        self, bootstrap_configuration, db_session, bootstrap_authorization
    ):
        # Act
        user_id = await bootstrap_admin(configuration=bootstrap_configuration, postgres_session=db_session)

        # Assert
        user = (await db_session.execute(select(UserTable.email, UserTable.role_id).where(UserTable.id == user_id))).one()
        assert user.email == ADMIN_USERNAME
        assert user.role_id is None
        assert await db_session.scalar(select(func.count()).select_from(RoleTable)) == 0
        assert await bootstrap_authorization.get_platform_admin_ids() == [user_id]

    async def test_should_change_nothing_when_the_store_holds_an_admin(self, bootstrap_configuration, db_session, bootstrap_authorization):
        # Arrange
        admin = UserSQLFactory(regular_user=True)
        await db_session.flush()
        await bootstrap_authorization.grant_platform_admin(user_id=admin.id)

        # Act
        user_id = await bootstrap_admin(configuration=bootstrap_configuration, postgres_session=db_session)

        # Assert
        assert user_id == admin.id
        assert await db_session.scalar(select(func.count()).select_from(UserTable)) == 1
        assert await bootstrap_authorization.get_platform_admin_ids() == [admin.id]
