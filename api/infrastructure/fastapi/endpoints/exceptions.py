from fastapi import HTTPException
from humanize import naturalsize

from api.domain.plan.entities import LimitType


# 400
class InconsistentModelMaxContextLengthHTTPException(HTTPException):
    status_code = 400
    detail = "Inconsistent max context length for {model_name}. Expected: {expected_length}. Actual: {actual_length}"

    def __init__(self, input_max_context_length: int | None, model_max_context_length: int | None, model_name: str) -> None:
        super().__init__(
            status_code=self.status_code,
            detail=f"Inconsistent max context length for {model_name}. Expected: {model_max_context_length}. Actual: {input_max_context_length}",
        )


class InconsistentModelQosLimitHTTPException(HTTPException):
    status_code = 400
    detail = "Inconsistent qos_limit for router {router_id}: its open providers must all have a qos_limit, or none of them."

    def __init__(self, router_id: int) -> None:
        super().__init__(
            status_code=self.status_code,
            detail=f"Inconsistent qos_limit for router {router_id}: its open providers must all have a qos_limit, or none of them.",
        )


class InconsistentModelVectorSizeHTTPException(HTTPException):
    status_code = 400
    detail = "Inconsistent vector size for {model_name}. Expected: {expected_size}. Actual: {actual_size}"

    def __init__(self, input_vector_size: int | None, model_vector_size: int | None, model_name: str) -> None:
        super().__init__(
            status_code=self.status_code,
            detail=f"Inconsistent vector size for {model_name}. Expected: {model_vector_size}. Actual: {input_vector_size}",
        )


class InvalidProviderTypeHTTPException(HTTPException):
    status_code = 400
    detail = "Invalid model provider type {input_type} for {expected_type} router."

    def __init__(self, incorrect_provider_type: str, router_type: str) -> None:
        super().__init__(status_code=self.status_code, detail=f"Invalid model provider type {incorrect_provider_type} for {router_type} router.")


class KeyNameReservedHTTPException(HTTPException):
    status_code = 400
    detail = "Key name {name} is reserved."

    def __init__(self, name: str) -> None:
        super().__init__(status_code=self.status_code, detail=f"Key name {name} is reserved.")


class KeyExpirationInvalidHTTPException(HTTPException):
    status_code = 400
    detail = "Key expiration timestamp cannot be greater than {max_expiration_days} days from now."

    def __init__(self, max_expiration_days: int) -> None:
        super().__init__(
            status_code=self.status_code,
            detail=f"Key expiration timestamp cannot be greater than {max_expiration_days} days from now.",
        )


# 401
class InvalidAPIKeyHTTPException(HTTPException):
    status_code = 401
    detail = "Invalid API key."

    def __init__(self) -> None:
        super().__init__(status_code=self.status_code, detail=self.detail)


class InvalidCredentialsHTTPException(HTTPException):
    status_code = 401
    detail = "Invalid email or password."

    def __init__(self) -> None:
        super().__init__(status_code=self.status_code, detail=self.detail)


class InvalidCurrentPasswordHTTPException(HTTPException):
    status_code = 401
    detail = "Invalid current password."

    def __init__(self) -> None:
        super().__init__(status_code=self.status_code, detail=self.detail)


class InvalidAuthenticationSchemeHTTPException(HTTPException):
    status_code = 401
    detail = "Invalid authentication scheme."

    def __init__(self) -> None:
        super().__init__(status_code=self.status_code, detail=self.detail)


class SsoInvalidSessionHTTPException(HTTPException):
    status_code = 401
    detail = "Invalid SSO session."

    def __init__(self) -> None:
        super().__init__(status_code=self.status_code, detail=self.detail)


# 403
class AccountExpiredHTTPException(HTTPException):
    status_code = 403
    detail = "Your account has expired. Please contact support to renew your account."

    def __init__(self) -> None:
        super().__init__(status_code=self.status_code, detail=self.detail)


class NotAdminUserHTTPException(HTTPException):
    status_code = 403
    detail = "User has no admin rights."

    def __init__(self) -> None:
        super().__init__(status_code=self.status_code, detail=self.detail)


class UnauthorizedActionHTTPException(HTTPException):
    status_code = 403
    detail = "User {user_id} is not allowed to perform this action."

    def __init__(self, user_id: int) -> None:
        super().__init__(status_code=self.status_code, detail=f"User {user_id} is not allowed to perform this action.")


class SSOAccessDeniedHTTPException(HTTPException):
    status_code = 403
    detail = "Access denied, please contact your administrator."

    def __init__(self) -> None:
        super().__init__(status_code=self.status_code, detail=self.detail)


# 404
class ModelNotFoundHTTPException(HTTPException):
    status_code = 404
    detail = "Model {name} not found."

    def __init__(self, name: str) -> None:
        super().__init__(status_code=self.status_code, detail=f"Model {name} not found.")


class PlanAlreadyExistsHTTPException(HTTPException):
    status_code = 409
    detail = "Plan {name} already exists."

    def __init__(self, name: str):
        super().__init__(status_code=self.status_code, detail=f"Plan {name} already exists.")


class PlanNotFoundHTTPException(HTTPException):
    status_code = 404
    detail = "Plan {plan_id} not found."

    def __init__(self, plan_id: int | None = None) -> None:
        detail = f"Plan {plan_id} not found." if plan_id is not None else "Plan not found."
        super().__init__(status_code=self.status_code, detail=detail)


class PlanHasUsersHTTPException(HTTPException):
    status_code = 409
    detail = "Plan {plan_id} still has users and cannot be removed."

    def __init__(self, plan_id: int) -> None:
        super().__init__(status_code=409, detail=f"Plan {plan_id} still has users and cannot be removed.")


class UserNotInProjectOrganizationHTTPException(HTTPException):
    status_code = 409
    detail = "User {user_id} does not belong to the organization of project {project_id}."

    def __init__(self, user_id: int, project_id: int) -> None:
        super().__init__(status_code=self.status_code, detail=f"User {user_id} does not belong to the organization of project {project_id}.")


class UserNotRemovableFromDefaultProjectHTTPException(HTTPException):
    status_code = 409
    detail = "User {user_id} cannot be removed from project {project_id}, the default project of their organization."

    def __init__(self, user_id: int, project_id: int) -> None:
        super().__init__(
            status_code=self.status_code,
            detail=f"User {user_id} cannot be removed from project {project_id}, the default project of their organization.",
        )


class ProjectIsDefaultHTTPException(HTTPException):
    status_code = 409
    detail = "Project {project_id} is the default project of its organization and cannot be removed."

    def __init__(self, project_id: int) -> None:
        super().__init__(
            status_code=self.status_code, detail=f"Project {project_id} is the default project of its organization and cannot be removed."
        )


class ProjectUserNotFoundHTTPException(HTTPException):
    status_code = 404
    detail = "User {user_id} is not in project {project_id}."

    def __init__(self, project_id: int, user_id: int) -> None:
        super().__init__(status_code=self.status_code, detail=f"User {user_id} is not in project {project_id}.")


class ProjectUserAlreadyExistsHTTPException(HTTPException):
    status_code = 409
    detail = "User {user_id} is already in project {project_id}."

    def __init__(self, project_id: int, user_id: int) -> None:
        super().__init__(status_code=self.status_code, detail=f"User {user_id} is already in project {project_id}.")


class ProjectNotFoundHTTPException(HTTPException):
    status_code = 404
    detail = "Project {project_id} not found."

    def __init__(self, project_id: int) -> None:
        super().__init__(status_code=self.status_code, detail=f"Project {project_id} not found.")


class RoleNotFoundHTTPException(HTTPException):
    status_code = 404
    detail = "Role {role_id}|{name} not found."

    def __init__(self, role_id: int | None = None, name: str | None = None) -> None:
        if role_id is not None:
            detail = f"Role {role_id} not found."
        elif name is not None:
            detail = f"Role {name} not found."
        else:
            detail = "Role not found."

        super().__init__(status_code=self.status_code, detail=detail)


class OrganizationNotFoundHTTPException(HTTPException):
    status_code = 404
    detail = "Organization {organization_id}|{name} not found."

    def __init__(self, organization_id: int | None = None, name: str | None = None) -> None:
        if organization_id is not None:
            detail = f"Organization {organization_id} not found."
        elif name is not None:
            detail = f"Organization {name} not found."
        else:
            detail = "Organization not found."

        super().__init__(status_code=self.status_code, detail=detail)


class RouterNotFoundHTTPException(HTTPException):
    status_code = 404
    detail = "Model router {router_id} not found."

    def __init__(self, router_id: int) -> None:
        super().__init__(status_code=self.status_code, detail=f"Model router {router_id} not found.")


class ProviderNotFoundHTTPException(HTTPException):
    status_code = 404
    detail = "Model provider {provider_id} not found."

    def __init__(self, provider_id: int) -> None:
        super().__init__(status_code=self.status_code, detail=f"Model provider {provider_id} not found.")


class UserNotFoundHTTPException(HTTPException):
    status_code = 404
    detail = "User {user_id}|{email} not found."

    def __init__(self, user_id: int | None = None, email: str | None = None) -> None:

        if user_id is not None:
            detail = f"User {user_id} not found."
        elif email is not None:
            detail = f"User {email} not found."
        else:
            detail = "User not found."

        super().__init__(status_code=self.status_code, detail=detail)


class KeyNotFoundHTTPException(HTTPException):
    status_code = 404
    detail = "Key {key_id} not found."

    def __init__(self, key_id: int) -> None:
        super().__init__(status_code=self.status_code, detail=f"Key {key_id} not found.")


# 409
class UserAlreadyExistsHTTPException(HTTPException):
    status_code = 409
    detail = "User {email} already exists."

    def __init__(self, email: str):
        super().__init__(status_code=self.status_code, detail=f"User {email} already exists.")


class UserHasNoPasswordHTTPException(HTTPException):
    status_code = 409
    detail = "User {user_id} has no current password set."

    def __init__(self, user_id: int) -> None:
        super().__init__(status_code=self.status_code, detail=f"User {user_id} has no current password set.")


class RoleAlreadyExistsHTTPException(HTTPException):
    status_code = 409
    detail = "Role {role_name} already exists."

    def __init__(self, name: str):
        super().__init__(status_code=self.status_code, detail=f"Role {name} already exists.")


class RouterAliasAlreadyExistsHTTPException(HTTPException):
    status_code = 409
    detail = "Following aliases already exist: '{router_aliases}'"

    def __init__(self, aliases: list[str]):
        super().__init__(status_code=self.status_code, detail=f"Following aliases already exist: '{aliases}'")


class RouterAlreadyExistsHTTPException(HTTPException):
    status_code = 409
    detail = "Router {router_name} already exists."

    def __init__(self, name: str):
        super().__init__(status_code=self.status_code, detail=f"Router {name} already exists.")


class OrganizationAlreadyExistsHTTPException(HTTPException):
    status_code = 409
    detail = "Organization {name} already exists."

    def __init__(self, name: str):
        super().__init__(status_code=self.status_code, detail=f"Organization {name} already exists.")


class ProviderAlreadyExistsHTTPException(HTTPException):
    status_code = 409
    detail = "Model provider {model_name} for url {url} already exists for router {router_id}."

    def __init__(self, model_name: str, url: str, router_id: int) -> None:
        super().__init__(status_code=409, detail=f"Model provider {model_name} for url {url} already exists for router {router_id}.")


class RoleHasUsersHTTPException(HTTPException):
    status_code = 409
    detail = "Role {role_id} still has users and cannot be removed."

    def __init__(self, role_id: int) -> None:
        super().__init__(status_code=409, detail=f"Role {role_id} still has users and cannot be removed.")


class RoleAdminPermissionChangeHTTPException(HTTPException):
    status_code = 409
    detail = "The admin permission of role {role_id} cannot be added or removed."

    def __init__(self, role_id: int) -> None:
        super().__init__(status_code=409, detail=f"The admin permission of role {role_id} cannot be added or removed.")


class OrganizationHasUsersHTTPException(HTTPException):
    status_code = 409
    detail = "Organization {organization_id} still has users and cannot be removed."

    def __init__(self, organization_id: int) -> None:
        super().__init__(status_code=409, detail=f"Organization {organization_id} still has users and cannot be removed.")


class UserHasRoutersHTTPException(HTTPException):
    status_code = 409
    detail = "User {user_id} still has routers and cannot be removed."

    def __init__(self, user_id: int) -> None:
        super().__init__(status_code=409, detail=f"User {user_id} still has routers and cannot be removed.")


class UserHasProvidersHTTPException(HTTPException):
    status_code = 409
    detail = "User {user_id} still has providers and cannot be removed."

    def __init__(self, user_id: int) -> None:
        super().__init__(status_code=409, detail=f"User {user_id} still has providers and cannot be removed.")


# 413
class FileSizeLimitExceededHTTPException(HTTPException):
    status_code = 413
    detail = "File size limit exceeded. Expected: {expected_size}. Actual: {size}."

    def __init__(self, size: int, expected_size: int) -> None:
        size, expected_size = naturalsize(size), naturalsize(expected_size)
        super().__init__(status_code=self.status_code, detail=f"File size limit exceeded. Expected: {expected_size}. Actual: {size}.")


# 422
class TextNotTokenizableHTTPException(HTTPException):
    status_code = 422
    detail = "The prompt cannot be tokenized: it may contain a run of whitespace too long to process."

    def __init__(self) -> None:
        super().__init__(status_code=self.status_code, detail=self.detail)


class WrongModelTypeHTTPException(HTTPException):
    status_code = 422
    detail = "Model has wrong type. Expected: {expected_type}. Actual: {actual_type}."

    def __init__(self, actual_type: str, expected_type: str) -> None:
        super().__init__(status_code=422, detail=f"Model has wrong type. Expected: {expected_type}. Actual: {actual_type}.")


class UnsupportedResponsesParametersHTTPException(HTTPException):
    status_code = 422
    detail = "(Currently) Unsupported parameters for v1/responses endpoint: {unsupported_params}."

    def __init__(self, unsupported_params: list[str]) -> None:
        super().__init__(status_code=422, detail=f"(Currently) Unsupported parameters for v1/responses endpoint: {unsupported_params}.")


# 424
class ProviderNotReachableHTTPException(HTTPException):
    status_code = 424
    detail = "Model provider {name} not reachable ({status_code}): {detail}"

    def __init__(self, name: str, status_code: int, detail: str) -> None:
        super().__init__(status_code=self.status_code, detail=f"Model provider {name} not reachable ({status_code}): {detail}")


class ProvidersUpdateRejectedHTTPException(HTTPException):
    status_code = 400
    detail = 'Providers of the update are refused, and none is updated: [{"provider_id": <id>, "field": <the field at fault, or null>, "status_code": <status>, "message": <message>}], with the status and message the update of that single provider returns.'  # fmt: off

    def __init__(self, rejections: list[tuple[int, str | None, HTTPException]]) -> None:
        super().__init__(
            status_code=self.status_code,
            detail=[
                {"provider_id": provider_id, "field": field, "status_code": cause.status_code, "message": cause.detail}
                for provider_id, field, cause in rejections
            ],
        )


class ProviderInvalidResponseHTTPException(HTTPException):
    status_code = 424
    detail = "Model provider {name} returned an invalid response: {detail}"

    def __init__(self, name: str, detail: str) -> None:
        super().__init__(status_code=self.status_code, detail=f"Model provider {name} returned an invalid response: {detail}")


# 429
class RateLimitExceededHTTPException(HTTPException):
    status_code = 429
    detail = "Token/request limit per minute/day exceeded."

    def __init__(self, limit_type: LimitType, headers: dict[str, str]) -> None:
        match limit_type:
            case LimitType.TPM:
                detail = "Token limit per minute exceeded."
            case LimitType.TPD:
                detail = "Token limit per day exceeded."
            case LimitType.RPM:
                detail = "Request limit per minute exceeded."
            case LimitType.RPD:
                detail = "Request limit per day exceeded."
        super().__init__(status_code=self.status_code, detail=detail, headers=headers)


# 500
class InternalServerHTTPException(HTTPException):
    status_code = 500
    detail = "An unexpected error occurred"

    def __init__(self) -> None:
        super().__init__(status_code=self.status_code, detail=self.detail)


class UnsupportedProviderEndpointHTTPException(HTTPException):
    status_code = 500
    detail = "Model provider type {provider_type} does not support the {endpoint} endpoint."

    def __init__(self, endpoint: str, provider_type: str | None = None) -> None:
        super().__init__(
            status_code=self.status_code,
            detail=f"Model provider type {provider_type} does not support the {endpoint} endpoint.",
        )


# 503
class ModelIsTooBusyExceptionHTTPException(HTTPException):
    status_code = 503
    detail = "Model is too busy, please try again later."

    def __init__(self, retry_after: int = 10) -> None:
        super().__init__(
            status_code=self.status_code,
            detail="Model is too busy, please try again later.",
            headers={"Retry-After": str(retry_after)},
        )


class SsoProviderNotAvailableHTTPException(HTTPException):
    status_code = 503
    detail = "SSO provider is not available."

    def __init__(self) -> None:
        super().__init__(status_code=self.status_code, detail=self.detail)
