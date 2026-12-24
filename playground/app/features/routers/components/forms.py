import reflex as rx

from app.core.variables import SPACING_MEDIUM
from app.features.routers.models import Router
from app.features.routers.router_page_state import RouterPageState
from app.features.routers.state import RoutersState
from app.shared.components.forms import entity_form_input_field, entity_form_select_field


def router_settings_form_fields() -> rx.Component:
    """Fields of the router settings form."""
    return rx.grid(
        entity_form_input_field(
            label="Name",
            value=RouterPageState.page_router.name,
            on_change=lambda value: RouterPageState.set_router_attribute("name", value),
            tooltip="Router name corresponding to the model will be called by users (e.g., my-model)",
            disabled=RouterPageState.save_router_loading,
        ),
        entity_form_select_field(
            label="Type",
            items=RoutersState.router_types_list,
            value=RouterPageState.page_router.type,
            on_change=lambda value: RouterPageState.set_router_attribute("type", value),
            tooltip="Router type corresponds to the type of the model that will be served (e.g., text-generation for LLM)",
            disabled=RouterPageState.save_router_loading,
        ),
        entity_form_input_field(
            label="Aliases",
            value=RouterPageState.page_router.aliases,
            on_change=lambda value: RouterPageState.set_router_attribute("aliases", value),
            type="list",
            disabled=RouterPageState.save_router_loading,
            placeholder="No aliases",
        ),
        entity_form_input_field(
            label="QoS max wait (seconds)",
            value=RouterPageState.page_router.qos_max_wait_seconds,
            on_change=lambda value: RouterPageState.set_router_attribute("qos_max_wait_seconds", value),
            tooltip="Seconds a saturated request waits for a provider before a 503. Leave empty to not enforce the provider limits; 0 rejects immediately.",
            placeholder="Provider limits not enforced",
            type="number",
            min=0,
            disabled=RouterPageState.save_router_loading,
        ),
        entity_form_input_field(
            label="Prompt tokens cost",
            value=RouterPageState.page_router.cost_prompt_tokens,
            on_change=lambda value: RouterPageState.set_router_attribute("cost_prompt_tokens", value),
            tooltip="Cost of a million prompt tokens. If 0, no cost is applied.",
            type="number",
            min=0,
            disabled=RouterPageState.save_router_loading,
        ),
        entity_form_input_field(
            label="Completion tokens cost",
            value=RouterPageState.page_router.cost_completion_tokens,
            on_change=lambda value: RouterPageState.set_router_attribute("cost_completion_tokens", value),
            tooltip="Cost of a million completion tokens. If 0, no cost is applied.",
            type="number",
            min=0,
            disabled=RouterPageState.save_router_loading,
        ),
        columns="2",
        spacing=SPACING_MEDIUM,
        width="100%",
    )


def new_router_form_fields(router: Router, index: int) -> rx.Component:
    """Fields of a new router of the routers page, created by its own button."""

    def on_change(attribute: str):
        return lambda value: RoutersState.set_new_router_attribute(index, attribute, value)

    return rx.grid(
        entity_form_input_field(
            label="Name*",
            value=router.name,
            on_change=on_change("name"),
            error=router.field_errors.get("name", ""),
            tooltip="Router name corresponds to the name of the model that will be called by the user (e.g., my-model)",
            placeholder="Enter router name",
        ),
        entity_form_select_field(
            label="Type",
            items=RoutersState.router_types_list,
            value=router.type,
            on_change=on_change("type"),
            error=router.field_errors.get("type", ""),
            tooltip="Router type (e.g., text-generation)",
            placeholder="Select type",
        ),
        entity_form_input_field(
            label="Aliases",
            value=router.aliases,
            on_change=on_change("aliases"),
            error=router.field_errors.get("aliases", ""),
            type="list",
            placeholder="Enter aliases (comma-separated)",
            tooltip="Aliases of the router (e.g., alias1, alias2)",
        ),
        entity_form_input_field(
            label="QoS max wait (seconds)",
            value=router.qos_max_wait_seconds,
            on_change=on_change("qos_max_wait_seconds"),
            error=router.field_errors.get("qos_max_wait_seconds", ""),
            tooltip="Seconds a saturated request waits for a provider before a 503. Leave empty to not enforce the provider limits; 0 rejects immediately.",
            placeholder="Provider limits not enforced",
            type="number",
            min=0,
        ),
        entity_form_input_field(
            label="Prompt tokens cost",
            value=router.cost_prompt_tokens,
            on_change=on_change("cost_prompt_tokens"),
            error=router.field_errors.get("cost_prompt_tokens", ""),
            tooltip="Cost of a million prompt tokens. If 0, no cost is applied.",
            type="number",
            min=0,
        ),
        entity_form_input_field(
            label="Completion tokens cost",
            value=router.cost_completion_tokens,
            on_change=on_change("cost_completion_tokens"),
            error=router.field_errors.get("cost_completion_tokens", ""),
            tooltip="Cost of a million completion tokens. If 0, no cost is applied.",
            type="number",
            min=0,
        ),
        columns="2",
        spacing=SPACING_MEDIUM,
        width="100%",
    )
