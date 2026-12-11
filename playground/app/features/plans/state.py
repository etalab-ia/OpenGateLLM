import math

import httpx
import reflex as rx

from app.features.plans.models import Plan, format_plan, parse_limit, policies_payload, remove_policy, upsert_policy
from app.shared.components.toasts import httpx_error_toast
from app.shared.states.entity_state import EntityState

ALL_ROUTERS = "All routers"


class PlansState(EntityState):
    """Plans management state."""

    @rx.var
    def routers_name_list(self) -> list[str]:
        return sorted(router["name"] for router in self.routers_list)

    ############################################################
    # Load entities
    ############################################################
    entities: list[Plan] = []
    routers_list: list[dict[str, str | int]] = []
    routers_dict: dict[str, int] = {}

    @rx.var
    def plans(self) -> list[Plan]:
        """Get plans list with correct typing for Reflex."""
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
                routers_list = []
                offset = 0
                while True:
                    response = await client.get(
                        f"{self.opengatellm_url}/v1/admin/routers",
                        params={"offset": offset, "limit": 100},
                        headers={"Authorization": f"Bearer {self._api_key}"},
                        timeout=self.opengatellm_timeout,
                    )

                    response.raise_for_status()
                    routers_data = response.json().get("data", [])
                    routers_list.extend({"id": router["id"], "name": router["name"]} for router in routers_data)
                    offset += 100
                    if len(routers_data) < 100:
                        break

                self.routers_list = routers_list
                self.routers_dict = {router["name"]: router["id"] for router in routers_list}

                response = await client.get(
                    f"{self.opengatellm_url}/v1/admin/plans",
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
                router_names = {router["id"]: router["name"] for router in routers_list}
                for plan in data.get("data", []):
                    self.entities.append(format_plan(plan, router_names))

            self.total = data.get("total", 0)

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.entities_loading = False
            yield

    ############################################################
    # Delete entity
    ############################################################
    entity_to_delete: Plan = Plan()
    delete_policy_loading = False

    @rx.event
    def set_entity_to_delete(self, entity: Plan):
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
            self.entity_to_delete = Plan()

    async def delete_entity(self):
        """Delete a plan."""
        self.delete_entity_loading = True
        yield

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.delete(
                    url=f"{self.opengatellm_url}/v1/admin/plans/{self.entity_to_delete.id}",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
                response.raise_for_status()

                self.handle_delete_entity_dialog_change(is_open=False)
                yield rx.toast.success("Plan deleted successfully", position="bottom-right")
                async for event in self.load_entities():
                    yield event

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.delete_entity_loading = False
            yield

    async def delete_policy(self, plan: Plan, router_id: int):
        """Delete a policy of a plan."""
        self.delete_policy_loading = True
        yield

        policies = remove_policy(plan.policies or [], router_id)
        payload = {"name": plan.name, "policies": policies_payload(policies)}
        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.patch(
                    url=f"{self.opengatellm_url}/v1/admin/plans/{plan.id}",
                    json=payload,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
                response.raise_for_status()

                yield rx.toast.success("Policy deleted successfully", position="bottom-right")
                async for event in self.load_entities():
                    yield event

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.delete_policy_loading = False
            yield

    ############################################################
    # Create entity
    ############################################################
    entity_to_create: Plan = Plan()
    is_create_entity_dialog_open = False

    @rx.event
    def handle_create_entity_dialog_change(self, is_open: bool):
        """Handle create dialog open/close state change."""
        self.is_create_entity_dialog_open = is_open
        if is_open:
            self.entity_to_create = Plan()

    # kept in the state: reloading the plans unmounts the accordion, which would close every opened plan
    opened_plans: list[str] = []

    @rx.event
    def set_opened_plans(self, opened_plans: str | list[str]):
        """Set the opened plans; a plan that just opened gets the policy form prefilled like its last policy."""
        opened_plans = [opened_plans] if isinstance(opened_plans, str) else opened_plans
        just_opened = [plan_id for plan_id in opened_plans if plan_id not in self.opened_plans]
        self.opened_plans = opened_plans
        if just_opened:
            self._prefill_new_policy(plan_id=just_opened[-1])

    def _prefill_new_policy(self, plan_id: str):
        """Reset the limit form, its values being those of the last limit of the plan (unlimited without limits)."""
        plan = next((plan for plan in self.entities if str(plan.id) == plan_id), None)
        last = plan.policies[-1] if plan and plan.policies else {}
        self.new_policy = {"router": None, **{key: last.get(key) for key in ("rpm", "rpd", "tpm", "tpd")}}

    new_policy: dict[str, int | str | None] = {"router": None, "rpm": None, "rpd": None, "tpm": None, "tpd": None}
    create_policy_loading = False

    @rx.event
    def set_create_policy_loading(self, loading: bool):
        """Set create policy loading."""
        self.create_policy_loading = loading

    @rx.event
    def set_new_policy_value(self, type: str, value: str | None):
        """Set new policy value."""
        if type == "router":
            self.new_policy[type] = value
        else:
            self.new_policy[type] = parse_limit(value)

    @rx.event
    def set_new_entity_attribut(self, attribute: str, value: str | bool | None):
        """Set new entity attributes."""
        if isinstance(value, str):
            setattr(self.entity_to_create, attribute, value.strip())
        else:
            setattr(self.entity_to_create, attribute, value)

    @rx.event
    async def create_entity(self):
        """Create a plan."""
        if not self.entity_to_create.name:
            yield rx.toast.warning("Plan name is required", position="bottom-right")
            return

        self.create_entity_loading = True
        yield

        payload = {"name": self.entity_to_create.name, "policies": []}

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    url=f"{self.opengatellm_url}/v1/admin/plans",
                    json=payload,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
                response.raise_for_status()

                self.is_create_entity_dialog_open = False
                yield rx.toast.success("Plan created successfully", position="bottom-right")
                async for event in self.load_entities():
                    yield event

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.create_entity_loading = False
            yield

    @rx.event
    async def create_policy(self, plan: Plan):
        """Create policies for a plan."""
        if not self.new_policy["router"]:
            yield rx.toast.warning("Router is required", position="bottom-right")
            return

        self.create_policy_loading = True
        yield

        router_names = list(self.routers_dict) if self.new_policy["router"] == ALL_ROUTERS else [self.new_policy["router"]]
        policies = plan.policies or []
        for router_name in router_names:
            policy = {
                "router_id": self.routers_dict[router_name],
                "router": router_name,
                "rpm": self.new_policy["rpm"],
                "rpd": self.new_policy["rpd"],
                "tpm": self.new_policy["tpm"],
                "tpd": self.new_policy["tpd"],
            }
            policies = upsert_policy(policies, policy)
        payload = {"name": plan.name, "policies": policies_payload(policies)}
        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.patch(
                    f"{self.opengatellm_url}/v1/admin/plans/{plan.id}",
                    json=payload,
                    headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
                    timeout=self.opengatellm_timeout,
                )
                response.raise_for_status()

                yield rx.toast.success("Policies added successfully", position="bottom-right")
                async for event in self.load_entities():
                    yield event
                self._prefill_new_policy(plan_id=str(plan.id))

        except Exception as e:
            yield httpx_error_toast(exception=e, response=response)
        finally:
            self.create_policy_loading = False
            yield

    ############################################################
    # Entity settings
    ############################################################
    entity: Plan = Plan()

    @rx.event
    def set_entity_settings(self, entity: Plan):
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
            self.entity = Plan()

    @rx.event
    async def edit_entity(self):
        """Update a plan."""
        self.edit_entity_loading = True
        yield

        payload = {"name": self.entity.name, "policies": policies_payload(self.entity.policies or [])}

        response = None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.patch(
                    url=f"{self.opengatellm_url}/v1/admin/plans/{self.entity.id}",
                    json=payload,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=self.opengatellm_timeout,
                )
            response.raise_for_status()

            self.handle_settings_entity_dialog_change(is_open=False)
            yield rx.toast.success("Plan updated successfully", position="bottom-right")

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
