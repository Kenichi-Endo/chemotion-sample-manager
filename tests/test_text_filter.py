"""Regex filtering searches visible inventory columns and their searchable names."""
from threading import Event
from types import SimpleNamespace

import pytest

from chemotion_sample_manager.gui import SampleManager
from chemotion_sample_manager import settings
from chemotion_sample_manager.samples import inventory_row


@pytest.mark.parametrize("pattern, columns, location, expected", [
    ("", ("sample",), "All locations", [1, 2]),
    ("^eth.*ol$", ("sample",), "All locations", [1]),
    ("ethanol|acetone", ("sample",), "All locations", [1, 2]),
    ("vendor", ("sample",), "All locations", []),
    ("vendor", ("vendor",), "All locations", [1]),
    (".*", ("sample",), "Shelf A", [1]),
    ("[", ("sample",), "All locations", []),
])
def test_regex_filter(pattern, columns, location, expected):
    view = SimpleNamespace(
        rows=[
            {"id": 1, "sample": "Ethanol", "vendor": "Vendor", "location": "Shelf A"},
            {"id": 2, "sample": "Acetone", "vendor": "Other", "location": "Shelf B"},
        ],
        location_filter=SimpleNamespace(get=lambda: location),
        location_filter_retained_row_ids=set(),
        text_filter=SimpleNamespace(get=lambda: pattern),
        keys=("sample", "vendor"),
        visible_column_keys=lambda: columns,
        row_values=lambda row: (row["sample"], row["vendor"]),
    )
    assert [row["id"] for row in SampleManager.filtered_rows(view)] == expected


@pytest.mark.parametrize("pattern, columns, matches", [
    ("^ETHYL ALCOHOL$", ("molecule",), True),
    ("^grain alcohol$", ("molecule",), True),
    ("^ethanol$", ("molecule",), True),
    ("^ethyl alcohol$", ("sample",), False),
])
def test_regex_filter_uses_molecule_names_from_sample_details(pattern, columns, matches):
    row = inventory_row({
        "id": 1, "name": "Solvent",
        "molecule_name_hash": {"label": "Ethanol", "value": 2},
        "molecule": {
            "names": ["Grain alcohol"],
            "molecule_names": [{"id": 2, "name": "Ethanol"}, {"id": 3, "name": "Ethyl alcohol"}],
        },
    })
    view = SimpleNamespace(
        rows=[row],
        location_filter=SimpleNamespace(get=lambda: "All locations"),
        location_filter_retained_row_ids=set(),
        text_filter=SimpleNamespace(get=lambda: pattern),
        keys=("sample", "molecule"),
        visible_column_keys=lambda: columns,
        row_values=lambda row: (row["sample"], row["molecule"]),
    )
    assert row["molecule"] == "Ethanol"
    assert SampleManager.filtered_rows(view) == ([row] if matches else [])


@pytest.mark.parametrize("pattern, location", [("^eth.*ol$", "Shelf B"), ("", "All locations")])
def test_filters_profile_round_trip(pattern, location, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "PROFILE_SETTINGS_PATH", tmp_path / "settings.json")
    view = SimpleNamespace(
        profile_settings={"table_font_size": 18},
        text_filter=SimpleNamespace(get=lambda: pattern),
        location_filter=SimpleNamespace(get=lambda: location),
    )
    SampleManager.save_filters(view)
    assert settings.saved_profile_settings() == {
        "table_font_size": 18, "text_filter": pattern, "location_filter": location,
    }


def test_location_menu_refreshes_on_opening_and_stays_stable_during_loading():
    menus = []
    loading = Event()
    view = SimpleNamespace(
        rows=[], inventory_loading=True, inventory_cancel_event=loading,
        column_visibility={"structure": SimpleNamespace(get=lambda: False)},
        render_rows=lambda: None,
        location_filter=SimpleNamespace(get=lambda: "Shelf B"),
        location_filter_menu=SimpleNamespace(set_menu=lambda default, *choices: menus.append(choices)),
    )
    view.update_location_filter = lambda: SampleManager.update_location_filter(view)
    view.update_location_filter()
    SampleManager._rows_loaded(view, [{"location": "Shelf A"}], loading)
    assert menus == [("All locations", "Shelf B")]

    view.update_location_filter()
    SampleManager._rows_loaded(view, [{"location": "Shelf B"}, {"location": "Shelf C"}], loading)
    assert menus[-1] == ("All locations", "Shelf A", "Shelf B")

    view.update_location_filter()
    assert menus == [
        ("All locations", "Shelf B"),
        ("All locations", "Shelf A", "Shelf B"),
        ("All locations", "Shelf A", "Shelf B", "Shelf C"),
    ]


def test_edit_refresh_keeps_filter_membership_until_filter_changes():
    rows = [{"id": 1, "sample": "Changed", "location": "Shelf B"},
            {"id": 2, "sample": "Ethanol", "location": "Shelf A"}]
    displayed = {"1": {}}
    view = SimpleNamespace(
        rows=rows, sort_key="sample", sort_reverse=False,
        tree=SimpleNamespace(
            get_children=lambda: tuple(displayed),
            item=lambda item_id, **options: displayed.update({item_id: options}),
            move=lambda *args: None,
            selection=lambda: (), selection_set=lambda *args: None,
        ),
        location_filter=SimpleNamespace(get=lambda: "Shelf A"),
        location_filter_retained_row_ids=set(),
        text_filter=SimpleNamespace(get=lambda: "Ethanol"),
        column_visibility={"structure": SimpleNamespace(get=lambda: False)},
        structure_images={}, keys=("sample",),
        visible_column_keys=lambda: ("sample",), row_values=lambda row: (row["sample"],),
    )
    view.filtered_rows = lambda: SampleManager.filtered_rows(view)
    SampleManager.render_rows(view, preserve_display_order=True)
    assert tuple(displayed) == ("1",)
    assert displayed["1"]["values"] == ("Changed",)
    assert view.filtered_rows() == [rows[0]]
    view.selected_row_ids = set()
    view.status = SimpleNamespace(configure=lambda **kwargs: None)
    view.colors = {"muted": "gray"}
    view.render_rows = lambda: None
    SampleManager.filter_by_location(view)
    assert view.filtered_rows() == [rows[1]]


@pytest.mark.parametrize("pattern, filter_status", [
    ("Ethanol", "1 sample"),
    ("[", "Invalid regex:"),
])
def test_filter_updates_rows_without_overwriting_sample_edit_progress(pattern, filter_status):
    rows = [{"id": 1, "sample": "Ethanol"}, {"id": 2, "sample": "Acetone"}]
    displayed = []
    status = SimpleNamespace(text="Updating amount: 1 of 2…")
    view = SimpleNamespace(
        rows=rows, sample_edit_saving=True, inventory_loading=False,
        location_filter=SimpleNamespace(get=lambda: "All locations"),
        location_filter_retained_row_ids=set(),
        text_filter=SimpleNamespace(get=lambda: pattern),
        keys=("sample",), visible_column_keys=lambda: ("sample",),
        row_values=lambda row: (row["sample"],),
        column_visibility={"structure": SimpleNamespace(get=lambda: False)},
        tree=SimpleNamespace(selection=lambda: (), selection_set=lambda ids: None),
        status=SimpleNamespace(configure=lambda text, fg: setattr(status, "text", text)),
        colors={"muted": "gray"}, update_filter_placeholder=lambda: None,
    )
    view.filtered_rows = lambda: SampleManager.filtered_rows(view)
    view.render_rows = lambda: displayed.extend(row["id"] for row in view.filtered_rows())
    view.filter_by_location = lambda: SampleManager.filter_by_location(view)

    SampleManager.filter_by_text(view)

    assert displayed == ([1] if pattern == "Ethanol" else [])
    assert status.text == "Updating amount: 1 of 2…"

    view.sample_edit_saving = False
    SampleManager.filter_by_text(view)
    assert status.text.startswith(filter_status)
