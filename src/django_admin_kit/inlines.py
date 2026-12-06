"""The inlines of an admin form: the formsets the admin draws under the form's own fields,
tabular or stacked, which edit the objects that belong to the one on the page.

An inline is addressed by the prefix its formset posts, never by the heading shown over it,
the way a field is addressed by its name.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Dict

from django.contrib.admin import ModelAdmin
from django.contrib.admin.options import InlineModelAdmin
from django.db.models import Model
from django.db.models.fields.reverse_related import ForeignObjectRel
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

    ``element`` is the box the admin draws around the whole inline. ``parent_admin`` is the
    model admin of the form the inline is on. ``check`` is run before every read, and fails
    when the browser no longer shows the page the inline is on.
    """

    def __init__(
        self,
        element: Locator,
        prefix: str,
        *,
        parent_admin: ModelAdmin,
        check: Callable[[], None],
    ) -> None:
        self._element = element
        self._prefix = prefix
        self._parent_admin = parent_admin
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
        model = _inline_model(self._parent_admin, self._prefix)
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


def _inline_model(parent_admin: ModelAdmin, prefix: str) -> type[Model] | None:
    """The model an inline on a form of ``parent_admin`` edits, found from the inline's
    ``prefix``, or ``None`` when it can't be told.

    It is the model of the class in the parent admin's ``inlines`` that posts under ``prefix``.
    A project's ``get_inlines()`` can return other classes, so without one the model is found
    from the relation ``prefix`` names, when the relations with that name all point from one
    model.
    """
    declared = _declared_inline(parent_admin, prefix)
    if declared is not None:
        model: type[Model] = declared.model
        return model
    relations = _relations(parent_admin.model)
    named = {relation.related_model for name, relation in relations if name == prefix}
    if not named:
        # The prefix of a second and third inline of a relation has "-2", "-3" added, and so
        # does the prefix of every inline of a relation without a name.
        base = re.sub(r"-[0-9]+$", "", prefix)
        named = {relation.related_model for name, relation in relations if name == base}
    return named.pop() if len(named) == 1 else None


def _declared_inline(parent_admin: ModelAdmin, prefix: str) -> type[InlineModelAdmin] | None:
    """The class in the inlines ``parent_admin`` declares that posts under ``prefix``, or
    ``None`` when none does.

    Each class posts under the name of the relation it edits, and the admin adds "-2", "-3" to
    the second and third class of the same relation. A relation hidden with a "+" has no name,
    so the admin adds "-1" to its first class too.
    """
    relations = _relations(parent_admin.model)
    seen: dict[str, int] = {}
    inline_class: type[InlineModelAdmin]
    for inline_class in parent_admin.inlines:
        # The relations of the parent the class can edit. A valid inline has exactly one. It
        # has several only when its model has more than one foreign key to the parent and the
        # inline sets no `fk_name` to pick one, which Django refuses at startup. It has none
        # for a generic inline, which points at the parent through a content type rather than
        # a foreign key. Neither gives a prefix to compare with.
        names = [
            name
            for name, relation in relations
            if relation.related_model is inline_class.model
            and inline_class.fk_name in (None, relation.field.name)
        ]
        if len(names) != 1:
            continue
        name = names[0]
        count = seen.get(name, 0) + 1
        seen[name] = count
        # The first class of a relation posts under the relation's name. A later one has its
        # number added, and so has the first one of a relation without a name.
        own_prefix = name
        if count > 1 or not name:
            own_prefix = f"{name}-{count}"
        if own_prefix == prefix:
            return inline_class
    return None


def _relations(parent_model: type[Model]) -> list[tuple[str, ForeignObjectRel]]:
    """The relations an inline on a form for ``parent_model`` can edit, with the prefix the
    admin gives an inline of each: the relation's name on the parent's side, without a "+".

    An inline edits the objects whose foreign key, or one-to-one key, points at the parent. A
    list rather than a dict, since every relation hidden with a "+" has the same empty name.
    """
    return [
        ((relation.get_accessor_name() or "").replace("+", ""), relation)
        for relation in parent_model._meta.get_fields(include_hidden=True)
        if isinstance(relation, ForeignObjectRel) and (relation.one_to_many or relation.one_to_one)
    ]
