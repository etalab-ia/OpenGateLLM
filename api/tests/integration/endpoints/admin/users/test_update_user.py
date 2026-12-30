import datetime as dt
from unittest.mock import AsyncMock

from httpx import AsyncClient
from openfga_sdk.client.models import ClientTuple
from openfga_sdk.models import ReadRequestTupleKey
import pytest
import pytest_asyncio
from sqlalchemy import select

from api.dependencies import _get_user_authorization, update_user_use_case_factory
from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.plan.errors import PlanNotFoundError
from api.domain.project.entities import ProjectUserRole
from api.domain.project.errors import ProjectNotFoundError, ProjectUserAlreadyExistsError
from api.domain.user.entities import PlatformAccess
from api.domain.user.errors import IncorrectCurrentPasswordError, UserAlreadyExistsError, UserNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.openfga import OpenFgaAuthorizationClient, OpenFgaUserAuthorization
from api.infrastructure.postgres.models import ProjectUser as ProjectUserTable
from api.infrastructure.postgres.models import User as UserTable
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import OrganizationSQLFactory, ProjectSQLFactory, ProjectUserSQLFactory, UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_USERS}"


def _valid_body(**overrides) -> dict:
    body = {
        "email": "updated@example.com",
        "name": "Updated Name",
        "is_admin": False,
        "permissions": [],
        "plan_id": 1,
        "organization_id": 1,
        "expires": None,
        "priority": 5,
    }
    body.update(overrides)
    return body


@pytest.mark.asyncio(loop_scope="session")
class TestUpdateUser:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session, grant_platform_admin):
        self.admin_user = UserSQLFactory()
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)
        await grant_platform_admin(self.admin_user.id)

    async def test_happy_path(self, client: AsyncClient, db_session, openfga_client):
        user = UserSQLFactory()
        previous_projects = [
            ProjectUserSQLFactory(user=user, project=ProjectSQLFactory(organization=user.organization), role=ProjectUserRole.ADMIN),
            ProjectUserSQLFactory(user=user, project=ProjectSQLFactory(organization=user.organization), role=ProjectUserRole.USER),
        ]
        organization = OrganizationSQLFactory()
        default_project = ProjectSQLFactory(organization=organization, default=True)
        await db_session.flush()
        await openfga_client.write_tuples(
            [ClientTuple(user=f"user:{user.id}", relation="user", object=f"organization:{user.organization_id}")]
            + [
                ClientTuple(user=f"user:{user.id}", relation=membership.role, object=f"project:{membership.project_id}")
                for membership in previous_projects
            ]
        )

        response = await client.patch(
            url=f"{URL}/{user.id}",
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(plan_id=user.plan_id, organization_id=organization.id, priority=2),
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["id"] == user.id
        assert data["email"] == "updated@example.com"
        assert data["name"] == "Updated Name"
        assert data["priority"] == 2
        assert data["is_admin"] is False
        assert data["permissions"] == []
        assert "role_id" not in data
        assert data["organization_id"] == organization.id
        memberships = await openfga_client.read(ReadRequestTupleKey(user=f"user:{user.id}", relation="user", object="organization:"))
        assert [membership.key.object for membership in memberships.tuples] == [f"organization:{organization.id}"]
        project_users = (
            await db_session.execute(select(ProjectUserTable.project_id, ProjectUserTable.role).where(ProjectUserTable.user_id == user.id))
        ).all()
        assert project_users == [(default_project.id, "user")]
        project_memberships = await openfga_client.read(ReadRequestTupleKey(user=f"user:{user.id}", relation="user", object="project:"))
        assert [membership.key.object for membership in project_memberships.tuples] == [f"project:{default_project.id}"]
        project_administrations = await openfga_client.read(ReadRequestTupleKey(user=f"user:{user.id}", relation="admin", object="project:"))
        assert project_administrations.tuples == []

    @pytest.mark.parametrize(
        "held_relations,rights,expected_relations",
        [
            pytest.param(["can_read_user"], {"permissions": ["can_read_plan"]}, {"can_read_plan"}, id="other-permissions"),
            pytest.param(["admin"], {"permissions": ["can_read_user"]}, {"can_read_user"}, id="admin-to-permissions"),
            pytest.param(["can_read_user"], {"is_admin": True, "permissions": ["can_read_user"]}, {"admin"}, id="permissions-to-admin"),
            pytest.param(["admin"], {}, set(), id="nothing-left"),
        ],
    )
    async def test_should_replace_the_platform_relations_of_the_user(
        self, client: AsyncClient, db_session, openfga_client, held_relations, rights, expected_relations
    ):
        # Arrange
        user = UserSQLFactory()
        await db_session.flush()
        await openfga_client.write_tuples(
            [ClientTuple(user=f"user:{user.id}", relation=relation, object="platform:api") for relation in held_relations]
        )

        # Act
        response = await client.patch(
            url=f"{URL}/{user.id}",
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(plan_id=user.plan_id, organization_id=user.organization_id, **rights),
        )

        # Assert
        assert response.status_code == 200, response.text
        assert response.json()["is_admin"] is ("admin" in expected_relations)
        assert response.json()["permissions"] == sorted(expected_relations - {"admin"})
        platform_relations = await openfga_client.read(ReadRequestTupleKey(user=f"user:{user.id}", object="platform:api"))
        assert {relation_tuple.key.relation for relation_tuple in platform_relations.tuples} == expected_relations

    async def test_should_not_update_the_user_when_openfga_fails(self, client: AsyncClient, app, db_session, openfga_client):
        # Arrange
        user = UserSQLFactory()
        await db_session.flush()

        class FailingUserAuthorization(OpenFgaUserAuthorization):
            async def change_platform_access(self, user_id: int, access: PlatformAccess) -> None:
                raise ConnectionError("OpenFGA is unavailable")

        app.dependency_overrides[_get_user_authorization] = lambda: FailingUserAuthorization(
            openfga_client=OpenFgaAuthorizationClient(client=openfga_client)
        )

        # Act
        response = await client.patch(
            url=f"{URL}/{user.id}",
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(plan_id=user.plan_id, organization_id=user.organization_id),
        )

        # Assert
        assert response.status_code == 500, response.text
        assert (await db_session.execute(select(UserTable.id).where(UserTable.email == "updated@example.com"))).scalar_one_or_none() is None

    async def test_clears_nullable_fields_sent_as_null(self, client: AsyncClient, db_session):
        user = UserSQLFactory(expires=dt.datetime.now() + dt.timedelta(days=30))
        await db_session.flush()

        response = await client.patch(
            url=f"{URL}/{user.id}",
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(plan_id=user.plan_id, organization_id=user.organization_id, name=None, expires=None),
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["name"] is None
        assert data["expires"] is None
        # organization is not nullable: the membership survives the update.
        assert data["organization_id"] == user.organization_id

    async def test_accepts_past_expiration_timestamp(self, client: AsyncClient, db_session):
        user = UserSQLFactory()
        await db_session.flush()
        expires = int((dt.datetime.now(tz=dt.UTC) - dt.timedelta(minutes=5)).timestamp())

        response = await client.patch(
            url=f"{URL}/{user.id}",
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(plan_id=user.plan_id, organization_id=user.organization_id, expires=expires),
        )

        assert response.status_code == 200, response.text
        assert response.json()["expires"] == expires

    @pytest.mark.parametrize("priority", [0, 11])
    async def test_should_reject_the_priority_when_it_is_out_of_range(self, client: AsyncClient, priority):
        # Act
        response = await client.patch(
            url=f"{URL}/1",
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(priority=priority),
        )

        # Assert
        assert response.status_code == 422, response.text
        assert [error["loc"] for error in response.json()["detail"]] == [["body", "priority"]]

    async def test_keeps_password_when_password_is_omitted(self, client: AsyncClient, db_session):
        user = UserSQLFactory()
        current_password = user.password
        await db_session.flush()

        response = await client.patch(
            url=f"{URL}/{user.id}",
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(plan_id=user.plan_id, organization_id=user.organization_id),
        )

        assert response.status_code == 200, response.text
        await db_session.refresh(user)
        assert user.password == current_password

    async def test_rejects_a_new_password_over_72_bytes(self, client: AsyncClient, db_session):
        # Arrange
        user = UserSQLFactory()
        await db_session.flush()
        password_of_72_characters_and_73_bytes = "a" * 71 + "é"
        body = _valid_body(
            organization_id=user.organization_id,
            current_password="current-password",
            password=password_of_72_characters_and_73_bytes,
        )

        # Act
        response = await client.patch(url=f"{URL}/{user.id}", headers={"Authorization": f"Bearer {self.key.value}"}, json=body)

        # Assert
        assert response.status_code == 422, response.text
        errors = response.json()["detail"]
        assert len(errors) == 1
        assert errors[0]["loc"] == ["body", "password"]
        assert errors[0]["msg"] == "Value error, Password must be at most 72 bytes long."

    async def test_rejects_a_current_password_over_72_bytes(self, client: AsyncClient, db_session):
        # Arrange
        user = UserSQLFactory()
        await db_session.flush()
        password_of_72_characters_and_73_bytes = "a" * 71 + "é"
        body = _valid_body(
            organization_id=user.organization_id,
            current_password=password_of_72_characters_and_73_bytes,
            password="new-password",
        )

        # Act
        response = await client.patch(url=f"{URL}/{user.id}", headers={"Authorization": f"Bearer {self.key.value}"}, json=body)

        # Assert
        assert response.status_code == 422, response.text
        errors = response.json()["detail"]
        assert len(errors) == 1
        assert errors[0]["loc"] == ["body", "current_password"]
        assert errors[0]["msg"] == "Value error, Password must be at most 72 bytes long."

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param({key: value for key, value in _valid_body().items() if key != "email"}, id="missing-required-field"),
            pytest.param(_valid_body(email=None), id="null-on-non-nullable-field"),
            pytest.param({key: value for key, value in _valid_body().items() if key != "organization_id"}, id="missing-organization"),
            pytest.param(_valid_body(organization_id=None), id="null-organization"),
            pytest.param({key: value for key, value in _valid_body().items() if key != "is_admin"}, id="missing-is-admin"),
            pytest.param({key: value for key, value in _valid_body().items() if key != "permissions"}, id="missing-permissions"),
            pytest.param(_valid_body(permissions=["can_create_role"]), id="unknown-permission"),
        ],
    )
    async def test_rejects_incomplete_body(self, client: AsyncClient, db_session, body):
        user = UserSQLFactory()
        await db_session.flush()

        response = await client.patch(
            url=f"{URL}/{user.id}",
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=body,
        )

        assert response.status_code == 422, response.text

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
                IncorrectCurrentPasswordError(user_id=1),
                401,
                "Invalid current password.",
            ),
            (
                ProjectNotFoundError(id=99),
                404,
                "Project 99 not found.",
            ),
            (
                ProjectUserAlreadyExistsError(project_id=99, user_id=1),
                409,
                "User 1 is already in project 99.",
            ),
        ],
    )
    async def test_error_maps_to_correct_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[update_user_use_case_factory] = lambda: mock_use_case

        response = await client.patch(
            url=f"{URL}/1",
            headers={"Authorization": f"Bearer {self.key.value}"},
            json=_valid_body(),
        )

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    async def test_rejects_non_admin_user(self, client: AsyncClient, db_session):
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        response = await client.patch(
            url=f"{URL}/1",
            headers={"Authorization": f"Bearer {key.value}"},
            json=_valid_body(),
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
        response = await client.patch(url=f"{URL}/1", headers=headers, json=_valid_body())

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
