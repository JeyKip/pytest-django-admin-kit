"""Admin pages after they have been opened: where the browser ended up, and whether
it got in.

The admin answers a page request in more ways than a status code shows. A user who
is not logged in or not staff is redirected to the login page. A staff user without
permission for a model is refused in place with a 403. A user who has permission but
asks for an object that does not exist is sent to the index with a message, and a
URL the admin does not serve is a 404. One resolver turns the requested path, the
final path and the status into ``works``, ``denied``, ``missing`` and ``redirected``,
so that reading is written once.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from enum import Enum
from typing import Any, Dict, TypeVar
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from django.apps import apps
from django.contrib.admin.views.main import ALL_VAR, PAGE_VAR
from django.db.models import Model
from django.urls import Resolver404, resolve
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import Locator, Page, Response

from . import matching
from ._html import class_suffix, stripped_text
from .actions import ChangelistActions
from .columns import ChangelistColumn, SortDirection, _sort_state, _sortable
from .errors import ValidationErrors
from .fields import Fields, Fieldset, FormField
from .filters import ChangelistFilters
from .inlines import Inline, Inlines
from .messages import Messages
from .normalize import integer
from .rendered import text_of
from .results import SubmissionResult
from .rows import NO_ACTIONS, Row
from .tools import PageTools
from .urls import model_admin

_M = TypeVar("_M", bound="ModelPage")

# What the admin answers a popup's save with: a page whose script updates the page the popup
# was opened from and closes the popup.
_POPUP_RESPONSE = "#django-admin-popup-response-constants"

_NOTHING = object()
"""What a source has for a field it says nothing about, which `None` cannot stand for."""


class PagePopulationMode(str, Enum):
    """Which of a form's fields ``FormPage.populate`` fills.

    A member is its own word, so ``PagePopulationMode.REQUIRED`` and ``"required"`` are
    the same thing to pass and the same thing to read in a failure.
    """

    REQUIRED = "required"
    OPTIONAL = "optional"
    ALL = "all"


class FormAction(str, Enum):
    """The actions the admin puts on every create and edit form, by the names they post.

    A member is the name itself, so it compares and hashes as that string and mixes with
    the name of an action a project adds: ``{FormAction.SAVE, "_approve"}``.
    """

    SAVE = "_save"
    SAVE_AND_CONTINUE = "_continue"
    SAVE_AND_ADD_ANOTHER = "_addanother"
    SAVE_AS_NEW = "_saveasnew"


class AdminPage:
    """One opened admin page."""

    # The page type the admin declares in the `body` class, or None for pages the
    # package does not model. The path and the status are usually enough to tell
    # whether the browser still shows this page. The class is needed when the admin
    # answers with a different page at the same URL and status 200: for example, a
    # project's `response_add` or `response_change` that renders a confirmation page
    # instead of redirecting, or the confirmation page of "Delete selected", which the
    # changelist's URL answers.
    _kind: str | None = None

    def __init__(
        self,
        page: Page,
        status_code: int,
        requested: str,
        tools: PageTools,
    ) -> None:
        self._page = page
        self._status_code = status_code
        self._requested = requested
        self._tools = tools
        self._landed()

    @property
    def native(self) -> Page:
        """The browser page, unwrapped, for anything the package does not model."""
        return self._page

    @property
    def status_code(self) -> int:
        """The status of the response the browser ended up on, after any redirects."""
        self._check()
        return self._status_code

    @property
    def destination(self) -> str:
        """The path the browser ended up on, comparable with ``admin_ui.url``.

        Query string and fragment are dropped, so a redirect to the login page compares
        equal to ``admin_ui.url.login()`` whatever ``next`` it carries.
        """
        self._check()
        return self._destination

    @property
    def redirected(self) -> bool:
        """Ended up somewhere other than the page asked for."""
        self._check()
        return self._redirected

    @property
    def works(self) -> bool:
        """Loaded where it was asked for."""
        self._check()
        return self._works

    @property
    def denied(self) -> bool:
        """Refused, whether by redirect to the login page or in place."""
        self._check()
        return self._status_code == 403 or self._destination == self._tools.urls.login()

    @property
    def missing(self) -> bool:
        """Not there: a URL the admin does not serve, or an object that does not exist.

        The admin reports a missing object to a user with permission by redirecting
        to the index with a message, so a redirect there is read as missing. A user
        without permission is refused before the object is looked up. The one other
        page that redirects to the index is the login page, when the user is already
        logged in; that is a plain redirect.
        """
        self._check()
        if self._status_code == 404:
            return True
        return (
            self._redirected
            and self._destination == self._tools.urls.index()
            and self._requested != self._tools.urls.login()
        )

    @property
    def title(self) -> str:
        """The title the admin renders for the page, or ``""`` when it renders none."""
        return stripped_text(self._shown().locator("#content h1").first)

    @property
    def subtitle(self) -> str:
        """The subtitle under the title, such as the object's name on a change page."""
        # The subtitle is the heading right after the title. The content area holds
        # other h2 elements, for filters and the like, but none next to the h1.
        return stripped_text(self._shown().locator("#content h1 + h2"))

    @property
    def messages(self) -> Messages:
        """The messages the page shows, in order, each with its level and its text.

        Unlike everything else on a page, they are read even when the page did not open
        where it was asked. A missing object is the case in point: the admin sends the user
        to the index with a warning, and Django shows a message only once.
        """
        self._check()
        return Messages(self._message_items)

    @property
    def _destination(self) -> str:
        return urlsplit(self._page.url).path

    @property
    def _redirected(self) -> bool:
        return self._destination != self._requested

    @property
    def _works(self) -> bool:
        return self._status_code == 200 and not self._redirected

    def _shown(self) -> Page:
        """The page, once it is known to be the one that was asked for.

        A page that did not open shows nothing to read, and reading it anyway would
        let a test pass for a user who never saw it.
        """
        self._check()
        if not self._works:
            raise LookupError(
                "The page did not open, so there is nothing to read from it. "
                f"Status {self._status_code}, at {self._destination}."
            )
        return self._page

    def _message_items(self) -> Locator:
        # `_check` and not `_shown`: the messages of a page that did not open are where the
        # admin says why, so they are read from wherever the page landed. A page the browser
        # has left still fails, so held messages never read the next page's.
        self._check()
        return self._page.locator("ul.messagelist > li")

    def _landed(self) -> None:
        """Remember where the browser is now, as the page this object stands for.

        A page that did not open, such as one refused with a redirect to the login page,
        stands for wherever the browser landed, so it can still say how it was refused.
        """
        self._path = self._destination
        self._of_kind = _is_kind(self._page, self._kind)

    def _still_shown(self) -> bool:
        """Whether the browser still shows this page: the same path and, if the page was
        of its type, still that type."""
        if self._destination != self._path:
            return False
        return not self._of_kind or _is_kind(self._page, self._kind)

    def _check(self) -> None:
        """Fail at once if the browser has moved on to another page.

        Every reader runs this first, and so does every object the page hands out, so
        nothing reads a page the browser no longer shows.
        """
        if not self._still_shown():
            raise LookupError(
                f"The browser no longer shows this page; it is at {self._destination}. "
                "Read the page it shows now, such as a submission's result.page."
            )

    def _submitted(self, response: Response | None) -> SubmissionResult:
        """The result of a submission from this page, given the response it ended on."""
        # A navigation of the page always comes with a response.
        assert response is not None
        redirected = response.request.redirected_from is not None
        if self._still_shown():
            # The browser loaded a new document here, so report its status.
            self._status_code = response.status
            return SubmissionResult(self, redirected, self._tools.urls)
        landed = _page_at(self._page, response.status, self._tools)
        return SubmissionResult(landed, redirected, self._tools.urls)


class IndexPage(AdminPage):
    """The admin index: which models it lists for the current user."""

    _kind = "dashboard"

    @property
    def apps(self) -> list[str]:
        """The apps the index shows, by the name shown, in the order shown.

        An app is shown only when the user may see at least one of its models.
        """
        return list(self._app_list)

    @property
    def models(self) -> list[type]:
        """The registered models the index shows, in the order shown.

        A model the user may not see is not on the page, so it is not here either.
        """
        return [model for models in self._app_list.values() for model in models]

    def models_for(self, app: str) -> list[type]:
        """The models the index shows under one app, named as ``apps`` names it."""
        try:
            return list(self._app_list[app])
        except KeyError:
            raise LookupError(
                f"The index shows no app named {app!r}. Shown: "
                f"{', '.join(repr(name) for name in self._app_list) or 'none'}."
            ) from None

    @property
    def _app_list(self) -> dict[str, list[type]]:
        """App name to the registered models under it, as the page shows them."""
        # Django renders the app list twice, the second time in the navigation
        # sidebar, so reading stays inside the content area. Each app is a `module`
        # block with an `app-<label>` class; each model a row with `model-<name>`,
        # which also leaves out the header row newer Django versions add. The names
        # are read from the class list rather than by a substring match because
        # Django 6.1 puts a class named `app-list` on the content area itself.
        app_list: dict[str, list[type]] = {}
        for app in self._shown().locator("#content-main div.module").all():
            # `text_content`, not `inner_text`: the admin's stylesheet upper-cases
            # captions, and the name is what the document says, not how it is drawn.
            name = stripped_text(app.locator("caption"))
            app_label = class_suffix(app, "app-")
            app_list[name] = [
                model
                for row in app.locator("tr[class*='model-']").all()
                if (model := self._registered_model(app_label, row)) is not None
            ]
        return app_list

    def _registered_model(self, app_label: str, row: Locator) -> type | None:
        # Matching the registry rather than the changelist link finds a model the
        # user may only add, which the admin lists without a link. A row that is no
        # registered model, which a third-party app may add, is left out.
        try:
            model = apps.get_model(app_label, class_suffix(row, "model-"))
        except LookupError:
            return None
        return model if self._tools.urls.site.is_registered(model) else None


class LoginPage(AdminPage):
    """The admin's login form, filled and submitted in separate steps."""

    _kind = "login"

    def fill(self, *, username: str | None = None, password: str | None = None) -> None:
        """Type into each input given, exactly as given, and leave the other one as it is.

        ``username`` is what the user model identifies users by, such as an email address
        on a model without a ``username`` field.
        """
        form = self._form
        # The admin's form names the identity input `username` whatever the user
        # model calls the field; only the value it expects follows the model.
        if username is not None:
            form.locator('input[name="username"]').fill(username)
        if password is not None:
            form.locator('input[name="password"]').fill(password)

    def submit(self) -> SubmissionResult:
        """Click the login button, and wait for the next page.

        The admin redirects after a login it accepts and shows the form again after one it
        refuses, so the result's page is then this same object, ready to fill again. The
        browser itself refuses to send a form with an empty input: the result is then no
        success, at once, on this same page.
        """
        form = self._form
        button = form.locator('input[type="submit"]')
        # A form or a button marked `novalidate` is sent whatever its inputs hold.
        sends = "b => b.form.noValidate || b.formNoValidate || b.form.checkValidity()"
        if not button.evaluate(sends):
            # The click still shows the browser's message, as a user would see it, but
            # nothing is sent, so no next page comes.
            button.click()
            return SubmissionResult(self, False, self._tools.urls)
        with self._page.expect_navigation() as navigation:
            button.click()
        return self._submitted(navigation.value)

    @property
    def errors(self) -> list[str]:
        """The notes the page shows above the form, in order, or ``[]`` when it shows none.

        A refused login shows why, the same way for a wrong password, an inactive user and a
        user who isn't staff. A form with field errors shows that it has them, and a user who
        is logged in but isn't staff is told so.
        """
        # The notes about the form come before the main content, and the note about who is
        # logged in comes inside it, so all of them are read from the content area.
        notes = self._shown().locator("#content p.errornote")
        return [text_of(note) for note in notes.all()]

    @property
    def field_errors(self) -> dict[str, list[str]]:
        """The errors the admin shows under each input that has any, by the input's name
        (``username`` or ``password``), in the order of the form.

        The browser's own message for an empty input is not one of them: the browser
        shows it, not the admin, and only as long as the input stays empty.
        """
        errors: dict[str, list[str]] = {}
        for row in self._form.locator(".form-row").all():
            items = row.locator("ul.errorlist > li").all()
            if items:
                # A row holds hidden inputs too, such as where to go after logging in.
                name = row.locator('input:not([type="hidden"])').first.get_attribute("name")
                # Django names every input it renders.
                assert name is not None
                errors[name] = [text_of(item) for item in items]
        return errors

    @property
    def _form(self) -> Locator:
        return self._shown().locator("#login-form")


class ModelPage(AdminPage):
    """An admin page about one model, which it keeps for what reads it.

    ``opener`` is the form page this one was opened from, for a page in a popup.
    """

    def __init__(
        self,
        page: Page,
        status_code: int,
        requested: str,
        tools: PageTools,
        model: type[Model],
        opener: FormPage | None = None,
    ) -> None:
        super().__init__(page, status_code, requested, tools)
        self._model = model
        self._opener = opener

    def _check(self) -> None:
        if self._opener is not None and self._page.is_closed():
            raise LookupError(
                "The popup is closed, so there is nothing to read from it. "
                "Read the page it was opened from."
            )
        super()._check()


class ChangelistPage(ModelPage):
    """A model's changelist: its columns, its rows, and how many records it reports."""

    _kind = "change-list"

    @property
    def headers(self) -> list[str]:
        """The column labels the page shows, in order.

        An empty changelist shows no table, so it has no headers either.
        """
        return [stripped_text(cell.locator("div.text")) for cell in self._header_cells]

    def has_header(self, label: str) -> bool:
        return label in self.headers

    @property
    def columns(self) -> list[str]:
        """The same columns by the names the admin is configured with, in the same order."""
        return [class_suffix(cell, "column-") for cell in self._header_cells]

    def has_column(self, name: str) -> bool:
        return name in self.columns

    def column(self, name: str) -> ChangelistColumn:
        """The column ``name`` names, as an object that reads its header.

        A name the page doesn't show among ``columns`` raises ``LookupError`` listing the ones
        it does. The column is found by its name each time it is used, so it keeps working after
        the page loads again.
        """
        columns = self.columns
        if name not in columns:
            raise LookupError(_no_column(name, columns))
        return ChangelistColumn(name, self._shown, self._follow)

    @property
    def sortable_columns(self) -> list[str]:
        """The names of the columns the user can sort by, in the order shown.

        This reads the page rather than ``ModelAdmin.sortable_by``, so it follows
        ``get_sortable_by()``, and a method column counts when it has an ordering. An empty
        changelist shows no table, so it has none.
        """
        return [class_suffix(cell, "column-") for cell in self._header_cells if _sortable(cell)]

    @property
    def sorted_columns(self) -> list[str]:
        """The names of the columns the headers show sorted, in priority order, with ``-`` in
        front of a descending one, such as ``["-price", "name"]``.

        These are the marks Django puts on the headers. Without a sort in the URL, it marks the
        columns of the admin's default ordering it can match to a column, and never the ``-pk``
        it adds last, so the rows show the real order. An empty changelist shows no table, so it
        has none.
        """
        # One pass over the header cells rather than a `column()` per name: each column finds its
        # cell again for every attribute, which made this about seven times slower.
        marked = []
        for cell in self._header_cells:
            state = _sort_state(cell)
            if state is not None:
                direction, priority = state
                sign = "-" if direction is SortDirection.DESCENDING else ""
                marked.append((priority, sign + class_suffix(cell, "column-")))
        return [name for _, name in sorted(marked)]

    def sort(self, *columns: str) -> None:
        """Sort the changelist by exactly ``columns``, the first one first, as
        ``sort("-price", "name")``.

        A name is one of ``columns``, with ``-`` in front for a descending sort, as
        ``sorted_columns`` lists them, so ``sort(*saved)`` restores a sort read from it. A column
        sorted before and left out is no longer sorted, and ``sort()`` sorts by none, which
        orders the records as ``ChangelistColumn.remove_from_sort`` says. To add one column in
        front of the current sort instead, use ``column(name).make_primary_sort()``.

        This clicks the headers' controls as a user would, and nothing when the headers already
        show that sort. This same page then reads the results, and a search and filters stay
        applied. A name that isn't a column, or names a column the user can't sort by, raises
        ``LookupError``, and a column given twice raises ``ValueError``, before anything is
        clicked. If the admin sends the browser elsewhere, such as to the login page after the
        session ended, the page stands for where it landed and reports it as ``denied`` or
        ``redirected``.
        """
        wanted = self._sort_order(columns)
        names = {name for name, _ in wanted}
        shown = [_sorted_column(column) for column in self.sorted_columns]
        for name, _ in shown:
            if name not in names:
                self.column(name).remove_from_sort()
                if not self._works:
                    return
        kept = dict(column for column in shown if column[0] in names)
        moved = _columns_to_move([name for name, _ in wanted], list(kept))
        # The columns the headers already end with, in that order, keep their place, and the
        # arrow flips one sorted the other way.
        for name, direction in wanted[moved:]:
            if kept[name] is not direction:
                self.column(name).set_sort_direction(direction)
                if not self._works:
                    return
        # Each column made primary pushes the earlier ones down, so the others are clicked from
        # the least important.
        for name, direction in reversed(wanted[:moved]):
            self.column(name).make_primary_sort(direction)
            if not self._works:
                return

    def _sort_order(self, columns: tuple[str, ...]) -> list[tuple[str, SortDirection]]:
        """``columns`` as names and directions, once each is known to be a column the user can
        sort by, given once."""
        names = self.columns
        sortable = self.sortable_columns
        order: list[tuple[str, SortDirection]] = []
        for column in columns:
            name, direction = _sorted_column(column)
            if name not in names:
                raise LookupError(_no_column(name, names))
            if name not in sortable:
                listed = (
                    f"Sortable columns: {', '.join(repr(each) for each in sortable)}."
                    if sortable
                    else "No column can be sorted."
                )
                raise LookupError(f"The column {name!r} cannot be sorted. {listed}")
            if any(name == seen for seen, _ in order):
                raise ValueError(f"The column {name!r} is given more than once.")
            order.append((name, direction))
        return order

    @property
    def rows(self) -> list[Row]:
        """The rows of the page shown, in order.

        An empty changelist shows no table, so it has no rows either.
        """
        columns = self.columns
        elements = self._shown().locator("#result_list tbody tr").all()
        return [
            Row(
                element,
                index,
                columns=columns,
                model=self._model,
                urls=self._tools.urls,
                check=self._check,
                normalizers=self._tools.normalizers,
                popup=None if self._opener is None else self._page,
            )
            for index, element in enumerate(elements)
        ]

    def contains(self, pattern: Any) -> bool:
        """Whether some row matches ``pattern``, a cell pattern per column in order,
        or ``ANY_ROW``.

        Returns ``True``; when no row matches, raises ``AssertionError`` showing the
        pattern and every row the changelist has.
        """
        __tracebackhide__ = True
        return matching.contains(pattern, self.rows)

    def match(self, patterns: Any) -> bool:
        """Whether the changelist is exactly ``patterns``: as many rows as patterns, in a
        list or tuple, each row matching the pattern at its position; ``ANY_ROW`` holds
        a position.

        Returns ``True``; otherwise raises ``AssertionError`` showing the patterns, what
        went wrong and every row the changelist has.
        """
        __tracebackhide__ = True
        return matching.match(patterns, self.rows)

    @property
    def _header_cells(self) -> list[Locator]:
        # The checkbox Django adds for actions is a column only for users who have an
        # action to run, and it has no label, so it is not one here. The label is read
        # from `div.text` because the cell also holds sorting controls.
        return self._shown().locator("#result_list thead th:not(.action-checkbox-column)").all()

    @property
    def count(self) -> int:
        """The number of records the changelist reports, across all of its pages."""
        return integer(self._count_line.group("number"))

    @property
    def summary(self) -> str:
        """The count as the page words it, such as ``"3 products"``."""
        return self._count_line.group(0)

    @property
    def empty(self) -> bool:
        """Reports no records at all."""
        return self.count == 0

    @property
    def page_number(self) -> int:
        """The page of the changelist shown, counting from 1.

        This is the page the paginator marks current. A changelist that fits on one page shows
        no page links, so it reads ``1``, and so does an empty one.
        """
        # The current page is a `span.this-page` up to Django 5.2, and a link marked
        # `aria-current` from 6.0.
        current = self._paginator.locator('.this-page, [aria-current="page"]')
        return integer(stripped_text(current)) if current.count() else 1

    @property
    def page_count(self) -> int:
        """How many pages the changelist has, ``1`` when it shows no page links.

        This is the highest number the paginator shows. Django leaves out the numbers far from
        the current page, but always shows the last one.
        """
        # Every number is a link but the current page up to 5.2. The ellipsis between them is
        # loose text up to 5.2 and a list item without a link from 6.0, so it is never read.
        numbers = self._paginator.locator(".this-page, a:not(.showall)").all_text_contents()
        return max((integer(number) for number in numbers), default=1)

    def go_to_page(self, number: int) -> None:
        """Show page ``number`` of the changelist, counting from 1.

        This clicks the page's link. Django leaves out the numbers far from the current page,
        so for one it doesn't show, this opens the address of a page link it drew with only the
        page number changed. Either way the page loads once, and not at all for the page shown.
        This same page then reads the results, and a search, filters and a sort stay applied.

        A number that isn't an ``int`` raises ``TypeError``, and one that isn't among the pages
        raises ``LookupError``, before anything is clicked. While ``shows_all``, the only page is
        1. If the admin sends the browser elsewhere, such as to the login page after the session
        ended, the page stands for where it landed and reports it as ``denied`` or
        ``redirected``.
        """
        # A bool is an int, but `True` taken as page 1 would hide a mistake.
        if isinstance(number, bool) or not isinstance(number, int):
            raise TypeError(f"A page number is an int, not {type(number).__name__}.")
        count = self.page_count
        if not 1 <= number <= count:
            if self.shows_all:
                raise LookupError(
                    f"The changelist shows all of its records on one page, so there is no page "
                    f"{number}."
                )
            pages = "1 page" if count == 1 else f"{count} pages"
            raise LookupError(f"The changelist has {pages}, so there is no page {number}.")
        if number == self.page_number:
            return
        links = self._page_links
        shown = [integer(text) for text in links.all_text_contents()]
        if number in shown:
            self._follow(links.nth(shown.index(number)))
        else:
            self._visit(_with_page(self._page.url, links.first.get_attribute("href") or "", number))

    @property
    def can_show_all(self) -> bool:
        """Whether the changelist offers "Show all".

        Django draws it while the records span several pages and number no more than the admin's
        ``list_max_show_all``, 200 unless it says otherwise.
        """
        return self._show_all_link.count() > 0

    @property
    def shows_all(self) -> bool:
        """Whether the changelist shows all of its records on one page, after "Show all".

        The page has no mark for it, and looks like a changelist that fits on one page, so this
        reads the address: it asks for all records, and the paginator draws no page links, which
        it would if there were too many to show.
        """
        query = parse_qsl(urlsplit(self._shown().url).query, keep_blank_values=True)
        return any(name == ALL_VAR for name, _ in query) and not self._page_links.count()

    def show_all(self) -> None:
        """Show all of the changelist's records on one page, by clicking "Show all".

        This same page then reads the results, so ``rows`` are all of them, and a search, filters
        and a sort stay applied and keep showing all. It does nothing when ``shows_all``, and the
        page isn't loaded again. A changelist that doesn't offer "Show all", because it fits on
        one page or has more records than the admin's ``list_max_show_all``, raises
        ``LookupError``, and nothing is clicked. If the admin sends the browser elsewhere, such as
        to the login page after the session ended, the page stands for where it landed and
        reports it as ``denied`` or ``redirected``.
        """
        if self.shows_all:
            return
        link = self._show_all_link
        if not link.count():
            raise LookupError("The changelist doesn't offer to show all of its records.")
        self._follow(link)

    @property
    def _show_all_link(self) -> Locator:
        return self._paginator.locator("a.showall")

    @property
    def _paginator(self) -> Locator:
        return self._shown().locator("#changelist .paginator")

    @property
    def _page_links(self) -> Locator:
        # From Django 6.0 the current page is a link too, to `href=""`, so it is left out.
        return self._paginator.locator('a:not(.showall):not([aria-current="page"])')

    @property
    def _count_line(self) -> re.Match[str]:
        # The count is the paginator's own text. Page links, "Show all" and, from
        # Django 6.0, a heading for screen readers are all inside child elements, so
        # only the element's direct text nodes are read.
        text = self._paginator.evaluate(
            "el => Array.from(el.childNodes)"
            ".filter(node => node.nodeType === Node.TEXT_NODE)"
            ".map(node => node.textContent).join(' ')"
        )
        # The number may carry grouping characters when the project localizes it,
        # which is why the name is required to start with something other than a
        # digit.
        match = re.search(r"(?P<number>\d[\d,.\s]*?)\s+[^\d\s].*", " ".join(str(text).split()))
        assert match is not None, f"unexpected paginator text {text!r}"
        return match

    @property
    def can_search(self) -> bool:
        """Whether the changelist has a search box.

        The admin draws one only when it has search fields for this request. This reads the
        page rather than ``ModelAdmin.search_fields``, so it also follows
        ``get_search_fields()`` and a project's own template.
        """
        return self._search_box.count() > 0

    def search(self, term: str) -> None:
        """Type ``term`` into the search box, click the button, and wait for the results.

        This same page then reads the results, so ``count``, ``summary``, ``rows`` and the rest
        describe what the search found. A search keeps any filters applied, and an empty term
        clears the search. If the page has no search box, nothing is clicked and ``LookupError``
        says so.

        The page stands for wherever the browser ended up. If the admin sends it elsewhere, such
        as to the login page after the session ended, the page reports that as ``denied`` or
        ``redirected``.
        """
        box = self._search_box
        if not box.count():
            raise LookupError("The page offers no search.")
        box.fill(term)
        self._follow(self._search_form.locator('input[type="submit"]'))

    @property
    def search_term(self) -> str:
        """The term the search box shows, exactly as it shows it, or ``""`` without a box."""
        box = self._search_box
        return box.input_value() if box.count() else ""

    @property
    def _search_box(self) -> Locator:
        return self._search_form.locator("#searchbar")

    @property
    def _search_form(self) -> Locator:
        return self._shown().locator("#changelist-search")

    @property
    def can_filter(self) -> bool:
        """Whether the changelist offers any filter in its sidebar.

        This reads the page rather than ``ModelAdmin.list_filter``, so it follows
        ``get_list_filter()``, and a filter the admin leaves out because it has nothing to
        offer doesn't count.
        """
        return bool(self.filters)

    @property
    def filters(self) -> ChangelistFilters:
        """The filters the changelist offers, by the field they filter, in the order shown.

        A field usually has one filter. The filters are read from the page again whenever they
        are used.
        """
        # A page that did not open fails here rather than at the first use of what it hands out.
        self._shown()
        return ChangelistFilters(self._shown, self._model, self._follow)

    @property
    def actions(self) -> ChangelistActions:
        """The actions the changelist offers, by name, in the order its action bar lists them.

        It is empty when the page draws no action bar, as for a user allowed no action. The
        actions are read from the page again whenever they are used.
        """
        # A page that did not open fails here rather than at the first use of what it hands out.
        self._shown()
        return ChangelistActions(self._shown, self._run_action)

    def select_all(self) -> None:
        """Select every row on the page through the checkbox over them, which loads nothing.

        Nothing changes when every row is already selected. A changelist that offers no actions
        has no checkboxes, so this raises ``LookupError``.
        """
        self._action_toggle().check()

    def deselect_all(self) -> None:
        """Deselect every row on the page, which loads nothing.

        Nothing changes when no row is selected. A changelist that offers no actions has no
        checkboxes, so this raises ``LookupError``.
        """
        # The admin's script shows the toggle checked only while every row is, so it is checked
        # first, and unchecking it then clears every row in one click, where unchecking the rows
        # one by one takes a click each.
        toggle = self._action_toggle()
        toggle.check()
        toggle.uncheck()

    def select_across_pages(self) -> None:
        """Select every record the changelist lists, on every page, which loads nothing.

        This selects every row on the page, then clicks the admin's "Select all N", so an action
        then runs on every record that the search and the filters let through. Nothing changes
        when the page already selects across pages. Deselecting a row, or every row, selects
        only the rows checked again.

        Django offers this only while the records span several pages and the admin shows its
        selection counter, so otherwise this raises ``LookupError``, and nothing is clicked. A
        changelist that offers no actions raises it too.
        """
        self._action_toggle()
        if self.selects_across_pages:
            return
        # The admin draws the link hidden, and shows it once every row is selected. It draws
        # none when every record is on the page or `actions_selection_counter` is off.
        link = self._shown().locator("div.actions span.question a")
        if not link.count():
            raise LookupError(
                "The changelist doesn't offer to select its records across pages: it shows "
                "every record on this page, or its admin turns off the selection counter."
            )
        self.select_all()
        link.first.click()

    @property
    def selects_across_pages(self) -> bool:
        """Whether the page selects every record across the pages, as ``select_across_pages``
        does; ``False`` on a changelist that offers no actions."""
        field = self._shown().locator("div.actions input.select-across")
        return field.count() > 0 and field.first.input_value() == "1"

    def _run_action(self, name: str) -> AdminPage:
        """Choose the action ``name`` in the first action bar, click that bar's button, and
        return the page the browser shows after it: this object when it is still the
        changelist, and a new one otherwise."""
        bar = self._shown().locator("div.actions").first
        bar.locator('select[name="action"]').select_option(name)
        # The admin tells the bars apart by the button's value, so the first bar's button
        # runs the action chosen in the first bar's select.
        with self._page.expect_navigation() as navigation:
            bar.locator('button[name="index"]').click()
        return self._submitted(navigation.value).page

    def _action_toggle(self) -> Locator:
        """The checkbox over the rows that selects them all, or ``LookupError`` when the
        changelist offers no actions."""
        toggle = self._shown().locator("#action-toggle")
        if not toggle.count():
            raise LookupError(NO_ACTIONS)
        return toggle

    def _follow(self, element: Locator) -> bool:
        """Click ``element`` and wait for the page it leads to, which this page then stands
        for, wherever the admin sent the browser.

        Returns whether the page opened, so a step of several clicks stops at one the admin
        refused, such as after the session ended.
        """
        with self._page.expect_navigation() as navigation:
            element.click()
        return self._arrived(navigation.value)

    def _visit(self, url: str) -> bool:
        """Open ``url`` in the browser page, which this page then stands for, as ``_follow``
        does for a click."""
        return self._arrived(self._page.goto(url))

    def _arrived(self, response: Response | None) -> bool:
        # A navigation of the page always comes with a response.
        assert response is not None
        self._status_code = response.status
        self._landed()
        return self._works


class FormPage(ModelPage):
    """An admin page with the model's form on it: which fields the form shows."""

    _kind = "change-form"

    @property
    def fields(self) -> Fields:
        """The fields the form shows, by name, in the order the admin presents them.

        A field the admin renders hidden is not shown to the user, so it is not here
        either; the browser posts it with the form all the same.
        """
        fields = Fields()
        for fieldset in self.fieldsets:
            fields.update(fieldset.fields)
        return fields

    @property
    def fieldsets(self) -> list[Fieldset]:
        """The fieldsets the form draws its fields in, in order.

        A form whose admin sets no ``fieldsets`` has one, without a name.
        """
        # The form's own fieldsets are direct children of the form's one div, which
        # leaves out the inline formsets next to them.
        page = self._shown()
        # The admin says which language it rendered the page in, and the fields need
        # it to know what the form put after each label.
        language = page.locator("html").get_attribute("lang") or ""
        admin = model_admin(self._tools.urls.site, self._model)
        return [
            Fieldset(
                element,
                language=language,
                check=self._check,
                normalizers=self._tools.normalizers,
                model_admin=admin,
                widgets=self._tools.widgets,
                page=self,
            )
            for element in page.locator("form > div > fieldset.module").all()
        ]

    @property
    def inlines(self) -> Inlines:
        """The inlines the form draws under its own fields, by the prefix their formsets
        post, in the order the admin shows them. A form without inlines has none.
        """
        page = self._shown()
        language = page.locator("html").get_attribute("lang") or ""
        admin = model_admin(self._tools.urls.site, self._model)
        inlines = Inlines()
        # Each inline is a group the admin gives the id "<prefix>-group".
        for element in page.locator("#content-main form div.inline-group").all():
            prefix = (element.get_attribute("id") or "")[: -len("-group")]
            inlines[prefix] = Inline(
                element,
                prefix,
                parent_admin=admin,
                language=language,
                check=self._check,
                normalizers=self._tools.normalizers,
                widgets=self._tools.widgets,
                page=self,
            )
        return inlines

    @property
    def required_fields(self) -> set[str]:
        """The names of the fields the form requires."""
        return {name for name, field in self.fields.items() if field.required}

    @property
    def optional_fields(self) -> set[str]:
        """The names of the fields the user may fill or leave alone.

        A field the user may only read is in neither set: there is nothing to fill.
        """
        return {
            name for name, field in self.fields.items() if field.editable and not field.required
        }

    @property
    def readonly_fields(self) -> set[str]:
        """The names of the fields the user may only read.

        They follow what the admin renders rather than ``ModelAdmin.readonly_fields``, so
        for a user who may only view, every field is here.
        """
        return {name for name, field in self.fields.items() if not field.editable}

    @property
    def editable_fields(self) -> set[str]:
        """The names of the fields with a control to fill: the required and the optional
        ones together."""
        return {name for name, field in self.fields.items() if field.editable}

    @property
    def errors(self) -> ValidationErrors:
        """The validation errors the form shows; none until the admin rejects it."""
        self._shown()
        return ValidationErrors(
            lambda: self._shown().locator("#content-main form"), lambda: self.fields
        )

    @property
    def actions(self) -> set[str]:
        """The names of the actions the form offers: what each of its buttons posts.

        The names are the buttons' own, as the admin's view checks for them, so the admin's
        are ``"_save"`` and the like, also found in ``FormAction``, and a project's are what
        its template writes. A link submits nothing, so the delete link is not an action,
        and neither is the "Close" link shown to a user who may not save.
        """
        # A button without a name cannot be told apart by the view, so it is no action.
        buttons = self._submit_row.locator(
            'input[type="submit"][name], button[type="submit"][name], button:not([type])[name]'
        )
        return {str(button.get_attribute("name")) for button in buttons.all()}

    def has_action(self, name: str) -> bool:
        return name in self.actions

    @property
    def can_save(self) -> bool:
        return self.has_action(FormAction.SAVE)

    @property
    def can_save_and_continue(self) -> bool:
        return self.has_action(FormAction.SAVE_AND_CONTINUE)

    @property
    def can_save_and_add_another(self) -> bool:
        return self.has_action(FormAction.SAVE_AND_ADD_ANOTHER)

    @property
    def can_save_as_new(self) -> bool:
        return self.has_action(FormAction.SAVE_AS_NEW)

    @property
    def can_delete(self) -> bool:
        """Whether the form links to the page that deletes its object."""
        return self._submit_row.locator("a.deletelink").count() > 0

    @property
    def _submit_row(self) -> Locator:
        # An admin with `save_on_top` draws the same row above the form as well.
        return self._shown().locator("#content-main form .submit-row").first

    def populate(
        self,
        source: Any = None,
        mode: PagePopulationMode = PagePopulationMode.ALL,
        /,
        **values: Any,
    ) -> None:
        """Fill the form from ``source``, from ``values``, or from both.

        ``source`` is a dictionary read by field name, or any object read by attribute:
        a model instance, a namespace, or something the project wrote. A keyword adds a
        field the source lacks or overrides what it holds for one, so a test states the
        value it cares about next to the data it reuses. A field neither names is left
        as the page rendered it, and a name the form does not have fills nothing.

        ``mode`` narrows which fields are filled to the ones the form requires or to
        the ones it leaves to the user, so one set of data serves a test about either.
        Whatever the mode, the source is not checked against it: what it says about a
        field outside the mode is simply not used.

        The form decides what may be filled, not the source: the fields are filled in
        the order the form shows them, and a field the user may only read is passed
        over, as is one the admin renders hidden.
        """
        wanted = PagePopulationMode(mode)
        for name, field in self.fields.items():
            if not _within(wanted, field):
                continue
            value = values[name] if name in values else _value_of(source, name)
            if value is not _NOTHING:
                field.fill(value)

    def submit(self, action: str) -> SubmissionResult:
        """Click the button that posts ``action``, and wait for the next page.

        ``action`` is the button's ``name``, or a ``FormAction``. If the page has no such
        button, nothing is clicked and ``LookupError`` lists the actions it has.

        The result's page is this same object if the browser stayed on this page, for
        example when the admin rejects the form and shows it again. In a popup the admin
        closes after a save, it is the page the popup was opened from.
        """
        # Use the plain name, so an error shows "_save" rather than the enum member.
        name = action.value if isinstance(action, FormAction) else action
        # Read the actions once, for both the check and the error message.
        offered = self.actions
        if name not in offered:
            raise LookupError(
                f"The page offers no action {name!r}. Actions: "
                f"{', '.join(repr(each) for each in sorted(offered)) or 'none'}."
            )
        button = self._submit_row.locator(f'[name="{name}"]').first
        response = None
        try:
            with self._page.expect_navigation() as navigation:
                button.click()
            response = navigation.value
            # After a successful save, a new small page loads in the popup window. Its
            # script closes the popup. If the new page has loaded and the popup is still
            # open, wait until the popup closes. The page that opened the popup does not
            # reload.
            if (
                self._opener is not None
                and self._page.locator(_POPUP_RESPONSE).count()
                and not self._page.is_closed()
            ):
                self._page.wait_for_event("close")
        except BrowserError:
            # Usually the popup closes before the new page in it has loaded. Playwright then
            # raises an error, but the save was successful. Any other error is a real one.
            if self._opener is None or not self._page.is_closed():
                raise
        if self._opener is not None and self._page.is_closed():
            return SubmissionResult(self._opener, False, self._tools.urls, success=True)
        return self._submitted(response)

    def _open_popup(self, link: Locator, page_class: type[_M]) -> _M:
        """Click ``link``, which opens a page in a popup, and return the popup's page.

        It comes back as opening it directly would give it, so it can say how it was
        refused.
        """
        # The link carries the popup's parameters in its query; the page is its path.
        path = urlsplit(link.get_attribute("href") or "").path
        found = _model_view(resolve(path).url_name or "", self._tools)
        # The admin draws these links to the pages of registered models only.
        assert found is not None
        model, _ = found
        # The popup's own events start after its page was answered, so its response is
        # heard from the browsing context.
        responses: list[Response] = []

        def note(response: Response) -> None:
            responses.append(response)

        context = self._page.context
        context.on("response", note)
        try:
            with self._page.expect_popup() as popup:
                link.click()
            window = popup.value
            window.wait_for_load_state()
        finally:
            context.remove_listener("response", note)
        status_code = next(each.status for each in responses if each.url == window.url)
        return page_class(window, status_code, path, self._tools, model, opener=self)

    def save(self) -> SubmissionResult:
        return self.submit(FormAction.SAVE)

    def save_and_continue(self) -> SubmissionResult:
        return self.submit(FormAction.SAVE_AND_CONTINUE)

    def save_and_add_another(self) -> SubmissionResult:
        return self.submit(FormAction.SAVE_AND_ADD_ANOTHER)


class CreatePage(FormPage):
    """The page that adds a new instance of a model."""


class EditPage(FormPage):
    """The change page of one instance, read only for a user who may only view it."""

    # Both of these need an object that already exists, so the admin offers them on an
    # edit page and never on a create page.
    def save_as_new(self) -> SubmissionResult:
        return self.submit(FormAction.SAVE_AS_NEW)

    def delete(self) -> DeletePage:
        """Follow the delete link to the page that asks to confirm the deletion.

        Deleting takes two steps in the admin, and this is the first: nothing is deleted
        until ``confirm_deleting`` on the returned page. The link submits nothing, so the
        confirmation page comes back on its own, as opening it directly would give it. If
        the page has no delete link, nothing is clicked and ``LookupError`` says so.
        """
        link = self._submit_row.locator("a.deletelink")
        if not link.count():
            raise LookupError("The page offers no delete link.")
        # The link may carry the changelist's filters in its query; the page is its path.
        path = urlsplit(link.get_attribute("href") or "").path
        with self._page.expect_navigation() as navigation:
            link.click()
        response = navigation.value
        # A navigation of the page always comes with a response.
        assert response is not None
        return DeletePage(self._page, response.status, path, self._tools, self._model)


class DeletePage(ModelPage):
    """The page that asks whether to delete one instance, or the rows selected on a changelist,
    which "Delete selected" leads to.

    Django draws both alike, so both read the same way. The one for the rows is at the
    changelist's own URL, since Django answers the action with it without a redirect, and its
    ``deletions`` list every object selected in turn, each followed by what it takes with it.
    """

    _kind = "delete-confirmation"

    @property
    def can_confirm_deleting(self) -> bool:
        """Whether the page lets the user confirm the deletion.

        The admin offers no confirmation when deleting the object would also delete
        objects that are protected, or that the user may not delete; the page then lists
        them instead.
        """
        return self._confirm_button.count() > 0

    @property
    def deletions(self) -> list[str]:
        """What the deletion will remove, as the page lists it: each object, then every related
        object it takes with it, in the order shown.

        Each entry is the text the page shows, such as ``"Product: Widget"``, whether or not
        the admin links it. The page draws the list nested; it is read top to bottom. A page
        that cannot be confirmed removes nothing, so it has none. On Django 6.1, an admin
        that sets ``delete_confirmation_max_display`` shows only part of the list, ending in
        an entry such as "…and 2 more objects.", which is read as shown too.
        """
        # The lists of what is removed, one per object deleted, follow their heading, which
        # follows the summary's list. The lists a page shows when it cannot be confirmed follow
        # the opening sentence, and before Django 4.2 none of the lists has an id to tell them
        # apart.
        items = self._shown().locator("#content > ul + h2 ~ ul li").all()
        return [_own_text(item) for item in items]

    @property
    def intro(self) -> str:
        """The sentence the page starts with, as shown, or ``""`` when it has none.

        It asks to confirm the deletion, or says why the page cannot. Its wording depends on
        which, on the language, and on the Django version: 6.0 changed its quote marks.
        """
        sentence = self._shown().locator("#content > p").first
        return text_of(sentence) if sentence.count() else ""

    @property
    def blockers(self) -> list[str]:
        """What keeps the deletion from being confirmed, as the page lists it in place of the
        deletions: the objects that protect this one, such as ``"Product: Widget"``, or the
        kinds of object it would take with it that the user may not delete, such as
        ``"product"``.

        The page draws both lists alike, so they are one list here; ``intro`` says which it is.
        When both apply, the admin lists only the kinds. A page that can be confirmed has none.
        Django gathers both lists without an order, so several entries come in the admin's.
        """
        # The list follows the opening sentence. On a page that can be confirmed, the
        # summary's heading follows it instead.
        items = self._shown().locator("#content > p + ul > li").all()
        return [text_of(item) for item in items]

    @property
    def deletion_counts(self) -> DeletionCounts:
        """How many objects of each model the deletion will remove, as the page's "Summary"
        counts them, such as ``{"Products": 1, "Reviews": 2}``.

        The keys are the labels the page shows, in the order shown; the page names a model by
        nothing else. A model the deletion removes none of is not counted, so it is not a key.
        A page that cannot be confirmed removes nothing, so it counts nothing. The counts stay
        whole when Django 6.1 shows only part of the deletions.
        """
        # The summary's list follows its heading, which follows the opening sentence. A page
        # that cannot be confirmed has a list right after the sentence, and no heading.
        counts = DeletionCounts()
        for item in self._shown().locator("#content > p + h2 + ul > li").all():
            label, _, count = text_of(item).rpartition(": ")
            counts[label] = integer(count)
        return counts

    def confirm_deleting(self) -> SubmissionResult:
        """Click "Yes, I'm sure", and wait for the next page.

        If the page offers no confirmation, nothing is clicked and ``LookupError`` says
        so.
        """
        button = self._confirm_button
        if not button.count():
            raise LookupError("The page offers no way to confirm the deletion.")
        with self._page.expect_navigation() as navigation:
            button.click()
        return self._submitted(navigation.value)

    @property
    def _confirm_button(self) -> Locator:
        return self._shown().locator('#content form input[type="submit"]')


class DeletionCounts(Dict[str, int]):
    """How many objects of each model a deletion removes, by the label the page shows.

    A plain dict, so membership, ``set()`` and ``list()`` are what they always are; only a
    miss says more than a bare ``KeyError`` would.
    """

    def __missing__(self, key: str) -> int:
        raise KeyError(
            f"The page counts no model {key!r}. Models: "
            f"{', '.join(repr(label) for label in self) or 'none'}."
        )


# The page classes each admin view of a model can show, by the end of the view's URL name, in
# the order they are tried. The changelist's URL also answers "Delete selected" with a delete
# confirmation, whose `body` carries the single delete page's class.
_MODEL_PAGES: dict[str, tuple[type[ModelPage], ...]] = {
    "changelist": (ChangelistPage, DeletePage),
    "add": (CreatePage,),
    "change": (EditPage,),
    "delete": (DeletePage,),
}


def _page_at(page: Page, status_code: int, tools: PageTools) -> AdminPage:
    """A page object for the page the browser is on.

    The class comes from the URL, and is used only if the page's ``body`` class confirms
    it; otherwise the result is a plain ``AdminPage``. The page counts as requested at its
    current path, so it reads like a page the test opened directly.
    """
    path = urlsplit(page.url).path
    try:
        match = resolve(path)
    except Resolver404:
        return AdminPage(page, status_code, path, tools)
    # A view added to the admin without a name has no URL name.
    url_name = match.url_name or ""
    if match.namespace != tools.urls.site.name:
        return AdminPage(page, status_code, path, tools)
    # A view can render a different page at its own URL, so the URL alone is not trusted.
    if url_name == "index" and _is_kind(page, IndexPage._kind):
        return IndexPage(page, status_code, path, tools)
    if url_name == "login" and _is_kind(page, LoginPage._kind):
        return LoginPage(page, status_code, path, tools)
    found = _model_view(url_name, tools)
    if found is not None:
        model, view = found
        for page_class in _MODEL_PAGES[view]:
            if _is_kind(page, page_class._kind):
                return page_class(page, status_code, path, tools, model)
    return AdminPage(page, status_code, path, tools)


def _model_view(url_name: str, tools: PageTools) -> tuple[type[Model], str] | None:
    """The registered model and the view of it, a key of ``_MODEL_PAGES``, that the admin
    URL named ``url_name`` leads to, or ``None`` when it leads to no such view."""
    # Find the model by the full prefix of its URL names, such as "shop_product_",
    # because an app label may itself contain underscores.
    for model in apps.get_models():
        prefix = f"{model._meta.app_label}_{model._meta.model_name}_"
        view = url_name[len(prefix) :]
        if (
            url_name.startswith(prefix)
            and view in _MODEL_PAGES
            and tools.urls.site.is_registered(model)
        ):
            return model, view
    return None


def _is_kind(page: Page, kind: str | None) -> bool:
    """Whether ``page`` has the page type ``kind`` in its ``body`` class. ``None``
    matches any page."""
    if kind is None:
        return True
    return kind in (page.locator("body").get_attribute("class") or "").split()


def _within(mode: PagePopulationMode, field: FormField) -> bool:
    """Whether ``mode`` covers ``field``, which must have something to fill at all."""
    if not field.editable:
        return False
    if mode is PagePopulationMode.REQUIRED:
        return field.required
    if mode is PagePopulationMode.OPTIONAL:
        return not field.required
    return True


def _value_of(source: Any, name: str) -> Any:
    """What ``source`` holds for the field named ``name``, or ``_NOTHING``.

    A dictionary is read by key and anything else by attribute, so a model instance, a
    namespace and a project's own object are all sources, and only the form's own field
    names are ever asked for.
    """
    if source is None:
        return _NOTHING
    if isinstance(source, Mapping):
        return source.get(name, _NOTHING)
    # A many-to-many field holds the related objects, which an unsaved instance has none
    # of yet: Django refuses to look them up until it has a primary key.
    if isinstance(source, Model) and name in {f.name for f in source._meta.many_to_many}:
        return _NOTHING if source.pk is None else list(getattr(source, name).all())
    return getattr(source, name, _NOTHING)


def _own_text(item: Locator) -> str:
    """The text of a list entry without the entries nested in it, whitespace collapsed."""
    text = item.evaluate(
        "el => Array.from(el.childNodes)"
        ".filter(node => node.nodeName !== 'UL')"
        ".map(node => node.textContent).join('')"
    )
    return " ".join(str(text).split())


def _no_column(name: str, columns: list[str]) -> str:
    """What to say when the changelist shows no column ``name``, listing the ones it does."""
    shown = (
        f"Columns: {', '.join(repr(column) for column in columns)}."
        if columns
        else "The changelist shows no columns."
    )
    return f"No column named {name!r} here. {shown}"


def _sorted_column(column: str) -> tuple[str, SortDirection]:
    """A name as ``sorted_columns`` lists it, such as ``"-price"``, split into the column's
    name and its direction."""
    if column.startswith("-"):
        return column[1:], SortDirection.DESCENDING
    return column, SortDirection.ASCENDING


def _columns_to_move(wanted: list[str], kept: list[str]) -> int:
    """How many of the ``wanted`` columns, from the first, have to be made primary for the
    headers to show them in that order, when they show ``kept`` sorted now.

    The columns after those keep their place, so they have to be what ``kept`` is without the
    ones moved. Their directions don't count, since the arrow flips a column in its place.
    """
    for count in range(len(wanted)):
        moved = set(wanted[:count])
        if [name for name in kept if name not in moved] == wanted[count:]:
            return count
    return len(wanted)


def _with_page(url: str, href: str, number: int) -> str:
    """The address of the link ``href`` on the page at ``url``, asking for page ``number``.

    Every other parameter is kept as the link has it, blank values included, so the search,
    filters and sort stay applied.
    """
    link = urlsplit(urljoin(url, href))
    query = [pair for pair in parse_qsl(link.query, keep_blank_values=True) if pair[0] != PAGE_VAR]
    query.append((PAGE_VAR, str(number)))
    return urlunsplit(link._replace(query=urlencode(query)))
