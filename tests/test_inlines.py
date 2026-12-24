"""The inlines of a create or edit page: the formsets the admin draws under the form's own
fields, addressed by the prefix they post, in the order the admin shows them."""

import datetime

import django
import pytest
from django.contrib import admin

from django_admin_kit.pages import PagePopulationMode
from project.shop.admin import (
    CollapsedOrderLineInline,
    DeliveryInline,
    OrderAdmin,
    OrderLineInline,
    ProductAdmin,
)
from project.shop.models import Bundle, Delivery, Order, OrderLine, Product

# The order admin's inlines in its order: the lines, named on the order side, and the
# deliveries, under Django's default name.
PREFIXES = ["lines", "delivery_set"]

# How many empty forms each inline shows on a create page. The lines show the one they need at
# least (`min_num`) and one more (`extra`). The deliveries show Django's default `extra`.
EMPTY_FORMS = [("lines", 2), ("delivery_set", 3)]

# The blank option Django puts first in a select.
BLANK = ("", "- Select an option -" if django.VERSION >= (6, 1) else "---------")

# What an empty order line form shows before anything is filled in.
EMPTY_ORDER_LINE = {"product": BLANK, "quantity": "1", "note": "", "stock": "-"}

# What an empty delivery form shows before anything is filled in.
EMPTY_DELIVERY = {
    "address": "",
    "shipped_on": "",
    "service": ("standard", "Standard"),
    "tracking": "(not yet)",
    "signed_by": "(not yet)",
}

# What the admin says under a required field left empty.
REQUIRED = "This field is required."

# One mistake in one inline form, by kind, as the inline's prefix, the form's position and what
# it is filled with: a second line without its product, and a delivery without its address.
MISTAKES = [
    ("lines", 1, {"quantity": 2}),
    ("delivery_set", 0, {"shipped_on": datetime.date(2026, 2, 1)}),
]


# Inlines of a product, one for each foreign key that points at the product: the order lines
# through `OrderLine.product`, the bundles the product leads through `Bundle.lead`, and the
# bundles it replaces in through `Bundle.replacement`. A bundle has two foreign keys to the
# product, so each bundle inline sets `fk_name` to pick one. All three keys are hidden with "+",
# so they have no name on the product's side, and the admin posts the inlines under "-1", "-2"
# and "-3", in order. Two models are behind these empty names, so the name alone can't tell
# which model an inline edits.
class ProductLineInline(admin.TabularInline):
    model = OrderLine


class LeadBundleInline(admin.TabularInline):
    model = Bundle
    fk_name = "lead"


class ReplacementBundleInline(admin.TabularInline):
    model = Bundle
    fk_name = "replacement"


class AutocompleteLineInline(admin.TabularInline):
    """Picks the product in an autocomplete box, which the admin's script has to set up in each
    form it adds."""

    model = OrderLine
    autocomplete_fields = ("product",)


@pytest.fixture
def collapsed_inlines(monkeypatch):
    """Collapses the order lines as well, so both inlines of an order are collapsed."""
    monkeypatch.setattr(OrderAdmin, "inlines", (CollapsedOrderLineInline, DeliveryInline))


@pytest.fixture
def order(db):
    return Order.objects.create(reference="A-100")


@pytest.fixture
def gadget(db):
    """A second product, for a second line: the order admin lists each product once."""
    return Product.objects.create(name="Gadget", sku="SKU-2", price="5.00")


@pytest.fixture
def order_lines(order, product, gadget):
    return [
        OrderLine.objects.create(order=order, product=product, quantity=2),
        OrderLine.objects.create(order=order, product=gadget, quantity=5),
    ]


@pytest.fixture
def product_relations(order, product):
    """An order line of the product, a bundle it leads and a bundle it replaces in, one for each
    hidden relation the inlines above edit."""
    return [
        OrderLine.objects.create(order=order, product=product),
        Bundle.objects.create(name="Starter kit", lead=product),
        Bundle.objects.create(name="Spare kit", replacement=product),
    ]


@pytest.fixture
def deliveries(order):
    return [
        Delivery.objects.create(order=order, address="1 Main Street"),
        Delivery.objects.create(order=order, address="2 Side Street"),
    ]


@pytest.fixture
def order_line_data(product):
    """Values for all three editable fields of an order line form: product, quantity and note.

    The populate tests use it as their source. Because it has a value for every field, a
    field that stays empty after populate was skipped by the mode, not left out of the data.
    """
    return {"product": product, "quantity": 4, "note": "Gift"}


@pytest.fixture
def delivery_data():
    """Values for all three editable fields of a delivery form: address, shipped_on and service.

    The populate tests use it as their source. Because it has a value for every field, a
    field that keeps its first value after populate was skipped by the mode, not left out of
    the data.
    """
    return {
        "address": "3 High Street",
        "shipped_on": datetime.date(2026, 2, 1),
        "service": "express",
    }


@pytest.fixture
def order_form(admin_ui, superuser, product, gadget):
    """An order's create page with its reference and its first line filled in, so the admin
    accepts it until a test adds a mistake. Both products exist before the page loads, so a
    line can pick either."""
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    page.populate(reference="A-200")
    page.inlines["lines"].forms[0].populate(product=product)
    return page


def field_values(form):
    return {name: field.value for name, field in form.fields.items()}


def saved_lines(reference):
    """The lines stored for the order with ``reference``, in the order they were saved."""
    lines = OrderLine.objects.filter(order__reference=reference).order_by("pk")
    return list(lines.values_list("product__name", "quantity", "note"))


def saved_deliveries(reference):
    """The deliveries stored for the order with ``reference``, in the order they were saved."""
    deliveries = Delivery.objects.filter(order__reference=reference).order_by("pk")
    return list(deliveries.values_list("address", "shipped_on", "service"))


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


@pytest.mark.parametrize(("prefix", "empty"), EMPTY_FORMS, ids=["tabular", "stacked"])
def test_a_create_page_shows_only_empty_forms(admin_ui, superuser, prefix, empty):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    assert [form.object for form in page.inlines[prefix].forms] == [None] * empty


@pytest.mark.parametrize(("prefix", "empty"), EMPTY_FORMS, ids=["tabular", "stacked"])
def test_the_template_new_forms_are_copied_from_is_not_a_form(admin_ui, superuser, prefix, empty):
    """The admin draws it last, hidden, with the id "<prefix>-empty"."""
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    forms = page.inlines[prefix].forms
    assert [form.native.get_attribute("id") for form in forms] == [
        f"{prefix}-{index}" for index in range(empty)
    ]


@pytest.mark.parametrize(
    ("prefix", "saved", "empty"),
    [("lines", "order_lines", 1), ("delivery_set", "deliveries", 3)],
    ids=["tabular", "stacked"],
)
def test_the_forms_for_saved_objects_come_before_the_empty_ones(
    admin_ui, superuser, order, request, prefix, saved, empty
):
    objects = request.getfixturevalue(saved)
    admin_ui.login(superuser)

    page = admin_ui.edit(order)

    assert [form.object for form in page.inlines[prefix].forms] == [*objects, *[None] * empty]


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
    assert [form.object for form in page.inlines["lines-2"].forms] == [*order_lines, None]


def test_inlines_of_hidden_relations_stand_for_their_objects(
    admin_ui, superuser, product, product_relations, monkeypatch
):
    """The admin numbers every inline of a relation without a name, so the prefixes are "-1",
    "-2" and "-3", and they name no relation. Each is matched to its class in `inlines`."""
    monkeypatch.setattr(
        ProductAdmin, "inlines", (ProductLineInline, LeadBundleInline, ReplacementBundleInline)
    )
    admin_ui.login(superuser)

    page = admin_ui.edit(product)

    assert list(page.inlines) == ["-1", "-2", "-3"]
    assert [inline.forms[0].object for inline in page.inlines.values()] == product_relations


def test_an_inline_get_inlines_returns_stands_for_the_objects_of_the_relation_it_names(
    admin_ui, superuser, order, order_lines, monkeypatch
):
    """With nothing in `inlines`, the model comes from the relation the prefix names."""
    monkeypatch.setattr(OrderAdmin, "inlines", ())
    monkeypatch.setattr(OrderAdmin, "get_inlines", lambda self, request, obj: (OrderLineInline,))
    admin_ui.login(superuser)

    page = admin_ui.edit(order)

    assert [form.object for form in page.inlines["lines"].forms] == [*order_lines, None]


def test_an_inline_get_inlines_returns_for_a_hidden_relation_of_several_models_has_no_object(
    admin_ui, superuser, product, product_relations, monkeypatch
):
    """Without a class in `inlines`, a prefix like "-1" only says the relation has no name, and
    both the order lines and the bundles have one of those, so the model can't be told."""
    monkeypatch.setattr(
        ProductAdmin, "get_inlines", lambda self, request, obj: (ProductLineInline,)
    )
    admin_ui.login(superuser)

    page = admin_ui.edit(product)

    assert list(page.inlines) == ["-1"]
    assert page.inlines["-1"].forms[0].object is None


@pytest.mark.parametrize(("prefix", "total"), EMPTY_FORMS, ids=["tabular", "stacked"])
def test_the_forms_of_a_create_page_are_counted(admin_ui, superuser, prefix, total):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    inline = page.inlines[prefix]
    assert inline.total_forms == total
    assert inline.initial_forms == 0


@pytest.mark.parametrize(
    ("prefix", "saved", "total"),
    [("lines", "order_lines", 3), ("delivery_set", "deliveries", 5)],
    ids=["tabular", "stacked"],
)
def test_the_forms_of_an_edit_page_are_counted_with_the_saved_ones_apart(
    admin_ui, superuser, order, request, prefix, saved, total
):
    objects = request.getfixturevalue(saved)
    admin_ui.login(superuser)

    page = admin_ui.edit(order)

    inline = page.inlines[prefix]
    assert inline.total_forms == total
    assert inline.initial_forms == len(objects)


def test_an_inline_has_the_minimum_and_maximum_its_admin_sets(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    lines = page.inlines["lines"]
    assert lines.min_forms == 1
    assert lines.max_forms == 3


def test_an_inline_whose_admin_sets_no_minimum_or_maximum_has_the_django_defaults(
    admin_ui, superuser
):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    deliveries = page.inlines["delivery_set"]
    assert deliveries.min_forms == 0
    assert deliveries.max_forms == 1000


def test_the_maximum_is_zero_for_a_user_who_may_not_add(admin_ui, order_viewer, order, order_lines):
    """The admin shows the saved lines all the same, and no empty form."""
    admin_ui.login(order_viewer)

    page = admin_ui.edit(order)

    lines = page.inlines["lines"]
    assert lines.max_forms == 0
    assert lines.total_forms == len(order_lines)
    assert lines.initial_forms == len(order_lines)


@pytest.mark.parametrize(("prefix", "total"), EMPTY_FORMS, ids=["tabular", "stacked"])
def test_an_added_form_is_the_last_one_and_empty(admin_ui, superuser, prefix, total):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    inline = page.inlines[prefix]

    form = inline.add()

    assert form.native.get_attribute("id") == f"{prefix}-{total}"
    assert form.object is None
    assert inline.total_forms == total + 1
    assert len(inline.forms) == total + 1
    assert inline.initial_forms == 0


def test_an_added_tabular_form_is_filled_like_any_other(admin_ui, superuser, product):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)

    form = page.inlines["lines"].add()
    form.fields["product"].fill(product)
    form.fields["quantity"].fill(5)
    form.fields["note"].fill("Fragile")

    assert form.fields["product"].value == (str(product.pk), "Widget")
    assert form.fields["quantity"].value == "5"
    assert form.fields["note"].value == "Fragile"


def test_an_added_stacked_form_is_filled_like_any_other(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)

    form = page.inlines["delivery_set"].add()
    form.fields["address"].fill("3 High Street")
    form.fields["shipped_on"].fill(datetime.date(2026, 2, 1))
    form.fields["service"].fill("express")

    assert form.fields["address"].value == "3 High Street"
    assert form.fields["shipped_on"].value == "2026-02-01"
    assert form.fields["service"].value == ("express", "Express")


def test_an_autocomplete_box_works_in_an_added_form(admin_ui, superuser, product, monkeypatch):
    monkeypatch.setattr(OrderAdmin, "inlines", (AutocompleteLineInline,))
    admin_ui.login(superuser)
    page = admin_ui.create(Order)

    field = page.inlines["lines"].add().fields["product"]
    field.fill(product)

    assert field.value == (str(product.pk), "Widget")


def test_a_form_read_before_another_is_added_stays_the_same_form(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    inline = page.inlines["delivery_set"]
    first = inline.forms[0]
    first.fields["address"].fill("1 Main Street")

    added = inline.add()
    added.fields["address"].fill("2 Side Street")

    assert first.fields["address"].value == "1 Main Street"


def test_forms_are_added_up_to_the_maximum(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    lines = page.inlines["lines"]
    assert lines.can_add

    lines.add()

    assert lines.total_forms == lines.max_forms
    assert not lines.can_add
    with pytest.raises(LookupError) as failure:
        lines.add()
    assert failure.value.args[0] == (
        "The inline 'lines' offers no way to add a form. It has 3 forms, and its maximum is 3."
    )
    assert lines.total_forms == 3


@pytest.mark.parametrize("username", ["line_editor", "order_viewer"])
def test_a_user_who_may_not_add_is_offered_no_new_form(
    admin_ui, order, order_lines, request, username
):
    admin_ui.login(request.getfixturevalue(username))

    page = admin_ui.edit(order)

    lines = page.inlines["lines"]
    assert not lines.can_add
    with pytest.raises(LookupError) as failure:
        lines.add()
    assert failure.value.args[0] == (
        "The inline 'lines' offers no way to add a form. "
        "The user may not add to it, or its admin sets max_num to 0."
    )
    assert [form.object for form in lines.forms] == order_lines


@pytest.mark.parametrize(
    ("prefix", "saved", "empty"),
    [("lines", "order_lines", 1), ("delivery_set", "deliveries", 3)],
    ids=["tabular", "stacked"],
)
def test_only_the_forms_for_saved_objects_can_be_deleted(
    admin_ui, superuser, order, request, prefix, saved, empty
):
    objects = request.getfixturevalue(saved)
    admin_ui.login(superuser)

    page = admin_ui.edit(order)

    assert [form.can_delete for form in page.inlines[prefix].forms] == [
        *[True] * len(objects),
        *[False] * empty,
    ]


@pytest.mark.parametrize(
    ("prefix", "saved"),
    [("lines", "order_lines"), ("delivery_set", "deliveries")],
    ids=["tabular", "stacked"],
)
def test_marking_a_form_for_deletion_leaves_the_others_unmarked(
    admin_ui, superuser, order, request, prefix, saved
):
    request.getfixturevalue(saved)
    admin_ui.login(superuser)
    page = admin_ui.edit(order)
    first, second = page.inlines[prefix].forms[:2]
    assert not first.marked_for_deletion
    assert not second.marked_for_deletion

    second.mark_for_deletion()

    assert second.marked_for_deletion
    assert not first.marked_for_deletion


def test_a_form_marked_for_deletion_twice_stays_marked(admin_ui, superuser, order, order_lines):
    admin_ui.login(superuser)
    page = admin_ui.edit(order)
    form = page.inlines["lines"].forms[0]

    form.mark_for_deletion()
    form.mark_for_deletion()

    assert form.marked_for_deletion


def test_an_empty_form_cannot_be_marked_for_deletion(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    form = page.inlines["lines"].forms[0]

    with pytest.raises(LookupError) as failure:
        form.mark_for_deletion()
    assert failure.value.args[0] == (
        "The inline form 'lines-0' has no delete box. Only a form for a saved object has one, "
        "when the user may delete it and the inline admin's can_delete allows it."
    )
    assert not form.marked_for_deletion


@pytest.mark.parametrize("username", ["line_editor", "order_viewer"])
def test_a_user_who_may_not_delete_is_offered_no_delete_box(
    admin_ui, order, order_lines, request, username
):
    admin_ui.login(request.getfixturevalue(username))

    page = admin_ui.edit(order)

    form = page.inlines["lines"].forms[0]
    assert not form.can_delete
    assert not form.marked_for_deletion
    with pytest.raises(LookupError) as failure:
        form.mark_for_deletion()
    assert failure.value.args[0] == (
        "The inline form 'lines-0' has no delete box. Only a form for a saved object has one, "
        "when the user may delete it and the inline admin's can_delete allows it."
    )


def test_an_inline_whose_admin_allows_no_deleting_offers_no_delete_box(
    admin_ui, superuser, order, order_lines, monkeypatch
):
    monkeypatch.setattr(OrderLineInline, "can_delete", False)
    admin_ui.login(superuser)

    page = admin_ui.edit(order)

    assert not page.inlines["lines"].forms[0].can_delete


def test_populate_fills_a_tabular_form_from_a_dictionary(
    admin_ui, superuser, product, order_line_data
):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    form = page.inlines["lines"].forms[0]

    form.populate(order_line_data)

    assert field_values(form) == {
        "product": (str(product.pk), "Widget"),
        "quantity": "4",
        "note": "Gift",
        "stock": "-",
    }


def test_populate_fills_a_stacked_form_from_a_dictionary(admin_ui, superuser, delivery_data):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    form = page.inlines["delivery_set"].forms[0]

    form.populate(delivery_data)

    assert field_values(form) == {
        "address": "3 High Street",
        "shipped_on": "2026-02-01",
        "service": ("express", "Express"),
        "tracking": "(not yet)",
        "signed_by": "(not yet)",
    }


def test_populate_fills_a_stacked_form_from_an_unsaved_instance(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    form = page.inlines["delivery_set"].forms[0]

    form.populate(
        Delivery(address="3 High Street", shipped_on=datetime.date(2026, 2, 1), service="express")
    )

    assert field_values(form) == {
        "address": "3 High Street",
        "shipped_on": "2026-02-01",
        "service": ("express", "Express"),
        "tracking": "(not yet)",
        "signed_by": "(not yet)",
    }


def test_populate_fills_a_tabular_form_from_an_unsaved_instance(admin_ui, superuser, product):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    form = page.inlines["lines"].forms[0]

    form.populate(OrderLine(product=product, quantity=4, note="Gift"))

    assert field_values(form) == {
        "product": (str(product.pk), "Widget"),
        "quantity": "4",
        "note": "Gift",
        "stock": "-",
    }


def test_a_populate_keyword_wins_over_the_source_in_a_tabular_form(
    admin_ui, superuser, product, order_line_data
):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    form = page.inlines["lines"].forms[0]

    form.populate(order_line_data, quantity=7)

    assert field_values(form) == {
        "product": (str(product.pk), "Widget"),
        "quantity": "7",
        "note": "Gift",
        "stock": "-",
    }


def test_a_populate_keyword_wins_over_the_source_in_a_stacked_form(
    admin_ui, superuser, delivery_data
):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    form = page.inlines["delivery_set"].forms[0]

    form.populate(delivery_data, address="4 Low Street")

    assert field_values(form) == {
        "address": "4 Low Street",
        "shipped_on": "2026-02-01",
        "service": ("express", "Express"),
        "tracking": "(not yet)",
        "signed_by": "(not yet)",
    }


def test_populate_keywords_alone_fill_the_fields_they_name_in_a_tabular_form(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    form = page.inlines["lines"].forms[0]

    form.populate(note="Gift")

    assert field_values(form) == {**EMPTY_ORDER_LINE, "note": "Gift"}


def test_populate_keywords_alone_fill_the_fields_they_name_in_a_stacked_form(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    form = page.inlines["delivery_set"].forms[0]

    form.populate(address="3 High Street")

    assert field_values(form) == {**EMPTY_DELIVERY, "address": "3 High Street"}


def test_populating_one_tabular_form_leaves_the_others_as_the_page_rendered_them(
    admin_ui, superuser, order_line_data
):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    first, second = page.inlines["lines"].forms

    second.populate(order_line_data)

    assert field_values(first) == EMPTY_ORDER_LINE


def test_populating_one_stacked_form_leaves_the_others_as_the_page_rendered_them(
    admin_ui, superuser, delivery_data
):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    first, second, third = page.inlines["delivery_set"].forms

    second.populate(delivery_data)

    assert field_values(first) == EMPTY_DELIVERY
    assert field_values(third) == EMPTY_DELIVERY


@pytest.mark.parametrize(
    ("mode", "filled"),
    [
        (PagePopulationMode.REQUIRED, {"product": "Widget", "quantity": "4", "note": ""}),
        (PagePopulationMode.OPTIONAL, {"product": BLANK[1], "quantity": "1", "note": "Gift"}),
        (PagePopulationMode.ALL, {"product": "Widget", "quantity": "4", "note": "Gift"}),
        ("required", {"product": "Widget", "quantity": "4", "note": ""}),
    ],
    ids=["required", "optional", "all", "a mode given as its word"],
)
def test_a_populate_mode_fills_the_tabular_fields_it_covers_and_leaves_the_rest(
    admin_ui, superuser, order_line_data, mode, filled
):
    """The product is compared by the label of the option chosen."""
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    form = page.inlines["lines"].forms[0]

    form.populate(order_line_data, mode)

    assert {
        "product": form.fields["product"].value.label,
        "quantity": form.fields["quantity"].value,
        "note": form.fields["note"].value,
    } == filled


@pytest.mark.parametrize(
    ("mode", "filled"),
    [
        (
            PagePopulationMode.REQUIRED,
            {"address": "3 High Street", "shipped_on": "", "service": "Express"},
        ),
        (
            PagePopulationMode.OPTIONAL,
            {"address": "", "shipped_on": "2026-02-01", "service": "Standard"},
        ),
        (
            PagePopulationMode.ALL,
            {"address": "3 High Street", "shipped_on": "2026-02-01", "service": "Express"},
        ),
        ("required", {"address": "3 High Street", "shipped_on": "", "service": "Express"}),
    ],
    ids=["required", "optional", "all", "a mode given as its word"],
)
def test_a_populate_mode_fills_the_stacked_fields_it_covers_and_leaves_the_rest(
    admin_ui, superuser, delivery_data, mode, filled
):
    """The service is compared by the label of the option chosen."""
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    form = page.inlines["delivery_set"].forms[0]

    form.populate(delivery_data, mode)

    assert {
        "address": form.fields["address"].value,
        "shipped_on": form.fields["shipped_on"].value,
        "service": form.fields["service"].value.label,
    } == filled


def test_populate_passes_over_a_rendered_only_field_of_a_tabular_form(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    form = page.inlines["lines"].forms[0]

    form.populate({"note": "Gift", "stock": "Plenty"})

    assert field_values(form) == {**EMPTY_ORDER_LINE, "note": "Gift"}


def test_populate_passes_over_a_rendered_only_field_of_a_stacked_form(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    form = page.inlines["delivery_set"].forms[0]

    form.populate({"address": "3 High Street", "tracking": "Somewhere", "signed_by": "Ann"})

    assert field_values(form) == {**EMPTY_DELIVERY, "address": "3 High Street"}


def test_a_user_who_may_only_view_has_no_tabular_form_to_populate(
    admin_ui, order_viewer, order, product
):
    OrderLine.objects.create(order=order, product=product, quantity=2, note="Gift")
    admin_ui.login(order_viewer)
    page = admin_ui.edit(order)
    form = page.inlines["lines"].forms[0]

    form.populate(quantity=9, note="Fragile")

    assert field_values(form) == {
        "product": "Widget",
        "quantity": "2",
        "note": "Gift",
        "stock": "In stock",
    }


def test_a_user_who_may_only_view_has_no_stacked_form_to_populate(admin_ui, order_viewer, order):
    Delivery.objects.create(order=order, address="1 Main Street")
    admin_ui.login(order_viewer)
    page = admin_ui.edit(order)
    form = page.inlines["delivery_set"].forms[0]

    form.populate(address="4 Low Street", service="express")

    assert field_values(form) == {
        "address": "1 Main Street",
        "shipped_on": "(not yet)",
        "service": "Standard",
        "tracking": "Track",
        "signed_by": "(not yet)",
    }


@pytest.mark.parametrize("prefix", PREFIXES, ids=["tabular", "stacked"])
def test_an_inline_and_its_forms_show_no_errors_before_the_page_is_saved(
    admin_ui, superuser, prefix
):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    inline = page.inlines[prefix]

    assert inline.errors == []
    for form in inline.forms:
        assert not form.errors
        assert form.errors.non_field == []
        assert form.errors.fields == {}


def test_a_tabular_form_shows_the_errors_of_its_fields(order_form):
    order_form.inlines["lines"].forms[1].populate(quantity=2)

    result = order_form.save()

    first, second = result.page.inlines["lines"].forms
    assert second.errors.fields == {"product": [REQUIRED]}
    assert second.errors.non_field == []
    assert not first.errors


def test_a_stacked_form_shows_the_errors_of_its_fields(order_form):
    order_form.inlines["delivery_set"].forms[0].populate(shipped_on=datetime.date(2026, 2, 1))

    result = order_form.save()

    first, second, third = result.page.inlines["delivery_set"].forms
    assert first.errors.fields == {"address": [REQUIRED]}
    assert first.errors.non_field == []
    assert not second.errors
    assert not third.errors


def test_a_tabular_form_shows_its_errors_as_a_whole(order_form):
    order_form.inlines["lines"].forms[0].populate(quantity=11)

    result = order_form.save()

    first, second = result.page.inlines["lines"].forms
    assert first.errors.non_field == ["A line of more than 10 needs a note."]
    assert first.errors.fields == {}
    assert not second.errors


def test_a_stacked_form_shows_its_errors_as_a_whole(order_form):
    order_form.inlines["delivery_set"].forms[0].populate(address="1 Main Street", service="express")

    result = order_form.save()

    first, second, third = result.page.inlines["delivery_set"].forms
    assert first.errors.non_field == ["An express delivery needs a ship date."]
    assert first.errors.fields == {}
    assert not second.errors
    assert not third.errors


def test_a_tabular_inline_shows_its_errors_as_a_whole_apart_from_its_forms(order_form, product):
    order_form.inlines["lines"].forms[1].populate(product=product)

    result = order_form.save()

    inline = result.page.inlines["lines"]
    assert inline.errors == ["An order lists each product once."]
    assert [bool(form.errors) for form in inline.forms] == [False, False]


def test_a_stacked_inline_shows_its_errors_as_a_whole_apart_from_its_forms(order_form):
    first, second, _ = order_form.inlines["delivery_set"].forms
    first.populate(address="1 Main Street")
    second.populate(address="1 Main Street")

    result = order_form.save()

    inline = result.page.inlines["delivery_set"]
    assert inline.errors == ["An order sends one delivery to each address."]
    assert [bool(form.errors) for form in inline.forms] == [False, False, False]


@pytest.mark.parametrize(("prefix", "position", "values"), MISTAKES, ids=["tabular", "stacked"])
def test_a_mistake_in_an_inline_form_shows_the_notice_above_the_page(
    order_form, prefix, position, values
):
    order_form.inlines[prefix].forms[position].populate(values)

    result = order_form.save()

    assert result.page.errors.banner == "Please correct the error below."


@pytest.mark.parametrize(("prefix", "position", "values"), MISTAKES, ids=["tabular", "stacked"])
def test_a_mistake_in_an_inline_form_is_not_an_error_of_the_page_form(
    order_form, prefix, position, values
):
    order_form.inlines[prefix].forms[position].populate(values)

    result = order_form.save()

    assert result.page.errors.non_field == []
    assert result.page.errors.fields == {}


def test_saving_the_page_saves_each_filled_tabular_form(order_form, gadget):
    order_form.inlines["lines"].forms[1].populate(product=gadget, quantity=3, note="Gift")

    result = order_form.save()

    assert result.success
    assert saved_lines("A-200") == [("Widget", 1, ""), ("Gadget", 3, "Gift")]


def test_saving_the_page_saves_each_filled_stacked_form(order_form):
    first, second, _ = order_form.inlines["delivery_set"].forms
    first.populate(address="1 Main Street")
    second.populate(
        address="2 Side Street", shipped_on=datetime.date(2026, 2, 1), service="express"
    )

    result = order_form.save()

    assert result.success
    assert saved_deliveries("A-200") == [
        ("1 Main Street", None, "standard"),
        ("2 Side Street", datetime.date(2026, 2, 1), "express"),
    ]


def test_saving_the_page_saves_an_added_tabular_form(order_form, gadget):
    order_form.inlines["lines"].add().populate(product=gadget, quantity=2)

    result = order_form.save()

    assert result.success
    assert saved_lines("A-200") == [("Widget", 1, ""), ("Gadget", 2, "")]


def test_saving_the_page_saves_an_added_stacked_form(order_form):
    order_form.inlines["delivery_set"].add().populate(address="4 Low Street")

    result = order_form.save()

    assert result.success
    assert saved_deliveries("A-200") == [("4 Low Street", None, "standard")]


def test_saving_the_page_saves_a_changed_tabular_form(admin_ui, superuser, order, order_lines):
    admin_ui.login(superuser)
    page = admin_ui.edit(order)
    page.inlines["lines"].forms[0].populate(quantity=3)

    result = page.save()

    assert result.success
    assert saved_lines("A-100") == [("Widget", 3, ""), ("Gadget", 5, "")]


def test_saving_the_page_saves_a_changed_stacked_form(
    admin_ui, superuser, order, order_lines, deliveries
):
    """The order has lines too, since the order admin asks for at least one."""
    admin_ui.login(superuser)
    page = admin_ui.edit(order)
    page.inlines["delivery_set"].forms[0].populate(
        service="express", shipped_on=datetime.date(2026, 2, 1)
    )

    result = page.save()

    assert result.success
    assert saved_deliveries("A-100") == [
        ("1 Main Street", datetime.date(2026, 2, 1), "express"),
        ("2 Side Street", None, "standard"),
    ]


def test_saving_the_page_deletes_the_object_of_a_marked_tabular_form(
    admin_ui, superuser, order, order_lines
):
    admin_ui.login(superuser)
    page = admin_ui.edit(order)
    page.inlines["lines"].forms[1].mark_for_deletion()

    result = page.save()

    assert result.success
    assert saved_lines("A-100") == [("Widget", 2, "")]


def test_saving_the_page_deletes_the_object_of_a_marked_stacked_form(
    admin_ui, superuser, order, order_lines, deliveries
):
    """The order has lines too, since the order admin asks for at least one."""
    admin_ui.login(superuser)
    page = admin_ui.edit(order)
    page.inlines["delivery_set"].forms[0].mark_for_deletion()

    result = page.save()

    assert result.success
    assert saved_deliveries("A-100") == [("2 Side Street", None, "standard")]


def test_a_rejected_page_shows_a_filled_tabular_form_as_it_was_filled(admin_ui, superuser, product):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    page.inlines["lines"].forms[0].populate(product=product, quantity=3, note="Gift")

    result = page.save()

    assert not result.success
    first, second = result.page.inlines["lines"].forms
    assert field_values(first) == {
        "product": (str(product.pk), "Widget"),
        "quantity": "3",
        "note": "Gift",
        "stock": "-",
    }
    assert field_values(second) == EMPTY_ORDER_LINE


def test_a_rejected_page_shows_a_filled_stacked_form_as_it_was_filled(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    page.inlines["delivery_set"].forms[0].populate(
        address="3 High Street", shipped_on=datetime.date(2026, 2, 1), service="express"
    )

    result = page.save()

    assert not result.success
    first, second, third = result.page.inlines["delivery_set"].forms
    assert field_values(first) == {
        "address": "3 High Street",
        "shipped_on": "2026-02-01",
        "service": ("express", "Express"),
        "tracking": "(not yet)",
        "signed_by": "(not yet)",
    }
    assert field_values(second) == EMPTY_DELIVERY
    assert field_values(third) == EMPTY_DELIVERY


def test_a_rejected_page_shows_an_added_tabular_form_as_it_was_filled(admin_ui, superuser, product):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    page.inlines["lines"].add().populate(product=product, quantity=3)

    result = page.save()

    assert not result.success
    lines = result.page.inlines["lines"]
    assert lines.total_forms == 3
    assert field_values(lines.forms[2]) == {
        "product": (str(product.pk), "Widget"),
        "quantity": "3",
        "note": "",
        "stock": "-",
    }


def test_a_rejected_page_shows_an_added_stacked_form_as_it_was_filled(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    page.inlines["delivery_set"].add().populate(address="4 Low Street")

    result = page.save()

    assert not result.success
    deliveries = result.page.inlines["delivery_set"]
    assert deliveries.total_forms == 4
    assert field_values(deliveries.forms[3]) == {**EMPTY_DELIVERY, "address": "4 Low Street"}


def test_a_rejected_page_keeps_a_tabular_form_marked_for_deletion(
    admin_ui, superuser, order, order_lines
):
    admin_ui.login(superuser)
    page = admin_ui.edit(order)
    page.populate(reference="")
    page.inlines["lines"].forms[1].mark_for_deletion()

    result = page.save()

    assert not result.success
    first, second, _ = result.page.inlines["lines"].forms
    assert not first.marked_for_deletion
    assert second.marked_for_deletion
    assert saved_lines("A-100") == [("Widget", 2, ""), ("Gadget", 5, "")]


def test_a_rejected_page_keeps_a_stacked_form_marked_for_deletion(
    admin_ui, superuser, order, deliveries
):
    admin_ui.login(superuser)
    page = admin_ui.edit(order)
    page.populate(reference="")
    page.inlines["delivery_set"].forms[0].mark_for_deletion()

    result = page.save()

    assert not result.success
    first, second, *_ = result.page.inlines["delivery_set"].forms
    assert first.marked_for_deletion
    assert not second.marked_for_deletion
    assert saved_deliveries("A-100") == [
        ("1 Main Street", None, "standard"),
        ("2 Side Street", None, "standard"),
    ]


@pytest.mark.parametrize("prefix", PREFIXES, ids=["tabular", "stacked"])
def test_a_collapsed_inline_offers_a_new_form(admin_ui, superuser, collapsed_inlines, prefix):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    inline = page.inlines[prefix]

    assert not inline.native.locator(".add-row a").is_visible()
    assert inline.can_add


@pytest.mark.parametrize(
    ("prefix", "inline_class", "empty"),
    [("lines", CollapsedOrderLineInline, 2), ("delivery_set", DeliveryInline, 3)],
    ids=["tabular", "stacked"],
)
def test_a_collapsed_inline_at_its_maximum_offers_no_new_form(
    admin_ui, superuser, collapsed_inlines, monkeypatch, prefix, inline_class, empty
):
    monkeypatch.setattr(inline_class, "max_num", empty)
    admin_ui.login(superuser)
    page = admin_ui.create(Order)

    assert not page.inlines[prefix].can_add


@pytest.mark.parametrize(("prefix", "empty"), EMPTY_FORMS, ids=["tabular", "stacked"])
def test_adding_a_form_opens_a_collapsed_inline(
    admin_ui, superuser, collapsed_inlines, prefix, empty
):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    inline = page.inlines[prefix]

    form = inline.add()

    assert inline.total_forms == empty + 1
    assert form.native.is_visible()


@pytest.mark.parametrize(
    ("prefix", "objects"),
    [("lines", "order_lines"), ("delivery_set", "deliveries")],
    ids=["tabular", "stacked"],
)
def test_marking_a_form_for_deletion_opens_a_collapsed_inline(
    admin_ui, superuser, collapsed_inlines, order, request, prefix, objects
):
    request.getfixturevalue(objects)
    admin_ui.login(superuser)
    page = admin_ui.edit(order)
    first, second, *_ = page.inlines[prefix].forms
    assert not first.native.is_visible()

    first.mark_for_deletion()

    assert first.native.is_visible()
    assert first.marked_for_deletion
    assert not second.marked_for_deletion
