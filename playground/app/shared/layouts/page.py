import reflex as rx

from app.core.variables import MAX_PAGE_WIDTH, PADDING_PAGE, SPACING_XL


def page(*content: rx.Component, header: rx.Component | None = None) -> rx.Component:
    """Scrollable page: the header spans the whole width, the content stops at MAX_PAGE_WIDTH.

    Content stretched over a wide screen is hard to read, and puts the save buttons far from their fields.
    """
    return rx.box(
        rx.scroll_area(
            rx.vstack(
                header if header is not None else rx.fragment(),
                rx.vstack(*content, spacing=SPACING_XL, width="100%", max_width=MAX_PAGE_WIDTH, margin_x="auto"),
                spacing=SPACING_XL,
                width="100%",
                padding=PADDING_PAGE,
            ),
            height="100%",
        ),
        flex="1",
        width="100%",
        height="auto",
        background_color=rx.color("mauve", 1),
    )
