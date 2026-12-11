import reflex as rx

from app.core.variables import SPACING_MEDIUM
from app.features.keys.state import KeysState
from app.shared.components.forms import entity_form_input_field


def keys_settings_form_fields() -> rx.Component:
    """Fields of the key settings form."""
    return rx.grid(
        entity_form_input_field(
            label="Name",
            value=KeysState.entity.name,
            on_change=lambda value: KeysState.set_edit_entity_attribut("name", value),
            disabled=KeysState.edit_entity_loading,
            placeholder="Enter key name",
        ),
        columns="1",
        spacing=SPACING_MEDIUM,
        width="100%",
    )


def keys_create_form_fields() -> rx.Component:
    """Fields of the key create form."""
    return rx.grid(
        entity_form_input_field(
            label="Name*",
            value=KeysState.entity_to_create.name,
            on_change=lambda value: KeysState.set_new_entity_attribut("name", value),
            placeholder="Enter key name",
        ),
        entity_form_input_field(
            label="Expires at",
            value=KeysState.entity_to_create.expires,
            on_change=lambda value: KeysState.set_new_entity_attribut("expires", value),
            tooltip="Key expiration date. Leave empty for no expiration.",
            placeholder="No expiration",
            min=KeysState.min_expiry_date,
            max=KeysState.max_expiry_date,
            type="date",
        ),
        columns="2",
        spacing=SPACING_MEDIUM,
        width="100%",
    )
