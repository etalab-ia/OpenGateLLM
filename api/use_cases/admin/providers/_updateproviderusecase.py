from dataclasses import dataclass

from api.domain.model.errors import (
    InconsistentModelMaxContextLengthError,
    InconsistentModelQosLimitError,
    InconsistentModelVectorSizeError,
    ModelNotFoundError,
)
from api.domain.provider import ProviderAuthorization, ProviderRepository
from api.domain.provider.entities import HostingZone, KeyChange, Provider, ProviderCapabilities, QosLimit
from api.domain.provider.errors import (
    InvalidProviderTypeError,
    ProviderAlreadyExistsError,
    ProviderInvalidResponseError,
    ProviderNotFoundError,
    ProviderNotReachableError,
    UserCannotUpdateProviderError,
)
from api.domain.router import RouterRepository
from api.domain.router.entities import Router
from api.domain.router.errors import RouterNotFoundError
from api.use_cases.services import ProviderCapabilitiesProbe


@dataclass
class UpdateProviderCommand:
    authenticated_user_id: int
    provider_id: int
    router_id: int
    timeout: int
    model_hosting_zone: HostingZone
    model_total_params: int
    model_active_params: int
    qos_limit: QosLimit
    key_change: KeyChange
    # the router the provider belongs to before the update; None on the deprecated /v1/admin/providers route, which can move it
    current_router_id: int | None


@dataclass
class UpdateProviderUseCaseSuccess:
    provider: Provider


type UpdateProviderUseCaseResult = (
    UpdateProviderUseCaseSuccess
    | InvalidProviderTypeError
    | InconsistentModelMaxContextLengthError
    | InconsistentModelVectorSizeError
    | InconsistentModelQosLimitError
    | RouterNotFoundError
    | ProviderAlreadyExistsError
    | ProviderNotFoundError
    | UserCannotUpdateProviderError
    | ProviderNotReachableError
    | ModelNotFoundError
    | ProviderInvalidResponseError
)


class UpdateProviderUseCase:
    def __init__(
        self,
        router_repository: RouterRepository,
        provider_repository: ProviderRepository,
        provider_authorization: ProviderAuthorization,
        provider_capabilities_probe: ProviderCapabilitiesProbe,
    ):
        self.router_repository = router_repository
        self.provider_repository = provider_repository
        self.provider_authorization = provider_authorization
        self.provider_capabilities_probe = provider_capabilities_probe

    async def execute(self, command: UpdateProviderCommand) -> UpdateProviderUseCaseResult:
        match await self.provider_repository.get_one_provider(provider_id=command.provider_id):
            case ProviderNotFoundError() as error:
                return error
            case Provider() as existing_provider:
                pass

        if not existing_provider.belongs_to(command.current_router_id):
            return ProviderNotFoundError(id=command.provider_id)

        if not await self.provider_authorization.can_update_provider(user_id=command.authenticated_user_id, router_id=existing_provider.router_id):
            return UserCannotUpdateProviderError(user_id=command.authenticated_user_id)

        # moving the provider (deprecated /v1/admin/providers route only) also writes to the target router
        is_moving = command.router_id != existing_provider.router_id
        if is_moving and not await self.provider_authorization.can_update_provider(
            user_id=command.authenticated_user_id, router_id=command.router_id
        ):
            return UserCannotUpdateProviderError(user_id=command.authenticated_user_id)

        provider_to_persist = (
            existing_provider.with_router_id(command.router_id)
            .with_timeout(command.timeout)
            .with_model_hosting_zone(command.model_hosting_zone)
            .with_model_total_params(command.model_total_params)
            .with_model_active_params(command.model_active_params)
            .with_qos_limit(command.qos_limit)
            .with_key(command.key_change.resulting_key(existing_provider.key))
        )

        if existing_provider == provider_to_persist:
            return UpdateProviderUseCaseSuccess(existing_provider)

        match await self.router_repository.lock_and_get_router_by_id(router_id=command.router_id):
            case RouterNotFoundError() as error:
                return error
            case Router() as target_router:
                pass

        inconsistency = target_router.check_provider(provider_to_persist)
        if inconsistency is not None:
            return inconsistency

        if provider_to_persist.key != existing_provider.key:
            match await self.provider_capabilities_probe.get_capabilities(
                router_type=target_router.type,
                provider_type=provider_to_persist.type,
                url=provider_to_persist.url,
                key=provider_to_persist.key,
                timeout=provider_to_persist.timeout,
                model_name=provider_to_persist.model_name,
            ):
                case ProviderNotReachableError() | ModelNotFoundError() | ProviderInvalidResponseError() as error:
                    return error
                case ProviderCapabilities() as probed_capabilities:
                    pass

            inconsistency = target_router.check_capabilities(probed_capabilities)
            if inconsistency is not None:
                return inconsistency

        result = await self.provider_repository.update_provider(provider_to_persist)

        match result:
            case Provider() as updated_provider:
                return UpdateProviderUseCaseSuccess(provider=updated_provider)
            case error:
                return error
