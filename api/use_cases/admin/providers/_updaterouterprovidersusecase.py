from dataclasses import dataclass

from api.domain.model.errors import ModelNotFoundError
from api.domain.provider import ProviderAuthorization, ProviderRepository
from api.domain.provider.entities import HostingZone, KeyChange, Provider, ProviderCapabilities, ProviderUpdateRejectionField, QosLimit
from api.domain.provider.errors import (
    ProviderAlreadyExistsError,
    ProviderInvalidResponseError,
    ProviderNotFoundError,
    ProviderNotReachableError,
    ProvidersUpdateRejectedError,
    ProviderUpdateRejection,
    UserCannotUpdateProviderError,
)
from api.domain.router import RouterRepository
from api.domain.router.entities import Router
from api.domain.router.errors import RouterNotFoundError
from api.use_cases.services import ProviderCapabilitiesProbe


@dataclass
class ProviderUpdate:
    provider_id: int
    timeout: int
    model_hosting_zone: HostingZone
    model_total_params: int
    model_active_params: int
    qos_limit: QosLimit
    key_change: KeyChange


@dataclass
class UpdateRouterProvidersCommand:
    authenticated_user_id: int
    router_id: int
    provider_updates: list[ProviderUpdate]


@dataclass
class UpdateRouterProvidersUseCaseSuccess:
    router: Router


type UpdateRouterProvidersUseCaseResult = (
    UpdateRouterProvidersUseCaseSuccess | UserCannotUpdateProviderError | RouterNotFoundError | ProvidersUpdateRejectedError
)


class UpdateRouterProvidersUseCase:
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

    async def execute(self, command: UpdateRouterProvidersCommand) -> UpdateRouterProvidersUseCaseResult:
        if not await self.provider_authorization.can_update_provider(user_id=command.authenticated_user_id, router_id=command.router_id):
            return UserCannotUpdateProviderError(user_id=command.authenticated_user_id)

        match await self.router_repository.lock_and_get_router_by_id(router_id=command.router_id):
            case RouterNotFoundError() as error:
                return error
            case Router() as router:
                pass

        changed_providers = self._changed_providers(router, command.provider_updates)
        router_after_update = router.with_updated_providers(changed_providers)
        providers_with_new_qos_limit = router.providers.whose_qos_limit_changes_in(changed_providers)
        providers_with_new_key = router.providers.whose_key_changes_in(changed_providers)

        rejections = self._unknown_provider_rejections(router, command.provider_updates)
        rejections += self._qos_limit_rejections(router_after_update, providers_with_new_qos_limit)
        rejections += await self._probe_rejections(router, providers_with_new_key)
        if rejections:
            return ProvidersUpdateRejectedError(rejections=rejections)

        persisted_providers = []
        for provider in changed_providers:
            match await self.provider_repository.update_provider(provider):
                case ProviderAlreadyExistsError() as error:
                    return ProvidersUpdateRejectedError(rejections=[ProviderUpdateRejection(provider_id=provider.id, field=None, cause=error)])
                case Provider() as persisted_provider:
                    persisted_providers.append(persisted_provider)

        return UpdateRouterProvidersUseCaseSuccess(router=router.with_updated_providers(persisted_providers))

    @staticmethod
    def _changed_providers(router: Router, provider_updates: list[ProviderUpdate]) -> list[Provider]:
        changed_providers = []
        for update in provider_updates:
            existing_provider = router.providers.get_provider(update.provider_id)
            if existing_provider is None:
                continue

            updated_provider = (
                existing_provider.with_timeout(update.timeout)
                .with_model_hosting_zone(update.model_hosting_zone)
                .with_model_total_params(update.model_total_params)
                .with_model_active_params(update.model_active_params)
                .with_qos_limit(update.qos_limit)
                .with_key(update.key_change.resulting_key(existing_provider.key))
            )
            if updated_provider != existing_provider:
                changed_providers.append(updated_provider)
        return changed_providers

    @staticmethod
    def _unknown_provider_rejections(router: Router, provider_updates: list[ProviderUpdate]) -> list[ProviderUpdateRejection]:
        return [
            ProviderUpdateRejection(
                provider_id=provider_update.provider_id,
                field=ProviderUpdateRejectionField.ID,
                cause=ProviderNotFoundError(id=provider_update.provider_id),
            )
            for provider_update in provider_updates
            if not router.providers.has_provider(provider_update.provider_id)
        ]

    @staticmethod
    def _qos_limit_rejections(router_after_update: Router, providers_with_new_qos_limit: list[Provider]) -> list[ProviderUpdateRejection]:
        rejections = []
        for provider in providers_with_new_qos_limit:
            inconsistency = router_after_update.check_qos_limit(provider)
            if inconsistency is not None:
                rejections.append(ProviderUpdateRejection(provider_id=provider.id, field=ProviderUpdateRejectionField.QOS_LIMIT, cause=inconsistency))
        return rejections

    async def _probe_rejections(self, router: Router, providers_with_new_key: list[Provider]) -> list[ProviderUpdateRejection]:
        rejections = []
        for provider in providers_with_new_key:
            match await self.provider_capabilities_probe.get_capabilities(
                router_type=router.type,
                provider_type=provider.type,
                url=provider.url,
                key=provider.key,
                timeout=provider.timeout,
                model_name=provider.model_name,
            ):
                case ProviderNotReachableError() | ModelNotFoundError() | ProviderInvalidResponseError() as error:
                    rejections.append(ProviderUpdateRejection(provider_id=provider.id, field=ProviderUpdateRejectionField.KEY, cause=error))
                case ProviderCapabilities() as probed_capabilities:
                    inconsistency = router.check_capabilities(probed_capabilities)
                    if inconsistency is not None:
                        rejections.append(
                            ProviderUpdateRejection(provider_id=provider.id, field=ProviderUpdateRejectionField.KEY, cause=inconsistency)
                        )
        return rejections
