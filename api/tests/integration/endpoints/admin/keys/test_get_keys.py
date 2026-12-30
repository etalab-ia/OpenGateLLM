from httpx import AsyncClient
from openfga_sdk.client.models import ClientTuple
import pytest
import pytest_asyncio

from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import KeySQLFactory, UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_KEYS}"


@pytest.mark.asyncio(loop_scope="session")
class TestGetKeys:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session, grant_platform_admin):
        self.admin_user = UserSQLFactory(admin_user=True)
        await db_session.flush()
        await grant_platform_admin(self.admin_user.id)
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    async def test_happy_path(self, client: AsyncClient, db_session):
        user = UserSQLFactory()
        KeySQLFactory(user=user, name="key-a", never_expires=True)
        KeySQLFactory(user=user, name="key-b", never_expires=True)
        await db_session.flush()

        response = await client.get(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "list"
        assert isinstance(data["total"], int)
        assert data["offset"] == 0
        assert data["limit"] == 10
        assert len(data["data"]) >= 2
        assert all(item["object"] == "key" for item in data["data"])

    async def test_filters_by_user(self, client: AsyncClient, db_session):
        user = UserSQLFactory()
        other_user = UserSQLFactory()
        key = KeySQLFactory(user=user, name="user-key", never_expires=True)
        KeySQLFactory(user=other_user, name="other-key", never_expires=True)
        await db_session.flush()

        response = await client.get(
            url=URL,
            params={"user": user.id},
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["total"] == 1
        assert data["data"][0]["id"] == key.id
        assert data["data"][0]["user_id"] == user.id

    async def test_returns_expired_and_revoked_keys_when_status_is_omitted(self, client: AsyncClient, db_session):
        user = UserSQLFactory()
        KeySQLFactory(user=user, name="active-key", never_expires=True)
        KeySQLFactory(user=user, name="expired-key", expired=True)
        KeySQLFactory(user=user, name="revoked-key", never_expires=True, revoked=True)
        await db_session.flush()

        response = await client.get(
            url=URL,
            params={"user": user.id},
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["total"] == 3
        assert {item["name"] for item in data["data"]} == {"active-key", "expired-key", "revoked-key"}

    async def test_filters_active_keys(self, client: AsyncClient, db_session):
        user = UserSQLFactory()
        KeySQLFactory(user=user, name="active-key", never_expires=True)
        KeySQLFactory(user=user, name="expired-key", expired=True)
        KeySQLFactory(user=user, name="revoked-key", never_expires=True, revoked=True)
        await db_session.flush()

        response = await client.get(
            url=URL,
            params={"user": user.id, "status": "active"},
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["total"] == 1
        assert data["data"][0]["name"] == "active-key"

    async def test_filters_expired_keys(self, client: AsyncClient, db_session):
        user = UserSQLFactory()
        KeySQLFactory(user=user, name="active-key", never_expires=True)
        KeySQLFactory(user=user, name="expired-key", expired=True)
        await db_session.flush()

        response = await client.get(
            url=URL,
            params={"user": user.id, "status": "expired"},
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["total"] == 1
        assert data["data"][0]["name"] == "expired-key"

    async def test_filters_revoked_keys(self, client: AsyncClient, db_session):
        user = UserSQLFactory()
        KeySQLFactory(user=user, name="active-key", never_expires=True)
        KeySQLFactory(user=user, name="revoked-key", never_expires=True, revoked=True)
        await db_session.flush()

        response = await client.get(
            url=URL,
            params={"user": user.id, "status": "revoked"},
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["total"] == 1
        assert data["data"][0]["name"] == "revoked-key"
        assert data["data"][0]["revoked"] is True

    async def test_should_return_403_when_the_user_holds_no_permission(self, client: AsyncClient, db_session):
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        response = await client.get(
            url=URL,
            headers={"Authorization": f"Bearer {key.value}"},
        )

        assert response.status_code == 403, response.text
        assert response.json().get("detail") == f"User {regular_user.id} is not allowed to perform this action."

    async def test_should_return_the_keys_of_another_user_when_the_user_holds_can_read_key(self, client: AsyncClient, db_session, openfga_client):
        # Arrange
        reader = UserSQLFactory(regular_user=True)
        reader_key = await create_key(db_session, name="reader_key", user=reader, never_expires=True)
        user = UserSQLFactory()
        key = KeySQLFactory(user=user, never_expires=True)
        await db_session.flush()
        await openfga_client.write_tuples([ClientTuple(user=f"user:{reader.id}", relation="can_read_key", object="platform:api")])

        # Act
        response = await client.get(url=URL, params={"user": user.id}, headers={"Authorization": f"Bearer {reader_key.value}"})

        # Assert
        assert response.status_code == 200, response.text
        assert [item["id"] for item in response.json()["data"]] == [key.id]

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
