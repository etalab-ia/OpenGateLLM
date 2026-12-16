from unittest.mock import AsyncMock

from httpx import AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import select

from api.dependencies import create_role_use_case_factory
from api.domain.role.errors import RoleAlreadyExistsError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.postgres.models import Limit as LimitTable
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import RouterSQLFactory, UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_ROLES}"


def _valid_body(**overrides) -> dict:
    body = {"name": "new-role"}
    body.update(overrides)
    return body


@pytest.mark.asyncio(loop_scope="session")
class TestCreateRole:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory()
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    async def test_should_return_the_role_when_the_user_is_allowed_to_create_it(self, client: AsyncClient, db_session, grant_platform_admin):
        await db_session.flush()
        await grant_platform_admin(self.admin_user.id)

        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.token}"},
            json=_valid_body(),
        )

        assert response.status_code == 201, response.text
        data = response.json()
        assert data["name"] == "new-role"
        assert isinstance(data["id"], int)
        assert data["permissions"] == []
        assert "limits" not in data

    async def test_should_ignore_limits_when_the_body_still_sends_them(self, client: AsyncClient, db_session, grant_platform_admin):
        # Arrange
        router = RouterSQLFactory()
        await db_session.flush()
        await grant_platform_admin(self.admin_user.id)

        # Act
        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.token}"},
            json=_valid_body(limits=[{"router_id": router.id, "type": "tpm", "value": 10}]),
        )

        # Assert
        assert response.status_code == 201, response.text
        data = response.json()
        assert "limits" not in data
        assert (await db_session.execute(select(LimitTable).where(LimitTable.role_id == data["id"]))).all() == []

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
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
        app.dependency_overrides[create_role_use_case_factory] = lambda: mock_use_case

        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.token}"},
            json=_valid_body(),
        )

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_platform_admin(self, client: AsyncClient, db_session):
        # Arrange
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {key.token}"}, json=_valid_body())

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
        response = await client.post(url=URL, headers=headers, json=_valid_body())

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
