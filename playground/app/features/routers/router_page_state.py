import httpx
import reflex as rx

from app.features.auth.state import AuthState
from app.features.routers.models import PROVIDER_TYPES_BY_LABEL, Provider, Router
from app.shared.components.toasts import httpx_error_toast


class RouterPageState(AuthState):
    """Page of a router: its settings, its capabilities and its providers, edited together."""

    page_router: Router = Router()
    # edited apart from the router, so that saving the settings keeps the provider edits
    providers: list[Provider] = []
    # the providers as last loaded, to tell which ones hold unsaved edits
    saved_providers: list[Provider] = []
    expanded_provider_ids: list[int] = []
    router_loading: bool = False
    save_router_loading: bool = False
    save_providers_loading: bool = False

    def _router_url(self) -> str:
        # router_id: the dynamic argument of the /routers/[router_id] route
        return f"{self.opengatellm_url}/v1/admin/routers/{self.router_id}"

    def _show_router(self, router: dict):
        self.page_router = Router.from_api(router)
        self.providers = self.page_router.providers
        # built apart, so that editing a provider does not edit its saved copy
        self.saved_providers = Router.from_api(router).providers

    ############################################################
    # Load
    ############################################################
    @rx.event
    async def load_router(self):
        """Load the router of the page, with its providers."""
        if not self.is_authenticated or not self._api_key:
            return

        self.router_loading = True
        self.page_router = Router()
        self.providers = []
        self.saved_providers = []
        self.new_providers = []
        self.expanded_provider_ids = []
        yield

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    url=self._router_url(), headers={"Authorization": f"Bearer {self._api_key}"}, timeout=self.opengatellm_timeout
                )
            response.raise_for_status()
            self._show_router(response.json())

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.router_loading = False
            yield

    ############################################################
    # Router settings
    ############################################################
    @rx.event
    def set_router_attribute(self, attribute: str, value: str):
        setattr(self.page_router, attribute, value.strip())

    @rx.event
    async def save_router(self):
        """Save the settings of the router."""
        self.save_router_loading = True
        yield

        payload = {
            "name": self.page_router.name,
            "type": self.page_router.type,
            "aliases": [alias.strip() for alias in self.page_router.aliases.split(",") if alias.strip()],
            "qos_retries_before_reject": self.page_router.qos_retries_before_reject if self.page_router.qos_retries_before_reject != "" else None,
            "cost_prompt_tokens": self.page_router.cost_prompt_tokens,
            "cost_completion_tokens": self.page_router.cost_completion_tokens,
        }

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.patch(
                    url=self._router_url(), json=payload, headers={"Authorization": f"Bearer {self._api_key}"}, timeout=self.opengatellm_timeout
                )
            response.raise_for_status()
            self.page_router = Router.from_api(response.json())
            yield rx.toast.success("Router updated successfully", position="bottom-right")

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.save_router_loading = False
            yield

    ############################################################
    # Providers
    ############################################################
    @rx.event
    def toggle_provider(self, provider_id: int):
        """Show or hide the settings of a provider."""
        if provider_id in self.expanded_provider_ids:
            self.expanded_provider_ids = [expanded_id for expanded_id in self.expanded_provider_ids if expanded_id != provider_id]
        else:
            self.expanded_provider_ids = [*self.expanded_provider_ids, provider_id]

    @rx.event
    def set_provider_attribute(self, provider_id: int, attribute: str, value: str | bool):
        for provider in self.providers:
            if provider.id == provider_id:
                setattr(provider, attribute, value.strip() if isinstance(value, str) else value)
                if attribute == "remove_key" and value:
                    provider.key = None

    @rx.var
    def unsaved_provider_ids(self) -> list[int]:
        """The existing providers whose fields differ from the last loaded ones."""
        saved = {provider.id: self._comparable_payload(provider) for provider in self.saved_providers}
        return [provider.id for provider in self.providers if self._comparable_payload(provider) != saved.get(provider.id)]

    @rx.var
    def has_unsaved_providers(self) -> bool:
        return bool(self.new_providers) or bool(self.unsaved_provider_ids)

    @staticmethod
    def _comparable_payload(provider: Provider) -> dict:
        # the form gives strings and the API numbers: "30" and 30 are the same value, "" and None too
        return {field: None if value in (None, "") else str(value) for field, value in RouterPageState._provider_payload(provider).items()}

    @rx.event
    def forget_provider(self, provider_id: int):
        """Remove a deleted provider from the page, keeping the unsaved edits of the others and the new rows."""
        self.providers = [provider for provider in self.providers if provider.id != provider_id]
        self.saved_providers = [provider for provider in self.saved_providers if provider.id != provider_id]
        self.expanded_provider_ids = [expanded_id for expanded_id in self.expanded_provider_ids if expanded_id != provider_id]
        # the capabilities are those of the first provider, which every other one matches: they only change when none is left
        if not self.providers:
            self.page_router.max_context_length = None
            self.page_router.vector_size = None

    @staticmethod
    def _provider_payload(provider: Provider) -> dict:
        payload = {
            "id": provider.id,
            "timeout": provider.timeout,
            "qos_limit": provider.qos_limit if provider.qos_limit != "" else None,
            "model_hosting_zone": provider.model_hosting_zone,
            "model_total_params": provider.model_total_params,
            "model_active_params": provider.model_active_params,
        }
        # the API never returns the key: absent keeps the stored one, null removes it, a value replaces it
        if provider.remove_key:
            payload["key"] = None
        elif provider.key:
            payload["key"] = provider.key
        return payload

    ############################################################
    # New providers
    ############################################################
    # rows added to the list, created by the save button once the existing providers are updated
    new_providers: list[Provider] = []

    @rx.event
    def add_new_provider(self):
        self.new_providers = [*self.new_providers, Provider()]

    @rx.event
    def duplicate_provider(self, provider_id: int):
        """Add a new provider holding the settings of an existing one, but its key, which the API never returns."""
        for provider in self.providers:
            if provider.id == provider_id:
                duplicate = Provider(
                    type=provider.type,
                    url=provider.url,
                    model_name=provider.model_name,
                    timeout=provider.timeout,
                    qos_limit=provider.qos_limit,
                    model_hosting_zone=provider.model_hosting_zone,
                    model_total_params=provider.model_total_params,
                    model_active_params=provider.model_active_params,
                )
                self.new_providers = [*self.new_providers, duplicate]

    @rx.event
    def remove_new_provider(self, index: int):
        self.new_providers = [provider for position, provider in enumerate(self.new_providers) if position != index]

    @rx.event
    def set_new_provider_attribute(self, index: int, attribute: str, value: str):
        setattr(self.new_providers[index], attribute, value.strip())

    @staticmethod
    def _missing_fields(provider: Provider) -> dict[str, str]:
        return {attribute: "Required" for attribute in ("type", "model_name") if not getattr(provider, attribute)}

    @staticmethod
    def _new_provider_payload(provider: Provider) -> dict:
        return {
            "type": PROVIDER_TYPES_BY_LABEL[provider.type],
            "model_name": provider.model_name,
            "url": provider.url if provider.url else None,
            "key": provider.key if provider.key else None,
            "timeout": provider.timeout,
            "qos_limit": provider.qos_limit if provider.qos_limit != "" else None,
            "model_hosting_zone": provider.model_hosting_zone,
            "model_total_params": provider.model_total_params,
            "model_active_params": provider.model_active_params,
        }

    @staticmethod
    def _creation_errors(exception: Exception, response: httpx.Response | None) -> tuple[dict[str, str], list[str]]:
        """Errors of a refused creation: under its field when the API names it (422), else about the whole provider."""
        if not isinstance(exception, httpx.HTTPStatusError) or response is None:
            return {}, [f"{type(exception).__name__}: {exception}"]
        detail = response.json().get("detail", response.text)
        if not isinstance(detail, list):
            return {}, [str(detail)]
        field_errors, errors = {}, []
        for error in detail:
            field = error["loc"][-1] if isinstance(error, dict) and error.get("loc") else None
            if field in Provider.model_fields:
                field_errors[field] = error["msg"]
            else:
                errors.append(error["msg"] if isinstance(error, dict) else str(error))
        return field_errors, errors

    ############################################################
    # Save providers
    ############################################################
    # background: a new key or a new provider makes the API probe it, longer than Reflex holds the state lock
    @rx.event(background=True)
    async def save_providers(self):
        """Update the existing providers at once, all or nothing, then create the new ones one by one."""
        async with self:
            for provider in [*self.providers, *self.new_providers]:
                provider.field_errors = {}
                provider.errors = []
            for provider in self.new_providers:
                provider.field_errors = self._missing_fields(provider)
            has_incomplete_new_provider = any(provider.field_errors for provider in self.new_providers)
            self.save_providers_loading = not has_incomplete_new_provider
            has_providers = bool(self.providers)
            router_url = self._router_url()
            headers = {"Authorization": f"Bearer {self._api_key}"}
            timeout = self.opengatellm_timeout
            update_payload = {"providers": [self._provider_payload(provider) for provider in self.providers]}
            create_payloads = [self._new_provider_payload(provider) for provider in self.new_providers]

        if has_incomplete_new_provider:
            yield rx.toast.warning("Fill the required fields of the new providers", position="bottom-right")
            return

        response = None
        try:
            async with httpx.AsyncClient() as client:
                # the existing providers first: when one is refused, nothing is written and no provider is created
                if has_providers:
                    response = await client.patch(url=f"{router_url}/providers", json=update_payload, headers=headers, timeout=timeout)
                    if response.status_code == 400 and isinstance(response.json().get("detail"), list):
                        async with self:
                            self._show_rejections(response.json()["detail"])
                        yield rx.toast.error("Some providers are refused: none is saved", position="bottom-right")
                        return
                    response.raise_for_status()

                errors_by_new_provider = []
                for create_payload in create_payloads:
                    create_response = None
                    try:
                        create_response = await client.post(url=f"{router_url}/providers", json=create_payload, headers=headers, timeout=timeout)
                        create_response.raise_for_status()
                        errors_by_new_provider.append(({}, []))
                    except Exception as e:
                        errors_by_new_provider.append(self._creation_errors(e, create_response))

                # reloaded: creating the first provider sets the capabilities of the router
                response = await client.get(url=router_url, headers=headers, timeout=timeout)
                response.raise_for_status()

            async with self:
                self._show_router(response.json())
                refused_new_providers = []
                for provider, (field_errors, errors) in zip(self.new_providers, errors_by_new_provider, strict=False):
                    if field_errors or errors:
                        provider.field_errors = field_errors
                        provider.errors = errors
                        refused_new_providers.append(provider)
                self.new_providers = refused_new_providers

            if refused_new_providers:
                yield rx.toast.error(f"{len(refused_new_providers)} new provider(s) refused: the other changes are saved", position="bottom-right")
            else:
                yield rx.toast.success("Providers saved successfully", position="bottom-right")

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            async with self:
                self.save_providers_loading = False

    def _show_rejections(self, rejections: list[dict]):
        """Show each refusal under the field at fault, or on its provider when it names none, and expand the provider."""
        for rejection in rejections:
            for provider in self.providers:
                if provider.id != rejection["provider_id"]:
                    continue
                # field: qos_limit, key, id (not a provider of the router) or null; only the first two are fields of the form
                if rejection.get("field") in ("qos_limit", "key"):
                    provider.field_errors = {**provider.field_errors, rejection["field"]: rejection["message"]}
                else:
                    provider.errors = [*provider.errors, rejection["message"]]
        rejected_ids = [rejection["provider_id"] for rejection in rejections]
        self.expanded_provider_ids = list(dict.fromkeys([*self.expanded_provider_ids, *rejected_ids]))
