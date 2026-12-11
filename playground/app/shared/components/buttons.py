from typing import Any

import reflex as rx

from app.core.variables import ICON_SIZE_MEDIUM, TEXT_SIZE_LABEL


def icon_button(icon: str, label: str, on_click: Any = None, **kwargs: Any) -> rx.Component:
    """Icon-only ghost button with its tooltip, the style of the action buttons of the lists and headers."""
    return rx.tooltip(
        rx.button(
            rx.icon(icon, size=ICON_SIZE_MEDIUM, color="black", stroke_width=1.5),
            on_click=on_click,
            variant="ghost",
            size=TEXT_SIZE_LABEL,
            aria_label=label,
            **kwargs,
        ),
        content=label,
    )


def settings_button(on_click: Any = None, label: str = "Settings", **kwargs: Any) -> rx.Component:
    return icon_button("settings", label, on_click, **kwargs)


def delete_button(on_click: Any = None, label: str = "Delete", **kwargs: Any) -> rx.Component:
    return icon_button("trash-2", label, on_click, **kwargs)
