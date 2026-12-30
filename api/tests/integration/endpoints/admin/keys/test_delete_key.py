from unittest.mock import AsyncMock

from httpx import AsyncClient
from openfga_sdk.client.models import ClientTuple
import pytest
import pytest_asyncio

from api.dependencies import delete_key_use_case_factory
from api.domain.key.errors import KeyNotFoundError, UserCannotDeleteKeyError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import KeySQLFactory, UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_KEYS}"


@pytest.mark.asyncio(loop_scope="session")
class TestDeleteKey:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session, grant_platform_admin):
        self.admin_user = UserSQLFactory(admin_user=True)
        await db_session.flush()
        await grant_platform_admin(self.admin_user.id)
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    async def test_happy_path(self, client: AsyncClient, db_session):
        user = UserSQLFactory()
        key = KeySQLFactory(user=user, name="to-delete", never_expires=True)
        await db_session.flush()

        response = await client.delete(
            url=f"{URL}/{key.id}",
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "key"
        assert data["id"] == key.id
        assert data["name"] == "to-delete"
        assert data["user_id"] == user.id
        assert data["revoked"] is True

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (
                KeyNotFoundError(id=1),
                404,
                "Key 1 not found.",
            ),
            (
                UserCannotDeleteKeyError(user_id=7),
                403,
                "User 7 is not allowed to perform this action.",
            ),
        ],
    )
    async def test_error_maps_to_correct_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[delete_key_use_case_factory] = lambda: mock_use_case

        response = await client.delete(
            url=f"{URL}/1",
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    async def test_should_return_403_when_the_user_holds_no_permission(self, client: AsyncClient, db_session):
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        response = await client.delete(
            url=f"{URL}/1",
            headers={"Authorization": f"Bearer {key.value}"},
        )

        assert response.status_code == 403, response.text
        assert response.json().get("detail") == f"User {regular_user.id} is not allowed to perform this action."

    async def test_should_revoke_the_key_of_another_user_when_the_user_holds_can_delete_key(self, client: AsyncClient, db_session, openfga_client):
        # Arrange
        revoker = UserSQLFactory(regular_user=True)
        revoker_key = await create_key(db_session, name="revoker_key", user=revoker, never_expires=True)
        key = KeySQLFactory(user=UserSQLFactory(), never_expires=True)
        await db_session.flush()
        await openfga_client.write_tuples([ClientTuple(user=f"user:{revoker.id}", relation="can_delete_key", object="platform:api")])

        # Act
        response = await client.delete(url=f"{URL}/{key.id}", headers={"Authorization": f"Bearer {revoker_key.value}"})

        # Assert
        assert response.status_code == 200, response.text
        assert response.json()["revoked"] is True

    @pytest.mark.parametrize(
        "headers,expected_status,expected_detail",
        [
            ({}, 401, "Not authenticated"),
            ({"Authorization": "Bearer malformed-token"}, 401, "Invalid API key."),
            ({"Authorization": f"Bearer {INVALID_API_KEY}"}, 401, "Invalid API key."),
        ],
    )
    async def test_auth(self, client: AsyncClient, headers, expected_status, expected_detail):
        response = await client.delete(url=f"{URL}/1", headers=headers)

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
