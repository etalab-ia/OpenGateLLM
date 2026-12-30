from collections.abc import AsyncGenerator
import random
from typing import Any

from fastapi import BackgroundTasks, Depends, Request
import redis.asyncio as redis
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from api.domain.auth import AuthSsoSessionValidator
from api.domain.authorization import AuthorizationClient
from api.domain.key import KeyEncoder, KeyRepository
from api.domain.model import ModelEnvironmentalImpactsComputer, ModelQuery, ModelTokenizer
from api.domain.monitoring import MonitoringAuthorization
from api.domain.organization import OrganizationAuthorization, OrganizationRepository
from api.domain.plan import PlanAuthorization
from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.provider import (
    ProviderAuthorization,
    ProviderClient,
    ProviderRepository,
)
from api.domain.role import PermissionRepository, RoleAuthorization
from api.domain.router import RouterAuthorization, RouterConcurrencyLimiter, RouterRateLimiter, RouterRepository, RouterWaitingQueue
from api.domain.usage import UsageContext, UsageRepository
from api.domain.user import AuthenticatedUserQuery, UserAuthorization, UserPasswordEncoder
from api.infrastructure.bcrypt import BcryptUserPasswordEncoder
from api.infrastructure.configuration import Configuration
from api.infrastructure.context import global_context
from api.infrastructure.ecologit import EcologitModelEnvironmentalImpactsComputer
from api.infrastructure.fastapi import NoOpRequestTracer, UsageRecorder
from api.infrastructure.fastapi.dependencies import request_context
from api.infrastructure.http import HttpAuthSsoSessionValidator, HttpProviderAdapterBuilder, HttpProviderClient
from api.infrastructure.jwt import JwtKeyEncoder
from api.infrastructure.langfuse import LangfuseRequestTracer
from api.infrastructure.openfga import (
    OpenFgaAuthorizationClient,
    OpenFgaMonitoringAuthorization,
    OpenFgaPlanAuthorization,
    OpenFgaProviderAuthorization,
    OpenFgaRoleAuthorization,
    OpenFgaUserAuthorization,
)
from api.infrastructure.openfga._openfgaorganizationauthorization import OpenFgaOrganizationAuthorization
from api.infrastructure.openfga._openfgaprojectauthorization import OpenFgaProjectAuthorization
from api.infrastructure.openfga._openfgarouterauthorization import OpenFgaRouterAuthorization
from api.infrastructure.postgres import (
    AutocommitSession,
    PostgresAuthenticatedUserQuery,
    PostgresKeyRepository,
    PostgresModelQuery,
    PostgresOrganizationRepository,
    PostgresPermissionRepository,
    PostgresPlanRepository,
    PostgresProjectRepository,
    PostgresProjectUserRepository,
    PostgresProviderRepository,
    PostgresRolesRepository,
    PostgresRouterRepository,
    PostgresUsageRepository,
    PostgresUserRepository,
)
from api.infrastructure.redis import RedisRouterConcurrencyLimiter, RedisRouterRateLimiter, RedisRouterWaitingQueue
from api.infrastructure.tiktoken import TiktokenModelTokenizer
from api.use_cases.admin.keys import CreateKeyUseCase, DeleteKeyUseCase, GetKeysUseCase, GetOneKeyUseCase, UpdateKeyUseCase
from api.use_cases.admin.organizations import (
    CreateOrganizationUseCase,
    DeleteOrganizationUseCase,
    GetOneOrganizationUseCase,
    GetOrganizationsUseCase,
    UpdateOrganizationUseCase,
)
from api.use_cases.admin.plans import CreatePlanUseCase, DeletePlanUseCase, GetOnePlanUseCase, GetPlansUseCase, UpdatePlanUseCase
from api.use_cases.admin.projects import (
    CreateProjectUserUseCase,
    DeleteProjectUseCase,
    DeleteProjectUserUseCase,
    GetOneProjectUseCase,
    GetProjectsUseCase,
    GetProjectUsersUseCase,
    UpdateProjectUseCase,
    UpdateProjectUserUseCase,
)
from api.use_cases.admin.providers import (
    CreateProviderUseCase,
    DeleteProviderUseCase,
    GetOneProviderUseCase,
    GetProvidersUseCase,
    UpdateProviderUseCase,
    UpdateRouterProvidersUseCase,
)
from api.use_cases.admin.roles import CreateRoleUseCase, DeleteRoleUseCase, GetOneRoleUseCase, GetRolesUseCase, UpdateRoleUseCase
from api.use_cases.admin.routers import CreateRouterUseCase, DeleteRouterUseCase, GetOneRouterUseCase, GetRoutersUseCase, UpdateRouterUseCase
from api.use_cases.admin.users import CreateUserUseCase, DeleteUserUseCase, GetOneUserUseCase, GetUsersUseCase, UpdateUserUseCase
from api.use_cases.audio import CreateAudioTranscriptionsUseCase
from api.use_cases.auth import AuthLoginUseCase, AuthSsoLoginUseCase
from api.use_cases.chat import CreateChatCompletionsUseCase
from api.use_cases.embeddings import CreateEmbeddingsUseCase
from api.use_cases.health import GetHealthModelsUseCase, ProviderLivenessProbe
from api.use_cases.limits import GetLimitsUseCase
from api.use_cases.me import GetMeUseCase, UpdateMeUseCase
from api.use_cases.models import GetModelsUseCase, GetOneModelUseCase
from api.use_cases.ocr import CreateOCRUseCase
from api.use_cases.organizations import (
    CreateMyProjectUserUseCase,
    DeleteMyProjectUseCase,
    DeleteMyProjectUserUseCase,
    GetMyOrganizationUseCase,
    GetMyProjectsUseCase,
    GetMyProjectUseCase,
    GetMyProjectUsersUseCase,
    UpdateMyProjectUseCase,
    UpdateMyProjectUserUseCase,
)
from api.use_cases.reranks import CreateRerankUseCase
from api.use_cases.responses import CreateResponsesUseCase
from api.use_cases.services import (
    ProviderCapabilitiesProbe,
    ProviderRequestForwarder,
    ProviderReserver,
    RequestAdmitter,
    UsageBiller,
)
from api.use_cases.usage import GetUsagesUseCase


# infrastructure
async def get_app_configuration(request: Request) -> Configuration:
    return request.app.state.configuration


async def get_postgres_session() -> AsyncGenerator[AsyncSession]:
    session_factory = global_context.postgres_session_factory
    async with session_factory() as postgres_session:
        try:
            yield postgres_session
            if postgres_session.in_transaction():
                await postgres_session.commit()
        except Exception:
            if postgres_session.in_transaction():
                await postgres_session.rollback()
            raise


async def get_autocommit_postgres_session() -> AsyncGenerator[AutocommitSession]:
    session_factory = global_context.autocommit_postgres_session_factory
    async with session_factory() as postgres_session:
        yield postgres_session


async def get_redis_client() -> AsyncGenerator[Redis, Any]:
    client = redis.Redis(connection_pool=global_context.redis_pool)
    yield client
    await client.aclose()


# queries
def _authenticated_user_query(session: AutocommitSession = Depends(get_autocommit_postgres_session)) -> AuthenticatedUserQuery:
    return PostgresAuthenticatedUserQuery(postgres_session=session)


def _model_query(session: AsyncSession) -> ModelQuery:
    return PostgresModelQuery(postgres_session=session)


# helpers
def _auth_sso_session_validator(configuration: Configuration = Depends(get_app_configuration)) -> AuthSsoSessionValidator:
    return HttpAuthSsoSessionValidator(auth_playground_url=configuration.settings.auth_playground_url)


def _key_encoder(configuration: Configuration = Depends(get_app_configuration)) -> KeyEncoder:
    return JwtKeyEncoder(secret_key=configuration.settings.auth_secret_key)


def _model_tokenizer() -> ModelTokenizer:
    return TiktokenModelTokenizer(model=global_context.tokenizer)


def _model_environmental_impacts_computer() -> ModelEnvironmentalImpactsComputer:
    return EcologitModelEnvironmentalImpactsComputer()


def _provider_adapter_builder() -> HttpProviderAdapterBuilder:
    return HttpProviderAdapterBuilder()


def _provider_client(provider_adapter_builder: HttpProviderAdapterBuilder = Depends(_provider_adapter_builder)) -> ProviderClient:
    return HttpProviderClient(adapter_builder=provider_adapter_builder)


def _router_concurrency_limiter(redis_client: Redis = Depends(get_redis_client)) -> RouterConcurrencyLimiter:
    return RedisRouterConcurrencyLimiter(redis_client=redis_client)


def _router_waiting_queue(redis_client: Redis = Depends(get_redis_client)) -> RouterWaitingQueue:
    return RedisRouterWaitingQueue(redis_client=redis_client)


def _provider_reserver(redis_client: Redis = Depends(get_redis_client)) -> ProviderReserver:
    return ProviderReserver(
        router_concurrency_limiter=_router_concurrency_limiter(redis_client),
        router_waiting_queue=_router_waiting_queue(redis_client),
        random_generator=random.Random(),
    )


def _provider_capabilities_probe(provider_client: ProviderClient = Depends(_provider_client)) -> ProviderCapabilitiesProbe:
    return ProviderCapabilitiesProbe(provider_client=provider_client)


def _provider_liveness_probe(provider_client: ProviderClient = Depends(_provider_client)) -> ProviderLivenessProbe:
    return ProviderLivenessProbe(provider_client=provider_client)


def _user_password_encoder() -> UserPasswordEncoder:
    return BcryptUserPasswordEncoder()


def _router_rate_limiter(background_tasks: BackgroundTasks, configuration: Configuration = Depends(get_app_configuration)) -> RouterRateLimiter:
    return RedisRouterRateLimiter(
        background_tasks=background_tasks,
        redis_pool=global_context.redis_pool,
        strategy=configuration.settings.rate_limiting_strategy,
        cached_tokens_discount=configuration.settings.rate_limiting_cached_tokens_discount,
    )


# authorization
def _authorization_client() -> AuthorizationClient:
    return OpenFgaAuthorizationClient(client=global_context.openfga_client)


def _get_organization_authorization(openfga_client: OpenFgaAuthorizationClient = Depends(_authorization_client)) -> OrganizationAuthorization:
    return OpenFgaOrganizationAuthorization(openfga_client=openfga_client)


def _get_project_authorization(openfga_client: OpenFgaAuthorizationClient = Depends(_authorization_client)) -> ProjectAuthorization:
    return OpenFgaProjectAuthorization(openfga_client=openfga_client)


def _get_user_authorization(openfga_client: OpenFgaAuthorizationClient = Depends(_authorization_client)) -> UserAuthorization:
    return OpenFgaUserAuthorization(openfga_client=openfga_client)


def _get_router_authorization(openfga_client: OpenFgaAuthorizationClient = Depends(_authorization_client)) -> RouterAuthorization:
    return OpenFgaRouterAuthorization(openfga_client=openfga_client)


def _get_provider_authorization(router_authorization: RouterAuthorization = Depends(_get_router_authorization)) -> ProviderAuthorization:
    return OpenFgaProviderAuthorization(router_authorization=router_authorization)


def _get_plan_authorization(openfga_client: OpenFgaAuthorizationClient = Depends(_authorization_client)) -> PlanAuthorization:
    return OpenFgaPlanAuthorization(openfga_client=openfga_client)


def _get_role_authorization(openfga_client: OpenFgaAuthorizationClient = Depends(_authorization_client)) -> RoleAuthorization:
    return OpenFgaRoleAuthorization(openfga_client=openfga_client)


def _get_monitoring_authorization(openfga_client: OpenFgaAuthorizationClient = Depends(_authorization_client)) -> MonitoringAuthorization:
    return OpenFgaMonitoringAuthorization(openfga_client=openfga_client)


# repositories
def _authentication_key_repository(
    key_encoder: KeyEncoder = Depends(_key_encoder),
    session: AutocommitSession = Depends(get_autocommit_postgres_session),
) -> KeyRepository:
    return PostgresKeyRepository(key_encoder=key_encoder, postgres_session=session)


def _key_repository(key_encoder: KeyEncoder = Depends(_key_encoder), session: AsyncSession = Depends(get_postgres_session)) -> KeyRepository:
    return PostgresKeyRepository(key_encoder=key_encoder, postgres_session=session)


def _organization_repository(session: AsyncSession) -> OrganizationRepository:
    return PostgresOrganizationRepository(postgres_session=session)


def _project_repository(session: AsyncSession) -> ProjectRepository:
    return PostgresProjectRepository(postgres_session=session)


def _project_user_repository(session: AsyncSession) -> ProjectUserRepository:
    return PostgresProjectUserRepository(postgres_session=session)


def _user_repository(session: AsyncSession) -> PostgresUserRepository:
    return PostgresUserRepository(postgres_session=session)


def _plan_repository(session: AsyncSession) -> PostgresPlanRepository:
    return PostgresPlanRepository(postgres_session=session)


def _role_repository(session: AsyncSession) -> PostgresRolesRepository:
    return PostgresRolesRepository(postgres_session=session)


def _router_repository(session: AsyncSession) -> PostgresRouterRepository:
    return PostgresRouterRepository(postgres_session=session)


def _permission_repository(session: AsyncSession) -> PermissionRepository:
    return PostgresPermissionRepository(postgres_session=session)


def _provider_repository(session: AsyncSession) -> ProviderRepository:
    return PostgresProviderRepository(postgres_session=session)


def _usage_repository(postgres_session: AutocommitSession = Depends(get_autocommit_postgres_session)) -> UsageRepository:
    return PostgresUsageRepository(postgres_session=postgres_session, session_factory=global_context.autocommit_postgres_session_factory)


def _usage_recorder(request: Request) -> UsageContext:
    context = request_context.get()
    recorder = UsageRecorder.open(
        tracer=LangfuseRequestTracer(client=global_context.langfuse) if global_context.langfuse is not None else NoOpRequestTracer(),
        request_id=context.id,
        # the matched route, so usage.endpoint keeps the value GET /v1/usage filters on
        endpoint=request.scope["route"].path,
        user=context.user,
        key=context.key,
    )
    context.usage_recorder = recorder

    return recorder


def _usage_biller(
    model_environmental_impacts_computer: ModelEnvironmentalImpactsComputer,
    model_tokenizer: ModelTokenizer,
    router_rate_limiter: RouterRateLimiter,
    usage_context: UsageContext,
    usage_repository: UsageRepository,
) -> UsageBiller:
    return UsageBiller(
        model_environmental_impacts_computer=model_environmental_impacts_computer,
        model_tokenizer=model_tokenizer,
        router_rate_limiter=router_rate_limiter,
        usage_context=usage_context,
        usage_repository=usage_repository,
    )


def _request_admitter(
    model_tokenizer: ModelTokenizer,
    router_rate_limiter: RouterRateLimiter,
    router_repository: RouterRepository,
    usage_context: UsageContext,
) -> RequestAdmitter:
    return RequestAdmitter(
        model_tokenizer=model_tokenizer,
        router_rate_limiter=router_rate_limiter,
        router_repository=router_repository,
        usage_context=usage_context,
    )


def _provider_request_forwarder(
    provider_client: ProviderClient,
    provider_reserver: ProviderReserver,
    request_admitter: RequestAdmitter,
    usage_biller: UsageBiller,
    usage_context: UsageContext,
) -> ProviderRequestForwarder:
    return ProviderRequestForwarder(
        provider_client=provider_client,
        provider_reserver=provider_reserver,
        request_admitter=request_admitter,
        usage_biller=usage_biller,
        usage_context=usage_context,
    )


# audio use cases
def create_audio_transcriptions_use_case_factory(
    postgres_session: AutocommitSession = Depends(get_autocommit_postgres_session),
    redis_client: Redis = Depends(get_redis_client),
    router_rate_limiter: RouterRateLimiter = Depends(_router_rate_limiter),
    model_environmental_impacts_computer: ModelEnvironmentalImpactsComputer = Depends(_model_environmental_impacts_computer),
    model_tokenizer: ModelTokenizer = Depends(_model_tokenizer),
    provider_client: ProviderClient = Depends(_provider_client),
    usage_context: UsageContext = Depends(_usage_recorder),
    usage_repository: UsageRepository = Depends(_usage_repository),
    configuration: Configuration = Depends(get_app_configuration),
) -> CreateAudioTranscriptionsUseCase:
    usage_biller = _usage_biller(
        model_environmental_impacts_computer=model_environmental_impacts_computer,
        model_tokenizer=model_tokenizer,
        router_rate_limiter=router_rate_limiter,
        usage_context=usage_context,
        usage_repository=usage_repository,
    )
    request_admitter = _request_admitter(
        model_tokenizer=model_tokenizer,
        router_rate_limiter=router_rate_limiter,
        router_repository=_router_repository(postgres_session),
        usage_context=usage_context,
    )
    provider_reserver = _provider_reserver(redis_client)
    provider_request_forwarder = _provider_request_forwarder(
        provider_client=provider_client,
        provider_reserver=provider_reserver,
        request_admitter=request_admitter,
        usage_biller=usage_biller,
        usage_context=usage_context,
    )
    return CreateAudioTranscriptionsUseCase(
        provider_request_forwarder=provider_request_forwarder,
        audio_file_size_limit=configuration.settings.audio_file_size_limit,
    )


# chat use cases
def create_chat_completions_use_case_factory(
    postgres_session: AutocommitSession = Depends(get_autocommit_postgres_session),
    redis_client: Redis = Depends(get_redis_client),
    router_rate_limiter: RouterRateLimiter = Depends(_router_rate_limiter),
    model_environmental_impacts_computer: ModelEnvironmentalImpactsComputer = Depends(_model_environmental_impacts_computer),
    model_tokenizer: ModelTokenizer = Depends(_model_tokenizer),
    provider_client: ProviderClient = Depends(_provider_client),
    usage_context: UsageContext = Depends(_usage_recorder),
    usage_repository: UsageRepository = Depends(_usage_repository),
) -> CreateChatCompletionsUseCase:
    usage_biller = _usage_biller(
        model_environmental_impacts_computer=model_environmental_impacts_computer,
        model_tokenizer=model_tokenizer,
        router_rate_limiter=router_rate_limiter,
        usage_context=usage_context,
        usage_repository=usage_repository,
    )
    request_admitter = _request_admitter(
        model_tokenizer=model_tokenizer,
        router_rate_limiter=router_rate_limiter,
        router_repository=_router_repository(postgres_session),
        usage_context=usage_context,
    )
    provider_reserver = _provider_reserver(redis_client)
    provider_request_forwarder = _provider_request_forwarder(
        provider_client=provider_client,
        provider_reserver=provider_reserver,
        request_admitter=request_admitter,
        usage_biller=usage_biller,
        usage_context=usage_context,
    )
    return CreateChatCompletionsUseCase(provider_request_forwarder=provider_request_forwarder)


# responses use cases
def create_responses_use_case_factory(
    postgres_session: AutocommitSession = Depends(get_autocommit_postgres_session),
    redis_client: Redis = Depends(get_redis_client),
    router_rate_limiter: RouterRateLimiter = Depends(_router_rate_limiter),
    model_environmental_impacts_computer: ModelEnvironmentalImpactsComputer = Depends(_model_environmental_impacts_computer),
    model_tokenizer: ModelTokenizer = Depends(_model_tokenizer),
    provider_client: ProviderClient = Depends(_provider_client),
    usage_context: UsageContext = Depends(_usage_recorder),
    usage_repository: UsageRepository = Depends(_usage_repository),
) -> CreateResponsesUseCase:
    usage_biller = _usage_biller(
        model_environmental_impacts_computer=model_environmental_impacts_computer,
        model_tokenizer=model_tokenizer,
        router_rate_limiter=router_rate_limiter,
        usage_context=usage_context,
        usage_repository=usage_repository,
    )
    request_admitter = _request_admitter(
        model_tokenizer=model_tokenizer,
        router_rate_limiter=router_rate_limiter,
        router_repository=_router_repository(postgres_session),
        usage_context=usage_context,
    )
    provider_reserver = _provider_reserver(redis_client)
    provider_request_forwarder = _provider_request_forwarder(
        provider_client=provider_client,
        provider_reserver=provider_reserver,
        request_admitter=request_admitter,
        usage_biller=usage_biller,
        usage_context=usage_context,
    )
    return CreateResponsesUseCase(provider_request_forwarder=provider_request_forwarder)


# auth use cases
def auth_login_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    key_encoder: KeyEncoder = Depends(_key_encoder),
    password_encoder: UserPasswordEncoder = Depends(_user_password_encoder),
    configuration: Configuration = Depends(get_app_configuration),
) -> AuthLoginUseCase:
    return AuthLoginUseCase(
        key_repository=PostgresKeyRepository(key_encoder=key_encoder, postgres_session=postgres_session),
        user_repository=PostgresUserRepository(postgres_session=postgres_session),
        user_password_encoder=password_encoder,
        auth_login_type=configuration.settings.auth_login_type,
        auth_login_session_duration=configuration.settings.auth_login_session_duration,
    )


def auth_sso_login_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    key_encoder: KeyEncoder = Depends(_key_encoder),
    auth_sso_session_validator: AuthSsoSessionValidator = Depends(_auth_sso_session_validator),
    organization_authorization: OrganizationAuthorization = Depends(_get_organization_authorization),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
    configuration: Configuration = Depends(get_app_configuration),
) -> AuthSsoLoginUseCase:
    return AuthSsoLoginUseCase(
        key_repository=_key_repository(key_encoder=key_encoder, session=postgres_session),
        organization_repository=_organization_repository(session=postgres_session),
        user_repository=_user_repository(session=postgres_session),
        role_repository=_role_repository(session=postgres_session),
        auth_sso_session_validator=auth_sso_session_validator,
        organization_authorization=organization_authorization,
        project_repository=_project_repository(session=postgres_session),
        project_authorization=project_authorization,
        project_user_repository=_project_user_repository(session=postgres_session),
        auth_login_type=configuration.settings.auth_login_type,
        auth_sso_default_role_id=configuration.settings.auth_sso_default_role_id,
        auth_sso_default_organization_id=configuration.settings.auth_sso_default_organization_id,
        auth_sso_default_plan_id=configuration.settings.auth_sso_default_plan_id,
    )


# health use cases
def get_health_models_use_case_factory(
    postgres_session: AutocommitSession = Depends(get_autocommit_postgres_session),
    provider_liveness_probe: ProviderLivenessProbe = Depends(_provider_liveness_probe),
    redis_client: Redis = Depends(get_redis_client),
) -> GetHealthModelsUseCase:
    return GetHealthModelsUseCase(
        provider_liveness_probe=provider_liveness_probe,
        router_concurrency_limiter=_router_concurrency_limiter(redis_client),
        router_repository=_router_repository(postgres_session),
    )


# embeddings use cases
def create_embeddings_use_case_factory(
    postgres_session: AutocommitSession = Depends(get_autocommit_postgres_session),
    redis_client: Redis = Depends(get_redis_client),
    router_rate_limiter: RouterRateLimiter = Depends(_router_rate_limiter),
    model_environmental_impacts_computer: ModelEnvironmentalImpactsComputer = Depends(_model_environmental_impacts_computer),
    model_tokenizer: ModelTokenizer = Depends(_model_tokenizer),
    provider_client: ProviderClient = Depends(_provider_client),
    usage_context: UsageContext = Depends(_usage_recorder),
    usage_repository: UsageRepository = Depends(_usage_repository),
) -> CreateEmbeddingsUseCase:
    usage_biller = _usage_biller(
        model_environmental_impacts_computer=model_environmental_impacts_computer,
        model_tokenizer=model_tokenizer,
        router_rate_limiter=router_rate_limiter,
        usage_context=usage_context,
        usage_repository=usage_repository,
    )
    request_admitter = _request_admitter(
        model_tokenizer=model_tokenizer,
        router_rate_limiter=router_rate_limiter,
        router_repository=_router_repository(postgres_session),
        usage_context=usage_context,
    )
    provider_reserver = _provider_reserver(redis_client)
    provider_request_forwarder = _provider_request_forwarder(
        provider_client=provider_client,
        provider_reserver=provider_reserver,
        request_admitter=request_admitter,
        usage_biller=usage_biller,
        usage_context=usage_context,
    )
    return CreateEmbeddingsUseCase(provider_request_forwarder=provider_request_forwarder)


# keys use cases
def create_key_use_case_factory(
    key_repository: KeyRepository = Depends(_key_repository),
    configuration: Configuration = Depends(get_app_configuration),
) -> CreateKeyUseCase:
    return CreateKeyUseCase(
        key_repository=key_repository,
        key_max_expiration_days=configuration.settings.auth_key_max_expiration_days,
    )


def create_me_key_use_case_factory(
    key_repository: KeyRepository = Depends(_key_repository),
    configuration: Configuration = Depends(get_app_configuration),
) -> CreateKeyUseCase:
    return CreateKeyUseCase(
        key_repository=key_repository,
        key_max_expiration_days=configuration.settings.auth_key_max_expiration_days,
    )


def get_keys_use_case_factory(key_repository: KeyRepository = Depends(_key_repository)) -> GetKeysUseCase:
    return GetKeysUseCase(key_repository=key_repository)


def get_one_key_use_case_factory(key_repository: KeyRepository = Depends(_key_repository)) -> GetOneKeyUseCase:
    return GetOneKeyUseCase(key_repository=key_repository)


def delete_key_use_case_factory(key_repository: KeyRepository = Depends(_key_repository)) -> DeleteKeyUseCase:
    return DeleteKeyUseCase(key_repository=key_repository)


def update_key_use_case_factory(key_repository: KeyRepository = Depends(_key_repository)) -> UpdateKeyUseCase:
    return UpdateKeyUseCase(key_repository=key_repository)


# me use cases
def get_me_use_case_factory() -> GetMeUseCase:
    return GetMeUseCase()


def update_me_info_use_case_factory(postgres_session: AsyncSession = Depends(get_postgres_session)) -> UpdateMeUseCase:
    return UpdateMeUseCase(user_repository=_user_repository(postgres_session), user_password_encoder=_user_password_encoder())


# usage use cases
def get_usages_use_case_factory(usage_repository: UsageRepository = Depends(_usage_repository)) -> GetUsagesUseCase:
    return GetUsagesUseCase(usage_repository=usage_repository)


# models use cases
def get_models_use_case_factory(postgres_session: AsyncSession = Depends(get_postgres_session)) -> GetModelsUseCase:
    return GetModelsUseCase(model_query=_model_query(postgres_session))


def get_one_model_use_case_factory(postgres_session: AsyncSession = Depends(get_postgres_session)) -> GetOneModelUseCase:
    return GetOneModelUseCase(model_query=_model_query(postgres_session))


# limits use cases
def get_limits_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    router_rate_limiter: RouterRateLimiter = Depends(_router_rate_limiter),
) -> GetLimitsUseCase:
    return GetLimitsUseCase(model_query=_model_query(postgres_session), router_rate_limiter=router_rate_limiter)


# ocr use cases
def create_ocr_use_case_factory(
    postgres_session: AutocommitSession = Depends(get_autocommit_postgres_session),
    redis_client: Redis = Depends(get_redis_client),
    router_rate_limiter: RouterRateLimiter = Depends(_router_rate_limiter),
    model_environmental_impacts_computer: ModelEnvironmentalImpactsComputer = Depends(_model_environmental_impacts_computer),
    model_tokenizer: ModelTokenizer = Depends(_model_tokenizer),
    provider_client: ProviderClient = Depends(_provider_client),
    usage_context: UsageContext = Depends(_usage_recorder),
    usage_repository: UsageRepository = Depends(_usage_repository),
) -> CreateOCRUseCase:
    usage_biller = _usage_biller(
        model_environmental_impacts_computer=model_environmental_impacts_computer,
        model_tokenizer=model_tokenizer,
        router_rate_limiter=router_rate_limiter,
        usage_context=usage_context,
        usage_repository=usage_repository,
    )
    request_admitter = _request_admitter(
        model_tokenizer=model_tokenizer,
        router_rate_limiter=router_rate_limiter,
        router_repository=_router_repository(postgres_session),
        usage_context=usage_context,
    )
    provider_reserver = _provider_reserver(redis_client)
    provider_request_forwarder = _provider_request_forwarder(
        provider_client=provider_client,
        provider_reserver=provider_reserver,
        request_admitter=request_admitter,
        usage_biller=usage_biller,
        usage_context=usage_context,
    )
    return CreateOCRUseCase(provider_request_forwarder=provider_request_forwarder)


# organization use cases
def create_organization_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    organization_authorization: OrganizationAuthorization = Depends(_get_organization_authorization),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> CreateOrganizationUseCase:
    return CreateOrganizationUseCase(
        organization_repository=_organization_repository(postgres_session),
        organization_authorization=organization_authorization,
        project_repository=_project_repository(postgres_session),
        project_authorization=project_authorization,
    )


def delete_organization_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    organization_authorization: OrganizationAuthorization = Depends(_get_organization_authorization),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> DeleteOrganizationUseCase:
    return DeleteOrganizationUseCase(
        organization_repository=_organization_repository(session=postgres_session),
        organization_authorization=organization_authorization,
        project_repository=_project_repository(session=postgres_session),
        project_authorization=project_authorization,
    )


def get_organizations_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    organization_authorization: OrganizationAuthorization = Depends(_get_organization_authorization),
) -> GetOrganizationsUseCase:
    return GetOrganizationsUseCase(
        organization_repository=_organization_repository(session=postgres_session), organization_authorization=organization_authorization
    )


def get_one_organization_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    organization_authorization: OrganizationAuthorization = Depends(_get_organization_authorization),
) -> GetOneOrganizationUseCase:
    return GetOneOrganizationUseCase(
        organization_repository=_organization_repository(session=postgres_session), organization_authorization=organization_authorization
    )


def get_my_organization_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    organization_authorization: OrganizationAuthorization = Depends(_get_organization_authorization),
) -> GetMyOrganizationUseCase:
    return GetMyOrganizationUseCase(
        organization_repository=_organization_repository(session=postgres_session), organization_authorization=organization_authorization
    )


def get_my_project_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> GetMyProjectUseCase:
    return GetMyProjectUseCase(project_repository=_project_repository(session=postgres_session), project_authorization=project_authorization)


def update_my_project_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> UpdateMyProjectUseCase:
    return UpdateMyProjectUseCase(project_repository=_project_repository(session=postgres_session), project_authorization=project_authorization)


def delete_my_project_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> DeleteMyProjectUseCase:
    return DeleteMyProjectUseCase(
        project_repository=_project_repository(session=postgres_session),
        project_user_repository=_project_user_repository(session=postgres_session),
        project_authorization=project_authorization,
    )


def get_one_project_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> GetOneProjectUseCase:
    return GetOneProjectUseCase(project_repository=_project_repository(session=postgres_session), project_authorization=project_authorization)


def get_my_projects_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> GetMyProjectsUseCase:
    return GetMyProjectsUseCase(project_repository=_project_repository(session=postgres_session), project_authorization=project_authorization)


def get_projects_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> GetProjectsUseCase:
    return GetProjectsUseCase(project_repository=_project_repository(session=postgres_session), project_authorization=project_authorization)


def get_project_users_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> GetProjectUsersUseCase:
    return GetProjectUsersUseCase(
        project_repository=_project_repository(session=postgres_session),
        project_user_repository=_project_user_repository(session=postgres_session),
        project_authorization=project_authorization,
    )


def get_my_project_users_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> GetMyProjectUsersUseCase:
    return GetMyProjectUsersUseCase(
        project_user_repository=_project_user_repository(session=postgres_session), project_authorization=project_authorization
    )


def create_project_user_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> CreateProjectUserUseCase:
    return CreateProjectUserUseCase(
        project_repository=_project_repository(session=postgres_session),
        project_user_repository=_project_user_repository(session=postgres_session),
        user_repository=_user_repository(session=postgres_session),
        project_authorization=project_authorization,
    )


def create_my_project_user_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> CreateMyProjectUserUseCase:
    return CreateMyProjectUserUseCase(
        project_repository=_project_repository(session=postgres_session),
        project_user_repository=_project_user_repository(session=postgres_session),
        user_repository=_user_repository(session=postgres_session),
        project_authorization=project_authorization,
    )


def update_project_user_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> UpdateProjectUserUseCase:
    return UpdateProjectUserUseCase(
        project_repository=_project_repository(session=postgres_session),
        project_user_repository=_project_user_repository(session=postgres_session),
        project_authorization=project_authorization,
    )


def update_my_project_user_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> UpdateMyProjectUserUseCase:
    return UpdateMyProjectUserUseCase(
        project_user_repository=_project_user_repository(session=postgres_session), project_authorization=project_authorization
    )


def delete_project_user_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> DeleteProjectUserUseCase:
    return DeleteProjectUserUseCase(
        project_repository=_project_repository(session=postgres_session),
        project_user_repository=_project_user_repository(session=postgres_session),
        project_authorization=project_authorization,
    )


def delete_my_project_user_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> DeleteMyProjectUserUseCase:
    return DeleteMyProjectUserUseCase(
        project_repository=_project_repository(session=postgres_session),
        project_user_repository=_project_user_repository(session=postgres_session),
        project_authorization=project_authorization,
    )


def delete_project_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> DeleteProjectUseCase:
    return DeleteProjectUseCase(
        project_repository=_project_repository(session=postgres_session),
        project_user_repository=_project_user_repository(session=postgres_session),
        project_authorization=project_authorization,
    )


def update_project_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> UpdateProjectUseCase:
    return UpdateProjectUseCase(project_repository=_project_repository(session=postgres_session), project_authorization=project_authorization)


def update_organization_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    organization_authorization: OrganizationAuthorization = Depends(_get_organization_authorization),
) -> UpdateOrganizationUseCase:
    return UpdateOrganizationUseCase(
        organization_repository=_organization_repository(session=postgres_session), organization_authorization=organization_authorization
    )


# user use cases
def create_user_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    user_authorization: UserAuthorization = Depends(_get_user_authorization),
    organization_authorization: OrganizationAuthorization = Depends(_get_organization_authorization),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> CreateUserUseCase:
    return CreateUserUseCase(
        user_repository=_user_repository(postgres_session),
        role_repository=_role_repository(postgres_session),
        user_password_encoder=_user_password_encoder(),
        user_authorization=user_authorization,
        organization_authorization=organization_authorization,
        project_repository=_project_repository(session=postgres_session),
        project_user_repository=_project_user_repository(session=postgres_session),
        project_authorization=project_authorization,
    )


def get_one_user_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    user_authorization: UserAuthorization = Depends(_get_user_authorization),
) -> GetOneUserUseCase:
    return GetOneUserUseCase(user_repository=_user_repository(postgres_session), user_authorization=user_authorization)


def get_users_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    user_authorization: UserAuthorization = Depends(_get_user_authorization),
) -> GetUsersUseCase:
    return GetUsersUseCase(user_repository=_user_repository(postgres_session), user_authorization=user_authorization)


def delete_user_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    user_authorization: UserAuthorization = Depends(_get_user_authorization),
    organization_authorization: OrganizationAuthorization = Depends(_get_organization_authorization),
) -> DeleteUserUseCase:
    return DeleteUserUseCase(
        user_repository=_user_repository(postgres_session),
        user_authorization=user_authorization,
        organization_authorization=organization_authorization,
    )


def update_user_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    user_authorization: UserAuthorization = Depends(_get_user_authorization),
    organization_authorization: OrganizationAuthorization = Depends(_get_organization_authorization),
    project_authorization: ProjectAuthorization = Depends(_get_project_authorization),
) -> UpdateUserUseCase:
    return UpdateUserUseCase(
        user_repository=_user_repository(postgres_session),
        role_repository=_role_repository(postgres_session),
        user_password_encoder=_user_password_encoder(),
        user_authorization=user_authorization,
        organization_authorization=organization_authorization,
        project_repository=_project_repository(session=postgres_session),
        project_user_repository=_project_user_repository(session=postgres_session),
        project_authorization=project_authorization,
    )


# rerank use cases
def create_rerank_use_case_factory(
    postgres_session: AutocommitSession = Depends(get_autocommit_postgres_session),
    redis_client: Redis = Depends(get_redis_client),
    router_rate_limiter: RouterRateLimiter = Depends(_router_rate_limiter),
    model_environmental_impacts_computer: ModelEnvironmentalImpactsComputer = Depends(_model_environmental_impacts_computer),
    model_tokenizer: ModelTokenizer = Depends(_model_tokenizer),
    provider_client: ProviderClient = Depends(_provider_client),
    usage_context: UsageContext = Depends(_usage_recorder),
    usage_repository: UsageRepository = Depends(_usage_repository),
) -> CreateRerankUseCase:
    usage_biller = _usage_biller(
        model_environmental_impacts_computer=model_environmental_impacts_computer,
        model_tokenizer=model_tokenizer,
        router_rate_limiter=router_rate_limiter,
        usage_context=usage_context,
        usage_repository=usage_repository,
    )
    request_admitter = _request_admitter(
        model_tokenizer=model_tokenizer,
        router_rate_limiter=router_rate_limiter,
        router_repository=_router_repository(postgres_session),
        usage_context=usage_context,
    )
    provider_reserver = _provider_reserver(redis_client)
    provider_request_forwarder = _provider_request_forwarder(
        provider_client=provider_client,
        provider_reserver=provider_reserver,
        request_admitter=request_admitter,
        usage_biller=usage_biller,
        usage_context=usage_context,
    )
    return CreateRerankUseCase(provider_request_forwarder=provider_request_forwarder)


# roles use cases
def create_role_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    role_authorization: RoleAuthorization = Depends(_get_role_authorization),
) -> CreateRoleUseCase:
    return CreateRoleUseCase(
        role_repository=_role_repository(postgres_session),
        permission_repository=_permission_repository(postgres_session),
        role_authorization=role_authorization,
    )


def update_role_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    role_authorization: RoleAuthorization = Depends(_get_role_authorization),
) -> UpdateRoleUseCase:
    return UpdateRoleUseCase(
        role_repository=_role_repository(postgres_session),
        permission_repository=_permission_repository(postgres_session),
        role_authorization=role_authorization,
    )


def get_roles_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    role_authorization: RoleAuthorization = Depends(_get_role_authorization),
) -> GetRolesUseCase:
    return GetRolesUseCase(
        role_repository=_role_repository(postgres_session),
        permission_repository=_permission_repository(postgres_session),
        role_authorization=role_authorization,
    )


def get_one_role_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    role_authorization: RoleAuthorization = Depends(_get_role_authorization),
) -> GetOneRoleUseCase:
    return GetOneRoleUseCase(role_repository=_role_repository(postgres_session), role_authorization=role_authorization)


def delete_role_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    role_authorization: RoleAuthorization = Depends(_get_role_authorization),
) -> DeleteRoleUseCase:
    return DeleteRoleUseCase(role_repository=_role_repository(postgres_session), role_authorization=role_authorization)


# plan use cases
def create_plan_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    plan_authorization: PlanAuthorization = Depends(_get_plan_authorization),
) -> CreatePlanUseCase:
    return CreatePlanUseCase(plan_repository=_plan_repository(postgres_session), plan_authorization=plan_authorization)


def delete_plan_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    plan_authorization: PlanAuthorization = Depends(_get_plan_authorization),
) -> DeletePlanUseCase:
    return DeletePlanUseCase(plan_repository=_plan_repository(postgres_session), plan_authorization=plan_authorization)


def get_plans_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    plan_authorization: PlanAuthorization = Depends(_get_plan_authorization),
) -> GetPlansUseCase:
    return GetPlansUseCase(plan_repository=_plan_repository(postgres_session), plan_authorization=plan_authorization)


def get_one_plan_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    plan_authorization: PlanAuthorization = Depends(_get_plan_authorization),
) -> GetOnePlanUseCase:
    return GetOnePlanUseCase(plan_repository=_plan_repository(postgres_session), plan_authorization=plan_authorization)


def update_plan_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    plan_authorization: PlanAuthorization = Depends(_get_plan_authorization),
) -> UpdatePlanUseCase:
    return UpdatePlanUseCase(plan_repository=_plan_repository(postgres_session), plan_authorization=plan_authorization)


# router use cases
def get_one_router_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    router_authorization: RouterAuthorization = Depends(_get_router_authorization),
) -> GetOneRouterUseCase:
    return GetOneRouterUseCase(
        router_repository=_router_repository(postgres_session),
        router_authorization=router_authorization,
    )


def get_routers_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    router_authorization: RouterAuthorization = Depends(_get_router_authorization),
) -> GetRoutersUseCase:
    return GetRoutersUseCase(
        router_repository=_router_repository(postgres_session),
        router_authorization=router_authorization,
    )


def create_router_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    router_authorization: RouterAuthorization = Depends(_get_router_authorization),
) -> CreateRouterUseCase:
    return CreateRouterUseCase(router_repository=_router_repository(postgres_session), router_authorization=router_authorization)


def delete_router_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    router_authorization: RouterAuthorization = Depends(_get_router_authorization),
) -> DeleteRouterUseCase:
    return DeleteRouterUseCase(router_repository=_router_repository(postgres_session), router_authorization=router_authorization)


def update_router_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    router_authorization: RouterAuthorization = Depends(_get_router_authorization),
) -> UpdateRouterUseCase:
    return UpdateRouterUseCase(router_repository=_router_repository(postgres_session), router_authorization=router_authorization)


# provider use cases
def create_provider_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    provider_capabilities_probe: ProviderCapabilitiesProbe = Depends(_provider_capabilities_probe),
    provider_authorization: ProviderAuthorization = Depends(_get_provider_authorization),
) -> CreateProviderUseCase:
    return CreateProviderUseCase(
        router_repository=_router_repository(postgres_session),
        provider_repository=_provider_repository(postgres_session),
        provider_capabilities_probe=provider_capabilities_probe,
        provider_authorization=provider_authorization,
    )


def update_provider_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    provider_authorization: ProviderAuthorization = Depends(_get_provider_authorization),
    provider_capabilities_probe: ProviderCapabilitiesProbe = Depends(_provider_capabilities_probe),
) -> UpdateProviderUseCase:
    return UpdateProviderUseCase(
        router_repository=_router_repository(postgres_session),
        provider_repository=_provider_repository(postgres_session),
        provider_authorization=provider_authorization,
        provider_capabilities_probe=provider_capabilities_probe,
    )


def update_router_providers_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    provider_authorization: ProviderAuthorization = Depends(_get_provider_authorization),
    provider_capabilities_probe: ProviderCapabilitiesProbe = Depends(_provider_capabilities_probe),
) -> UpdateRouterProvidersUseCase:
    return UpdateRouterProvidersUseCase(
        router_repository=_router_repository(postgres_session),
        provider_repository=_provider_repository(postgres_session),
        provider_authorization=provider_authorization,
        provider_capabilities_probe=provider_capabilities_probe,
    )


def delete_provider_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    provider_authorization: ProviderAuthorization = Depends(_get_provider_authorization),
) -> DeleteProviderUseCase:
    return DeleteProviderUseCase(
        provider_repository=_provider_repository(postgres_session),
        provider_authorization=provider_authorization,
    )


def get_one_provider_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    provider_authorization: ProviderAuthorization = Depends(_get_provider_authorization),
) -> GetOneProviderUseCase:
    return GetOneProviderUseCase(
        provider_repository=_provider_repository(postgres_session),
        provider_authorization=provider_authorization,
    )


def get_providers_use_case_factory(
    postgres_session: AsyncSession = Depends(get_postgres_session),
    provider_authorization: ProviderAuthorization = Depends(_get_provider_authorization),
) -> GetProvidersUseCase:
    return GetProvidersUseCase(
        provider_repository=_provider_repository(postgres_session),
        provider_authorization=provider_authorization,
    )
