import reflex as rx

from app.features.routers.components.forms import router_settings_form_fields
from app.features.routers.components.provider_forms import provider_create_form_fields, provider_settings_form_fields
from app.features.routers.providers_state import RouterProvidersState
from app.features.routers.state import RoutersState
from app.shared.components.dialogs import entity_create_dialog, entity_delete_dialog, entity_settings_dialog


def router_settings_dialog() -> rx.Component:
    return entity_settings_dialog(
        state=RoutersState,
        title="Settings",
        fields=router_settings_form_fields(),
    )


def router_delete_dialog() -> rx.Component:
    return entity_delete_dialog(
        state=RoutersState,
        title="Delete Router",
        description="Are you sure you want to delete this router? This action cannot be undone.",
    )


def provider_create_dialog() -> rx.Component:
    return entity_create_dialog(
        state=RouterProvidersState,
        title="Add provider",
        fields=provider_create_form_fields(),
    )


def provider_settings_dialog() -> rx.Component:
    return entity_settings_dialog(
        state=RouterProvidersState,
        title="Provider settings",
        fields=provider_settings_form_fields(),
    )


def provider_delete_dialog() -> rx.Component:
    return entity_delete_dialog(
        state=RouterProvidersState,
        title="Delete provider",
        description="Are you sure you want to delete this provider? This action cannot be undone.",
    )
