from fastapi import APIRouter, Depends, Request

from api.dependencies import auth_login_use_case_factory, auth_sso_login_use_case_factory
from api.domain.auth.errors import SSOAccessDeniedError, SsoInvalidSessionError, SsoProviderNotAvailableError
from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.plan.errors import PlanNotFoundError
from api.domain.project.errors import ProjectNotFoundError, ProjectUserAlreadyExistsError
from api.domain.role.errors import RoleNotFoundError
from api.domain.user.errors import InvalidUserPasswordError, UserAlreadyExistsError, UserNotFoundError
from api.infrastructure.fastapi.documentation import get_documentation_responses
from api.infrastructure.fastapi.endpoints.exceptions import (
    InvalidCredentialsHTTPException,
    OrganizationNotFoundHTTPException,
    PlanNotFoundHTTPException,
    ProjectNotFoundHTTPException,
    ProjectUserAlreadyExistsHTTPException,
    RoleNotFoundHTTPException,
    SSOAccessDeniedHTTPException,
    SsoInvalidSessionHTTPException,
    SsoProviderNotAvailableHTTPException,
    UserAlreadyExistsHTTPException,
    UserNotFoundHTTPException,
)
from api.infrastructure.fastapi.routes import EndpointRoute, RouterName
from api.infrastructure.fastapi.schemas.auth import AuthLoginBody, AuthLoginResponse, AuthSsoLoginBody
from api.use_cases.auth import (
    AuthLoginCommand,
    AuthLoginUseCase,
    AuthLoginUseCaseSuccess,
    AuthSsoLoginCommand,
    AuthSsoLoginUseCase,
    AuthSsoLoginUseCaseSuccess,
)

router = APIRouter(prefix="/v1", tags=[RouterName.AUTH.title()])


@router.post(
    path=EndpointRoute.AUTH_LOGIN,
    status_code=200,
    response_model=AuthLoginResponse,
    responses=get_documentation_responses([InvalidCredentialsHTTPException], add_auth_exceptions=False),
)
async def login(body: AuthLoginBody, auth_login_use_case: AuthLoginUseCase = Depends(auth_login_use_case_factory)):
    command = AuthLoginCommand(email=body.email, password=body.password)
    result = await auth_login_use_case.execute(command=command)

    match result:
        case AuthLoginUseCaseSuccess(key=key):
            return AuthLoginResponse.model_validate(key, from_attributes=True)
        case InvalidUserPasswordError() | UserNotFoundError():
            raise InvalidCredentialsHTTPException()


@router.post(
    path=EndpointRoute.AUTH_SSO_LOGIN,
    status_code=200,
    response_model=AuthLoginResponse,
    responses=get_documentation_responses(
        [
            OrganizationNotFoundHTTPException,
            RoleNotFoundHTTPException,
            PlanNotFoundHTTPException,
            UserNotFoundHTTPException,
            UserAlreadyExistsHTTPException,
            SSOAccessDeniedHTTPException,
            SsoInvalidSessionHTTPException,
            SsoProviderNotAvailableHTTPException,
            ProjectNotFoundHTTPException,
            ProjectUserAlreadyExistsHTTPException,
        ],
        add_auth_exceptions=False,
    ),
)
async def sso_login(
    request: Request,
    body: AuthSsoLoginBody,
    auth_sso_login_use_case: AuthSsoLoginUseCase = Depends(auth_sso_login_use_case_factory),
):
    session_cookie = request.headers.get("cookie")
    if not session_cookie:
        raise SsoInvalidSessionHTTPException()

    command = AuthSsoLoginCommand(
        session_cookie=session_cookie,
        sub=body.sub,
        iss=body.iss,
        exp=body.exp,
        claims=body.claims,
    )
    result = await auth_sso_login_use_case.execute(command=command)

    match result:
        case AuthSsoLoginUseCaseSuccess(key=key):
            return AuthLoginResponse.model_validate(key, from_attributes=True)
        case SsoInvalidSessionError():
            raise SsoInvalidSessionHTTPException()
        case SsoProviderNotAvailableError():
            raise SsoProviderNotAvailableHTTPException()
        case RoleNotFoundError(id=role_id, name=name):
            raise RoleNotFoundHTTPException(role_id=role_id, name=name)
        case PlanNotFoundError(id=plan_id):
            raise PlanNotFoundHTTPException(plan_id=plan_id)
        case OrganizationNotFoundError(id=organization_id, name=name):
            raise OrganizationNotFoundHTTPException(organization_id=organization_id, name=name)
        case UserNotFoundError(id=user_id, email=email):
            raise UserNotFoundHTTPException(user_id=user_id, email=email)
        case UserAlreadyExistsError(email=email):
            raise UserAlreadyExistsHTTPException(email=email)
        case SSOAccessDeniedError():
            raise SSOAccessDeniedHTTPException()
        case ProjectNotFoundError(id=project_id):
            raise ProjectNotFoundHTTPException(project_id)
        case ProjectUserAlreadyExistsError(project_id=project_id, user_id=user_id):
            raise ProjectUserAlreadyExistsHTTPException(project_id=project_id, user_id=user_id)
