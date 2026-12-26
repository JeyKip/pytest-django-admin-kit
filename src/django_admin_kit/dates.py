"""The date hierarchy a changelist draws over its rows: the admin's drill-down by date.

Django draws it as a bar of links to the years, to the months of a year or to the days of a
month, with a link back up one level in front of them. Before Django 4.2 the bar is a ``ul``
with an ``li`` for each link, and from 4.2 a ``nav`` with the links side by side.
"""

from __future__ import annotations

from typing import Callable

from playwright.sync_api import Locator, Page

# The bar Django draws for `date_hierarchy`, on every version.
_BAR = "#changelist .toplinks"

# The labels of the dates at the level shown, in order. Each is an `li` before Django 4.2, and a
# link or, for the day shown, plain text from 4.2. The link back up one level is left out, and so
# is the bar's own label from Django 5.0, which is in a `span`.
_CHOICES_SCRIPT = """bar => Array.from(bar.childNodes)
    .filter(node => node.nodeType === Node.TEXT_NODE
        || node.matches('li:not(.date-back), a:not(.date-back)'))
    .map(node => node.textContent)"""

# The links to the dates at the level shown, and the link back up one level, in either markup.
_DATE_LINKS = ":scope > li:not(.date-back) > a, :scope > a:not(.date-back)"
_BACK_LINK = ":scope > li.date-back > a, :scope > a.date-back"


class DateHierarchy:
    """The bar of date links a changelist draws over its rows for its ``date_hierarchy``,
    read each time it is used.

    ``field`` is the field the admin's ``date_hierarchy`` names, ``shown`` gives the page once
    it is known to be the changelist the bar is on, and ``follow`` clicks a link on it and waits
    for the page it leads to.
    """

    def __init__(
        self, field: str, shown: Callable[[], Page], follow: Callable[[Locator], bool]
    ) -> None:
        self._field = field
        self._shown = shown
        self._follow = follow

    @property
    def field(self) -> str:
        """The field the bar narrows the records by, as the admin's ``date_hierarchy`` names
        it, such as ``"released_on"``, or ``"order__placed_at"`` across a relation."""
        return self._field

    @property
    def native(self) -> Locator:
        """The bar, unwrapped, for anything the package does not model."""
        bar = self._shown().locator(_BAR)
        if not bar.count():
            raise LookupError("The page no longer shows a date hierarchy.")
        return bar.first

    @property
    def choices(self) -> list[str]:
        """The labels of the dates at the level shown, in order, as the page shows them.

        They are the years, the months of a year, such as ``"March 2026"``, or the days of a
        month, such as ``"March 17"``. Once a day is chosen, it is the one label. ``[]`` when
        no record has a date.
        """
        texts: list[str] = self.native.evaluate(_CHOICES_SCRIPT)
        labels = [_label(text) for text in texts]
        return [label for label in labels if label]

    def drill_down(self, choice: str) -> None:
        """Click the link of the date ``choice``, a label as ``choices`` reads it, and wait for
        the page it leads to, one level down.

        This same page then reads the records of that date. The admin's link keeps a search and
        the filters applied. A label the bar doesn't offer raises ``LookupError`` listing the
        choices, and so does the day already chosen, which has no level under it. Nothing is
        clicked then.
        """
        links = self.native.locator(_DATE_LINKS)
        labels = [_label(text) for text in links.all_text_contents()]
        if choice in labels:
            self._follow(links.nth(labels.index(choice)))
            return
        if choice in self.choices:
            raise LookupError(
                f"The date hierarchy shows {choice!r} as the day chosen, so it has no level "
                "under it to drill down to."
            )
        listed = ", ".join(repr(label) for label in self.choices) or "none"
        raise LookupError(
            f"The date hierarchy offers no date {choice!r} to drill down to. Choices: {listed}."
        )

    @property
    def can_go_back(self) -> bool:
        """Whether the bar has the link back up one level, which it has below the top level."""
        return self._back_link.count() > 0

    def back(self) -> None:
        """Click the link back up one level, such as the one to "All dates", and wait for the
        page it leads to.

        It goes up one level at a time, as the admin offers: from a day to its month, from a
        month to its year, and from a year to every date. At the top level there is no such
        link, so this raises ``LookupError``, and nothing is clicked.
        """
        link = self._back_link
        if not link.count():
            raise LookupError(
                "The date hierarchy is at its top level, so there is no level to go back to."
            )
        self._follow(link.first)

    @property
    def _back_link(self) -> Locator:
        return self.native.locator(_BACK_LINK)

    def __repr__(self) -> str:
        return f"DateHierarchy({self._field!r})"


def _draws_date_hierarchy(page: Page) -> bool:
    """Whether ``page`` draws the bar of date links."""
    return page.locator(_BAR).count() > 0


def _label(text: str) -> str:
    """``text`` as the user reads it, without the spaces and line breaks of the markup."""
    return " ".join(text.split())
