"""Which fields the create and edit pages show, by name and in the admin's order, and
what each one says about itself."""

import datetime

import django
import pytest
from django.utils import translation
from playwright.sync_api import Locator

from django_admin_kit.fields import ControlField, FieldChoice
from project.shop.models import Category, Feed, Product

# The product form as the admin lays it out: the model's fields, then the rendered-only
# one the admin appends. The hidden `source` field is on the page but never shown.
FIELDS = [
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

# The option a select shows for no choice. Django 6.1 reworded it; the package reports
# what the admin renders, so the suite proves the reader on both wordings.
BLANK = ("", "- Select an option -" if django.VERSION >= (6, 1) else "---------")

# The help the product form shows with three of its fields, as the user reads it. The
# model gives the quantity's help markup, which the user doesn't see.
SKU_HELP = "The code printed on the label."
QUANTITY_HELP = "How many are in stock, counted at the warehouse."
IS_ACTIVE_HELP = "Only active products are listed in the shop."


@pytest.fixture
def refreshed_feed(db):
    """A feed that has been refreshed, so its admin keeps the mode from changing."""
    return Feed.objects.create(
        source="refreshed.csv",
        refreshed_at=datetime.datetime(2026, 1, 15, 9, 30, tzinfo=datetime.timezone.utc),
    )


def test_the_add_page_lists_its_fields_in_the_admin_order(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert list(page.fields) == FIELDS


def test_fields_answer_membership_and_subset_checks(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert "name" in page.fields
    assert "color" not in page.fields
    assert {"name", "price"} <= set(page.fields)


def test_a_field_knows_its_name(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["name"].name == "name"
    assert repr(page.fields["name"]) == "FormField('name')"


def test_a_form_field_is_a_control_field(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert isinstance(page.fields["name"], ControlField)


def test_the_change_page_lists_the_product_fields(admin_ui, product_editor, product):
    admin_ui.login(product_editor)

    page = admin_ui.edit(product)

    assert list(page.fields) == FIELDS


def test_the_fields_are_listed_for_a_viewer_too(admin_ui, product_viewer, product):
    """The admin renders every field read-only for a viewer, and lists them all the same."""
    admin_ui.login(product_viewer)

    page = admin_ui.edit(product)

    assert list(page.fields) == FIELDS


def test_fields_sharing_a_line_are_listed_each_with_its_own_box(admin_ui, superuser):
    """The sku and the price are on one line; each field's box holds its own control and
    label, and nothing of the other's."""
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    for name in ("sku", "price"):
        native = page.fields[name].native
        assert isinstance(native, Locator)
        assert native.locator("input").count() == 1
        assert native.locator(f"input[name='{name}']").count() == 1
        assert native.locator("label").count() == 1


def test_a_hidden_field_is_on_the_page_but_not_among_the_fields(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert "source" not in page.fields
    assert page.native.locator("input[name='source']").count() == 1


def test_an_unknown_field_is_reported_with_the_ones_there(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    with pytest.raises(KeyError) as failure:
        page.fields["color"]
    assert failure.value.args[0] == (
        "No field named 'color' here. Fields: 'name', 'sku', 'price', 'quantity', "
        "'is_active', 'featured', 'released_on', 'category', 'price_with_tax'."
    )


def test_a_form_that_did_not_open_has_no_fields_to_read(admin_ui, product_viewer):
    """`"name" in page.fields` must not pass for a user who never saw the form."""
    admin_ui.login(product_viewer)

    page = admin_ui.create(Product)

    with pytest.raises(LookupError, match=r"did not open.*Status 403"):
        list(page.fields)


def test_the_native_handle_is_the_field_box_with_its_control_inside(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    native = page.fields["name"].native
    assert isinstance(native, Locator)
    assert native.locator("input[name='name']").count() == 1
    assert native.locator("label").count() == 1


def test_a_required_field_reads_as_required(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["name"].required


def test_an_optional_field_reads_as_not_required(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert not page.fields["is_active"].required


def test_the_form_not_the_model_says_whether_a_field_is_required(admin_ui, superuser):
    """The model lets the release date be blank; the admin's form requires it."""
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert Product._meta.get_field("released_on").blank
    assert page.fields["released_on"].required


def test_a_field_with_a_control_is_editable(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["name"].editable


def test_a_field_rendered_only_is_not_editable(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert not page.fields["price_with_tax"].editable


def test_a_rendered_only_field_is_never_required(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert not page.fields["price_with_tax"].required


def test_the_required_fields_are_named_as_a_set(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.required_fields == {"name", "sku", "price", "quantity", "released_on"}


def test_the_optional_fields_leave_out_what_cannot_be_filled(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.optional_fields == {"is_active", "featured", "category"}


def test_the_readonly_fields_are_the_rendered_only_ones(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.readonly_fields == {"price_with_tax"}


def test_the_editable_fields_are_those_with_a_control(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.editable_fields == {
        "name",
        "sku",
        "price",
        "quantity",
        "is_active",
        "featured",
        "released_on",
        "category",
    }


def test_every_field_is_either_readonly_or_editable(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert not page.readonly_fields & page.editable_fields
    assert page.readonly_fields | page.editable_fields == set(page.fields)
    assert page.editable_fields == page.required_fields | page.optional_fields


def test_a_viewer_reads_every_field_as_readonly(admin_ui, product_viewer, product):
    admin_ui.login(product_viewer)

    page = admin_ui.edit(product)

    assert page.readonly_fields == set(FIELDS)
    assert page.editable_fields == set()


def test_a_field_the_admin_locks_for_one_object_is_readonly_on_its_page_only(
    admin_ui, superuser, feed, refreshed_feed
):
    """The admin decides in `get_readonly_fields`, from the feed it is showing."""
    admin_ui.login(superuser)

    locked = admin_ui.edit(refreshed_feed)
    unlocked = admin_ui.edit(feed)

    assert locked.readonly_fields == {"mode"}
    assert "mode" in unlocked.editable_fields
    assert unlocked.readonly_fields == set()


def test_a_viewer_has_nothing_to_fill(admin_ui, product_viewer, product):
    """Every field is rendered only for a viewer, so none is required and none is optional."""
    admin_ui.login(product_viewer)

    page = admin_ui.edit(product)

    assert not page.fields["name"].editable
    assert not page.fields["name"].required
    assert page.required_fields == set()
    assert page.optional_fields == set()


def test_a_text_control_reads_as_its_text(admin_ui, product_editor, released):
    admin_ui.login(product_editor)

    page = admin_ui.edit(released)

    assert page.fields["name"].value == "Widget"


def test_a_number_control_reads_as_its_text(admin_ui, product_editor, released):
    admin_ui.login(product_editor)

    page = admin_ui.edit(released)

    assert page.fields["price"].value == "10.00"


def test_a_date_control_reads_as_the_text_typed_in_it(admin_ui, product_editor, released):
    admin_ui.login(product_editor)

    page = admin_ui.edit(released)

    assert page.fields["released_on"].value == "2026-01-15"


def test_a_checkbox_reads_as_a_boolean(admin_ui, product_editor, released):
    admin_ui.login(product_editor)

    page = admin_ui.edit(released)

    assert page.fields["is_active"].value is True


def test_a_select_reads_as_the_choice_made(admin_ui, product_editor, released, category):
    admin_ui.login(product_editor)

    page = admin_ui.edit(released)

    value = page.fields["category"].value
    assert value == FieldChoice(str(category.pk), "Tools")
    assert value == (str(category.pk), "Tools")
    assert value.value == str(category.pk)
    assert value.label == "Tools"


def test_a_select_with_nothing_chosen_reads_as_the_blank_choice(admin_ui, product_editor, product):
    admin_ui.login(product_editor)

    page = admin_ui.edit(product)

    assert page.fields["category"].value == BLANK


def test_a_nullable_boolean_is_a_select_and_reads_as_its_choice(admin_ui, product_editor, released):
    admin_ui.login(product_editor)

    page = admin_ui.edit(released)

    assert page.fields["featured"].value == ("unknown", "Unknown")


def test_a_rendered_only_field_reads_as_its_text(admin_ui, product_editor, released):
    admin_ui.login(product_editor)

    page = admin_ui.edit(released)

    assert page.fields["price_with_tax"].value == "12.000"


def test_a_control_no_widget_class_recognizes_is_reported_when_read(admin_ui, superuser):
    """The category's shelf is two inputs drawn by a widget of the project's own, neither
    named after the field, so no built-in widget class recognizes it."""
    admin_ui.login(superuser)

    page = admin_ui.create(Category)

    with pytest.raises(LookupError) as failure:
        _ = page.fields["shelf"].value
    assert str(failure.value) == (
        "No widget class can read the field 'shelf'. Add one for it to DJANGO_ADMIN_KIT['widgets']."
    )


def test_a_viewer_reads_text_fields_as_the_admin_renders_them(admin_ui, product_viewer, released):
    """A viewer gets every field rendered only: a number and a date in the display
    format rather than the input format, and a category as the name it links to."""
    admin_ui.login(product_viewer)

    page = admin_ui.edit(released)

    assert page.fields["name"].value == "Widget"
    assert page.fields["sku"].value == "SKU-1"
    assert page.fields["price"].value == "10.00"
    assert page.fields["quantity"].value == "1"
    assert page.fields["released_on"].value == "Jan. 15, 2026"
    assert page.fields["category"].value == "Tools"
    assert page.fields["price_with_tax"].value == "12.000"


def test_a_viewer_reads_a_boolean_icon_as_a_boolean(admin_ui, product_viewer, released):
    admin_ui.login(product_viewer)

    page = admin_ui.edit(released)

    assert page.fields["is_active"].value is True
    assert page.fields["featured"].value is None


def test_a_viewer_reads_an_unset_category_as_the_empty_value(admin_ui, product_viewer, product):
    admin_ui.login(product_viewer)

    page = admin_ui.edit(product)

    assert page.fields["category"].value == "(none)"


def test_the_add_page_starts_with_the_initial_values(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["name"].value == ""
    assert page.fields["sku"].value == ""
    assert page.fields["price"].value == ""
    assert page.fields["quantity"].value == "1"
    assert page.fields["is_active"].value is True
    assert page.fields["featured"].value == ("unknown", "Unknown")
    assert page.fields["released_on"].value == ""
    assert page.fields["category"].value == BLANK
    assert page.fields["price_with_tax"].value == "(none)"


def test_a_label_is_read_without_the_suffix_after_it(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["released_on"].label == "Released on"


def test_a_checkbox_label_has_no_suffix_to_take_off(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["is_active"].label == "Is active"


def test_a_rendered_only_field_has_a_label_too(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["price_with_tax"].label == "Price with tax"


def test_a_viewer_reads_the_same_labels(admin_ui, product_viewer, product):
    admin_ui.login(product_viewer)

    page = admin_ui.edit(product)

    assert page.fields["name"].label == "Name"
    assert page.fields["is_active"].label == "Is active"


@pytest.mark.parametrize(
    ("language", "shown"),
    [
        ("en", "Name:"),
        ("fr", "Name\xa0:"),  # a non-breaking space before the colon
        ("zh-hant", "Name\uff1a"),  # a full-width colon
    ],
)
def test_the_suffix_is_the_one_of_the_language_the_page_was_rendered_in(
    admin_ui, superuser, settings, language, shown
):
    """The test project's own labels are not translated, so only the suffix changes
    with the language, and whatever it is, it is taken off."""
    settings.LANGUAGE_CODE = language
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["name"].native.locator("label").text_content() == shown
    assert page.fields["name"].label == "Name"


def test_the_suffix_follows_the_page_not_the_test_process(admin_ui, superuser):
    """The page is rendered in the project's language whatever the test thread has
    activated; the label is read with the page's suffix, not the thread's. Traditional
    Chinese is the one locale whose suffix is not a colon at all."""
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    with translation.override("zh-hant"):
        assert page.fields["name"].native.locator("label").text_content() == "Name:"
        assert page.fields["name"].label == "Name"


def test_a_field_on_its_own_line_reads_its_help_text(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["quantity"].help_text == QUANTITY_HELP


def test_a_field_sharing_its_line_reads_only_its_own_help_text(admin_ui, superuser):
    """The sku has help and the price, on the same line, has none."""
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["sku"].help_text == SKU_HELP
    assert page.fields["price"].help_text == ""


def test_a_checkbox_reads_its_help_text(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["is_active"].help_text == IS_ACTIVE_HELP


def test_help_text_is_read_without_its_markup(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["quantity"].native.locator(".help em").text_content() == "at the warehouse"
    assert page.fields["quantity"].help_text == QUANTITY_HELP


def test_a_field_without_help_text_reads_as_empty(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["name"].help_text == ""


def test_a_viewer_reads_the_same_help_texts(admin_ui, product_viewer, product):
    """The admin shows a rendered-only field the help of its model field."""
    admin_ui.login(product_viewer)

    page = admin_ui.edit(product)

    assert not page.fields["sku"].editable
    assert page.fields["sku"].help_text == SKU_HELP
    assert page.fields["quantity"].help_text == QUANTITY_HELP
    assert page.fields["is_active"].help_text == IS_ACTIVE_HELP
    assert page.fields["name"].help_text == ""


def test_a_select_offers_its_choices_in_order_with_the_blank_one(admin_ui, superuser, category):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["category"].choices == [BLANK, (str(category.pk), "Tools")]


def test_a_nullable_boolean_offers_its_three_choices(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["featured"].choices == [
        ("unknown", "Unknown"),
        ("true", "Yes"),
        ("false", "No"),
    ]


def test_a_choice_is_looked_up_among_the_choices_as_a_pair(admin_ui, superuser, category):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert (str(category.pk), "Tools") in page.fields["category"].choices


def test_the_choice_made_is_one_of_the_choices(admin_ui, product_editor, released):
    admin_ui.login(product_editor)

    page = admin_ui.edit(released)

    field = page.fields["category"]
    assert field.value in field.choices


def test_a_field_without_options_offers_no_choices(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Product)

    assert page.fields["name"].choices == []
    assert page.fields["is_active"].choices == []


def test_a_rendered_only_field_offers_no_choices(admin_ui, product_viewer, released):
    admin_ui.login(product_viewer)

    page = admin_ui.edit(released)

    assert page.fields["category"].choices == []


def test_a_control_no_widget_class_recognizes_offers_no_choices(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Category)

    assert page.fields["shelf"].choices == []


def test_a_rendered_only_foreign_key_links_to_the_object(
    admin_ui, product_viewer, released, category
):
    admin_ui.login(product_viewer)

    page = admin_ui.edit(released)

    assert page.fields["category"].links == [("Tools", admin_ui.url.edit(category))]


def test_a_rendered_only_field_without_a_link_has_none(admin_ui, product_viewer, released):
    admin_ui.login(product_viewer)

    page = admin_ui.edit(released)

    assert page.fields["name"].links == []


def test_the_icons_next_to_a_select_are_not_the_fields_links(admin_ui, superuser, released):
    """Next to a foreign key select the admin draws icons to add, change, view and
    delete the related object, as links, for a user who may do those things. They are
    controls, not part of the field's value, so they are not its links."""
    admin_ui.login(superuser)

    page = admin_ui.edit(released)

    field = page.fields["category"]
    icons = field.native.locator("a.related-widget-wrapper-link")
    drawn = {icon.get_attribute("id") for icon in icons.all()}
    assert {"add_id_category", "change_id_category", "delete_id_category"} <= drawn
    assert field.links == []
