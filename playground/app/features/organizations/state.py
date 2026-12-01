import math

import httpx
import reflex as rx

from app.features.organizations.models import Organization
from app.shared.components.toasts import httpx_error_toast
from app.shared.states.entity_state import EntityState
from app.shared.utils.timestamps import format_datetime


class OrganizationsState(EntityState):
    """Organizations management state."""

    ############################################################
    # Load entities
    ############################################################
    entities: list[Organization] = []

    def _format_organization(self, organization: dict) -> Organization:
        """Format organization."""

        return Organization(
            id=organization["id"],
            name=organization["name"],
            users=organization["users"],
            created=format_datetime(organization["created"]),
            updated=format_datetime(organization["updated"]),
        )

    @rx.var
    def organizations(self) -> list[Organization]:
        """Get organizations list with correct typing for Reflex."""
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

        search_name = self.search_name_value.strip()
        if search_name:
            params["name"] = search_name

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    url=f"{self.opengatellm_url}/v1/admin/organizations",
                    params=params,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )

                response.raise_for_status()
                data = response.json()
                for organization in data.get("data", []):
                    self.entities.append(self._format_organization(organization))

            self.total = data.get("total", 0)

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.entities_loading = False
            yield

    ############################################################
    # Delete entity
    ############################################################
    entity_to_delete: Organization = Organization()

    @rx.event
    def set_entity_to_delete(self, entity: Organization):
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
            self.entity_to_delete = Organization()

    async def delete_entity(self):
        """Delete an organization."""
        self.delete_entity_loading = True
        yield

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.delete(
                    url=f"{self.opengatellm_url}/v1/admin/organizations/{self.entity_to_delete.id}",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
                response.raise_for_status()

                self.handle_delete_entity_dialog_change(is_open=False)
                yield rx.toast.success("Organization deleted successfully", position="bottom-right")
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
    entity_to_create: Organization = Organization()

    @rx.event
    def set_new_entity_attribut(self, attribute: str, value: str | bool | None):
        """Set new entity attributes."""
        if isinstance(value, str):
            setattr(self.entity_to_create, attribute, value.strip())
        else:
            setattr(self.entity_to_create, attribute, value)

    @rx.event
    async def create_entity(self):
        """Create a user."""
        if not self.entity_to_create.name:
            yield rx.toast.warning("Name is required", position="bottom-right")
            return

        self.create_entity_loading = True
        yield

        payload = {"name": self.entity_to_create.name}

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    url=f"{self.opengatellm_url}/v1/admin/organizations",
                    json=payload,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
                response.raise_for_status()

                yield rx.toast.success("Organization created successfully", position="bottom-right")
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
    entity: Organization = Organization()

    @rx.event
    def set_entity_settings(self, entity: Organization):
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
            self.entity = Organization()

    @rx.event
    async def edit_entity(self):
        """Update an organization."""
        self.edit_entity_loading = True
        yield

        payload = {"name": self.entity.name}

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.patch(
                    url=f"{self.opengatellm_url}/v1/admin/organizations/{self.entity.id}",
                    json=payload,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
            response.raise_for_status()

            self.handle_settings_entity_dialog_change(is_open=False)
            yield rx.toast.success("Organization updated successfully", position="bottom-right")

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
    search_name_value: str = ""

    @rx.var
    def total_pages(self) -> int:
        return max(1, math.ceil(self.total / self.per_page))

    @rx.var
    def has_search_name(self) -> bool:
        return self.search_name_value.strip() != ""

    @rx.event
    async def set_search_name(self, value: str):
        self.search_name_value = value
        self.page = 1
        yield
        async for event in self.load_entities():
            yield event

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
