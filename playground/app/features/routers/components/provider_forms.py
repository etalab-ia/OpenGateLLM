from collections.abc import Callable

import reflex as rx

from app.core.variables import ICON_SIZE_TINY, SPACING_MEDIUM, SPACING_TINY, TEXT_SIZE_LABEL
from app.features.routers.models import Provider
from app.features.routers.providers_state import RouterProvidersState
from app.features.routers.router_page_state import RouterPageState
from app.shared.components.forms import entity_form_input_field, entity_form_select_field


def is_provider_closed(provider: Provider) -> rx.Var[bool]:
    # a number as loaded from the API, a string once edited in the form: `.to(str)` casts the type, not the value
    return (provider.qos_limit == 0) | (provider.qos_limit.to(str) == "0")


def _qos_limit_field(provider: Provider, on_change: Callable) -> rx.Component:
    """The QoS limit, with a note under it when the limit is 0: the API then closes the provider."""
    return rx.vstack(
        entity_form_input_field(
            label="Requests concurrent limit",
            value=provider.qos_limit,
            on_change=on_change,
            error=provider.field_errors.get("qos_limit", ""),
            tooltip="Maximum request concurrent load. Leave empty for no provider limit; 0 closes the provider.",
            placeholder="No limit",
            type="number",
            min=0,
        ),
        rx.cond(is_provider_closed(provider), rx.text("Provider closed.", size=TEXT_SIZE_LABEL, color=rx.color("red", 11), font_style="italic")),
        spacing=SPACING_TINY,
        width="100%",
    )


def _no_api_key_field(provider: Provider, on_change: Callable) -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.text("No API key", size=TEXT_SIZE_LABEL, weight="bold"),
            rx.tooltip(
                rx.icon("info", size=ICON_SIZE_TINY, color=rx.color("mauve", 10)),
                content="For a provider without authentication. If enabled when you save the update, the existing API key is deleted.",
            ),
            spacing=SPACING_TINY,
            align="center",
        ),
        # as high as an input, to center the switch on the one of its row
        rx.flex(rx.switch(checked=provider.remove_key, on_change=on_change), align="center", height="var(--space-6)"),
        spacing=SPACING_TINY,
        width="100%",
    )


def new_provider_form_fields(provider: Provider, index: int) -> rx.Component:
    """Fields of a new provider of the router page, created by the save button."""

    def on_change(attribute: str):
        return lambda value: RouterPageState.set_new_provider_attribute(index, attribute, value)

    return rx.grid(
        entity_form_select_field(
            label="API type*",
            items=RouterProvidersState.provider_types_list,
            value=provider.type,
            on_change=on_change("type"),
            error=provider.field_errors.get("type", ""),
            placeholder="Select type",
        ),
        entity_form_input_field(
            label="Model name*",
            value=provider.model_name,
            on_change=on_change("model_name"),
            error=provider.field_errors.get("model_name", ""),
            tooltip="Model name from the model API (e.g., gpt-4)",
            placeholder="Enter model name",
        ),
        entity_form_input_field(
            label="API url",
            value=provider.url,
            on_change=on_change("url"),
            error=provider.field_errors.get("url", ""),
            tooltip="API url of the model without /v1 (e.g., https://api.openai.com). If not provided, the url will be automatically set based on the type of the provider.",
            pattern="(http|https)://.*",
            placeholder="Enter API url",
        ),
        entity_form_input_field(
            label="API key",
            value=provider.key,
            on_change=on_change("key"),
            error=provider.field_errors.get("key", ""),
            type="password",
            # a password field: without this hint, the browser fills it with the playground login password
            auto_complete="new-password",
            placeholder="Enter API key (optional)",
        ),
        entity_form_input_field(
            label="Timeout (seconds)",
            value=provider.timeout,
            on_change=on_change("timeout"),
            error=provider.field_errors.get("timeout", ""),
            tooltip="Timeout for the API request in seconds (default: 300)",
            type="number",
            min=0,
            max=600,
        ),
        _qos_limit_field(provider, on_change=on_change("qos_limit")),
        entity_form_select_field(
            label="Hosting country of the model",
            items=RouterProvidersState.model_hosting_zones_list,
            value=provider.model_hosting_zone,
            on_change=on_change("model_hosting_zone"),
            error=provider.field_errors.get("model_hosting_zone", ""),
            tooltip="Alpha-3 code of the country where the model is hosted for carbon footprint computation (e.g., FRA for France, USA for United States)",
        ),
        entity_form_input_field(
            label="Total params of the model",
            value=provider.model_total_params,
            on_change=on_change("model_total_params"),
            error=provider.field_errors.get("model_total_params", ""),
            tooltip="Total params of the model in billions of parameters for carbon footprint computation (e.g., 100)",
            type="number",
            min=0,
        ),
        entity_form_input_field(
            label="Active params of the model",
            value=provider.model_active_params,
            on_change=on_change("model_active_params"),
            error=provider.field_errors.get("model_active_params", ""),
            tooltip="Active params of the model in billions of parameters for carbon footprint computation (e.g., 100)",
            type="number",
            min=0,
        ),
        columns="2",
        spacing=SPACING_MEDIUM,
        width="100%",
    )


def provider_edit_form_fields(provider: Provider) -> rx.Component:
    """Fields of a provider on the router page, saved with the other providers by one button."""

    def on_change(attribute: str):
        return lambda value: RouterPageState.set_provider_attribute(provider.id, attribute, value)

    return rx.grid(
        entity_form_input_field(label="API type", value=provider.type, read_only=True),
        entity_form_input_field(label="API url", value=provider.url, read_only=True, placeholder="No url"),
        entity_form_input_field(label="Model name", value=provider.model_name, read_only=True),
        entity_form_input_field(
            label="Timeout (seconds)",
            value=provider.timeout,
            on_change=on_change("timeout"),
            error=provider.field_errors.get("timeout", ""),
            tooltip="Timeout for the API request in seconds (e.g., 300)",
            type="number",
            min=1,
        ),
        _qos_limit_field(provider, on_change=on_change("qos_limit")),
        entity_form_select_field(
            label="Hosting country of the model",
            items=RouterProvidersState.model_hosting_zones_list,
            value=provider.model_hosting_zone,
            on_change=on_change("model_hosting_zone"),
            error=provider.field_errors.get("model_hosting_zone", ""),
            tooltip="Alpha-3 code of the country where the model is hosted for carbon footprint computation (e.g., FRA for France, USA for United States)",
        ),
        entity_form_input_field(
            label="Total params of the model",
            value=provider.model_total_params,
            on_change=on_change("model_total_params"),
            error=provider.field_errors.get("model_total_params", ""),
            tooltip="Total params of the model in billions of parameters for carbon footprint computation (e.g., 100)",
            type="number",
            min=0,
        ),
        entity_form_input_field(
            label="Active params of the model",
            value=provider.model_active_params,
            on_change=on_change("model_active_params"),
            error=provider.field_errors.get("model_active_params", ""),
            tooltip="Active params of the model in billions of parameters for carbon footprint computation (e.g., 100)",
            type="number",
            min=0,
        ),
        entity_form_input_field(
            label="New API key",
            value=provider.key,
            on_change=on_change("key"),
            error=provider.field_errors.get("key", ""),
            tooltip="The stored key is never shown. Leave empty to keep it; a new key is checked against the provider before it is saved.",
            type="password",
            # a password field: without this hint, the browser fills it with the playground login password
            auto_complete="new-password",
            placeholder="Keep the stored key",
            disabled=provider.remove_key,
        ),
        _no_api_key_field(provider, on_change=on_change("remove_key")),
        columns="2",
        spacing=SPACING_MEDIUM,
        width="100%",
    )
