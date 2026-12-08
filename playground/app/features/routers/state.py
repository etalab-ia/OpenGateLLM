import math

import httpx
import reflex as rx

from app.features.routers.models import Provider, Router
from app.shared.components.toasts import httpx_error_toast
from app.shared.states.entity_state import EntityState
from app.shared.utils.timestamps import format_datetime


class RoutersState(EntityState):
    """Routers management state."""

    @rx.var
    def router_types_list(self) -> list[str]:
        """Get list of router types."""
        return sorted(
            [
                "image-to-text",
                "automatic-speech-recognition",
                "text-embeddings-inference",
                "text-generation",
                "text-classification",
            ]
        )

    ############################################################
    # Load entities
    ############################################################
    entities: list[Router] = []
    router_owners: dict[int, str] = {}
    expanded_router_ids: list[int] = []

    @rx.event
    def toggle_router(self, router_id: int):
        """Show or hide the providers of a router."""
        if router_id in self.expanded_router_ids:
            self.expanded_router_ids = [expanded_id for expanded_id in self.expanded_router_ids if expanded_id != router_id]
        else:
            self.expanded_router_ids = [*self.expanded_router_ids, router_id]

    def _format_router(self, router: dict) -> Router:
        """Format router."""
        return Router(
            id=router["id"],
            name=router["name"],
            user=self.router_owners[router["user_id"]],
            type=router["type"],
            aliases=",".join(router["aliases"]) if router["aliases"] else "",
            qos_retries_before_reject=router["qos_retries_before_reject"],
            cost_prompt_tokens=router["cost_prompt_tokens"],
            cost_completion_tokens=router["cost_completion_tokens"],
            max_context_length=router["max_context_length"],
            vector_size=router["vector_size"],
            providers=[Provider.from_api(provider) for provider in router["providers"]],
            created=format_datetime(router["created"]),
            updated=format_datetime(router["updated"]),
        )

    @rx.var
    def routers(self) -> list[Router]:
        """Get routers list with correct typing for Reflex."""
        return self.entities

    @rx.event
    async def load_entities(self):
        """Load entities."""
        if not self.is_authenticated or not self._api_key:
            return

        self.entities_loading = True
        self.entities = []
        self.total = 0
        yield

        params = {
            "offset": (self.page - 1) * self.per_page,
            "limit": self.per_page,
            "sort_by": self.order_by_value,
            "sort_order": self.order_direction_value,
        }

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.opengatellm_url}/v1/admin/routers",
                    params=params,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )

                response.raise_for_status()
                data = response.json()
                self.total = data.get("total", 0)

                for router in data.get("data", []):
                    if router["user_id"] not in self.router_owners:
                        async with httpx.AsyncClient() as client:
                            response = await client.get(
                                url=f"{self.opengatellm_url}/v1/admin/users/{router['user_id']}",
                                headers={"Authorization": f"Bearer {self._api_key}"},
                                timeout=self.opengatellm_timeout,
                            )
                            if response.status_code == 404:
                                self.router_owners[router["user_id"]] = "Master"
                            elif response.status_code == 200:
                                data = response.json()
                                self.router_owners[router["user_id"]] = data.get("name", "Unknown")
                            else:
                                self.router_owners[router["user_id"]] = "Unknown"

                    self.entities.append(self._format_router(router))

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.entities_loading = False
            yield

    ############################################################
    # Delete entity
    ############################################################
    entity_to_delete: Router = Router()

    @rx.event
    def set_entity_to_delete(self, entity: Router):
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
            self.entity_to_delete = Router()

    async def delete_entity(self):
        """Delete a router."""
        self.delete_entity_loading = True
        yield

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.delete(
                    url=f"{self.opengatellm_url}/v1/admin/routers/{self.entity_to_delete.id}",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
                response.raise_for_status()

                self.handle_delete_entity_dialog_change(is_open=False)
                yield rx.toast.success("Router deleted successfully", position="bottom-right")
                async for event in self.load_entities():
                    yield event

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.delete_entity_loading = False
            yield

    ############################################################
    # Create entity
    ############################################################
    entity_to_create: Router = Router(
        type="text-generation",
        cost_prompt_tokens=0.0,
        cost_completion_tokens=0.0,
    )

    @rx.event
    def set_new_entity_attribut(self, attribute: str, value: str | bool | None):
        """Set new entity attributes."""
        if isinstance(value, str):
            setattr(self.entity_to_create, attribute, value.strip())
        else:
            setattr(self.entity_to_create, attribute, value)

    @rx.event
    async def create_entity(self):
        """Create a router."""
        if not self.entity_to_create.name:
            yield rx.toast.warning("Router is required", position="bottom-right")
            return

        self.create_entity_loading = True
        yield

        payload = {
            "name": self.entity_to_create.name,
            "type": self.entity_to_create.type,
            "qos_retries_before_reject": (
                self.entity_to_create.qos_retries_before_reject if self.entity_to_create.qos_retries_before_reject != "" else None
            ),
            "cost_prompt_tokens": self.entity_to_create.cost_prompt_tokens,
            "cost_completion_tokens": self.entity_to_create.cost_completion_tokens,
        }

        if self.entity_to_create.aliases:
            new_router_aliases = [alias.strip() for alias in self.entity_to_create.aliases.split(",") if alias.strip()]
            if new_router_aliases:
                payload["aliases"] = new_router_aliases

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    url=f"{self.opengatellm_url}/v1/admin/routers",
                    json=payload,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
                response.raise_for_status()

                yield rx.toast.success("Router created successfully", position="bottom-right")
                async for event in self.load_entities():
                    yield event

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.create_entity_loading = False
            yield

    ############################################################
    # Entity settings
    ############################################################
    entity: Router = Router()

    @rx.event
    def set_entity_settings(self, entity: Router):
        """Set entity settings."""
        self.entity = entity

    @rx.event
    def set_edit_entity_attribut(self, attribute: str, value: str | bool | None):
        """Set edit entity attributes."""
        if isinstance(value, str):
            setattr(self.entity, attribute, value.strip())
        else:
            setattr(self.entity, attribute, value)

    @rx.var
    def is_settings_entity_dialog_open(self) -> bool:
        """Check if settings dialog should be open."""
        return self.entity.id is not None

    @rx.event
    def handle_settings_entity_dialog_change(self, is_open: bool):
        """Handle settings dialog open/close state change."""
        if not is_open:
            self.entity = Router()

    @rx.event
    async def edit_entity(self):
        """Update a router."""
        self.edit_entity_loading = True
        yield

        router_aliases = [alias.strip() for alias in self.entity.aliases.split(",") if alias.strip()]

        payload = {
            "name": self.entity.name,
            "type": self.entity.type,
            "aliases": router_aliases,
            "qos_retries_before_reject": self.entity.qos_retries_before_reject if self.entity.qos_retries_before_reject != "" else None,
            "cost_prompt_tokens": self.entity.cost_prompt_tokens,
            "cost_completion_tokens": self.entity.cost_completion_tokens,
        }

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.patch(
                    url=f"{self.opengatellm_url}/v1/admin/routers/{self.entity.id}",
                    json=payload,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
            response.raise_for_status()

            self.handle_settings_entity_dialog_change(is_open=False)
            yield rx.toast.success("Router updated successfully", position="bottom-right")

            async for event in self.load_entities():
                yield event

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.edit_entity_loading = False
            yield

    ############################################################
    # Pagination & filters
    ############################################################
    page: int = 1
    per_page: int = 20
    total: int = 0
    order_by_value: str = "id"
    order_direction: str = "asc"
    order_direction_options: list[str] = ["asc", "desc"]
    order_direction_value: str = "asc"
    order_by_options: list[str] = ["id", "name", "created"]

    @rx.var
    def total_pages(self) -> int:
        return max(1, math.ceil(self.total / self.per_page))

    @rx.event
    async def set_order_by(self, value: str):
        """Set order by field and reload."""
        self.order_by_value = value
        self.page = 1
        yield
        async for event in self.load_entities():
            yield event

    @rx.event
    async def set_order_direction(self, value: str):
        """Set order direction and reload."""
        self.order_direction_value = value
        self.page = 1
        yield
        async for event in self.load_entities():
            yield event

    @rx.event
    async def prev_page(self):
        if self.page > 1:
            self.page -= 1
            yield
            async for event in self.load_entities():
                yield event

    @rx.event
    async def next_page(self):
        if self.page < self.total_pages:
            self.page += 1
            yield
            async for event in self.load_entities():
                yield event
