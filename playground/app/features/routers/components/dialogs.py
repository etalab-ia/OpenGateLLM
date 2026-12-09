import reflex as rx

from app.features.routers.providers_state import RouterProvidersState
from app.features.routers.state import RoutersState
from app.shared.components.dialogs import entity_delete_dialog


def router_delete_dialog() -> rx.Component:
    return entity_delete_dialog(
        state=RoutersState,
        title="Delete Router",
        description="Are you sure you want to delete this router? This action cannot be undone.",
    )


def provider_delete_dialog() -> rx.Component:
    return entity_delete_dialog(
        state=RouterProvidersState,
        title="Delete provider",
        description="Are you sure you want to delete this provider? This action cannot be undone.",
    )
