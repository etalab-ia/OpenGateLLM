from unittest.mock import AsyncMock

from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.dependencies import create_key_use_case_factory
from api.domain.key.errors import KeyExpirationInvalidError, KeyNameReservedError, UserCannotCreateKeyError
from api.domain.user.errors import UserNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import create_key
from api.tests.integration.factories.sql import UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_KEYS}"


def _valid_body(user_id: int, **overrides) -> dict:
    body = {
        "name": "new-key",
        "user": user_id,
    }
    body.update(overrides)
    return body


@pytest.mark.asyncio(loop_scope="session")
class TestCreateKey:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session, grant_platform_admin):
        self.admin_user = UserSQLFactory(admin_user=True)
        await db_session.flush()
        await grant_platform_admin(self.admin_user.id)
        self.target_user = UserSQLFactory()
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    async def test_happy_path(self, client: AsyncClient):
        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(user_id=self.target_user.id),
        )

        assert response.status_code == 201, response.text
        data = response.json()
        assert data["object"] == "key"
        assert data["name"] == "new-key"
        assert data["user_id"] == self.target_user.id
        assert isinstance(data["id"], int)
        assert data["value"].startswith("sk-")
        assert data["expires"] is None
        assert data["revoked"] is False
        assert isinstance(data["created"], int)

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (
                KeyExpirationInvalidError(max_expiration_days=365),
                400,
                "Key expiration timestamp cannot be greater than 365 days from now.",
            ),
            (
                KeyNameReservedError(name="_system_playground_key"),
                400,
                "Key name _system_playground_key is reserved.",
            ),
            (
                UserNotFoundError(id=99),
                404,
                "User 99 not found.",
            ),
            (
                UserCannotCreateKeyError(user_id=7),
                403,
                "User 7 is not allowed to perform this action.",
            ),
        ],
    )
    async def test_error_maps_to_correct_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[create_key_use_case_factory] = lambda: mock_use_case

        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(user_id=self.target_user.id),
        )

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    async def test_should_return_403_when_the_user_holds_no_permission(self, client: AsyncClient, db_session):
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {key.value}"},
            json=_valid_body(user_id=self.target_user.id),
        )

        assert response.status_code == 403, response.text
        assert response.json().get("detail") == f"User {regular_user.id} is not allowed to perform this action."

    async def test_should_create_the_key_when_a_user_without_permission_targets_themselves(self, client: AsyncClient, db_session):
        # Arrange
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {key.value}"}, json=_valid_body(user_id=regular_user.id))

        # Assert
        assert response.status_code == 201, response.text
        assert response.json()["user_id"] == regular_user.id

    @pytest.mark.parametrize(
        "headers,expected_status,expected_detail",
        [
            ({}, 401, "Not authenticated"),
            ({"Authorization": "Bearer invalid-token"}, 401, "Invalid API key."),
        ],
    )
    async def test_auth(self, client: AsyncClient, headers, expected_status, expected_detail):
        response = await client.post(url=URL, headers=headers, json=_valid_body(user_id=self.target_user.id))

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
