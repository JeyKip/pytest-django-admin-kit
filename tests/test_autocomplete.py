"""The boxes the admin draws for `autocomplete_fields`: read as a select reads, with the choices
the admin's autocomplete view offers, and filled with any of them, whether the box held its
option before or not."""

import pytest

from django_admin_kit.fields import FieldChoice
from project.shop.models import Bundle, Product

# The admin's autocomplete view answers 20 options a page.
PAGE_SIZE = 20


@pytest.fixture
def parts(db):
    """More products than the autocomplete view answers on one page, in the order it gives."""
    return [
        Product.objects.create(name=f"Part {number:02}", sku=f"SKU-{number}", price="1.00")
        for number in range(1, PAGE_SIZE + 2)
    ]


def choice(product):
    return str(product.pk), product.name


def test_an_empty_box_reads_as_its_blank_option(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Bundle)

    assert page.fields["lead"].value == ("", "")


def test_an_empty_many_to_many_box_reads_as_empty(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Bundle)

    assert page.fields["add_ons"].value == []


def test_a_box_reads_as_the_products_stored(
    admin_ui, superuser, bolt_product, nut_product, washer_product
):
    """The admin draws the chosen products in their own order, by name."""
    bundle = Bundle.objects.create(name="Starter kit", lead=nut_product)
    bundle.add_ons.set([washer_product, bolt_product])
    admin_ui.login(superuser)

    page = admin_ui.edit(bundle)

    assert page.fields["lead"].value == choice(nut_product)
    assert page.fields["add_ons"].value == [choice(bolt_product), choice(washer_product)]


def test_the_choices_are_the_blank_option_then_every_product_offered(
    admin_ui, superuser, bolt_product, nut_product, washer_product
):
    admin_ui.login(superuser)

    page = admin_ui.create(Bundle)

    assert page.fields["lead"].choices == [
        ("", ""),
        choice(bolt_product),
        choice(nut_product),
        choice(washer_product),
    ]


def test_a_many_to_many_box_has_no_blank_choice(
    admin_ui, superuser, bolt_product, nut_product, washer_product
):
    admin_ui.login(superuser)

    page = admin_ui.create(Bundle)

    assert page.fields["add_ons"].choices == [
        choice(bolt_product),
        choice(nut_product),
        choice(washer_product),
    ]


def test_the_choices_hold_every_page_the_view_answers(admin_ui, superuser, parts):
    admin_ui.login(superuser)

    page = admin_ui.create(Bundle)

    assert page.fields["lead"].choices == [("", ""), *(choice(part) for part in parts)]


@pytest.mark.parametrize(
    "spell",
    [
        lambda product: product,
        lambda product: product.pk,
        lambda product: FieldChoice(str(product.pk), product.name),
    ],
    ids=["instance", "pk", "choice"],
)
def test_a_box_is_filled_with_a_product_it_had_no_option_for(
    admin_ui, superuser, nut_product, spell
):
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)

    page.fields["lead"].fill(spell(nut_product))

    assert page.fields["lead"].value == choice(nut_product)


def test_a_box_is_filled_with_another_product_than_the_one_stored(
    admin_ui, superuser, bolt_product, washer_product
):
    bundle = Bundle.objects.create(name="Starter kit", lead=bolt_product)
    admin_ui.login(superuser)
    page = admin_ui.edit(bundle)

    page.fields["lead"].fill(washer_product)

    assert page.fields["lead"].value == choice(washer_product)


def test_none_puts_a_box_on_its_blank_option(admin_ui, superuser, bolt_product):
    bundle = Bundle.objects.create(name="Starter kit", lead=bolt_product)
    admin_ui.login(superuser)
    page = admin_ui.edit(bundle)

    page.fields["lead"].fill(None)

    assert page.fields["lead"].value == ("", "")


def test_a_value_the_view_does_not_offer_changes_nothing(
    admin_ui, superuser, bolt_product, nut_product, washer_product
):
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)
    page.fields["lead"].fill(bolt_product)

    with pytest.raises(ValueError) as failure:
        page.fields["lead"].fill("Games")

    assert str(failure.value) == (
        f"The field 'lead' offers no option for 'Games'. "
        f"Options: '', '{bolt_product.pk}', '{nut_product.pk}', '{washer_product.pk}'."
    )
    assert page.fields["lead"].value == choice(bolt_product)


def test_a_many_to_many_box_is_filled_with_exactly_the_values_in_the_order_given(
    admin_ui, superuser, bolt_product, nut_product, washer_product
):
    bundle = Bundle.objects.create(name="Starter kit")
    bundle.add_ons.set([bolt_product])
    admin_ui.login(superuser)
    page = admin_ui.edit(bundle)

    page.fields["add_ons"].fill([washer_product, nut_product])

    assert page.fields["add_ons"].value == [choice(washer_product), choice(nut_product)]


def test_a_value_given_twice_is_chosen_once_in_a_many_to_many_box(admin_ui, superuser, nut_product):
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)

    page.fields["add_ons"].fill([nut_product, nut_product])

    assert page.fields["add_ons"].value == [choice(nut_product)]


@pytest.mark.parametrize("empty", [None, []], ids=["none", "empty list"])
def test_none_and_an_empty_list_clear_a_many_to_many_box(
    admin_ui, superuser, bolt_product, nut_product, empty
):
    bundle = Bundle.objects.create(name="Starter kit")
    bundle.add_ons.set([bolt_product, nut_product])
    admin_ui.login(superuser)
    page = admin_ui.edit(bundle)

    page.fields["add_ons"].fill(empty)

    assert page.fields["add_ons"].value == []


def test_a_lone_value_is_refused_for_a_many_to_many_box(admin_ui, superuser, bolt_product):
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)

    with pytest.raises(TypeError) as failure:
        page.fields["add_ons"].fill(bolt_product)

    assert str(failure.value) == (
        f"The field 'add_ons' takes a list of values or None, not {bolt_product!r}. "
        f"A single value is written as [value]."
    )


def test_the_products_chosen_are_stored_once_saved(
    admin_ui, superuser, bolt_product, nut_product, washer_product
):
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)
    page.populate(name="Starter kit", lead=nut_product, add_ons=[washer_product, bolt_product])

    assert page.save().success

    bundle = Bundle.objects.get()
    assert bundle.lead == nut_product
    assert list(bundle.add_ons.all()) == [bolt_product, washer_product]


def test_populate_fills_the_boxes_from_a_saved_instance(
    admin_ui, superuser, nut_product, washer_product
):
    other = Bundle.objects.create(name="Starter kit", lead=washer_product)
    other.add_ons.set([nut_product])
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)

    page.populate(other)

    assert page.fields["lead"].value == choice(washer_product)
    assert page.fields["add_ons"].value == [choice(nut_product)]
