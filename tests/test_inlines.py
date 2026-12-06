"""The inlines of a create or edit page: the formsets the admin draws under the form's own
fields, addressed by the prefix they post, in the order the admin shows them."""

import pytest

from project.shop.admin import OrderAdmin, OrderLineInline
from project.shop.models import Delivery, Order, OrderLine, Product

# The order admin's inlines in its order: the lines, named on the order side, and the
# deliveries, under Django's default name.
PREFIXES = ["lines", "delivery_set"]

# The empty forms an inline shows under the saved ones: Django's default `extra`, which the
# order admin's inlines keep.
EXTRA = 3


@pytest.fixture
def order(db):
    return Order.objects.create(reference="A-100")


@pytest.fixture
def order_lines(order, product):
    return [
        OrderLine.objects.create(order=order, product=product, quantity=2),
        OrderLine.objects.create(order=order, product=product, quantity=5),
    ]


@pytest.fixture
def deliveries(order):
    return [
        Delivery.objects.create(order=order, address="1 Main Street"),
        Delivery.objects.create(order=order, address="2 Side Street"),
    ]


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


@pytest.mark.parametrize("prefix", PREFIXES, ids=["tabular", "stacked"])
def test_a_create_page_shows_only_empty_forms(admin_ui, superuser, prefix):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    forms = page.inlines[prefix].forms
    assert len(forms) == EXTRA
    assert [form.object for form in forms] == [None] * EXTRA


@pytest.mark.parametrize("prefix", PREFIXES, ids=["tabular", "stacked"])
def test_the_template_new_forms_are_copied_from_is_not_a_form(admin_ui, superuser, prefix):
    """The admin draws it last, hidden, with the id "<prefix>-empty"."""
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    forms = page.inlines[prefix].forms
    assert [form.native.get_attribute("id") for form in forms] == [
        f"{prefix}-{index}" for index in range(EXTRA)
    ]


@pytest.mark.parametrize(
    ("prefix", "saved"),
    [("lines", "order_lines"), ("delivery_set", "deliveries")],
    ids=["tabular", "stacked"],
)
def test_the_forms_for_saved_objects_come_before_the_empty_ones(
    admin_ui, superuser, order, request, prefix, saved
):
    objects = request.getfixturevalue(saved)
    admin_ui.login(superuser)

    page = admin_ui.edit(order)

    assert [form.object for form in page.inlines[prefix].forms] == [*objects, *[None] * EXTRA]


def test_the_object_of_a_form_is_as_it_is_stored_now(admin_ui, superuser, order, order_lines):
    admin_ui.login(superuser)
    page = admin_ui.edit(order)
    form = page.inlines["lines"].forms[0]

    OrderLine.objects.filter(pk=order_lines[0].pk).update(quantity=9)

    assert form.object.quantity == 9


def test_a_second_inline_of_the_same_relation_stands_for_its_objects(
    admin_ui, superuser, order, order_lines, monkeypatch
):
    """The admin numbers its prefix "lines-2", which is no relation's name."""
    monkeypatch.setattr(OrderAdmin, "inlines", (OrderLineInline, OrderLineInline))
    admin_ui.login(superuser)

    page = admin_ui.edit(order)

    assert list(page.inlines) == ["lines", "lines-2"]
    assert [form.object for form in page.inlines["lines-2"].forms] == [
        *order_lines,
        None,
        None,
        None,
    ]
