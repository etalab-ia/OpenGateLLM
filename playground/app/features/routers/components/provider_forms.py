import reflex as rx

from app.core.variables import SPACING_MEDIUM
from app.features.routers.providers_state import RouterProvidersState
from app.shared.components.forms import entity_form_checkbox_field, entity_form_input_field, entity_form_select_field


def provider_create_form_fields() -> rx.Component:
    """Fields of the provider create form: the router is the one the dialog was opened from."""
    return rx.grid(
        entity_form_select_field(
            label="API type*",
            items=RouterProvidersState.provider_types_list,
            value=RouterProvidersState.entity_to_create.type,
            on_change=lambda value: RouterProvidersState.set_new_entity_attribut("type", value),
            placeholder="Select type",
        ),
        entity_form_input_field(
            label="Model name*",
            value=RouterProvidersState.entity_to_create.model_name,
            on_change=lambda value: RouterProvidersState.set_new_entity_attribut("model_name", value),
            tooltip="Model name from the model API (e.g., gpt-4)",
            placeholder="Enter model name",
        ),
        entity_form_input_field(
            label="API url",
            value=RouterProvidersState.entity_to_create.url,
            on_change=lambda value: RouterProvidersState.set_new_entity_attribut("url", value),
            tooltip="API url of the model without /v1 (e.g., https://api.openai.com). If not provided, the url will be automatically set based on the type of the provider.",
            pattern="(http|https)://.*",
            placeholder="Enter API url",
        ),
        entity_form_input_field(
            label="API key",
            value=RouterProvidersState.entity_to_create.key,
            on_change=lambda value: RouterProvidersState.set_new_entity_attribut("key", value),
            type="password",
            # a password field: without this hint, the browser fills it with the playground login password
            auto_complete="new-password",
            placeholder="Enter API key (optional)",
        ),
        entity_form_input_field(
            label="Timeout (seconds)",
            value=RouterProvidersState.entity_to_create.timeout,
            on_change=lambda value: RouterProvidersState.set_new_entity_attribut("timeout", value),
            tooltip="Timeout for the API request in seconds (default: 300)",
            type="number",
            min=0,
            max=600,
        ),
        entity_form_input_field(
            label="QoS concurrent limit",
            value=RouterProvidersState.entity_to_create.qos_limit,
            on_change=lambda value: RouterProvidersState.set_new_entity_attribut("qos_limit", value),
            tooltip="Maximum concurrent load. Leave empty for no provider limit; 0 closes the provider.",
            placeholder="No limit",
            type="number",
            min=0,
        ),
        entity_form_select_field(
            label="Hosting country of the model",
            items=RouterProvidersState.model_hosting_zones_list,
            value=RouterProvidersState.entity_to_create.model_hosting_zone,
            on_change=lambda value: RouterProvidersState.set_new_entity_attribut("model_hosting_zone", value),
            tooltip="Alpha-3 code of the country where the model is hosted for carbon footprint computation (e.g., FRA for France, USA for United States)",
        ),
        entity_form_input_field(
            label="Total params of the model",
            value=RouterProvidersState.entity_to_create.model_total_params,
            on_change=lambda value: RouterProvidersState.set_new_entity_attribut("model_total_params", value),
            tooltip="Total params of the model in billions of parameters for carbon footprint computation (e.g., 100)",
            type="number",
            min=0,
        ),
        entity_form_input_field(
            label="Active params of the model",
            value=RouterProvidersState.entity_to_create.model_active_params,
            on_change=lambda value: RouterProvidersState.set_new_entity_attribut("model_active_params", value),
            tooltip="Active params of the model in billions of parameters for carbon footprint computation (e.g., 100)",
            type="number",
            min=0,
        ),
        columns="2",
        spacing=SPACING_MEDIUM,
        width="100%",
    )


def provider_settings_form_fields() -> rx.Component:
    return rx.grid(
        entity_form_input_field(
            label="API type",
            value=RouterProvidersState.entity.type,
            tooltip="API type of the provider",
            read_only=True,
        ),
        entity_form_input_field(
            label="API url",
            value=RouterProvidersState.entity.url,
            tooltip="API url of the provider",
            read_only=True,
            placeholder="No url",
        ),
        entity_form_input_field(
            label="Model name",
            value=RouterProvidersState.entity.model_name,
            tooltip="Model name of the provider",
            read_only=True,
        ),
        entity_form_input_field(
            label="Timeout (seconds)",
            value=RouterProvidersState.entity.timeout,
            tooltip="Timeout for the API request in seconds (e.g., 300)",
            type="number",
            on_change=lambda value: RouterProvidersState.set_edit_entity_attribut("timeout", value),
            disable=RouterProvidersState.edit_entity_loading,
        ),
        entity_form_input_field(
            label="QoS concurrent limit",
            value=RouterProvidersState.entity.qos_limit,
            on_change=lambda value: RouterProvidersState.set_edit_entity_attribut("qos_limit", value),
            tooltip="Maximum concurrent load. Leave empty for no provider limit; 0 closes the provider.",
            placeholder="No limit",
            type="number",
            min=0,
            disable=RouterProvidersState.edit_entity_loading,
        ),
        entity_form_input_field(
            label="Hosting country of model",
            value=RouterProvidersState.entity.model_hosting_zone,
            tooltip="Alpha-3 code of the country where the model is hosted for carbon footprint computation (e.g., FRA for France, USA for United States)",
            on_change=lambda value: RouterProvidersState.set_edit_entity_attribut("model_hosting_zone", value),
        ),
        entity_form_input_field(
            label="Total params of the model",
            value=RouterProvidersState.entity.model_total_params,
            tooltip="Total params of the model in billions of parameters for carbon footprint computation (e.g., 100)",
            type="number",
            on_change=lambda value: RouterProvidersState.set_edit_entity_attribut("model_total_params", value),
            disable=RouterProvidersState.edit_entity_loading,
            min=0,
        ),
        entity_form_input_field(
            label="Active params of the model",
            value=RouterProvidersState.entity.model_active_params,
            tooltip="Active params of the model in billions of parameters for carbon footprint computation (e.g., 100)",
            type="number",
            on_change=lambda value: RouterProvidersState.set_edit_entity_attribut("model_active_params", value),
            disable=RouterProvidersState.edit_entity_loading,
            min=0,
        ),
        entity_form_input_field(
            label="New API key",
            value=RouterProvidersState.new_key,
            on_change=RouterProvidersState.set_new_key,
            tooltip="The stored key is never shown. Leave empty to keep it; a new key is checked against the provider before it is saved.",
            type="password",
            auto_complete="new-password",
            placeholder="Keep the stored key",
            disabled=RouterProvidersState.remove_key,
        ),
        entity_form_checkbox_field(
            label="Remove the API key",
            value=RouterProvidersState.remove_key,
            on_change=RouterProvidersState.set_remove_key,
            description="For a provider without authentication.",
        ),
        columns="2",
        spacing=SPACING_MEDIUM,
        width="100%",
    )
