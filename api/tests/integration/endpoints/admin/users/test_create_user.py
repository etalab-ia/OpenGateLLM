from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

from httpx import AsyncClient
from openfga_sdk.models import ReadRequestTupleKey
import pytest
import pytest_asyncio
from sqlalchemy import select

from api.dependencies import _get_user_authorization, create_user_use_case_factory
from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.plan.errors import PlanNotFoundError
from api.domain.project.errors import ProjectNotFoundError, ProjectUserAlreadyExistsError
from api.domain.user.entities import PlatformAccess
from api.domain.user.errors import UserAlreadyExistsError, UserNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.openfga import OpenFgaAuthorizationClient, OpenFgaUserAuthorization
from api.infrastructure.postgres.models import ProjectUser as ProjectUserTable
from api.infrastructure.postgres.models import User as UserTable
from api.tests.helpers import create_key
from api.tests.integration.factories.sql import OrganizationSQLFactory, PlanSQLFactory, ProjectSQLFactory, UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_USERS}"


def _valid_body(plan_id: int = 1, organization_id: int = 1, **overrides) -> dict:
    body = {
        "email": "newuser@test.com",
        "password": "s3cr3tpw",
        "plan_id": plan_id,
        "organization_id": organization_id,
    }
    body.update(overrides)
    return body


@pytest.mark.asyncio(loop_scope="session")
class TestCreateUser:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session, grant_platform_admin):
        self.admin_user = UserSQLFactory()
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)
        await grant_platform_admin(self.admin_user.id)

    async def test_happy_path(self, client: AsyncClient, db_session, openfga_client):
        plan = PlanSQLFactory()
        organization = OrganizationSQLFactory()
        default_project = ProjectSQLFactory(organization=organization, default=True)
        await db_session.flush()

        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(plan_id=plan.id, organization_id=organization.id),
        )

        assert response.status_code == 201, response.text
        data = response.json()
        assert data["email"] == "newuser@test.com"
        assert isinstance(data["id"], int)
        assert data["is_admin"] is False
        assert data["permissions"] == []
        assert "role_id" not in data
        assert data["plan_id"] == plan.id
        assert data["organization_id"] == organization.id
        assert data["expires"] is None
        assert data["priority"] == 5
        assert isinstance(data["created"], int)
        assert isinstance(data["updated"], int)
        memberships = await openfga_client.read(ReadRequestTupleKey(user=f"user:{data['id']}", relation="user", object="organization:"))
        assert [membership.key.object for membership in memberships.tuples] == [f"organization:{organization.id}"]
        project_users = (
            await db_session.execute(select(ProjectUserTable.project_id, ProjectUserTable.role).where(ProjectUserTable.user_id == data["id"]))
        ).all()
        assert project_users == [(default_project.id, "user")]
        project_memberships = await openfga_client.read(ReadRequestTupleKey(user=f"user:{data['id']}", relation="user", object="project:"))
        assert [membership.key.object for membership in project_memberships.tuples] == [f"project:{default_project.id}"]

    async def test_should_only_store_the_admin_relation_when_the_user_is_admin(self, client: AsyncClient, db_session, openfga_client):
        # Arrange
        plan = PlanSQLFactory()
        organization = OrganizationSQLFactory()
        ProjectSQLFactory(organization=organization, default=True)
        await db_session.flush()

        # Act
        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(plan_id=plan.id, organization_id=organization.id, is_admin=True, permissions=["can_read_user"]),
        )

        # Assert
        assert response.status_code == 201, response.text
        assert response.json()["is_admin"] is True
        assert response.json()["permissions"] == []
        platform_relations = await openfga_client.read(ReadRequestTupleKey(user=f"user:{response.json()['id']}", object="platform:api"))
        assert {relation_tuple.key.relation for relation_tuple in platform_relations.tuples} == {"admin"}

    async def test_should_only_allow_the_granted_permissions_when_the_user_is_not_admin(self, client: AsyncClient, db_session, openfga_client):
        # Arrange
        plan = PlanSQLFactory()
        organization = OrganizationSQLFactory()
        ProjectSQLFactory(organization=organization, default=True)
        await db_session.flush()

        # Act
        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(plan_id=plan.id, organization_id=organization.id, permissions=["can_read_user", "can_create_router", "can_read_user"]),
        )

        # Assert
        assert response.status_code == 201, response.text
        assert response.json()["is_admin"] is False
        assert response.json()["permissions"] == ["can_create_router", "can_read_user"]
        user_id = response.json()["id"]
        platform_relations = await openfga_client.read(ReadRequestTupleKey(user=f"user:{user_id}", object="platform:api"))
        assert {relation_tuple.key.relation for relation_tuple in platform_relations.tuples} == {"can_read_user", "can_create_router"}

        user = await db_session.get(UserTable, user_id)
        key = await create_key(db_session, name="created_user_key", user=user, never_expires=True)
        headers = {"Authorization": f"Bearer {key.value}"}
        assert (await client.get(url=URL, headers=headers)).status_code == 200
        assert (await client.delete(url=f"{URL}/{user_id}", headers=headers)).status_code == 403

    async def test_should_not_create_the_user_when_openfga_fails(self, client: AsyncClient, app, db_session, openfga_client):
        # Arrange
        plan = PlanSQLFactory()
        organization = OrganizationSQLFactory()
        ProjectSQLFactory(organization=organization, default=True)
        await db_session.flush()

        class FailingUserAuthorization(OpenFgaUserAuthorization):
            async def change_platform_access(self, user_id: int, access: PlatformAccess) -> None:
                raise ConnectionError("OpenFGA is unavailable")

        app.dependency_overrides[_get_user_authorization] = lambda: FailingUserAuthorization(
            openfga_client=OpenFgaAuthorizationClient(client=openfga_client)
        )

        # Act
        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(plan_id=plan.id, organization_id=organization.id),
        )

        # Assert
        assert response.status_code == 500, response.text
        assert (await db_session.execute(select(UserTable.id).where(UserTable.email == "newuser@test.com"))).scalar_one_or_none() is None

    @pytest.mark.parametrize("permission", ["admin", "read_metric", "can_create_role"])
    async def test_should_reject_an_unknown_permission(self, client: AsyncClient, permission):
        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.value}"}, json=_valid_body(permissions=[permission]))

        # Assert
        assert response.status_code == 422, response.text
        assert [error["loc"] for error in response.json()["detail"]] == [["body", "permissions", 0]]

    @pytest.mark.parametrize("priority", [1, 10])
    async def test_should_save_the_priority_when_it_is_the_highest_or_the_lowest(self, client: AsyncClient, db_session, priority):
        # Arrange
        plan = PlanSQLFactory()
        organization = OrganizationSQLFactory()
        ProjectSQLFactory(organization=organization, default=True)
        await db_session.flush()

        # Act
        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(plan_id=plan.id, organization_id=organization.id, priority=priority),
        )

        # Assert
        assert response.status_code == 201, response.text
        assert response.json()["priority"] == priority

    @pytest.mark.parametrize("priority", [0, 11])
    async def test_should_reject_the_priority_when_it_is_out_of_range(self, client: AsyncClient, priority):
        # Act
        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(priority=priority),
        )

        # Assert
        assert response.status_code == 422, response.text
        assert [error["loc"] for error in response.json()["detail"]] == [["body", "priority"]]

    @pytest.mark.parametrize(
        "expires_delta",
        [
            pytest.param(timedelta(days=-1), id="past"),
            pytest.param(timedelta(days=30), id="future"),
        ],
    )
    async def test_round_trips_expires_as_unix_timestamp(self, client: AsyncClient, db_session, expires_delta):
        plan = PlanSQLFactory()
        organization = OrganizationSQLFactory()
        ProjectSQLFactory(organization=organization, default=True)
        await db_session.flush()
        expires = int((datetime.now(tz=UTC) + expires_delta).timestamp())

        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(plan_id=plan.id, organization_id=organization.id, expires=expires),
        )

        assert response.status_code == 201, response.text
        assert response.json()["expires"] == expires
        stored = (await db_session.execute(select(UserTable.expires).where(UserTable.id == response.json()["id"]))).scalar_one()
        assert stored == datetime.fromtimestamp(timestamp=expires, tz=UTC)

    @pytest.mark.parametrize(
        "body,expected_msg",
        [
            ({"email": "newuser@test.com"}, "Field required"),
            ({"email": "newuser@test.com", "password": None}, "Input should be a valid string"),
        ],
        ids=["missing_password", "null_password"],
    )
    async def test_rejects_missing_or_null_password(self, client: AsyncClient, body, expected_msg):
        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=body,
        )

        assert response.status_code == 422, response.text
        password_errors = [error for error in response.json()["detail"] if error["loc"][-1] == "password"]
        assert len(password_errors) == 1
        assert password_errors[0]["msg"] == expected_msg

    async def test_rejects_password_over_72_bytes(self, client: AsyncClient):
        # Arrange
        password_of_72_characters_and_73_bytes = "a" * 71 + "é"

        # Act
        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(password=password_of_72_characters_and_73_bytes),
        )

        # Assert
        assert response.status_code == 422, response.text
        errors = response.json()["detail"]
        assert len(errors) == 1
        assert errors[0]["loc"] == ["body", "password"]
        assert errors[0]["msg"] == "Value error, Password must be at most 72 bytes long."

    async def test_accepts_password_at_72_bytes(self, client: AsyncClient, db_session):
        # Arrange
        plan = PlanSQLFactory()
        organization = OrganizationSQLFactory()
        ProjectSQLFactory(organization=organization, default=True)
        await db_session.flush()
        password_of_72_bytes = "a" * 72

        # Act
        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(plan_id=plan.id, organization_id=organization.id, password=password_of_72_bytes),
        )

        # Assert
        assert response.status_code == 201, response.text

    async def test_rejects_missing_plan(self, client: AsyncClient):
        body = _valid_body()
        del body["plan_id"]

        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=body,
        )

        assert response.status_code == 422, response.text
        assert [error for error in response.json()["detail"] if error["loc"][-1] == "plan_id"]

    async def test_rejects_missing_organization(self, client: AsyncClient):
        body = _valid_body()
        del body["organization_id"]

        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=body,
        )

        assert response.status_code == 422, response.text
        assert [error for error in response.json()["detail"] if error["loc"][-1] == "organization_id"]

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (
                UserAlreadyExistsError(email="existing@test.com"),
                409,
                "User existing@test.com already exists.",
            ),
            (
                PlanNotFoundError(id=99),
                404,
                "Plan 99 not found.",
            ),
            (
                OrganizationNotFoundError(id=99),
                404,
                "Organization 99 not found.",
            ),
            (
                ProjectNotFoundError(id=99),
                404,
                "Project 99 not found.",
            ),
            (
                UserNotFoundError(id=99),
                404,
                "User 99 not found.",
            ),
            (
                ProjectUserAlreadyExistsError(project_id=99, user_id=7),
                409,
                "User 7 is already in project 99.",
            ),
        ],
    )
    async def test_error_maps_to_correct_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[create_user_use_case_factory] = lambda: mock_use_case

        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(),
        )

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    async def test_rejects_non_admin_user(self, client: AsyncClient, db_session):
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        response = await client.post(
            url=URL,
            headers={"Authorization": f"Bearer {key.value}"},
            json=_valid_body(),
        )

        assert response.status_code == 403, response.text
        assert response.json().get("detail") == f"User {regular_user.id} is not allowed to perform this action."

    @pytest.mark.parametrize(
        "headers,expected_status,expected_detail",
        [
            ({}, 401, "Not authenticated"),
            ({"Authorization": "Bearer invalid-token"}, 401, "Invalid API key."),
        ],
    )
    async def test_auth(self, client: AsyncClient, headers, expected_status, expected_detail):
        response = await client.post(url=URL, headers=headers, json=_valid_body())

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
