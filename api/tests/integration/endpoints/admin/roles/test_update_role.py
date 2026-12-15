from unittest.mock import AsyncMock

from httpx import AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import select

from api.dependencies import update_role_use_case_factory
from api.domain.role.entities import LimitType, PermissionType
from api.domain.role.errors import RoleAlreadyExistsError, RoleNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.postgres.models import Limit as LimitTable
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import LimitSQLFactory, PermissionSQLFactory, RoleSQLFactory, RouterSQLFactory, UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_ROLES}"


def _valid_body(**overrides) -> dict:
    """A full update payload: every persisted field is required."""
    body = {"name": "updated-role", "permissions": []}
    body.update(overrides)
    return body


@pytest.mark.asyncio(loop_scope="session")
class TestUpdateRole:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory()
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    async def test_should_return_the_updated_role_when_the_user_is_allowed_to_update_it(self, client: AsyncClient, db_session, grant_platform_admin):
        role = RoleSQLFactory()
        PermissionSQLFactory(role=role, permission=PermissionType.READ_METRIC)
        await db_session.flush()
        await grant_platform_admin(self.admin_user.id)

        response = await client.patch(
            url=f"{URL}/{role.id}",
            headers={"Authorization": f"Bearer {self.key.token}"},
            json=_valid_body(name="updated-role", permissions=[PermissionType.PROVIDE_MODELS]),
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["id"] == role.id
        assert data["object"] == "role"
        assert data["name"] == "updated-role"
        assert data["permissions"] == [PermissionType.PROVIDE_MODELS]
        assert "limits" not in data

    async def test_should_ignore_limits_and_keep_existing_limit_rows_when_the_body_still_sends_them(
        self, client: AsyncClient, db_session, grant_platform_admin
    ):
        # Arrange
        role = RoleSQLFactory()
        router = RouterSQLFactory()
        LimitSQLFactory(role=role, router=router, type=LimitType.TPM, value=100)
        await db_session.flush()
        await grant_platform_admin(self.admin_user.id)

        # Act
        response = await client.patch(
            url=f"{URL}/{role.id}",
            headers={"Authorization": f"Bearer {self.key.token}"},
            json=_valid_body(limits=[{"router_id": router.id, "type": "rpm", "value": 10}]),
        )

        # Assert
        assert response.status_code == 200, response.text
        assert "limits" not in response.json()
        limits = (await db_session.execute(select(LimitTable).where(LimitTable.role_id == role.id))).scalars().all()
        assert len(limits) == 1
        assert limits[0].type == LimitType.TPM
        assert limits[0].value == 100

    async def test_should_clear_permissions_when_they_are_sent_as_an_empty_list(self, client: AsyncClient, db_session, grant_platform_admin):
        role = RoleSQLFactory()
        PermissionSQLFactory(role=role, permission=PermissionType.READ_METRIC)
        await db_session.flush()
        await grant_platform_admin(self.admin_user.id)

        response = await client.patch(
            url=f"{URL}/{role.id}",
            headers={"Authorization": f"Bearer {self.key.token}"},
            json=_valid_body(permissions=[]),
        )

        assert response.status_code == 200, response.text
        assert response.json()["permissions"] == []

    async def test_should_return_422_when_the_body_misses_a_required_field(self, client: AsyncClient, db_session):
        role = RoleSQLFactory()
        await db_session.flush()

        response = await client.patch(
            url=f"{URL}/{role.id}",
            headers={"Authorization": f"Bearer {self.key.token}"},
            json={"name": "updated-role"},
        )

        assert response.status_code == 422, response.text

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (
                RoleNotFoundError(id=1),
                404,
                "Role 1 not found.",
            ),
            (
                RoleAlreadyExistsError(name="existing-role"),
                409,
                "Role existing-role already exists.",
            ),
        ],
    )
    async def test_error_maps_to_correct_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[update_role_use_case_factory] = lambda: mock_use_case

        response = await client.patch(
            url=f"{URL}/1",
            headers={"Authorization": f"Bearer {self.key.token}"},
            json=_valid_body(),
        )

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_platform_admin(self, client: AsyncClient, db_session):
        # Arrange
        role = RoleSQLFactory()
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        # Act
        response = await client.patch(url=f"{URL}/{role.id}", headers={"Authorization": f"Bearer {key.token}"}, json=_valid_body())

        # Assert
        assert response.status_code == 403, response.text
        assert response.json().get("detail") == f"User {regular_user.id} is not allowed to perform this action."

    @pytest.mark.parametrize(
        "headers,expected_status,expected_detail",
        [
            ({}, 401, "Not authenticated"),
            ({"Authorization": "Bearer malformed-token"}, 401, "Invalid API key."),
            ({"Authorization": f"Bearer {INVALID_API_KEY}"}, 401, "Invalid API key."),
        ],
    )
    async def test_should_reject_the_request_when_the_key_is_missing_or_invalid(self, client: AsyncClient, headers, expected_status, expected_detail):
        response = await client.patch(url=f"{URL}/1", headers=headers, json=_valid_body())

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
