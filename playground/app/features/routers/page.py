import reflex as rx

from app.core.variables import HEADING_SIZE_FORM, ICON_SIZE_MEDIUM, PADDING_PAGE, SIZE_MEDIUM, SPACING_SMALL, SPACING_XL
from app.features.routers.components.dialogs import provider_delete_dialog
from app.features.routers.components.forms import router_create_form
from app.features.routers.components.headers import routers_header
from app.features.routers.components.lists import routers_list
from app.features.routers.components.router_details import router_providers_card, router_settings_card
from app.features.routers.router_page_state import RouterPageState


def _page(*children: rx.Component, max_width: str | None = None) -> rx.Component:
    return rx.box(
        rx.scroll_area(
            rx.vstack(*children, spacing=SPACING_XL, width="100%", max_width=max_width, margin_x="auto", padding=PADDING_PAGE),
            height="100%",
        ),
        flex="1",
        width="100%",
        height="auto",
        background_color=rx.color("mauve", 1),
    )


def routers_page() -> rx.Component:
    """Routers management page: the name of a router opens its page."""
    return _page(routers_header(), router_create_form(), routers_list())


def router_page() -> rx.Component:
    """Page of a router: its settings, its capabilities and its providers."""
    return _page(
        rx.hstack(
            rx.link(rx.icon("arrow-left", size=ICON_SIZE_MEDIUM), href="/routers", aria_label="Back to the routers"),
            rx.heading(rx.cond(RouterPageState.page_router.name, RouterPageState.page_router.name, "Router"), size=HEADING_SIZE_FORM),
            spacing=SPACING_SMALL,
            align="center",
        ),
        rx.cond(
            RouterPageState.router_loading,
            rx.center(rx.spinner(size=SIZE_MEDIUM), width="100%"),
            rx.cond(
                RouterPageState.page_router.id,
                rx.vstack(router_settings_card(), router_providers_card(), spacing=SPACING_XL, width="100%"),
                rx.text("Router not found.", color=rx.color("mauve", 10)),
            ),
        ),
        provider_delete_dialog(),
        # forms stretched over a wide screen are hard to read, and put the save buttons far from their fields
        max_width="1200px",
    )
