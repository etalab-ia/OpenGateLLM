import reflex as rx

from app.core.variables import ICON_SIZE_MEDIUM, SIZE_MEDIUM, SPACING_NONE, SPACING_SMALL, TEXT_SIZE_LABEL, TEXT_SIZE_LARGE
from app.features.routers.components.dialogs import router_delete_dialog
from app.features.routers.components.forms import new_router_form_fields
from app.features.routers.models import Router
from app.features.routers.state import RoutersState
from app.shared.components.lists import entity_list, entity_row


def router_row_content(router: Router) -> rx.Component:
    return rx.hstack(
        rx.link(
            rx.text(router.name, size=TEXT_SIZE_LARGE, weight="bold"),
            href="/routers/" + router.id.to(str),
        ),
        rx.tooltip(rx.badge(router.id.to(str), variant="soft", color_scheme="blue"), content="ID"),
        rx.badge(
            router.providers.length().to(str) + " provider" + rx.cond(router.providers.length() != 1, "s", ""),
            variant="soft",
            color_scheme="green",
        ),
        spacing=SPACING_SMALL,
        align="center",
    )


def router_row_description(router: Router) -> rx.Component:
    return rx.text(
        f"Created: {router.created} • Updated: {router.updated} • Owned by: {router.user}",
        size=TEXT_SIZE_LABEL,
        color=rx.color("mauve", 9),
    )


def router_renderer_row(router: Router, with_settings: bool = False) -> rx.Component:
    """A router of the list: its name opens its page."""
    return entity_row(
        state=RoutersState,
        entity=router,
        row_content=router_row_content(router),
        row_description=router_row_description(router),
        with_settings=with_settings,
        actions=rx.tooltip(
            rx.button(
                rx.icon("copy", size=ICON_SIZE_MEDIUM),
                on_click=RoutersState.duplicate_router(router.id).stop_propagation,
                variant="soft",
                color_scheme="gray",
                size=TEXT_SIZE_LABEL,
                aria_label="Duplicate",
            ),
            content="Add a new router with these settings: give it another name",
        ),
    )


def new_router_row(router: Router, index: int) -> rx.Component:
    """A router added to the list, created by its own button."""
    return rx.box(
        rx.hstack(
            rx.text(
                rx.cond(router.name, router.name, rx.cond(router.copied_from, "Copy of " + router.copied_from.to(str), "New router")),
                size=TEXT_SIZE_LARGE,
                weight="bold",
            ),
            rx.badge("New", variant="soft", color_scheme="green"),
            rx.cond((router.errors.length() > 0) | (router.field_errors.length() > 0), rx.badge("Refused", variant="soft", color_scheme="red")),
            rx.spacer(),
            rx.tooltip(
                rx.button(
                    rx.icon("x", size=ICON_SIZE_MEDIUM),
                    on_click=RoutersState.remove_new_router(index),
                    variant="soft",
                    color_scheme="gray",
                    size=TEXT_SIZE_LABEL,
                    aria_label="Remove the new router",
                ),
                content="Remove",
            ),
            rx.button(
                rx.cond(RoutersState.creating_new_router_index == index, rx.spinner(size=SIZE_MEDIUM), "Create"),
                on_click=RoutersState.create_new_router(index),
                disabled=RoutersState.creating_new_router_index != -1,
            ),
            width="100%",
            align="center",
            padding_y="0.75em",
        ),
        rx.vstack(
            rx.foreach(router.errors, lambda error: rx.callout(error, icon="triangle_alert", color_scheme="red", size="1", width="100%")),
            new_router_form_fields(router, index),
            spacing=SPACING_SMALL,
            width="100%",
            padding_bottom="0.75em",
        ),
        rx.divider(),
        width="100%",
    )


def routers_list() -> rx.Component:
    """Routers list: new routers are added as rows at its top, each created by its own button."""
    return entity_list(
        state=RoutersState,
        title="Routers",
        entities=RoutersState.routers,
        renderer_entity_row=router_renderer_row,
        no_entities_message="No routers yet",
        no_entities_description="Add your first router to get started",
        delete_dialog=router_delete_dialog(),
        pagination=True,
        sorting=True,
        actions=rx.button(rx.icon("plus", size=ICON_SIZE_MEDIUM), "Add router", on_click=RoutersState.add_new_router),
        new_rows=rx.vstack(rx.foreach(RoutersState.new_routers, new_router_row), spacing=SPACING_NONE, width="100%"),
    )
