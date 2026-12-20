"""The inlines of a create or edit page: the formsets the admin draws under the form's own
fields, addressed by the prefix they post, in the order the admin shows them."""

import datetime

import pytest
from django.contrib import admin

from project.shop.admin import OrderAdmin, OrderLineInline, ProductAdmin
from project.shop.models import Bundle, Delivery, Order, OrderLine, Product

# The order admin's inlines in its order: the lines, named on the order side, and the
# deliveries, under Django's default name.
PREFIXES = ["lines", "delivery_set"]

# How many empty forms each inline shows on a create page. The lines show the one they need at
# least (`min_num`) and one more (`extra`). The deliveries show Django's default `extra`.
EMPTY_FORMS = [("lines", 2), ("delivery_set", 3)]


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
def order(db):
    return Order.objects.create(reference="A-100")


@pytest.fixture
def order_lines(order, product):
    return [
        OrderLine.objects.create(order=order, product=product, quantity=2),
        OrderLine.objects.create(order=order, product=product, quantity=5),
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
