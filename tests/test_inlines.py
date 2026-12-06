"""The inlines of a create or edit page: the formsets the admin draws under the form's own
fields, addressed by the prefix they post, in the order the admin shows them."""

import pytest

from project.shop.models import Order, Product

# The order admin's inlines in its order: the lines, named on the order side, and the
# deliveries, under Django's default name.
PREFIXES = ["lines", "delivery_set"]


@pytest.fixture
def order(db):
    return Order.objects.create(reference="A-100")


def test_a_create_page_lists_its_inlines_by_prefix_in_the_admin_order(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    assert list(page.inlines) == PREFIXES
    assert [inline.prefix for inline in page.inlines.values()] == PREFIXES


def test_an_edit_page_lists_its_inlines_by_prefix_in_the_admin_order(admin_ui, superuser, order):
    admin_ui.login(superuser)

    page = admin_ui.edit(order)

    assert list(page.inlines) == PREFIXES
    assert [inline.prefix for inline in page.inlines.values()] == PREFIXES


def test_an_inline_is_the_box_the_admin_draws_around_it(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    assert page.inlines["lines"].native.get_attribute("id") == "lines-group"


def test_a_form_without_inlines_has_none(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.inlines == {}


def test_an_unknown_prefix_lists_the_inlines_there_are(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)

    with pytest.raises(KeyError) as failure:
        page.inlines["line"]
    assert failure.value.args[0] == (
        "No inline with the prefix 'line' here. Inlines: 'lines', 'delivery_set'."
    )


def test_an_unknown_prefix_on_a_form_without_inlines_says_there_are_none(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Product)

    with pytest.raises(KeyError) as failure:
        page.inlines["lines"]
    assert failure.value.args[0] == "No inline with the prefix 'lines' here. Inlines: none."
