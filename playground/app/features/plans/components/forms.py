import reflex as rx

from app.core.variables import SPACING_MEDIUM
from app.features.plans.state import PlansState
from app.shared.components.forms import entity_form_input_field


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
