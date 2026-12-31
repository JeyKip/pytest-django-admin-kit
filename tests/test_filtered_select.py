"""The two lists the admin's script draws for `filter_horizontal` and `filter_vertical`: read
as the choices in the chosen list, as shown, and filled by moving options between the lists,
so the chosen list holds exactly the values given, in that order."""

import pytest

from project.shop.models import Bundle, Category

# Counts the double-clicks the page gets from now on, so a test sees whether a fill moved
# anything.
COUNT_DOUBLE_CLICKS = """() => {
    window.doubleClicks = 0;
    document.addEventListener("dblclick", () => window.doubleClicks++, true);
}"""


@pytest.fixture
def garden(db):
    return Category.objects.create(name="Garden")


def choice(category):
    return str(category.pk), category.name


def test_two_lists_with_nothing_chosen_read_as_empty(admin_ui, superuser, tools_category):
    admin_ui.login(superuser)

    page = admin_ui.create(Bundle)

    assert page.fields["categories"].value == []


def test_two_lists_read_as_the_chosen_list_shows_them(
    admin_ui, superuser, garden, tools_category, toys_category
):
    """On a page just opened, the chosen list is in the categories' order, by name."""
    bundle = Bundle.objects.create(name="Starter kit")
    bundle.categories.set([toys_category, tools_category])
    admin_ui.login(superuser)

    page = admin_ui.edit(bundle)

    assert page.fields["categories"].value == [choice(tools_category), choice(toys_category)]


def test_the_choices_are_the_available_options_then_the_chosen_ones(
    admin_ui, superuser, garden, tools_category, toys_category
):
    bundle = Bundle.objects.create(name="Starter kit")
    bundle.categories.set([garden])
    admin_ui.login(superuser)

    page = admin_ui.edit(bundle)

    assert page.fields["categories"].choices == [
        choice(tools_category),
        choice(toys_category),
        choice(garden),
    ]


def test_the_choices_keep_their_options_in_the_order_a_fill_left_them(
    admin_ui, superuser, garden, tools_category, toys_category
):
    """A moved option goes to the end of the other list, and the admin sorts neither."""
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)
    offered = set(page.fields["categories"].choices)

    page.fields["categories"].fill([toys_category, garden])

    assert page.fields["categories"].choices == [
        choice(tools_category),
        choice(toys_category),
        choice(garden),
    ]
    assert set(page.fields["categories"].choices) == offered


def test_two_lists_are_filled_with_the_values_in_the_order_given(
    admin_ui, superuser, garden, tools_category, toys_category
):
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)

    page.fields["categories"].fill([toys_category, garden.pk, str(tools_category.pk)])

    assert page.fields["categories"].value == [
        choice(toys_category),
        choice(garden),
        choice(tools_category),
    ]


def test_two_lists_are_filled_with_exactly_the_values_given(
    admin_ui, superuser, tools_category, toys_category
):
    """An option chosen before is chosen again only when it is given."""
    bundle = Bundle.objects.create(name="Starter kit")
    bundle.categories.set([tools_category, toys_category])
    admin_ui.login(superuser)
    page = admin_ui.edit(bundle)

    page.fields["categories"].fill([toys_category])

    assert page.fields["categories"].value == [choice(toys_category)]


def test_two_lists_are_filled_with_their_own_choices(admin_ui, superuser, garden, tools_category):
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)

    page.fields["categories"].fill(page.fields["categories"].choices)

    assert page.fields["categories"].value == [choice(garden), choice(tools_category)]


def test_a_value_given_twice_is_chosen_once(admin_ui, superuser, tools_category, toys_category):
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)

    page.fields["categories"].fill([toys_category, toys_category])

    assert page.fields["categories"].value == [choice(toys_category)]


def test_the_values_already_chosen_in_that_order_move_nothing(
    admin_ui, superuser, tools_category, toys_category
):
    bundle = Bundle.objects.create(name="Starter kit")
    bundle.categories.set([tools_category, toys_category])
    admin_ui.login(superuser)
    page = admin_ui.edit(bundle)
    page.native.evaluate(COUNT_DOUBLE_CLICKS)

    page.fields["categories"].fill([tools_category, toys_category])

    assert page.native.evaluate("window.doubleClicks") == 0
    assert page.fields["categories"].value == [choice(tools_category), choice(toys_category)]


@pytest.mark.parametrize("empty", [None, []], ids=["none", "empty list"])
def test_none_and_an_empty_list_clear_two_lists(
    admin_ui, superuser, tools_category, toys_category, empty
):
    bundle = Bundle.objects.create(name="Starter kit")
    bundle.categories.set([tools_category, toys_category])
    admin_ui.login(superuser)
    page = admin_ui.edit(bundle)

    page.fields["categories"].fill(empty)

    assert page.fields["categories"].value == []


def test_a_lone_value_is_refused_for_two_lists(admin_ui, superuser, tools_category):
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)

    with pytest.raises(TypeError) as failure:
        page.fields["categories"].fill(tools_category)

    assert str(failure.value) == (
        f"The field 'categories' takes a list of values or None, not {tools_category!r}. "
        f"A single value is written as [value]."
    )


def test_a_value_two_lists_do_not_offer_moves_nothing(admin_ui, superuser, garden, tools_category):
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)
    page.fields["categories"].fill([tools_category])

    with pytest.raises(ValueError) as failure:
        page.fields["categories"].fill([garden, "Games"])

    assert str(failure.value) == (
        f"The field 'categories' offers no option for 'Games'. "
        f"Options: '{garden.pk}', '{tools_category.pk}'."
    )
    assert page.fields["categories"].value == [choice(tools_category)]


def test_stacked_lists_are_read_and_filled_the_same_way(
    admin_ui, superuser, garden, tools_category
):
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)

    page.fields["sections"].fill([tools_category, garden])

    assert page.fields["sections"].value == [choice(tools_category), choice(garden)]
    assert page.fields["sections"].choices == [choice(tools_category), choice(garden)]


def test_the_chosen_list_is_stored_once_saved(
    admin_ui, superuser, garden, tools_category, toys_category
):
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)
    page.populate(name="Starter kit", categories=[toys_category, garden], sections=[tools_category])

    assert page.save().success

    bundle = Bundle.objects.get()
    assert list(bundle.categories.all()) == [garden, toys_category]
    assert list(bundle.sections.all()) == [tools_category]


def test_populate_fills_two_lists_from_a_saved_instance(
    admin_ui, superuser, tools_category, toys_category
):
    other = Bundle.objects.create(name="Starter kit")
    other.categories.set([toys_category])
    other.sections.set([tools_category])
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)

    page.populate(other)

    assert page.fields["categories"].value == [choice(toys_category)]
    assert page.fields["sections"].value == [choice(tools_category)]


def test_a_rejected_form_renders_the_chosen_list_back(
    admin_ui, superuser, tools_category, toys_category
):
    """The name is required, so leaving it empty gets the form rejected."""
    admin_ui.login(superuser)
    page = admin_ui.create(Bundle)
    page.fields["categories"].fill([toys_category])

    result = page.save()

    assert not result.success
    assert result.page.fields["categories"].value == [choice(toys_category)]
