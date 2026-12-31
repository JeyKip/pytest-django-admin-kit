"""Helpers several test modules share. Fixtures go in `conftest.py`; these are plain functions
and constants."""

import datetime

import django

# The option a select shows for no choice. Django 6.1 reworded it, and the package reports what
# the admin renders, so the suite proves the reader on both wordings.
BLANK_CHOICE = ("", "- Select an option -" if django.VERSION >= (6, 1) else "---------")

# The product form as the admin lays it out: the model's fields, then the rendered-only one the
# admin appends. Its admin sets `fields`, not `fieldsets`, and the hidden `source` field is on the
# page but never shown.
PRODUCT_FORM_FIELDS = [
    "name",
    "sku",
    "price",
    "quantity",
    "is_active",
    "featured",
    "released_on",
    "category",
    "price_with_tax",
]

# Every field the product form requires, so the admin accepts the save.
REQUIRED_PRODUCT_VALUES = {
    "name": "Widget",
    "sku": "SKU-1",
    "price": "10.00",
    "released_on": datetime.date(2026, 1, 15),
}


def collect_page_loads(page):
    """The address of each page the browser loads from now on, as a list that grows with them.

    It lets a test check where a step took the browser, page by page.
    """
    loads = []
    page.native.on("load", lambda loaded: loads.append(loaded.url))
    return loads


def count_page_loads(page, change):
    """Run ``change`` and return how many pages the browser loaded meanwhile.

    It tells a step that loads a page once from one that loads twice, or from one that only
    changes the page in place, such as selecting a row or going to the page already shown.
    """
    loads = collect_page_loads(page)
    change()
    return len(loads)


def product_names_shown(page):
    """The names of the products on the changelist page shown, in order."""
    return [row["name"].value for row in page.rows]
