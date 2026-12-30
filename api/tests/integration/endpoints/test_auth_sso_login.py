from typing import Any
from unittest.mock import AsyncMock

from fastapi import Depends
import httpx
from httpx import AsyncClient
from openfga_sdk.client.models import ClientTuple
from openfga_sdk.models import ReadRequestTupleKey
import pytest
import pytest_asyncio
import respx
from sqlalchemy import select

from api.dependencies import (
    _get_organization_authorization,
    _get_project_authorization,
    _get_user_authorization,
    _key_encoder,
    auth_sso_login_use_case_factory,
    get_postgres_session,
)
from api.domain.auth.errors import SSOAccessDeniedError, SsoInvalidSessionError, SsoProviderNotAvailableError
from api.domain.key.entities import SYSTEM_PLAYGROUND_KEY_NAME
from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.plan.errors import PlanNotFoundError
from api.domain.project.entities import ProjectUserRole
from api.domain.project.errors import ProjectNotFoundError, ProjectUserAlreadyExistsError
from api.domain.user.entities import PlatformAccess, PlatformPermission
from api.domain.user.errors import UserAlreadyExistsError, UserNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.http import HttpAuthSsoSessionValidator
from api.infrastructure.openfga import OpenFgaAuthorizationClient, OpenFgaUserAuthorization
from api.infrastructure.postgres import (
    PostgresKeyRepository,
    PostgresOrganizationRepository,
    PostgresProjectRepository,
    PostgresProjectUserRepository,
    PostgresUserRepository,
)
from api.infrastructure.postgres.models import ProjectUser as ProjectUserTable
from api.infrastructure.postgres.models import User as UserTable
from api.tests.integration.factories.sql import OrganizationSQLFactory, PlanSQLFactory, ProjectSQLFactory, ProjectUserSQLFactory, UserSQLFactory
from api.use_cases.auth import AuthSsoLoginUseCase

URL = f"/v1{EndpointRoute.AUTH_SSO_LOGIN}"

PLAYGROUND_URL = "http://playground:8501"
AUTH_URL = f"{PLAYGROUND_URL}/oauth2/auth"
SESSION_COOKIE = "_oauth2_proxy_opengatellm=valid-session"
ISSUER_URL = "https://issuer.example.com"
SUBJECT = "oidc-subject"
TOKEN_EXPIRES = 1893456000
EMAIL = "sso-user@test.com"


def _valid_body(**overrides) -> dict:
    body = {
        "sub": SUBJECT,
        "iss": ISSUER_URL,
        "exp": TOKEN_EXPIRES,
        "claims": {
            "name": "SSO User",
        },
    }
    body.update(overrides)
    return body


def _sso_login_headers(**overrides) -> dict:
    headers = {"Cookie": SESSION_COOKIE}
    headers.update(overrides)
    return headers


def _mock_valid_session(email: str = EMAIL) -> None:
    respx.get(url=AUTH_URL).mock(
        return_value=httpx.Response(
            status_code=202,
            headers={"X-Auth-Request-Email": email, "X-Auth-Request-User": email},
        )
    )


class ClaimsAuthSsoLoginUseCase(AuthSsoLoginUseCase):
    async def get_is_admin(self, claims: dict[str, Any]) -> bool:
        return claims.get("is_admin", False)

    async def get_permissions(self, claims: dict[str, Any]) -> list[PlatformPermission]:
        return [PlatformPermission(permission) for permission in claims.get("permissions", [])]


def _oidc_auth_sso_login_use_case_factory(default_organization_id: int, default_plan_id: int):
    def factory(
        postgres_session=Depends(get_postgres_session),
        key_encoder=Depends(_key_encoder),
        user_authorization=Depends(_get_user_authorization),
        organization_authorization=Depends(_get_organization_authorization),
        project_authorization=Depends(_get_project_authorization),
    ) -> AuthSsoLoginUseCase:
        return ClaimsAuthSsoLoginUseCase(
            key_repository=PostgresKeyRepository(key_encoder=key_encoder, postgres_session=postgres_session),
            organization_repository=PostgresOrganizationRepository(postgres_session=postgres_session),
            user_repository=PostgresUserRepository(postgres_session=postgres_session),
            auth_sso_session_validator=HttpAuthSsoSessionValidator(auth_playground_url=PLAYGROUND_URL),
            user_authorization=user_authorization,
            organization_authorization=organization_authorization,
            project_repository=PostgresProjectRepository(postgres_session=postgres_session),
            project_authorization=project_authorization,
            project_user_repository=PostgresProjectUserRepository(postgres_session=postgres_session),
            auth_login_type="oidc",
            auth_sso_default_organization_id=default_organization_id,
            auth_sso_default_plan_id=default_plan_id,
        )

    return factory


@pytest.mark.asyncio(loop_scope="session")
class TestAuthSsoLogin:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session, app):
        plan = PlanSQLFactory()
        self.plan = plan
        organization = OrganizationSQLFactory()
        self.default_project = ProjectSQLFactory(organization=organization, default=True)
        await db_session.flush()
        self.user = UserSQLFactory(email=EMAIL, plan=plan, organization=organization, sub=SUBJECT, iss=ISSUER_URL)
        await db_session.flush()
        app.dependency_overrides[auth_sso_login_use_case_factory] = _oidc_auth_sso_login_use_case_factory(
            default_organization_id=organization.id,
            default_plan_id=plan.id,
        )

    @respx.mock
    async def test_returns_401_when_cookie_header_is_missing(self, client: AsyncClient):
        response = await client.post(url=URL, json=_valid_body())

        assert response.status_code == 401
        assert response.json().get("detail") == "Invalid SSO session."

    @respx.mock
    async def test_happy_path(self, client: AsyncClient):
        _mock_valid_session()

        response = await client.post(url=URL, json=_valid_body(), headers=_sso_login_headers())

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "key"
        assert data["name"] == SYSTEM_PLAYGROUND_KEY_NAME
        assert isinstance(data["id"], int)
        assert data["value"].startswith("sk-")
        assert isinstance(data["expires"], int)
        assert isinstance(data["created"], int)

    @respx.mock
    async def test_should_add_a_user_joining_through_sso_to_the_default_project_of_their_organization(
        self, client: AsyncClient, db_session, openfga_client
    ):
        # Arrange
        _mock_valid_session(email="new-sso-user@test.com")

        # Act
        response = await client.post(url=URL, json=_valid_body(sub="new-oidc-subject"), headers=_sso_login_headers())

        # Assert
        assert response.status_code == 200, response.text
        user_id = await db_session.scalar(select(UserTable.id).where(UserTable.email == "new-sso-user@test.com"))
        project_users = (
            await db_session.execute(select(ProjectUserTable.project_id, ProjectUserTable.role).where(ProjectUserTable.user_id == user_id))
        ).all()
        assert project_users == [(self.default_project.id, "user")]
        project_memberships = await openfga_client.read(ReadRequestTupleKey(user=f"user:{user_id}", relation="user", object="project:"))
        assert [membership.key.object for membership in project_memberships.tuples] == [f"project:{self.default_project.id}"]

    @respx.mock
    async def test_should_move_a_user_from_the_projects_of_their_previous_organization_when_sso_moves_them(
        self, client: AsyncClient, db_session, openfga_client
    ):
        # Arrange
        user = UserSQLFactory(email="moved-sso-user@test.com", plan=self.plan, sub="moved-oidc-subject", iss=ISSUER_URL)
        previous_projects = [
            ProjectUserSQLFactory(user=user, project=ProjectSQLFactory(organization=user.organization), role=ProjectUserRole.ADMIN),
            ProjectUserSQLFactory(user=user, project=ProjectSQLFactory(organization=user.organization), role=ProjectUserRole.USER),
        ]
        await db_session.flush()
        await openfga_client.write_tuples(
            [ClientTuple(user=f"user:{user.id}", relation="user", object=f"organization:{user.organization_id}")]
            + [
                ClientTuple(user=f"user:{user.id}", relation=membership.role, object=f"project:{membership.project_id}")
                for membership in previous_projects
            ]
        )
        _mock_valid_session(email="moved-sso-user@test.com")

        # Act
        response = await client.post(url=URL, json=_valid_body(sub="moved-oidc-subject"), headers=_sso_login_headers())

        # Assert
        assert response.status_code == 200, response.text
        project_users = (
            await db_session.execute(select(ProjectUserTable.project_id, ProjectUserTable.role).where(ProjectUserTable.user_id == user.id))
        ).all()
        assert project_users == [(self.default_project.id, "user")]
        project_memberships = await openfga_client.read(ReadRequestTupleKey(user=f"user:{user.id}", relation="user", object="project:"))
        assert [membership.key.object for membership in project_memberships.tuples] == [f"project:{self.default_project.id}"]
        project_administrations = await openfga_client.read(ReadRequestTupleKey(user=f"user:{user.id}", relation="admin", object="project:"))
        assert project_administrations.tuples == []

    @respx.mock
    async def test_should_replace_the_platform_relations_of_the_user_at_each_login(self, client: AsyncClient, openfga_client):
        # Arrange
        _mock_valid_session()
        relations = []

        # Act
        for claims in ({"is_admin": True}, {"permissions": ["can_read_user"]}, {}):
            response = await client.post(url=URL, json=_valid_body(claims=claims), headers=_sso_login_headers())
            assert response.status_code == 200, response.text
            platform_relations = await openfga_client.read(ReadRequestTupleKey(user=f"user:{self.user.id}", object="platform:api"))
            relations.append({relation_tuple.key.relation for relation_tuple in platform_relations.tuples})

        # Assert
        assert relations == [{"admin"}, {"can_read_user"}, set()]

    @respx.mock
    async def test_should_create_the_user_without_role_and_with_the_admin_relation(self, client: AsyncClient, db_session, openfga_client):
        # Arrange
        _mock_valid_session(email="new-sso-user@test.com")

        # Act
        response = await client.post(url=URL, json=_valid_body(sub="new-subject", claims={"is_admin": True}), headers=_sso_login_headers())

        # Assert
        assert response.status_code == 200, response.text
        statement = select(UserTable.id, UserTable.role_id).where(UserTable.email == "new-sso-user@test.com")
        user_id, role_id = (await db_session.execute(statement)).one()
        assert role_id is None
        platform_relations = await openfga_client.read(ReadRequestTupleKey(user=f"user:{user_id}", object="platform:api"))
        assert {relation_tuple.key.relation for relation_tuple in platform_relations.tuples} == {"admin"}

    @respx.mock
    async def test_should_not_create_the_user_when_openfga_fails(self, client: AsyncClient, app, db_session, openfga_client):
        # Arrange
        _mock_valid_session(email="new-sso-user@test.com")

        class FailingUserAuthorization(OpenFgaUserAuthorization):
            async def change_platform_access(self, user_id: int, access: PlatformAccess) -> None:
                raise ConnectionError("OpenFGA is unavailable")

        app.dependency_overrides[_get_user_authorization] = lambda: FailingUserAuthorization(
            openfga_client=OpenFgaAuthorizationClient(client=openfga_client)
        )

        # Act
        response = await client.post(url=URL, json=_valid_body(sub="new-subject", claims={"is_admin": True}), headers=_sso_login_headers())

        # Assert
        assert response.status_code == 500, response.text
        assert (await db_session.execute(select(UserTable.id).where(UserTable.email == "new-sso-user@test.com"))).scalar_one_or_none() is None

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (
                SsoInvalidSessionError(),
                401,
                "Invalid SSO session.",
            ),
            (
                SsoProviderNotAvailableError(),
                503,
                "SSO provider is not available.",
            ),
            (
                SSOAccessDeniedError(),
                403,
                "Access denied, please contact your administrator.",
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
                UserNotFoundError(email="missing@test.com"),
                404,
                "User missing@test.com not found.",
            ),
            (
                UserAlreadyExistsError(email="existing@test.com"),
                409,
                "User existing@test.com already exists.",
            ),
            (
                ProjectNotFoundError(id=99),
                404,
                "Project 99 not found.",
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
        app.dependency_overrides[auth_sso_login_use_case_factory] = lambda: mock_use_case

        response = await client.post(
            url=URL,
            json=_valid_body(),
            headers=_sso_login_headers(),
        )

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
