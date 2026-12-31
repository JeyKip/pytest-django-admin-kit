# Changelog

All notable changes to this project are listed in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.4.0] - 2026-12-31

### Added

- List the inlines of a create or edit page by the prefix their formsets post with `page.inlines`, in the order the admin shows them.
- Read an inline's forms by position with `inline.forms`, without the hidden template, each with the saved instance it stands for in `form.object`, or `None`.
- Read how many forms an inline has and may have with `inline.total_forms`, `inline.initial_forms`, `inline.min_forms` and `inline.max_forms`.
- Add a form to an inline through its "Add another" link with `inline.add()`, which returns the new form, and tell whether the link is there with `inline.can_add`.
- Mark an inline form's object for deletion with `form.mark_for_deletion()`, and read whether the form has a delete box and whether it is checked with `form.can_delete` and `form.marked_for_deletion`.
- Fill an inline form from a dictionary, an object or keywords with `form.populate()`, by the rules of `page.populate()`.
- Read the validation errors of an inline form with `form.errors`, as a whole and by field, and the errors of a whole inline, such as a rule across its forms, with `inline.errors`.
- Save a page's inlines with it: filled and added forms create objects, changed ones update theirs, and marked ones delete theirs. A rejected page shows every inline form again as it was sent.
- Fill a field of a collapsed inline, add a form to one and mark one of its forms for deletion without opening it first: the package opens the inline, and a collapsed fieldset inside it, as the user would.
- Read and fill the fields of an inline form, tabular or stacked, with `form.fields`, by name without the form's prefix, rendered-only ones through the normalization rules.
- Get the names of an inline form's fields by what the user may do with them: `form.required_fields`, `form.optional_fields`, `form.readonly_fields` and `form.editable_fields`, as on the page.
- Read the name a field's control posts with `field.html_name`, which has the form's prefix in front in an inline form. The built-in widget classes find their controls by it.
- Read a changelist's date hierarchy with `page.date_hierarchy`, `None` without one, with the field it narrows by in `field` and the dates at the level shown in `choices`.
- Drill down a changelist's date hierarchy with `drill_down()`, and go back up one level with `back()` while `can_go_back` says the bar offers it.
- Add `ControlField` to `django_admin_kit.fields`, the base class of `FormField` that the widget classes now take. A widget subclass that annotates its argument as `FormField` annotates `ControlField` instead, or mypy reports the override.
- Read the editable cells of a changelist with `list_editable`: `page.editable_columns` names their columns, and `row.form.fields` holds a row's cells by column name as `ChangelistField`s, read through the widget classes, with `row.form` `None` without any.
- Fill a changelist row's editable cells with `field.fill()` or `row.form.populate()`, which takes no `mode`, and save every row at once with `page.save()`.
- Read why a changelist rejected a save: `page.errors` has the notice and the errors of the rows together, and `row.form.errors` a row's own as a whole and by cell.

### Fixed

- A changelist cell of a `list_editable` column reads as what its control holds, so `page.contains()` and `page.match()` match editable columns. It used to read the text around the control, empty for an input, and a boolean one timed out waiting for an icon.
- `page.rows` leaves out the row Django adds before a row with errors of its own after a rejected `list_editable` save. It used to read it as a row of records, which shifted every row after it.

## [1.3.0] - 2026-11-25

### Added

- Read a file field as a `FormFile` with the file's `name` and `href`, or `None`, and fill it from a path, through a built-in `FileWidget`. A file input read as `""` before.
- Empty a file field with `None` or `""`, which checks "Clear" for a stored file, so the field reads as `None`. A required field holding a stored file raises `ValueError`.
- Fill a file field from a Django `File`, which uploads its content, so `populate(instance)` uploads the instance's stored files again.
- Document how a file field reads after the admin rejects its form: without the chosen file, as the admin renders it again.
- Read, list and fill the two lists the admin draws for `filter_horizontal` and `filter_vertical` through a built-in `FilteredSelectMultipleWidget`, which raised `LookupError` before.
- Fill an autocomplete box with any option the admin's autocomplete view offers, and list them all in `choices`, through a built-in `AutocompleteWidget`. `choices` held only the options chosen before.
- Fill a raw-ID input with a model instance as its pk, or a many-to-many one with a list of ids joined with `,`, through a built-in `RawIdWidget`. An instance was typed as its name before.
- Add and change a related object through the admin's popups with `field.add_related()` and `field.change_related()`, which return the page the popup shows.
- Choose a related object through a raw-ID field's lookup popup with `field.choose_related()`, which returns the popup's changelist, and `row.choose()`.

## [1.2.0] - 2026-11-19

### Added

- Tell whether a changelist offers a search with `page.can_search`. It follows what the page shows, so an admin without search fields offers none.
- Search a changelist through its search box with `page.search(term)`. The same page then reads the results, a search keeps any filters applied, and `page.search("")` clears the search.
- Read the term a changelist's search box shows with `page.search_term`, `""` for a changelist without a box.
- Open a changelist with a term already applied with `admin_ui.list(Model, search=term)`. An admin without search fields raises `LookupError`, as `page.search` does.
- List the filters a changelist offers by the field they filter with `page.filters`, and tell whether it offers any with `page.can_filter`. Several filters on one field share a group and are reached by index.
- Read a filter's choices with `filter.choices` and the one the page marks selected with `filter.selected`, as labels. A field with several filters reads a list of each.
- Apply a filter's choice by its label with `filter.apply(choice)`. The same page then reads the results, a label matches with or without Django's count after it, and on a field with several filters it applies through whichever filter offers it.
- Clear every filter with `page.filters.clear()`, one field's with `page.filters[name].clear()`, or one filter's with `filter.clear()`. None of them needs a label, and each does nothing when nothing is applied.
- List the columns a changelist can sort by with `page.sortable_columns`, in the order shown. It follows what the page shows, so a method column counts when it has an ordering.
- Read one changelist column as an object with `page.column(name)`, with its `name`, its `label`, its header cell as `native`, and whether it is `sortable`.
- Read the columns a changelist shows sorted with `page.sorted_columns`, in priority order with `-` for descending, such as `["-price", "name"]`.
- Read how a column is sorted with `column.sort_direction`, a `SortDirection` equal to `"asc"` or `"desc"`, and `column.sort_priority`. Both are `None` for a column that isn't sorted.
- Change how a column is sorted with `column.make_primary_sort(direction)`, `column.set_sort_direction(direction)` and `column.remove_from_sort()`. The same page then reads the results, and each does nothing when the column is already sorted as asked.
- Sort a changelist by exactly the columns given with `page.sort(*columns)`, `-` for descending. A column left out is no longer sorted.
- Read which page a changelist shows with `page.page_number`, counting from 1, and how many pages it has with `page.page_count`. Both are `1` for a changelist that fits on one page.
- Go to another page of a changelist with `page.go_to_page(number)`. The same page then reads its rows, and a search, filters and a sort stay applied.
- Show every record of a changelist on one page with `page.show_all()`, and read whether it offers that with `page.can_show_all` and whether it does with `page.shows_all`.
- List the actions a changelist offers by name with `page.actions`, each with its `label` and its `<option>` as `native`. It follows what the page shows, so a user allowed no action is offered none.
- Select changelist rows with `row.select()` and `row.deselect()`, every row on the page with `page.select_all()` and `page.deselect_all()`, and read a row's selection with `row.selected`. None of them loads a page.
- Run a changelist action on the selected rows with `action.run()`, which returns the page the browser shows after it: the same changelist object when the admin comes back to it, or a new page object for wherever the action leads.
- Read and confirm the confirmation of a changelist's "Delete selected" as a `DeletePage`, as the page for deleting one object is. Its `deletions` list each selected object, followed by what it takes with it.
- Select every record of a changelist across its pages with `page.select_across_pages()`, and read whether it does with `page.selects_across_pages`.

### Fixed

- `admin_ui.open()` with a query string in the path no longer reports `works` as false and `redirected` as true for a page that opened normally.

## [1.1.0] - 2026-11-05

### Added

- Open the login page with `admin_ui.login()`, fill it with `page.fill(username=..., password=...)`
  and submit it with `page.submit()`. A refused form is the same page, so it can be filled
  again. Opening the login page logs nobody out.
- `admin_ui.login(user, password=...)` returns the result of the submission, so
  `result.success` says whether the admin let the user in.
- A submission that ends on the login page has the login page as its `result.page`.
- Read what a login page says with `page.errors`, the notes above the form such as why a login
  was refused, and `page.field_errors`, the errors under each input.
- Read the help the admin shows with a field with `field.help_text`, `""` for a field without
  any. A field the user may only read has it too.
- Get the fields the user may only read and the ones with a control to fill with
  `page.readonly_fields` and `page.editable_fields`. They follow what the page shows, so a user
  who may only view gets every field as read-only.
- List the fieldsets of a form with `page.fieldsets`. Each one has its `name` and its
  `description`, `None` when it has none, and its `fields`, read and filled like `page.fields`.
- Tell whether a fieldset can be collapsed and whether it is collapsed now with
  `fieldset.collapsible` and `fieldset.collapsed`, and open or collapse it with
  `fieldset.open()` and `fieldset.close()`.
- Read and fill the admin's split date-time through the built-in `SplitDateTimeWidget`. It reads
  as the date and the time as typed, such as `("2026-01-15", "09:30:00")`, and is filled from a
  `datetime`, a `(date, time)` pair or `None`.
- Read and fill radio buttons, as the admin draws a field named in `radio_fields`, through the
  built-in `RadioWidget`. They're read, filled and listed as a select is, and read as `None`
  while none is checked.
- Read and fill a multiple select, as the admin draws a many-to-many field, through the built-in
  `SelectMultipleWidget`. It reads as the list of choices made and is filled with a list of
  values, each written as for a select. A lone value raises `TypeError`.
- `page.populate(instance)` fills a many-to-many field with a saved instance's related objects,
  and leaves it alone for an unsaved instance, which has none yet.

### Changed

- Asking `page.fields` for a field the form doesn't have now says
  `No field named 'color' here.`, rather than `The form has no field named 'color'.`, so the
  same message fits a fieldset's fields. It still lists the fields there are.

### Fixed

- A multiple select no longer reads as one option, and filling it no longer replaces the choice
  with a single option. It reads and fills as a list.
- `page.populate(instance)` no longer fails with `ValueError` on an unsaved model instance with
  a many-to-many field.
- A `filter_horizontal` or `filter_vertical` field raises `LookupError` at once when read or
  filled, rather than waiting for the timeout. No built-in widget class takes the two lists the
  admin's script draws for it, so a project can add its own.
- `admin_ui.login(user, password="")` no longer waits 30 seconds and fails. The browser does not
  send a form with an empty input, so the result is no success, at once.
- Filling a field of a collapsed fieldset, with `field.fill()` or `page.populate()`, no longer
  waits for the timeout and fails. The fieldset is opened first, as the user has to.

## [1.0.0] - 2026-10-13

The first release. Tests open the Django admin in a real browser and check it with plain
`assert` statements.

### Added

- The `admin_ui` fixture. It opens admin pages in a real browser against a live server.
- Log in as any user with `admin_ui.login(user)`. No password is needed, and custom user models
  work.
- Test the login page itself with `admin_ui.login(user, password="...")`.
- Log out with `admin_ui.logout()`.
- Open the index, a changelist, a create page, an edit page or a delete page with
  `admin_ui.index()`, `admin_ui.list(Model)`, `admin_ui.create(Model)`, `admin_ui.edit(obj)` and
  `admin_ui.delete(obj)`.
- Open any other admin page by its path with `admin_ui.open(path)`.
- See if a page opened with `page.works`. See why it did not with `page.denied`, `page.missing`,
  `page.redirected` and `page.status_code`.
- Read the title and subtitle of a page with `page.title` and `page.subtitle`.
- Get admin URLs without writing `/admin/` in tests, with `admin_ui.url.index()`,
  `admin_ui.url.list(Model)`, `admin_ui.url.create(Model)`, `admin_ui.url.edit(obj)`,
  `admin_ui.url.delete(obj)` and `admin_ui.url.login()`.
- Read the models and apps the index shows to the current user with `page.models`,
  `page.apps` and `page.models_for()`.
- Read changelist columns by label with `page.headers` and by name with `page.columns`.
- Read the number of records with `page.count`, and check an empty list with `page.empty`.
- Read rows and cells with `page.rows[0]["email"].value`.
- Read cells as the user sees them: icons become `True`, `False` or `None`, and links become
  their text, with the targets in `cell.links`.
- Check that a changelist has a row with `page.contains(...)`, and check all rows in order with
  `page.match([...])`.
- Use `ANY` for a cell you do not care about, `ANY_ROW` for a row you do not care about, and a
  function for a cell that needs its own check.
- Write an expected row as a tuple of all cells, or as a dictionary of only the columns you care
  about.
- See the expected row and the real rows in the error message when a row does not match.
- Read the fields of a create or edit page by name with `page.fields`, in the order the admin
  shows them.
- Read a field's label, value, choices and errors, and check if it is required or editable.
- Get the required and the optional fields with `page.required_fields` and
  `page.optional_fields`.
- Fill one field with `field.fill(value)`.
- Fill many fields in one call with `page.populate(...)`, from a dictionary, an object, a model
  instance or keyword arguments.
- Fill only the required fields, only the optional fields, or all of them, with
  `PagePopulationMode`.
- See which buttons a form offers with `page.actions`, `page.has_action()` and checks such as
  `page.can_save`.
- Submit a form with `save()`, `save_and_continue()`, `save_and_add_another()`,
  `save_as_new()`, or any button by its name with `submit()`.
- See if the admin accepted a form with `result.success`, and where it went next with
  `result.redirected_to()` and its short forms.
- Read the page the admin showed after a submission with `result.page`.
- Read form errors at three levels: the notice at the top, errors of the whole form, and errors
  of each field.
- Read the messages the admin shows after an action with `page.messages` and
  `page.messages.of_level()`.
- Delete an object in two steps, as the admin does, with `delete()` and `confirm_deleting()`.
- Read what a deletion will remove with `page.deletions` and `page.deletion_counts`, and what
  stops it with `page.blockers`.
- Every value is read from the page at the moment you ask for it, so it is always up to date.
- Reach the Playwright object behind a page, a field, a row or a cell with `.native`.
- Configure the package in one place, the `DJANGO_ADMIN_KIT` setting. Wrong keys and values fail
  at once with a clear message.
- Test another admin site, also one under a different URL prefix, with the `site` setting or the
  `admin_ui_urls` fixture.
- The browser uses the time zone and language of your project, so results are the same on every
  machine.
- Replace any rule that reads values, such as dates or numbers, with the `normalizers` setting.
- Teach the package to read and fill your own widgets with the `widgets` setting.
- Change the rules or the widgets for one folder, one module or one test by overriding the
  `admin_ui_normalizers` or `admin_ui_widgets` fixture.
- Tests can run in parallel, and every test starts logged out.
- Works with Python 3.8 to 3.14 and Django 3.2 to 6.1.

[Unreleased]: https://github.com/JeyKip/pytest-django-admin-kit/compare/v1.4.0...HEAD
[1.4.0]: https://github.com/JeyKip/pytest-django-admin-kit/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/JeyKip/pytest-django-admin-kit/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/JeyKip/pytest-django-admin-kit/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/JeyKip/pytest-django-admin-kit/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/JeyKip/pytest-django-admin-kit/releases/tag/v1.0.0
