import reflex as rx

from app.core.variables import SIZE_MEDIUM, SPACING_MEDIUM, SPACING_SMALL
from app.features.plans.models import Plan
from app.features.plans.state import PlansState
from app.shared.components.forms import entity_create_form, entity_form_input_field, entity_form_select_field


def plan_settings_form_fields() -> rx.Component:
    """Fields of the plan settings form."""
    return rx.grid(
        entity_form_input_field(
            label="Name*",
            value=PlansState.entity.name,
            on_change=lambda value: PlansState.set_edit_entity_attribut("name", value),
            disabled=PlansState.edit_entity_loading,
        ),
        columns="1",
        spacing=SPACING_MEDIUM,
        width="100%",
    )


def plan_create_form_fields() -> rx.Component:
    """Fields of the plan create form."""
    return rx.grid(
        entity_form_input_field(
            label="Name*",
            value=PlansState.entity_to_create.name,
            on_change=lambda value: PlansState.set_new_entity_attribut("name", value),
            placeholder="Enter plan name",
        ),
        columns="1",
        spacing=SPACING_MEDIUM,
        width="100%",
    )


def plan_create_form() -> rx.Component:
    """Form to create a new plan."""
    return entity_create_form(
        state=PlansState,
        title="Create new plan",
        fields=plan_create_form_fields(),
    )


def plan_create_limit_form(plan: Plan) -> rx.Component:
    """Form to add limits for a router (all 4 types)."""
    return rx.vstack(
        rx.hstack(
            entity_form_select_field(
                label="Router*",
                items=PlansState.routers_name_list,
                value=PlansState.new_limit["router"],
                on_change=lambda value: PlansState.set_new_limit_value("router", value),
                disabled=PlansState.create_limit_loading,
                placeholder="Select router",
                tooltip="Router",
            ),
            entity_form_input_field(
                label="RPM",
                value=PlansState.new_limit["rpm"],
                on_change=lambda value: PlansState.set_new_limit_value("rpm", value),
                disabled=PlansState.create_limit_loading,
                tooltip="Requests Per Minute",
                placeholder="Unlimited",
                type="number",
            ),
            entity_form_input_field(
                label="RPD",
                value=PlansState.new_limit["rpd"],
                on_change=lambda value: PlansState.set_new_limit_value("rpd", value),
                disabled=PlansState.create_limit_loading,
                tooltip="Requests Per Day",
                placeholder="Unlimited",
                type="number",
            ),
            entity_form_input_field(
                label="TPM",
                value=PlansState.new_limit["tpm"],
                on_change=lambda value: PlansState.set_new_limit_value("tpm", value),
                disabled=PlansState.create_limit_loading,
                tooltip="Tokens Per Minute",
                placeholder="Unlimited",
                type="number",
            ),
            entity_form_input_field(
                label="TPD",
                value=PlansState.new_limit["tpd"],
                tooltip="Tokens Per Day",
                placeholder="Unlimited",
                on_change=lambda value: PlansState.set_new_limit_value("tpd", value),
                disabled=PlansState.create_limit_loading,
                type="number",
            ),
            spacing=SPACING_SMALL,
            width="100%",
        ),
        rx.hstack(
            rx.spacer(),
            rx.button(
                rx.cond(
                    PlansState.create_limit_loading,
                    rx.spinner(size=SIZE_MEDIUM),
                    "Add",
                ),
                on_click=lambda: PlansState.create_limit(plan=plan),
                disabled=PlansState.create_limit_loading,
            ),
            width="100%",
        ),
        spacing=SPACING_MEDIUM,
        width="100%",
    )
