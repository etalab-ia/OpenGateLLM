import math

import httpx
import reflex as rx

from app.features.routers.models import Router
from app.shared.components.toasts import httpx_error_toast
from app.shared.states.entity_state import EntityState
from app.shared.utils.api_errors import creation_errors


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

                    self.entities.append(Router.from_api(router, user=self.router_owners[router["user_id"]]))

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
    # New routers
    ############################################################
    # rows added to the list, each created by its own button: the API creates one router at a time
    new_routers: list[Router] = []
    # the new row being created, -1 when none
    creating_new_router_index: int = -1

    @rx.event
    def add_new_router(self):
        self.new_routers = [Router(type="text-generation", cost_prompt_tokens=0.0, cost_completion_tokens=0.0), *self.new_routers]

    @rx.event
    def duplicate_router(self, router_id: int):
        """Add a new router holding the settings of an existing one, but its name and aliases, which must be unique."""
        for router in self.entities:
            if router.id == router_id:
                duplicate = Router(
                    copied_from=router.name,
                    type=router.type,
                    qos_retries_before_reject=router.qos_retries_before_reject,
                    cost_prompt_tokens=router.cost_prompt_tokens,
                    cost_completion_tokens=router.cost_completion_tokens,
                )
                self.new_routers = [duplicate, *self.new_routers]

    @rx.event
    def remove_new_router(self, index: int):
        self.new_routers = [router for position, router in enumerate(self.new_routers) if position != index]

    @rx.event
    def set_new_router_attribute(self, index: int, attribute: str, value: str):
        setattr(self.new_routers[index], attribute, value.strip())

    @staticmethod
    def _new_router_payload(router: Router) -> dict:
        return {
            "name": router.name,
            "type": router.type,
            "aliases": [alias.strip() for alias in (router.aliases or "").split(",") if alias.strip()],
            "qos_retries_before_reject": router.qos_retries_before_reject if router.qos_retries_before_reject != "" else None,
            "cost_prompt_tokens": router.cost_prompt_tokens,
            "cost_completion_tokens": router.cost_completion_tokens,
        }

    @staticmethod
    def _router_creation_errors(exception: Exception, response: httpx.Response | None) -> tuple[dict[str, str], list[str]]:
        field_errors, errors = creation_errors(exception, response, Router.model_fields)
        # the API answers 409 for a name and for aliases already taken, and names the field only in its message
        if response is not None and response.status_code == 409 and errors:
            return {"aliases" if "aliases" in errors[0] else "name": errors[0]}, []
        return field_errors, errors

    @rx.event
    async def create_new_router(self, index: int):
        """Create a new row: once created, it leaves the new rows; refused, it stays, with its errors."""
        router = self.new_routers[index]
        router.errors = []
        router.field_errors = {"name": "Required"} if not router.name else {}
        if router.field_errors:
            return

        self.creating_new_router_index = index
        yield

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    url=f"{self.opengatellm_url}/v1/admin/routers",
                    json=self._new_router_payload(self.new_routers[index]),
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
            response.raise_for_status()
        except Exception as e:
            self.new_routers[index].field_errors, self.new_routers[index].errors = self._router_creation_errors(e, response)
        else:
            self.new_routers = [new_router for position, new_router in enumerate(self.new_routers) if position != index]
            yield rx.toast.success("Router created successfully", position="bottom-right")
            async for event in self.load_entities():
                yield event
        finally:
            self.creating_new_router_index = -1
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
