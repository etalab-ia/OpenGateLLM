from typing import Any

import reflex as rx

from app.core.variables import ICON_SIZE_MEDIUM, SIZE_MEDIUM, SPACING_LARGE, TEXT_SIZE_LABEL


def icon_button(icon: str, label: str, on_click: Any = None, color: str = "black", stroke_width: float = 1.5, **kwargs: Any) -> rx.Component:
    """Icon-only ghost button with its tooltip, the style of the action buttons of the lists and headers."""
    return rx.tooltip(
        rx.button(
            rx.icon(icon, size=ICON_SIZE_MEDIUM, color=color, stroke_width=stroke_width),
            on_click=on_click,
            variant="ghost",
            size=TEXT_SIZE_LABEL,
            aria_label=label,
            **kwargs,
        ),
        content=label,
    )


def settings_button(on_click: Any = None, label: str = "Settings", **kwargs: Any) -> rx.Component:
    return icon_button("square-pen", label, on_click, **kwargs)


def delete_button(on_click: Any = None, label: str = "Delete", **kwargs: Any) -> rx.Component:
    return icon_button("trash-2", label, on_click, color=rx.color("red", 9), stroke_width=2, **kwargs)


def add_button(label: str, on_click: Any = None, **kwargs: Any) -> rx.Component:
    """Button adding an entity, at the right of the header of a list."""
    return rx.button(rx.icon("plus", size=ICON_SIZE_MEDIUM), label, on_click=on_click, variant="soft", **kwargs)


def save_button(label: str, on_click: Any, loading: rx.Var[bool] | bool = False, disabled: rx.Var[bool] | bool = False) -> rx.Component:
    """Button saving a form or a table, at the bottom right of its card."""
    return rx.button(rx.cond(loading, rx.spinner(size=SIZE_MEDIUM), label), on_click=on_click, disabled=loading | disabled)


def action_buttons(*buttons: rx.Component) -> rx.Component:
    """Icon buttons of a row, always spaced the same."""
    return rx.hstack(*buttons, spacing=SPACING_LARGE, align="center", justify="end")
