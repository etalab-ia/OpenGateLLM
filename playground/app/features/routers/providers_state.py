import httpx
import pycountry
import reflex as rx

from app.features.routers.models import PROVIDER_TYPE_LABELS, PROVIDER_TYPES_BY_LABEL, Provider
from app.features.routers.state import RoutersState
from app.shared.components.toasts import httpx_error_toast
from app.shared.states.entity_state import EntityState


class RouterProvidersState(EntityState):
    """Providers of a router, managed from the router page: the routers list shows them."""

    @rx.var
    def provider_types_list(self) -> list[str]:
        """Get list of provider types."""
        return sorted(PROVIDER_TYPE_LABELS.values())

    @rx.var
    def model_hosting_zones_list(self) -> list[str]:
        return sorted([country.alpha_3 for country in pycountry.countries] + ["WOR"])

    def _providers_url(self, router_id: int) -> str:
        return f"{self.opengatellm_url}/v1/admin/routers/{router_id}/providers"

    ############################################################
    # Delete entity
    ############################################################
    entity_to_delete: Provider = Provider()

    @rx.event
    def set_entity_to_delete(self, entity: Provider):
        """Set entity to delete."""
        self.entity_to_delete = entity

    @rx.var
    def is_delete_entity_dialog_open(self) -> bool:
        """Check if delete dialog should be open."""
        return self.entity_to_delete.id is not None

    @rx.event
    def handle_delete_entity_dialog_change(self, is_open: bool):
        """Handle delete entity dialog open/close state change."""
        if not is_open:
            self.entity_to_delete = Provider()

    @rx.event
    async def delete_entity(self):
        """Delete a provider."""
        self.delete_entity_loading = True
        yield

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.delete(
                    url=f"{self._providers_url(self.entity_to_delete.router_id)}/{self.entity_to_delete.id}",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
                response.raise_for_status()

                self.handle_delete_entity_dialog_change(is_open=False)
                yield rx.toast.success("Provider deleted successfully", position="bottom-right")
                yield RoutersState.load_entities

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.delete_entity_loading = False
            yield

    ############################################################
    # Create entity
    ############################################################
    entity_to_create: Provider = Provider()

    @rx.event
    def open_create_entity_dialog(self, router_id: int):
        """Open the create dialog for a router."""
        self.entity_to_create = Provider(router_id=router_id)

    @rx.var
    def is_create_entity_dialog_open(self) -> bool:
        """Check if create dialog should be open."""
        return self.entity_to_create.router_id is not None

    @rx.event
    def handle_create_entity_dialog_change(self, is_open: bool):
        """Handle create dialog open/close state change."""
        if not is_open:
            self.entity_to_create = Provider()

    @rx.event
    def set_new_entity_attribut(self, attribute: str, value: str | bool | None):
        """Set new entity attributes."""
        if isinstance(value, str):
            setattr(self.entity_to_create, attribute, value.strip())
        else:
            setattr(self.entity_to_create, attribute, value)

    @rx.event
    def create_entity(self):
        """Check the create form, then create the provider."""
        if not self.entity_to_create.model_name:
            return rx.toast.warning("Model name is required", position="bottom-right")

        if not self.entity_to_create.type:
            return rx.toast.warning("Type is required", position="bottom-right")

        return RouterProvidersState.post_entity

    # background: the API probes the provider before answering, longer than Reflex holds the state lock
    @rx.event(background=True)
    async def post_entity(self):
        """Create a provider in the router of the create dialog."""
        async with self:
            self.create_entity_loading = True
            url = self._providers_url(self.entity_to_create.router_id)
            headers = {"Authorization": f"Bearer {self._api_key}"}
            timeout = self.opengatellm_timeout
            payload = {
                "model_name": self.entity_to_create.model_name,
                "type": PROVIDER_TYPES_BY_LABEL[self.entity_to_create.type],
                "url": self.entity_to_create.url if self.entity_to_create.url else None,
                "key": self.entity_to_create.key if self.entity_to_create.key else None,
                "timeout": self.entity_to_create.timeout,
                "qos_limit": self.entity_to_create.qos_limit if self.entity_to_create.qos_limit != "" else None,
                "model_hosting_zone": self.entity_to_create.model_hosting_zone,
                "model_total_params": self.entity_to_create.model_total_params,
                "model_active_params": self.entity_to_create.model_active_params,
            }

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(url=url, headers=headers, json=payload, timeout=timeout)
            response.raise_for_status()

            async with self:
                self.handle_create_entity_dialog_change(is_open=False)
            yield rx.toast.success("Provider created successfully", position="bottom-right")
            yield RoutersState.load_entities

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            async with self:
                self.create_entity_loading = False

    ############################################################
    # Entity settings
    ############################################################
    entity: Provider = Provider()
    # the API never returns the key: an empty new key keeps the stored one
    new_key: str = ""
    remove_key: bool = False

    @rx.event
    def set_entity_settings(self, entity: Provider):
        """Set entity settings."""
        self.entity = entity
        self.new_key = ""
        self.remove_key = False

    @rx.event
    def set_edit_entity_attribut(self, attribute: str, value: str | bool | None):
        """Set edit entity attributes."""
        if isinstance(value, str):
            setattr(self.entity, attribute, value.strip())
        else:
            setattr(self.entity, attribute, value)

    @rx.event
    def set_new_key(self, value: str):
        self.new_key = value.strip()

    @rx.event
    def set_remove_key(self, value: bool):
        self.remove_key = value
        if value:
            self.new_key = ""

    @rx.var
    def is_settings_entity_dialog_open(self) -> bool:
        """Check if settings dialog should be open."""
        return self.entity.id is not None

    @rx.event
    def handle_settings_entity_dialog_change(self, is_open: bool):
        """Handle settings dialog open/close state change."""
        if not is_open:
            self.entity = Provider()
            self.new_key = ""
            self.remove_key = False

    # background: a new key makes the API probe the provider, longer than Reflex holds the state lock
    @rx.event(background=True)
    async def edit_entity(self):
        """Update a provider."""
        async with self:
            self.edit_entity_loading = True
            url = f"{self._providers_url(self.entity.router_id)}/{self.entity.id}"
            headers = {"Authorization": f"Bearer {self._api_key}"}
            timeout = self.opengatellm_timeout
            payload = {
                "timeout": self.entity.timeout,
                "qos_limit": self.entity.qos_limit if self.entity.qos_limit != "" else None,
                "model_hosting_zone": self.entity.model_hosting_zone,
                "model_total_params": self.entity.model_total_params,
                "model_active_params": self.entity.model_active_params,
            }
            # absent keeps the stored key, null removes it, a value replaces it
            if self.remove_key:
                payload["key"] = None
            elif self.new_key:
                payload["key"] = self.new_key

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.patch(url=url, json=payload, headers=headers, timeout=timeout)
            response.raise_for_status()

            async with self:
                self.handle_settings_entity_dialog_change(is_open=False)
            yield rx.toast.success("Provider updated successfully", position="bottom-right")
            yield RoutersState.load_entities

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            async with self:
                self.edit_entity_loading = False
