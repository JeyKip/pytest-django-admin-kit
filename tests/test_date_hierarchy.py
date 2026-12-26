"""The date hierarchy a changelist draws over its rows, read at the level the page shows."""

import datetime
import itertools

import pytest
from playwright.sync_api import Locator

from django_admin_kit.dates import DateHierarchy
from project.shop.admin import FeedAdmin, ProductAdmin
from project.shop.models import Feed, Product

# The release dates of the products, and the dates Django lists at the level it opens at.
OPENING_LEVELS = {
    "years, for records across years": (
        [datetime.date(2025, 11, 4), datetime.date(2026, 3, 17)],
        ["2025", "2026"],
    ),
    "months, for records in one year": (
        [datetime.date(2026, 1, 9), datetime.date(2026, 3, 17)],
        ["January 2026", "March 2026"],
    ),
    "days, for records in one month": (
        [datetime.date(2026, 3, 3), datetime.date(2026, 3, 17)],
        ["March 3", "March 17"],
    ),
}


@pytest.fixture
def release_date_hierarchy(monkeypatch):
    """Gives the product changelist a date hierarchy on the release date, for one test."""
    monkeypatch.setattr(ProductAdmin, "date_hierarchy", "released_on")


@pytest.fixture
def products_released_on(db):
    """Creates a product released on each date given, numbered in the order created."""
    numbers = itertools.count(1)
    return lambda *dates: [
        Product.objects.create(
            name=f"Product {number}", sku=f"SKU-{number}", price="1.00", released_on=date
        )
        for date, number in zip(dates, numbers)
    ]


def click_date(page, label):
    """Follows the link in the date bar labeled ``label``, as a user clicks it."""
    link = page.native.locator("#changelist .toplinks a", has_text=label)
    with page.native.expect_navigation():
        link.click()


def test_a_changelist_without_a_date_hierarchy_has_none(admin_ui, superuser, products):
    admin_ui.login(superuser)

    assert admin_ui.list(Product).date_hierarchy is None


def test_the_date_hierarchy_names_the_field_the_admin_sets(
    admin_ui, superuser, products_released_on, release_date_hierarchy
):
    products_released_on(datetime.date(2026, 3, 17))
    admin_ui.login(superuser)

    hierarchy = admin_ui.list(Product).date_hierarchy

    assert isinstance(hierarchy, DateHierarchy)
    assert hierarchy.field == "released_on"
    assert repr(hierarchy) == "DateHierarchy('released_on')"


@pytest.mark.parametrize(("dates", "choices"), OPENING_LEVELS.values(), ids=OPENING_LEVELS)
def test_the_choices_are_the_dates_at_the_level_django_opens_at(
    admin_ui, superuser, products_released_on, release_date_hierarchy, dates, choices
):
    products_released_on(*dates)
    admin_ui.login(superuser)

    assert admin_ui.list(Product).date_hierarchy.choices == choices


def test_a_date_and_time_field_lists_its_dates_too(admin_ui, superuser, monkeypatch, db):
    monkeypatch.setattr(FeedAdmin, "date_hierarchy", "refreshed_at")
    for year in (2025, 2026):
        Feed.objects.create(
            source=f"{year}.csv",
            refreshed_at=datetime.datetime(year, 3, 17, 9, 30, tzinfo=datetime.timezone.utc),
        )
    admin_ui.login(superuser)

    hierarchy = admin_ui.list(Feed).date_hierarchy

    assert hierarchy.field == "refreshed_at"
    assert hierarchy.choices == ["2025", "2026"]


def test_records_without_a_date_leave_no_choices(
    admin_ui, superuser, products_released_on, release_date_hierarchy
):
    products_released_on(None, None)
    admin_ui.login(superuser)

    assert admin_ui.list(Product).date_hierarchy.choices == []


def test_an_empty_changelist_still_has_its_date_hierarchy(
    admin_ui, superuser, release_date_hierarchy, db
):
    admin_ui.login(superuser)

    hierarchy = admin_ui.list(Product).date_hierarchy

    assert hierarchy.field == "released_on"
    assert hierarchy.choices == []


def test_the_link_back_up_a_level_is_not_a_choice(
    admin_ui, superuser, products_released_on, release_date_hierarchy
):
    products_released_on(
        datetime.date(2025, 11, 4), datetime.date(2026, 1, 9), datetime.date(2026, 3, 17)
    )
    admin_ui.login(superuser)
    page = admin_ui.list(Product)

    click_date(page, "2026")

    assert page.date_hierarchy.choices == ["January 2026", "March 2026"]


def test_the_day_chosen_is_the_one_choice(
    admin_ui, superuser, products_released_on, release_date_hierarchy
):
    """Django draws the day without a link, as there is no level under it."""
    products_released_on(datetime.date(2026, 3, 3), datetime.date(2026, 3, 17))
    admin_ui.login(superuser)
    page = admin_ui.list(Product)

    click_date(page, "March 17")

    assert page.date_hierarchy.choices == ["March 17"]


def test_native_is_the_bar_of_date_links(
    admin_ui, superuser, products_released_on, release_date_hierarchy
):
    products_released_on(datetime.date(2025, 11, 4), datetime.date(2026, 3, 17))
    admin_ui.login(superuser)

    bar = admin_ui.list(Product).date_hierarchy.native

    assert isinstance(bar, Locator)
    assert bar.locator("a").all_text_contents() == ["2025", "2026"]


def test_a_page_that_did_not_open_has_no_date_hierarchy_to_read(
    admin_ui, product_adder, release_date_hierarchy
):
    admin_ui.login(product_adder)
    page = admin_ui.list(Product)

    with pytest.raises(LookupError, match="The page did not open"):
        _ = page.date_hierarchy


def test_a_date_hierarchy_held_after_the_browser_left_fails_at_once(
    admin_ui, left_for, superuser, products_released_on, release_date_hierarchy
):
    products_released_on(datetime.date(2026, 3, 17))
    admin_ui.login(superuser)
    page = admin_ui.list(Product)
    hierarchy = page.date_hierarchy

    page.native.goto(admin_ui.absolute(admin_ui.url.index()))

    for read in (lambda: hierarchy.choices, lambda: hierarchy.native):
        with pytest.raises(LookupError) as failure:
            read()
        assert str(failure.value) == left_for(admin_ui.url.index())


def test_a_held_date_hierarchy_reads_the_page_again(
    admin_ui, superuser, products_released_on, release_date_hierarchy
):
    products_released_on(datetime.date(2026, 3, 17))
    admin_ui.login(superuser)
    page = admin_ui.list(Product)
    hierarchy = page.date_hierarchy
    assert hierarchy.choices == ["March 17"]

    products_released_on(datetime.date(2025, 11, 4))
    with page.native.expect_navigation():
        page.native.reload()

    assert hierarchy.choices == ["2025", "2026"]
