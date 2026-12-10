import httpx
import pycountry
import reflex as rx

from app.features.routers.models import PROVIDER_TYPE_LABELS, Provider
from app.features.routers.router_page_state import RouterPageState
from app.shared.components.toasts import httpx_error_toast
from app.shared.states.entity_state import EntityState


class RouterProvidersState(EntityState):
    """Deleting a provider from the router page: it acts at once, then removes it from the page, keeping the unsaved edits of the others."""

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

                deleted_provider_id = self.entity_to_delete.id
                self.handle_delete_entity_dialog_change(is_open=False)
                yield rx.toast.success("Provider deleted successfully", position="bottom-right")
                yield RouterPageState.forget_provider(deleted_provider_id)

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.delete_entity_loading = False
            yield
