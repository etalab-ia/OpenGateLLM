import reflex as rx

from app.features.keys.components.dialogs import keys_created_dialog
from app.features.keys.components.headers import keys_header
from app.features.keys.components.lists import keys_list
from app.shared.layouts.page import page


def keys_page() -> rx.Component:
    """Keys management page."""
    return page(keys_list(), keys_created_dialog(), header=keys_header())
