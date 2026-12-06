"""The inlines of an admin form: the formsets the admin draws under the form's own fields,
tabular or stacked, which edit the objects that belong to the one on the page.

An inline is addressed by the prefix its formset posts, never by the heading shown over it,
the way a field is addressed by its name.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Dict

from django.db.models import Model
from playwright.sync_api import Locator

# The positions of the forms among the elements of an inline whose id starts with its prefix.
# A form's id is "<prefix>-<number>". Other elements there have such an id too: the heading
# ("<prefix>-heading"), the template the admin copies new forms from ("<prefix>-empty"), and the
# forms of an inline nested in a form by a third-party app ("<prefix>-0-items-0"). They are all
# left out. A CSS selector can't say "a number", so the ids are checked here, in one browser call
# rather than one per element. Only the ids are used, not the classes the admin gives a form:
# Django's own script needs the ids to add and number forms, so a custom inline template keeps
# them, but it may give its forms other classes.
_FORM_POSITIONS = """(elements, prefix) => elements
    .map((element, position) => [element.id, position])
    .filter(([id]) => id.startsWith(prefix + "-") && /^[0-9]+$/.test(id.slice(prefix.length + 1)))
    .map(([, position]) => position)"""


class Inline:
    """One inline of a form, the formset posted under ``prefix``.

    ``element`` is the box the admin draws around the whole inline. ``parent_model`` is the
    model of the form the inline is on. ``check`` is run before every read, and fails when the
    browser no longer shows the page the inline is on.
    """

    def __init__(
        self,
        element: Locator,
        prefix: str,
        *,
        parent_model: type[Model],
        check: Callable[[], None],
    ) -> None:
        self._element = element
        self._prefix = prefix
        self._parent_model = parent_model
        self._check = check

    @property
    def prefix(self) -> str:
        """The prefix the inline's formset posts, such as ``"lines"``: the name of the
        relation on the parent's side, with ``-2``, ``-3`` added for a second and third
        inline of the same relation."""
        return self._prefix

    @property
    def native(self) -> Locator:
        """The inline's box, unwrapped, for anything the package does not model."""
        return self._element

    @property
    def forms(self) -> list[InlineForm]:
        """The inline's forms, in the order the admin shows them: the ones for saved objects
        first, then the empty ones. The hidden template the admin copies new forms from is
        not one of them.
        """
        self._check()
        candidates = self._element.locator(f'[id^="{self._prefix}-"]')
        positions = candidates.evaluate_all(_FORM_POSITIONS, self._prefix)
        model = _inline_model(self._parent_model, self._prefix)
        return [
            InlineForm(candidates.nth(position), model=model, check=self._check)
            for position in positions
        ]

    def __repr__(self) -> str:
        return f"Inline({self._prefix!r})"


class InlineForm:
    """One form of an inline, the one at its position.

    ``element`` is the row or the box the admin draws the form in. ``model`` is the model the
    inline edits, or ``None`` when it is not known. ``check`` is run before every read.
    """

    def __init__(
        self,
        element: Locator,
        *,
        model: type[Model] | None,
        check: Callable[[], None],
    ) -> None:
        self._element = element
        self._model = model
        self._check = check

    @property
    def native(self) -> Locator:
        """The form's row or box, unwrapped, for anything the package does not model."""
        return self._element

    @property
    def object(self) -> Any:
        """The saved instance the form stands for, or ``None`` for an empty form.

        It is the instance whose primary key the form posts. The database is asked each time,
        so the instance is as it is stored now.
        """
        self._check()
        if self._model is None:
            return None
        # Every form posts its object's primary key in a hidden input, which is empty in a
        # form that stands for no object yet.
        name = f"{self._element.get_attribute('id')}-{self._model._meta.pk.name}"
        pk = self._element.locator(f'input[name="{name}"]')
        value = pk.input_value() if pk.count() else ""
        return self._model._default_manager.get(pk=value) if value else None


class Inlines(Dict[str, Inline]):
    """The inlines of a form, by prefix, in the order the admin shows them.

    A plain dict, like ``Fields``. Only a miss says more than a bare ``KeyError`` would.
    """

    def __missing__(self, key: str) -> Inline:
        raise KeyError(
            f"No inline with the prefix {key!r} here. Inlines: "
            f"{', '.join(repr(prefix) for prefix in self) or 'none'}."
        )


def _inline_model(parent_model: type[Model], prefix: str) -> type[Model] | None:
    """The model an inline on a form for ``parent_model`` edits, found from the inline's
    ``prefix``, or ``None`` when no relation of ``parent_model`` posts under it.

    The admin gives an inline's formset the name of its relation on the parent's side, without
    a "+", and adds "-2", "-3" to a second and third inline of the same relation.
    """
    # An inline edits the objects whose foreign key, or one-to-one key, points at the parent.
    relations: dict[str, type[Model]] = {
        (relation.get_accessor_name() or "").replace("+", ""): relation.related_model
        for relation in parent_model._meta.get_fields(include_hidden=True)
        if relation.auto_created
        and not relation.concrete
        and (relation.one_to_many or relation.one_to_one)
    }
    if prefix in relations:
        return relations[prefix]
    return relations.get(re.sub(r"-[0-9]+$", "", prefix))
