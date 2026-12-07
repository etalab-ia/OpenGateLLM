from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.dependencies import update_me_info_use_case_factory
from api.domain.user.errors import IncorrectCurrentPasswordError, UserAlreadyExistsError, UserHasNoPasswordError, UserNotFoundError
from api.infrastructure.fastapi.endpoints.exceptions import AccountExpiredHTTPException
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import UserSQLFactory

URL = f"/v1{EndpointRoute.ME}"


@pytest.mark.asyncio(loop_scope="session")
class TestUpdateMeInfo:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.user = UserSQLFactory(regular_user=True, name="Original Name", email="original@example.com")
        self.key = await create_key(db_session, name="user_key", user=self.user, never_expires=True)

    async def test_happy_path(self, client: AsyncClient, db_session):
        response = await client.patch(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json={"email": "updated@example.com", "name": "Updated Name"},
        )

        assert response.status_code == 204, response.text
        assert response.content == b""

        await db_session.refresh(self.user)
        assert self.user.email == "updated@example.com"
        assert self.user.name == "Updated Name"

    async def test_rejects_current_password_without_new_password(self, client: AsyncClient):
        response = await client.patch(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json={"email": self.user.email, "name": self.user.name, "current_password": "old-password"},
        )

        assert response.status_code == 422, response.text
        assert any("password is required when current_password is provided" in error["msg"] for error in response.json()["detail"])

    async def test_rejects_a_new_password_over_72_bytes(self, client: AsyncClient):
        # Arrange
        password_of_72_characters_and_73_bytes = "a" * 71 + "é"
        body = {
            "email": self.user.email,
            "name": self.user.name,
            "current_password": "current-password",
            "password": password_of_72_characters_and_73_bytes,
        }

        # Act
        response = await client.patch(url=URL, headers={"Authorization": f"Bearer {self.key.value}"}, json=body)

        # Assert
        assert response.status_code == 422, response.text
        errors = response.json()["detail"]
        assert len(errors) == 1
        assert errors[0]["loc"] == ["body", "password"]
        assert errors[0]["msg"] == "Value error, Password must be at most 72 bytes long."

    async def test_rejects_a_current_password_over_72_bytes(self, client: AsyncClient):
        # Arrange
        password_of_72_characters_and_73_bytes = "a" * 71 + "é"
        body = {
            "email": self.user.email,
            "name": self.user.name,
            "current_password": password_of_72_characters_and_73_bytes,
            "password": "new-password",
        }

        # Act
        response = await client.patch(url=URL, headers={"Authorization": f"Bearer {self.key.value}"}, json=body)

        # Assert
        assert response.status_code == 422, response.text
        errors = response.json()["detail"]
        assert len(errors) == 1
        assert errors[0]["loc"] == ["body", "current_password"]
        assert errors[0]["msg"] == "Value error, Password must be at most 72 bytes long."

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (
                UserNotFoundError(id=1),
                404,
                "User 1 not found.",
            ),
            (
                UserAlreadyExistsError(email="taken@example.com"),
                409,
                "User taken@example.com already exists.",
            ),
            (
                IncorrectCurrentPasswordError(user_id=1),
                401,
                "Invalid current password.",
            ),
            (
                UserHasNoPasswordError(user_id=1),
                409,
                "User 1 has no current password set.",
            ),
        ],
    )
    async def test_error_maps_to_correct_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[update_me_info_use_case_factory] = lambda: mock_use_case

        response = await client.patch(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json={"email": self.user.email, "name": self.user.name},
        )

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    @pytest.mark.parametrize(
        "headers,expected_status,expected_detail",
        [
            ({}, 401, "Not authenticated"),
            ({"Authorization": "Bearer malformed-token"}, 401, "Invalid API key."),
            ({"Authorization": f"Bearer {INVALID_API_KEY}"}, 401, "Invalid API key."),
        ],
    )
    async def test_auth(self, client: AsyncClient, headers, expected_status, expected_detail):
        response = await client.patch(url=URL, headers=headers, json={"email": "user@example.com", "name": "User"})

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    async def test_rejects_expired_user(self, client: AsyncClient, db_session):
        expired_user = UserSQLFactory(role=self.user.role, expires=datetime.now(tz=UTC) - timedelta(days=1))
        key = await create_key(db_session, name="expired_user_key", user=expired_user, never_expires=True)
        response = await client.patch(
            url=URL, headers={"Authorization": f"Bearer {key.value}"}, json={"email": expired_user.email, "name": "New Name"}
        )

        assert response.status_code == 403, response.text
        assert response.json()["detail"] == AccountExpiredHTTPException.detail
