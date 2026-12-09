import httpx
import reflex as rx

from app.features.auth.state import AuthState
from app.features.routers.models import Provider, Router
from app.shared.components.toasts import httpx_error_toast


class RouterPageState(AuthState):
    """Page of a router: its settings, its capabilities and its providers, edited together."""

    page_router: Router = Router()
    # edited apart from the router, so that saving the settings keeps the provider edits
    providers: list[Provider] = []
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

    # background: a new key makes the API probe the provider, longer than Reflex holds the state lock
    @rx.event(background=True)
    async def save_providers(self):
        """Save every provider of the page at once: the API writes all of them or none."""
        async with self:
            self.save_providers_loading = True
            for provider in self.providers:
                provider.errors = []
            url = f"{self._router_url()}/providers"
            headers = {"Authorization": f"Bearer {self._api_key}"}
            timeout = self.opengatellm_timeout
            payload = {"providers": [self._provider_payload(provider) for provider in self.providers]}

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.patch(url=url, json=payload, headers=headers, timeout=timeout)

            if response.status_code == 400 and isinstance(response.json().get("detail"), list):
                async with self:
                    self._show_rejections(response.json()["detail"])
                yield rx.toast.error("Some providers are refused: none is saved", position="bottom-right")
                return

            response.raise_for_status()
            async with self:
                self._show_router(response.json())
            yield rx.toast.success("Providers updated successfully", position="bottom-right")

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            async with self:
                self.save_providers_loading = False

    def _show_rejections(self, rejections: list[dict]):
        """Show each refusal on its provider, and expand it."""
        for rejection in rejections:
            for provider in self.providers:
                if provider.id == rejection["provider_id"]:
                    field = rejection.get("field")
                    provider.errors = [*provider.errors, f"{field}: {rejection['message']}" if field else rejection["message"]]
        rejected_ids = [rejection["provider_id"] for rejection in rejections]
        self.expanded_provider_ids = list(dict.fromkeys([*self.expanded_provider_ids, *rejected_ids]))
