import math

import httpx
import reflex as rx

from app.features.roles.models import Role
from app.shared.components.toasts import httpx_error_toast
from app.shared.states.entity_state import EntityState
from app.shared.utils.timestamps import format_datetime


class RolesState(EntityState):
    """Roles management state."""

    def _format_role(self, role: dict) -> Role:
        """Format role from OpenGateLLM format to Playground format."""

        permissions_admin = True if "admin" in role["permissions"] else False
        permissions_read_metric = True if "read_metric" in role["permissions"] else False
        permissions_provide_models = True if "provide_models" in role["permissions"] else False

        return Role(
            id=role["id"],
            name=role["name"],
            permissions_admin=permissions_admin,
            permissions_read_metric=permissions_read_metric,
            permissions_provide_models=permissions_provide_models,
            users=role["users"],
            created=format_datetime(role["created"]),
            updated=format_datetime(role["updated"]),
        )

    def _format_permissions(self, role: Role) -> list[str]:
        """Format permissions from Playground format to OpenGateLLM format."""
        permissions = []
        if role.permissions_admin:
            permissions.append("admin")
        if role.permissions_read_metric:
            permissions.append("read_metric")
        if role.permissions_provide_models:
            permissions.append("provide_models")
        return permissions

    ############################################################
    # Load entities
    ############################################################
    entities: list[Role] = []

    @rx.var
    def roles(self) -> list[Role]:
        """Get roles list with correct typing for Reflex."""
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

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.opengatellm_url}/v1/admin/roles",
                    params={
                        "offset": (self.page - 1) * self.per_page,
                        "limit": self.per_page,
                        "sort_by": self.order_by_value,
                        "sort_order": self.order_direction_value,
                    },
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )

                response.raise_for_status()
                data = response.json()
                for role in data.get("data", []):
                    self.entities.append(self._format_role(role))

            self.total = data.get("total", 0)

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.entities_loading = False
            yield

    ############################################################
    # Delete entity
    ############################################################
    entity_to_delete: Role = Role()

    @rx.event
    def set_entity_to_delete(self, entity: Role):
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
            self.entity_to_delete = Role()

    async def delete_entity(self):
        """Delete a role."""
        self.delete_entity_loading = True
        yield

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.delete(
                    url=f"{self.opengatellm_url}/v1/admin/roles/{self.entity_to_delete.id}",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
                response.raise_for_status()

                self.handle_delete_entity_dialog_change(is_open=False)
                yield rx.toast.success("Role deleted successfully", position="bottom-right")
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
    entity_to_create: Role = Role()

    @rx.event
    def set_new_entity_attribut(self, attribute: str, value: str | bool | None):
        """Set edit entity attributes."""
        if isinstance(value, str):
            setattr(self.entity_to_create, attribute, value.strip())
        else:
            setattr(self.entity_to_create, attribute, value)

    @rx.event
    async def create_entity(self):
        """Create a role."""
        if not self.entity_to_create.name:
            yield rx.toast.warning("Role name is required", position="bottom-right")
            return

        self.create_entity_loading = True
        yield

        payload = {
            "name": self.entity_to_create.name,
            "permissions": self._format_permissions(self.entity_to_create),
        }

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    url=f"{self.opengatellm_url}/v1/admin/roles",
                    json=payload,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
                response.raise_for_status()

                yield rx.toast.success("Role created successfully", position="bottom-right")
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
    entity: Role = Role()

    @rx.event
    def set_entity_settings(self, entity: Role):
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

    @rx.var
    def permission_counters(self) -> dict[int, int]:
        """Get permission counters for all roles."""
        counters = {}
        for role in self.entities:
            count = 0
            if role.permissions_admin:
                count += 1
            if role.permissions_read_metric:
                count += 1
            if role.permissions_provide_models:
                count += 1
            counters[role.id] = count
        return counters

    @rx.event
    def handle_settings_entity_dialog_change(self, is_open: bool):
        """Handle settings dialog open/close state change."""
        if not is_open:
            self.entity = Role()

    @rx.event
    async def edit_entity(self):
        """Update a role."""
        self.edit_entity_loading = True
        yield

        payload = {"name": self.entity.name, "permissions": self._format_permissions(self.entity)}

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.patch(
                    url=f"{self.opengatellm_url}/v1/admin/roles/{self.entity.id}",
                    json=payload,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
            response.raise_for_status()

            self.handle_settings_entity_dialog_change(is_open=False)
            yield rx.toast.success("Role updated successfully", position="bottom-right")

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
    order_by_options: list[str] = ["id", "name", "created", "updated"]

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
