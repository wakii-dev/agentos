"""#2919 (spec ams-sr-09-1 R-1, R-8): ``ams_required_fields`` tier ``any_of`` — rows of ONE use case with the SAME ``field``
that all declare ``tier = any_of`` are one «one is enough» item. W1-01 ``s03r_required_values`` settles ``present``:
the group is present when any of its rows is (each row still scored by its own ``source``), and a missing group counts
once, on its FIRST row (its label in ``missing_text``, its ask in ``s03b_ask_reasons``). Rows without ``any_of`` are
scored alone, exactly as before — checked on every use case of the table, old expression against new.
Offline: the W1-01 steps from the pack, the pinned library skill; synthetic tickets only.
"""
from __future__ import annotations

import copy

import pytest

from services.tests.test_ams_2333_required_data import IMG, _run, _rows, _steps

#: the W1-01 1.110.0 ``present`` (before #2919), for the «nothing else changes» comparison
OLD_PRESENT = ("[1 if cell_text(map_value('tier', r, '')) == 'optional' else ((1 if col['values'][r['field']] else 0) "
               "if col['patterns'][i] else col['initial_present'][i]) for i, r in enumerate(col['rules'])]")


@pytest.fixture(scope="module")
def lib():
    from services.tests.test_ams_2333_required_data import _library

    return _library()


def _old_steps() -> dict:
    steps = copy.deepcopy(_steps())
    ders = steps["s03r_required_values"]["params"]["derivations"]
    ders[:] = [d for d in ders if d["as"] not in ("row_present", "any_of_group")]
    next(d for d in ders if d["as"] == "present")["expr"] = OLD_PRESENT
    return steps


def _row(state: dict) -> dict:
    return state["s03r_required_values"]["rows_derived"][0]


def _asks(state: dict) -> list:
    return state["s03b_ask_reasons"]["rows_derived"][0]["asks"]


def test_any_of_is_declared_by_the_sr091_system_rows_only_and_every_group_is_well_formed():
    rows = [r for r in _rows() if r["tier"] == "any_of"]
    assert [(r["use_case"], r["field"], r["source"]) for r in rows] == [("SR-09.1", "system", "text"),
                                                                       ("SR-09.1", "system", "image_attachment")]
    groups: dict[tuple, list] = {}
    for r in _rows():
        groups.setdefault((r["use_case"], r["field"]), []).append(r["tier"])
    for key, tiers in groups.items():  # a field is either one any_of group or no group at all (no half-declared group)
        assert "any_of" not in tiers or set(tiers) == {"any_of"}, (key, tiers)


def test_the_present_step_names_the_group_rule_once():
    ders = {d["as"]: d["expr"] for d in _steps()["s03r_required_values"]["params"]["derivations"]}
    assert ders["row_present"] == (
        "[(1 if col['values'][r['field']] else 0) if col['patterns'][i] else "
        "(1 if r['field'] == 'export_template' "
        "and map_value('source', r, '') == 'template_attachment' "
        "and len(col['description_columns']) >= 2 else col['initial_present'][i]) "
        "for i, r in enumerate(col['rules'])]"
    )
    assert "'any_of'" in ders["any_of_group"] and "'any_of'" not in ders["present"]
    order = [d["as"] for d in _steps()["s03r_required_values"]["params"]["derivations"]]
    assert order.index("row_present") < order.index("any_of_group") < order.index("present") < order.index("missing_text")


TICKETS = [
    dict(text="", attachments=[]),
    dict(text="Mã đơn hàng: 99000000000000000000901\nSĐT 0900000000\nUser nv_mock_011\nmong muốn kiểm tra đơn", attachments=IMG),
]


@pytest.mark.parametrize("ticket", range(len(TICKETS)))
def test_every_use_case_without_an_any_of_row_scores_as_before(lib, monkeypatch, ticket):
    """«UC khác không đổi hành vi»: present / missing_text / asks of every use case of the table, new vs old step."""
    import services.tests.test_ams_2333_required_data as w1

    grouped = {r["use_case"] for r in _rows() if r["tier"] == "any_of"}
    cases = sorted({r["use_case"] for r in _rows()} - grouped)
    assert len(cases) >= 40
    new = {uc: _run(lib, uc, **TICKETS[ticket]) for uc in cases}
    old_steps = _old_steps()
    monkeypatch.setattr(w1, "_steps", lambda: old_steps)
    for uc in cases:
        old = _run(lib, uc, **TICKETS[ticket])
        assert _row(new[uc])["present"] == _row(old)["present"], uc
        assert _row(new[uc])["missing_text"] == _row(old)["missing_text"], uc
        assert _asks(new[uc]) == _asks(old), uc


def _with_group(rows: list, use_case: str, field: str) -> list:
    """Synthetic: make the rows of (use_case, field) an any_of group and add an image row to it."""
    out = copy.deepcopy(rows)
    at = max(i for i, r in enumerate(out) if r["use_case"] == use_case and r["field"] == field)
    for r in out:
        if r["use_case"] == use_case and r["field"] == field:
            r["tier"] = "any_of"
    out.insert(at + 1, dict(out[at], pattern="", source="image_attachment", ask="ảnh khác", label="ảnh khác"))
    return out


def test_the_group_rule_is_generic_any_use_case_any_field(lib, monkeypatch):
    """A second use case declares a group by data only (R-8): INC-01.1 order_code by text OR an attached image."""
    import services.tests.test_ams_2333_required_data as w1

    assert not [r for r in _rows() if r["use_case"] == "INC-01.1" and r["tier"]]
    before = _run(lib, "INC-01.1", text="", attachments=IMG)
    assert "mã đơn hàng" in _row(before)["missing_text"]
    plain = _run(lib, "INC-01.1", text="", attachments=[])
    rows = _with_group(_rows(), "INC-01.1", "order_code")
    monkeypatch.setattr(w1, "_rows", lambda: rows)
    after = _run(lib, "INC-01.1", text="", attachments=IMG)
    assert "mã đơn hàng" not in _row(after)["missing_text"]  # the image row of the group made it present
    asked = _run(lib, "INC-01.1", text="", attachments=[])
    labels = [r["label"] for r, p in zip(_row(asked)["rules"], _row(asked)["present"], strict=True) if p == 0]
    assert labels.count("ảnh khác") == 0 and _asks(asked).count("ảnh khác") == 0  # missing group ⇒ its FIRST row only
    assert _row(asked)["missing_text"] == _row(plain)["missing_text"] and _asks(asked) == _asks(plain)  # asked once, as before


def test_optional_still_wins_over_everything(lib, monkeypatch):
    """INC-11.1 · ticket_code (tier optional, #2848) is never missing — untouched by the group rule."""
    state = _run(lib, "INC-11.1", project="VADS", text="", attachments=IMG)
    row = _row(state)
    assert row["present"][[r["field"] for r in row["rules"]].index("ticket_code")] == 1
