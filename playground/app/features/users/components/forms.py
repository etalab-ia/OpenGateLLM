import reflex as rx

from app.core.variables import (
    SPACING_MEDIUM,
)
from app.features.users.models import PLATFORM_PERMISSIONS
from app.features.users.state import UsersState
from app.shared.components.forms import (
    entity_create_form,
    entity_form_input_field,
    entity_form_multi_select_field,
    entity_form_select_field,
    entity_form_switch_field,
)

ADMIN_TOOLTIP = "An admin holds every permission and is never rate limited."
PERMISSIONS_TOOLTIP = "Platform permissions granted one by one. Creating or updating users is enough to make anyone an admin."


def user_settings_form_fields() -> rx.Component:
    """Fields of the user settings form."""
    return rx.grid(
        entity_form_input_field(
            label="Email",
            value=UsersState.entity.email,
            on_change=lambda value: UsersState.set_edit_entity_attribut("email", value),
            disabled=UsersState.edit_entity_loading,
        ),
        entity_form_input_field(
            label="Name",
            value=UsersState.entity.name,
            on_change=lambda value: UsersState.set_edit_entity_attribut("name", value),
            disabled=UsersState.edit_entity_loading,
            placeholder="No name",
        ),
        entity_form_input_field(
            label="Password",
            value=UsersState.entity.password,
            on_change=lambda value: UsersState.set_edit_entity_attribut("password", value),
            disabled=UsersState.edit_entity_loading,
            type="password",
            placeholder="Edit password (optional)",
        ),
        entity_form_select_field(
            label="Organization",
            items=UsersState.organizations_name_list,
            value=UsersState.entity.organization,
            on_change=lambda value: UsersState.set_edit_entity_attribut("organization", value),
            placeholder="Select organization",
        ),
        entity_form_select_field(
            label="Plan",
            items=UsersState.plans_name_list,
            value=UsersState.entity.plan,
            on_change=lambda value: UsersState.set_edit_entity_attribut("plan", value),
            placeholder="Select plan",
        ),
        entity_form_input_field(
            label="Expires at",
            value=UsersState.entity.expires,
            on_change=lambda value: UsersState.set_edit_entity_attribut("expires", value),
            tooltip="User account expiration date. Leave empty for no expiration.",
            placeholder="No expiration",
            type="date",
            disabled=UsersState.edit_entity_loading,
        ),
        entity_form_input_field(
            label="Priority",
            value=UsersState.entity.priority,
            on_change=lambda value: UsersState.set_edit_entity_attribut("priority", value),
            tooltip="Priority of the user, from 1 to 10. 1 is the highest priority, 10 the lowest. It orders the requests waiting for a saturated model.",
            type="number",
            min=1,
            max=10,
        ),
        entity_form_switch_field(
            label="Admin",
            value=UsersState.entity.is_admin,
            on_change=lambda value: UsersState.set_edit_entity_attribut("is_admin", value),
            tooltip=ADMIN_TOOLTIP,
            disabled=UsersState.edit_entity_loading,
        ),
        entity_form_multi_select_field(
            label="Permissions",
            items=PLATFORM_PERMISSIONS,
            values=UsersState.entity.permissions,
            on_item_change=UsersState.set_edit_entity_permission,
            tooltip=PERMISSIONS_TOOLTIP,
            disabled=UsersState.entity.is_admin | UsersState.edit_entity_loading,
        ),
        columns="2",
        spacing=SPACING_MEDIUM,
        width="100%",
    )


def user_create_form_fields() -> rx.Component:
    """Fields of the user create form."""
    return rx.grid(
        entity_form_input_field(
            label="Email*",
            value=UsersState.entity_to_create.email,
            on_change=lambda value: UsersState.set_new_entity_attribut("email", value),
            placeholder="Enter email",
        ),
        entity_form_input_field(
            label="Name",
            value=UsersState.entity_to_create.name,
            on_change=lambda value: UsersState.set_new_entity_attribut("name", value),
            placeholder="Enter user name (optional)",
        ),
        entity_form_input_field(
            label="Password*",
            value=UsersState.entity_to_create.password,
            on_change=lambda value: UsersState.set_new_entity_attribut("password", value),
            placeholder="Enter password",
            type="password",
        ),
        entity_form_select_field(
            label="Organization*",
            items=UsersState.organizations_name_list,
            value=UsersState.entity_to_create.organization,
            on_change=lambda value: UsersState.set_new_entity_attribut("organization", value),
            placeholder="Select organization",
            on_open_change=UsersState.handle_form_select_open_change,
        ),
        entity_form_select_field(
            label="Plan*",
            items=UsersState.plans_name_list,
            value=UsersState.entity_to_create.plan,
            on_change=lambda value: UsersState.set_new_entity_attribut("plan", value),
            placeholder="Select plan",
            on_open_change=UsersState.handle_form_select_open_change,
        ),
        entity_form_input_field(
            label="Expires at",
            value=UsersState.entity_to_create.expires,
            on_change=lambda value: UsersState.set_new_entity_attribut("expires", value),
            tooltip="User account expiration date. Leave empty for no expiration.",
            placeholder="No expiration",
            type="date",
        ),
        entity_form_input_field(
            label="Priority",
            value=UsersState.entity_to_create.priority,
            on_change=lambda value: UsersState.set_new_entity_attribut("priority", value),
            tooltip="Priority of the user, from 1 to 10. 1 is the highest priority, 10 the lowest. It orders the requests waiting for a saturated model.",
            type="number",
            min=1,
            max=10,
        ),
        entity_form_switch_field(
            label="Admin",
            value=UsersState.entity_to_create.is_admin,
            on_change=lambda value: UsersState.set_new_entity_attribut("is_admin", value),
            tooltip=ADMIN_TOOLTIP,
        ),
        entity_form_multi_select_field(
            label="Permissions",
            items=PLATFORM_PERMISSIONS,
            values=UsersState.entity_to_create.permissions,
            on_item_change=UsersState.set_new_entity_permission,
            tooltip=PERMISSIONS_TOOLTIP,
            disabled=UsersState.entity_to_create.is_admin,
        ),
        columns="2",
        spacing=SPACING_MEDIUM,
        width="100%",
    )


def user_create_form() -> rx.Component:
    """Form to create a new role."""
    return entity_create_form(
        state=UsersState,
        title="Create new user",
        fields=user_create_form_fields(),
    )
