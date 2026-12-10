import reflex as rx

from app.core.variables import (
    HEADING_SIZE_FORM,
    ICON_SIZE_MEDIUM,
    SIZE_MEDIUM,
    SPACING_MEDIUM,
    SPACING_NONE,
    SPACING_SMALL,
    TEXT_SIZE_LABEL,
    TEXT_SIZE_MEDIUM,
)
from app.features.routers.components.forms import router_settings_form_fields
from app.features.routers.components.provider_forms import new_provider_form_fields, provider_edit_form_fields
from app.features.routers.models import Provider
from app.features.routers.providers_state import RouterProvidersState
from app.features.routers.router_page_state import RouterPageState


def _save_button(label: str, on_click: rx.EventHandler, loading: rx.Var[bool], **kwargs) -> rx.Component:
    return rx.button(rx.cond(loading, rx.spinner(size=SIZE_MEDIUM), label), on_click=on_click, disabled=loading, **kwargs)


def router_settings_card() -> rx.Component:
    """Settings of the router, saved with their own button."""
    return rx.card(
        rx.vstack(
            rx.heading("Settings", size=HEADING_SIZE_FORM),
            rx.divider(),
            router_settings_form_fields(),
            rx.hstack(
                rx.spacer(),
                _save_button("Save settings", RouterPageState.save_router, RouterPageState.save_router_loading),
                width="100%",
            ),
            spacing=SPACING_MEDIUM,
            width="100%",
        ),
        width="100%",
    )


def _capability(label: str, value: rx.Var) -> rx.Component:
    return rx.text(label + ": " + rx.cond(value, value.to(str), "—"), size=TEXT_SIZE_LABEL, color=rx.color("mauve", 11))


def router_capabilities() -> rx.Component:
    """Capabilities of the model, those of the first provider of the router."""
    return rx.tooltip(
        rx.hstack(
            _capability("Max context length", RouterPageState.page_router.max_context_length),
            _capability("Vector size", RouterPageState.page_router.vector_size),
            spacing="4",
        ),
        content="Probed on the first provider of the router: every other provider must match them.",
    )


def _is_expanded(provider: Provider) -> rx.Var[bool]:
    return RouterPageState.expanded_provider_ids.contains(provider.id)


def provider_row(provider: Provider) -> rx.Component:
    """A provider of the router: expanding it shows its fields, and the refusals of the last save."""
    return rx.box(
        rx.hstack(
            rx.icon_button(
                rx.cond(_is_expanded(provider), rx.icon("chevron-down", size=ICON_SIZE_MEDIUM), rx.icon("chevron-right", size=ICON_SIZE_MEDIUM)),
                on_click=RouterPageState.toggle_provider(provider.id),
                variant="ghost",
                color_scheme="gray",
                aria_label="Show the provider settings",
            ),
            rx.vstack(
                rx.hstack(
                    rx.text(provider.model_name, size=TEXT_SIZE_MEDIUM, weight="bold", color=rx.color("mauve", 12)),
                    rx.tooltip(rx.badge(provider.id.to(str), variant="soft", color_scheme="blue"), content="ID"),
                    rx.badge(provider.type, variant="soft", color_scheme="gray"),
                    rx.cond(
                        (provider.errors.length() > 0) | (provider.field_errors.length() > 0), rx.badge("Refused", variant="soft", color_scheme="red")
                    ),
                    spacing=SPACING_SMALL,
                    align="center",
                ),
                rx.text(f"{provider.url} • Created: {provider.created}", size=TEXT_SIZE_LABEL, color=rx.color("mauve", 9)),
                spacing=SPACING_SMALL,
                align_items="start",
                flex="1",
            ),
            rx.tooltip(
                rx.button(
                    rx.icon("copy", size=ICON_SIZE_MEDIUM),
                    on_click=RouterPageState.duplicate_provider(provider.id),
                    variant="soft",
                    color_scheme="gray",
                    size=TEXT_SIZE_LABEL,
                    aria_label="Duplicate",
                ),
                content="Add a new provider with these settings: give it its key, and another url or model",
            ),
            rx.tooltip(
                rx.button(
                    rx.icon("trash-2", size=ICON_SIZE_MEDIUM),
                    on_click=RouterProvidersState.set_entity_to_delete(provider),
                    variant="soft",
                    color_scheme="red",
                    size=TEXT_SIZE_LABEL,
                    aria_label="Delete",
                ),
                content="Delete",
            ),
            width="100%",
            align="center",
            padding_y="0.75em",
        ),
        rx.cond(
            _is_expanded(provider),
            rx.vstack(
                _errors(provider.errors),
                provider_edit_form_fields(provider),
                spacing=SPACING_SMALL,
                width="100%",
                padding_left="2.5em",
                padding_bottom="0.75em",
            ),
        ),
        rx.divider(),
        width="100%",
    )


def _errors(errors: rx.Var[list[str]]) -> rx.Component:
    return rx.foreach(errors, lambda error: rx.callout(error, icon="triangle_alert", color_scheme="red", size="1", width="100%"))


def new_provider_row(provider: Provider, index: int) -> rx.Component:
    """A provider added to the list, created by the save button."""
    return rx.box(
        rx.hstack(
            rx.text(rx.cond(provider.model_name, provider.model_name, "New provider"), size=TEXT_SIZE_MEDIUM, weight="bold"),
            rx.badge("New", variant="soft", color_scheme="green"),
            rx.cond((provider.errors.length() > 0) | (provider.field_errors.length() > 0), rx.badge("Refused", variant="soft", color_scheme="red")),
            rx.spacer(),
            rx.tooltip(
                rx.button(
                    rx.icon("x", size=ICON_SIZE_MEDIUM),
                    on_click=RouterPageState.remove_new_provider(index),
                    variant="soft",
                    color_scheme="gray",
                    size=TEXT_SIZE_LABEL,
                    aria_label="Remove the new provider",
                ),
                content="Remove",
            ),
            width="100%",
            align="center",
            padding_y="0.75em",
        ),
        rx.vstack(
            _errors(provider.errors),
            new_provider_form_fields(provider, index),
            spacing=SPACING_SMALL,
            width="100%",
            padding_bottom="0.75em",
        ),
        rx.divider(),
        width="100%",
    )


def router_providers_card() -> rx.Component:
    """Providers of the router: edited and added in the list, then saved by one button; deleted at once."""
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.heading("Providers", size=HEADING_SIZE_FORM),
                rx.spacer(),
                rx.button(
                    rx.icon("plus", size=ICON_SIZE_MEDIUM),
                    "Add provider",
                    on_click=RouterPageState.add_new_provider,
                    variant="soft",
                ),
                align="center",
                width="100%",
            ),
            router_capabilities(),
            rx.divider(),
            rx.cond(
                (RouterPageState.providers.length() > 0) | (RouterPageState.new_providers.length() > 0),
                rx.vstack(
                    rx.foreach(RouterPageState.providers, provider_row),
                    rx.foreach(RouterPageState.new_providers, new_provider_row),
                    spacing=SPACING_NONE,
                    width="100%",
                ),
                rx.text("No providers yet: add the first one to serve this router.", size=TEXT_SIZE_LABEL, color=rx.color("mauve", 10)),
            ),
            rx.hstack(
                rx.text(
                    "The existing providers are saved together, or none of them; the new ones are then created one by one. A refused provider shows why.",
                    size=TEXT_SIZE_LABEL,
                    color=rx.color("mauve", 10),
                ),
                rx.spacer(),
                _save_button(
                    "Save providers",
                    RouterPageState.save_providers,
                    RouterPageState.save_providers_loading,
                ),
                align="center",
                width="100%",
            ),
            spacing=SPACING_MEDIUM,
            width="100%",
        ),
        width="100%",
    )
