from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from openfga_sdk.client.models import ClientTuple
import pytest
import pytest_asyncio

from api.infrastructure.fastapi.endpoints.exceptions import AccountExpiredHTTPException
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import UserSQLFactory

URL = f"/v1{EndpointRoute.ME}"


@pytest.mark.asyncio(loop_scope="session")
class TestGetMe:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.user = UserSQLFactory(regular_user=True, name="Alice", email="alice@example.com", priority=3)
        self.key = await create_key(db_session, name="user_key", user=self.user, never_expires=True)

    async def test_happy_path(self, client: AsyncClient):
        response = await client.get(url=URL, headers={"Authorization": f"Bearer {self.key.value}"})

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "userInfo"
        assert data["id"] == self.user.id
        assert data["email"] == "alice@example.com"
        assert data["name"] == "Alice"
        assert data["organization_id"] == self.user.organization_id
        assert data["is_admin"] is False
        assert data["permissions"] == []
        assert data["expires"] is None
        assert "organization" not in data
        assert "priority" not in data
        assert "created" not in data
        assert "updated" not in data
        assert "limit" not in data

    @pytest.mark.parametrize(
        "relations,expected_is_admin,expected_permissions",
        [
            pytest.param(["admin"], True, [], id="admin"),
            pytest.param(["can_read_user", "can_create_router"], False, ["can_create_router", "can_read_user"], id="permissions"),
        ],
    )
    async def test_should_return_the_rights_held_in_openfga(
        self, client: AsyncClient, openfga_client, relations, expected_is_admin, expected_permissions
    ):
        # Arrange
        await openfga_client.write_tuples(
            [ClientTuple(user=f"user:{self.user.id}", relation=relation, object="platform:api") for relation in relations]
        )

        # Act
        response = await client.get(url=URL, headers={"Authorization": f"Bearer {self.key.value}"})

        # Assert
        assert response.status_code == 200, response.text
        assert response.json()["is_admin"] is expected_is_admin
        assert response.json()["permissions"] == expected_permissions

    async def test_allows_not_expired_user(self, client: AsyncClient, db_session):
        expires = datetime.now(tz=UTC) + timedelta(days=1)
        user = UserSQLFactory(expires=expires)
        key = await create_key(db_session, name="not_expired_user_key", user=user, never_expires=True)
        response = await client.get(url=URL, headers={"Authorization": f"Bearer {key.value}"})

        assert response.status_code == 200, response.text
        assert response.json()["id"] == user.id
        assert response.json()["expires"] == int(expires.timestamp())

    async def test_rejects_expired_user(self, client: AsyncClient, db_session):
        expired_user = UserSQLFactory(expires=datetime.now(tz=UTC) - timedelta(days=1))
        key = await create_key(db_session, name="expired_user_key", user=expired_user, never_expires=True)
        response = await client.get(url=URL, headers={"Authorization": f"Bearer {key.value}"})

        assert response.status_code == 403, response.text
        assert response.json()["detail"] == AccountExpiredHTTPException.detail

    @pytest.mark.parametrize(
        "headers,expected_status,expected_detail",
        [
            ({}, 401, "Not authenticated"),
            ({"Authorization": "Bearer malformed-token"}, 401, "Invalid API key."),
            ({"Authorization": f"Bearer {INVALID_API_KEY}"}, 401, "Invalid API key."),
        ],
    )
    async def test_auth(self, client: AsyncClient, headers, expected_status, expected_detail):
        response = await client.get(url=URL, headers=headers)

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
