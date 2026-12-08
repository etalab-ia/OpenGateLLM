import reflex as rx

from app.core.variables import ICON_SIZE_MEDIUM, SPACING_NONE, SPACING_SMALL, TEXT_SIZE_LABEL, TEXT_SIZE_LARGE, TEXT_SIZE_MEDIUM
from app.features.routers.components.dialogs import router_delete_dialog, router_settings_dialog
from app.features.routers.models import Provider, Router
from app.features.routers.providers_state import RouterProvidersState
from app.features.routers.state import RoutersState
from app.shared.components.lists import entity_list, entity_row


def _is_expanded(router: Router) -> rx.Var[bool]:
    return RoutersState.expanded_router_ids.contains(router.id)


def router_row_content(router: Router) -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.icon_button(
                rx.cond(_is_expanded(router), rx.icon("chevron-down", size=ICON_SIZE_MEDIUM), rx.icon("chevron-right", size=ICON_SIZE_MEDIUM)),
                on_click=RoutersState.toggle_router(router.id),
                variant="ghost",
                color_scheme="gray",
                aria_label="Show providers",
            ),
            rx.text(
                router.name,
                size=TEXT_SIZE_LARGE,
                weight="bold",
                color=rx.color("mauve", 12),
            ),
            rx.tooltip(
                rx.badge(
                    router.id.to(str),
                    variant="soft",
                    color_scheme="blue",
                ),
                content="ID",
            ),
            rx.badge(
                router.providers.length().to(str) + " provider" + rx.cond(router.providers.length() != 1, "s", ""),
                variant="soft",
                color_scheme="green",
            ),
            spacing=SPACING_SMALL,
            align="center",
        ),
        spacing=SPACING_SMALL,
        align_items="start",
        flex="1",
    )


def router_row_description(router: Router) -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.text(
                f"Created: {router.created} • Updated: {router.updated} • Owned by: {router.user}",
                size=TEXT_SIZE_LABEL,
                color=rx.color("mauve", 9),
            ),
            spacing=SPACING_SMALL,
            align_items="start",
            flex="1",
        ),
    )


def _capability(label: str, value: rx.Var) -> rx.Component:
    return rx.text(
        label + ": " + rx.cond(value, value.to(str), "—"),
        size=TEXT_SIZE_LABEL,
        color=rx.color("mauve", 11),
    )


def router_capabilities(router: Router) -> rx.Component:
    """Capabilities of the model, those of the first provider of the router."""
    return rx.tooltip(
        rx.hstack(
            _capability("Max context length", router.max_context_length),
            _capability("Vector size", router.vector_size),
            spacing="4",
        ),
        content="Probed on the first provider of the router: every other provider must match them.",
    )


def provider_row(provider: Provider) -> rx.Component:
    return entity_row(
        state=RouterProvidersState,
        entity=provider,
        row_content=rx.hstack(
            rx.text(provider.model_name, size=TEXT_SIZE_MEDIUM, weight="bold", color=rx.color("mauve", 12)),
            rx.tooltip(rx.badge(provider.id.to(str), variant="soft", color_scheme="blue"), content="ID"),
            rx.badge(provider.type, variant="soft", color_scheme="gray"),
            spacing=SPACING_SMALL,
            align="center",
        ),
        row_description=rx.text(
            f"{provider.url} • Created: {provider.created}",
            size=TEXT_SIZE_LABEL,
            color=rx.color("mauve", 9),
        ),
        with_settings=True,
    )


def router_providers(router: Router) -> rx.Component:
    """Capabilities and providers of a router, shown when its row is expanded."""
    return rx.vstack(
        router_capabilities(router),
        rx.vstack(
            rx.foreach(router.providers, provider_row),
            spacing=SPACING_NONE,
            width="100%",
        ),
        rx.button(
            rx.icon("plus", size=ICON_SIZE_MEDIUM),
            "Add provider",
            on_click=RouterProvidersState.open_create_entity_dialog(router.id),
            variant="soft",
            size="1",
        ),
        spacing=SPACING_SMALL,
        width="100%",
        padding_left="2.5em",
        padding_y="0.75em",
    )


def router_renderer_row(router: Router, with_settings: bool = False) -> rx.Component:
    """Display a row with router information, and its providers when expanded."""
    return rx.vstack(
        entity_row(
            state=RoutersState,
            entity=router,
            row_content=router_row_content(router),
            row_description=router_row_description(router),
            with_settings=with_settings,
        ),
        rx.cond(_is_expanded(router), router_providers(router)),
        spacing=SPACING_NONE,
        width="100%",
    )


def routers_list() -> rx.Component:
    """Routers list."""
    return entity_list(
        state=RoutersState,
        title="Routers",
        entities=RoutersState.routers,
        renderer_entity_row=router_renderer_row,
        settings_dialog=router_settings_dialog(),
        no_entities_message="No routers yet",
        no_entities_description="Create your first router to get started",
        delete_dialog=router_delete_dialog(),
        pagination=True,
        sorting=True,
    )
