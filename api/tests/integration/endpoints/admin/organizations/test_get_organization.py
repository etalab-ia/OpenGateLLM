from unittest.mock import create_autospec

from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.dependencies import get_one_organization_use_case_factory
from api.domain.organization.errors import OrganizationNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import OrganizationSQLFactory, UserSQLFactory
from api.use_cases.admin.organizations import GetOneOrganizationUseCase

URL = f"/v1{EndpointRoute.ADMIN_ORGANIZATIONS}"


@pytest.mark.asyncio(loop_scope="session")
class TestGetOrganization:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session, grant_platform_admin):
        self.admin_user = UserSQLFactory()
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)
        await grant_platform_admin(self.admin_user.id)

    async def test_happy_path(self, client: AsyncClient, db_session):
        organization = OrganizationSQLFactory(name="my-organization")
        await db_session.flush()

        response = await client.get(
            url=f"{URL}/{organization.id}",
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "organization"
        assert data["id"] == organization.id
        assert data["name"] == "my-organization"

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (
                OrganizationNotFoundError(id=999),
                404,
                "Organization 999 not found.",
            ),
        ],
    )
    async def test_should_map_each_domain_error_to_its_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        mock_use_case = create_autospec(GetOneOrganizationUseCase, instance=True, spec_set=True)
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[get_one_organization_use_case_factory] = lambda: mock_use_case

        response = await client.get(
            url=f"{URL}/999",
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_platform_admin(self, client: AsyncClient, db_session):
        # Arrange
        organization = OrganizationSQLFactory()
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        # Act
        response = await client.get(url=f"{URL}/{organization.id}", headers={"Authorization": f"Bearer {key.value}"})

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
    async def test_auth(self, client: AsyncClient, headers, expected_status, expected_detail):
        response = await client.get(url=f"{URL}/1", headers=headers)

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
