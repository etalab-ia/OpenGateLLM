import reflex as rx

from app.features.users.components.forms import user_create_form_fields, user_settings_form_fields
from app.features.users.state import UsersState
from app.shared.components.dialogs import entity_create_dialog, entity_delete_dialog, entity_settings_dialog


def user_settings_dialog() -> rx.Component:
    return entity_settings_dialog(
        state=UsersState,
        title="Settings",
        fields=user_settings_form_fields(),
    )


def user_create_dialog() -> rx.Component:
    return entity_create_dialog(
        state=UsersState,
        title="Create new user",
        fields=user_create_form_fields(),
    )


def user_delete_dialog() -> rx.Component:
    return entity_delete_dialog(
        state=UsersState,
        title="Delete user",
        description="Are you sure you want to delete this user? This action cannot be undone.",
    )
