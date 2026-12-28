from unittest.mock import AsyncMock

from httpx import AsyncClient
from openfga_sdk.client.models import ClientTuple
import pytest
import pytest_asyncio

from api.dependencies import get_one_user_use_case_factory
from api.domain.user.errors import UserNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_USERS}"


@pytest.mark.asyncio(loop_scope="session")
class TestGetUser:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session, grant_platform_admin):
        self.admin_user = UserSQLFactory()
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)
        await grant_platform_admin(self.admin_user.id)

    async def test_happy_path(self, client: AsyncClient, db_session, openfga_client):
        target_user = UserSQLFactory()
        await db_session.flush()
        await openfga_client.write_tuples([ClientTuple(user=f"user:{target_user.id}", relation="can_read_user", object="platform:api")])

        response = await client.get(
            url=f"{URL}/{target_user.id}",
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["id"] == target_user.id
        assert data["object"] == "user"
        assert data["email"] == target_user.email
        assert data["created"] == int(target_user.created.timestamp())
        assert data["updated"] == int(target_user.updated.timestamp())
        assert data["expires"] is None
        assert data["is_admin"] is False
        assert data["permissions"] == ["can_read_user"]
        assert "role_id" not in data

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (
                UserNotFoundError(id=1),
                404,
                "User 1 not found.",
            ),
        ],
    )
    async def test_error_maps_to_correct_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[get_one_user_use_case_factory] = lambda: mock_use_case

        response = await client.get(
            url=f"{URL}/1",
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    async def test_rejects_non_admin_user(self, client: AsyncClient, db_session):
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        response = await client.get(
            url=f"{URL}/1",
            headers={"Authorization": f"Bearer {key.value}"},
        )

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
    async def test_auth(self, client: AsyncClient, headers, expected_status, expected_detail):
        response = await client.get(url=f"{URL}/1", headers=headers)

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
