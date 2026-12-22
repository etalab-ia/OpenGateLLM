import reflex as rx

from app.core.variables import HEADING_SIZE_FORM, ICON_SIZE_MEDIUM, SIZE_MEDIUM, SPACING_SMALL, SPACING_XL
from app.features.routers.components.dialogs import provider_delete_dialog
from app.features.routers.components.headers import routers_header
from app.features.routers.components.lists import routers_list
from app.features.routers.components.router_details import router_providers_card, router_settings_card
from app.features.routers.router_page_state import RouterPageState
from app.shared.layouts.page import page


def routers_page() -> rx.Component:
    """Routers management page: the name of a router opens its page."""
    return page(routers_list(), header=routers_header())


def router_page() -> rx.Component:
    """Page of a router: its settings, its capabilities and its providers."""
    return page(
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
    )
