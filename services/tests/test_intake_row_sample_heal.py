"""Dry-run healing of a missing ``row_sample`` (spec trial-sample-grounding T-2b, OQ-4 = 4-C).

Why this exists: a session sampled before per-sheet rows were kept has a slot with real
``columns`` but no ``row_sample``, and the upload bytes are retained NOWHERE
(``source_samples: {}``, ``uploaded_file_key: None``). Its Mode-A trial therefore ran on a
fabricated frame forever. The dry-run is the one place that legitimately holds the real bytes
again, so it heals the slot in passing — no re-upload, no object storage, no DB column.

DB-free: exercises the pure helpers the dry-run route delegates to.
"""

import json
from datetime import datetime

import pandas as pd
import pytest

from services.api._intake_dry_run_read import frame_row_samples
from services.api._intake_routes_helpers import _INTAKE_SPEC_KEY, dry_run_persist_updates
from services.api._intake_sampling import SAMPLE_ROW_LIMIT, heal_missing_row_samples


def _slot(filename: str, *, columns: list[str], row_sample: list[dict] | None = None) -> dict:
    entry: dict = {"filename": filename, "columns": list(columns)}
    if row_sample is not None:
        entry["row_sample"] = row_sample
    return {"__slot__": f"intake:{filename}", "files": [entry], "columns": list(columns)}


def _entry(spec: dict, slot_key: str, index: int = 0) -> dict:
    return spec["sample_columns"][slot_key]["files"][index]


# ── frame_row_samples: the internal channel the dry-run hands to the route ────


def test_frame_row_samples_caps_rows_and_keys_by_frame_stem():
    frames = {
        "giao_dich": pd.DataFrame({"txn": list(range(20)), "amt": list(range(20))}),
        "cqt": pd.DataFrame({"inv": ["I1", "I2"]}),
    }
    out = frame_row_samples(frames)

    assert set(out) == {"giao_dich", "cqt"}
    assert len(out["giao_dich"]) == SAMPLE_ROW_LIMIT, "row sample must stay bounded"
    assert len(out["cqt"]) == 2
    assert list(out["cqt"][0]) == ["inv"]


def test_frame_row_samples_is_json_safe_for_real_dates_and_nan():
    frames = {"gd": pd.DataFrame({
        "Ngày": pd.to_datetime(["2026-05-19", "2026-05-20"]),
        "Số tiền": [1000.0, float("nan")],
    })}
    out = frame_row_samples(frames)

    json.dumps(out)  # must not raise — a Timestamp/NaN here is the recurring 500 class
    assert out["gd"][0]["Ngày"].startswith("2026-05-19")
    assert out["gd"][1]["Số tiền"] is None


def test_frame_row_samples_skips_a_non_frame_instead_of_raising():
    out = frame_row_samples({"ok": pd.DataFrame({"a": [1]}), "broken": object()})
    assert set(out) == {"ok"}


# ── heal_missing_row_samples: bind by stem, never positional, never overwrite ──


def test_heals_only_the_entry_missing_its_sample():
    spec = {"sample_columns": {"intake:GD": _slot("giao_dich.xlsx", columns=["txn", "amt"])}}

    healed = heal_missing_row_samples(spec, {"giao_dich": [{"txn": 1, "amt": 10}]})

    assert healed is not None
    assert _entry(healed, "intake:GD")["row_sample"] == [{"txn": 1, "amt": 10}]
    # Pure: the caller's spec is untouched.
    assert "row_sample" not in _entry(spec, "intake:GD")


def test_an_existing_row_sample_is_NEVER_overwritten():
    kept = [{"txn": "real"}]
    spec = {"sample_columns": {
        "intake:GD": _slot("giao_dich.xlsx", columns=["txn"], row_sample=kept),
    }}

    assert heal_missing_row_samples(spec, {"giao_dich": [{"txn": "fresh"}]}) is None, \
        "nothing to heal ⇒ no write at all"


def test_rows_land_on_the_entry_whose_STEM_matches_never_positionally():
    """TD-0053 cross-assign class: handing source #1's rows to source #2 surfaces downstream
    as a column that "does not exist" — the exact misleading error this spec removes."""
    spec = {"sample_columns": {
        "intake:GD": _slot("giao_dich.xlsx", columns=["txn"]),
        "intake:CQT": _slot("cqt.xlsx", columns=["inv"]),
    }}

    healed = heal_missing_row_samples(spec, {
        "cqt": [{"inv": "I1"}],
        "giao_dich": [{"txn": "T1"}],
    })

    assert _entry(healed, "intake:GD")["row_sample"] == [{"txn": "T1"}]
    assert _entry(healed, "intake:CQT")["row_sample"] == [{"inv": "I1"}]


def test_an_entry_whose_stem_matches_no_frame_is_left_alone():
    spec = {"sample_columns": {
        "intake:GD": _slot("giao_dich.xlsx", columns=["txn"]),
        "intake:Khac": _slot("khong_upload.xlsx", columns=["x"]),
    }}

    healed = heal_missing_row_samples(spec, {"giao_dich": [{"txn": "T1"}]})

    assert _entry(healed, "intake:GD")["row_sample"] == [{"txn": "T1"}]
    assert "row_sample" not in _entry(healed, "intake:Khac")


def test_a_path_shaped_filename_is_sanitized_before_matching():
    spec = {"sample_columns": {
        "intake:GD": _slot("../../etc/giao_dich.xlsx", columns=["txn"]),
    }}
    healed = heal_missing_row_samples(spec, {"giao_dich": [{"txn": "T1"}]})
    assert _entry(healed, "intake:GD")["row_sample"] == [{"txn": "T1"}]


def test_legacy_slot_without_a_files_list_is_healed_in_place():
    spec = {"sample_columns": {
        "intake:GD": {"filename": "giao_dich.xlsx", "columns": ["txn"]},
    }}
    healed = heal_missing_row_samples(spec, {"giao_dich": [{"txn": "T1"}]})
    assert healed["sample_columns"]["intake:GD"]["row_sample"] == [{"txn": "T1"}]


@pytest.mark.parametrize("rows_by_stem", [None, {}])
def test_nothing_to_heal_returns_None_so_the_route_skips_the_write(rows_by_stem):
    spec = {"sample_columns": {"intake:GD": _slot("giao_dich.xlsx", columns=["txn"])}}
    assert heal_missing_row_samples(spec, rows_by_stem) is None


def test_a_non_dict_spec_is_tolerated():
    assert heal_missing_row_samples(None, {"a": [{"x": 1}]}) is None


# ── dry_run_persist_updates: one write, internal channel never leaks ──────────


def test_persist_updates_carry_the_healed_spec_and_pop_the_internal_channel():
    spec = {"sample_columns": {"intake:GD": _slot("giao_dich.xlsx", columns=["txn"])}}
    data = {"ok": True, "overall_status": "fail",
            "healed_row_samples": {"giao_dich": [{"txn": "T1"}]}}

    updates, gate_ok = dry_run_persist_updates(spec, "t1", "Đội intake", data, {})

    assert gate_ok is False, "a non-green dry-run must not satisfy the publish gate"
    assert _entry(updates[_INTAKE_SPEC_KEY], "intake:GD")["row_sample"] == [{"txn": "T1"}]
    # The channel is internal — it must never reach the API response.
    assert "healed_row_samples" not in data


def test_persist_updates_is_empty_when_there_is_nothing_to_write():
    updates, gate_ok = dry_run_persist_updates(None, "t1", "Đội intake", {"ok": False}, {})
    assert updates == {} and gate_ok is False


def test_healed_rows_survive_a_round_trip_through_json():
    """The spec is persisted into a JSONB column, so whatever heal writes must serialize."""
    spec = {"sample_columns": {"intake:GD": _slot("gd.xlsx", columns=["Ngày", "Số tiền"])}}
    frames = {"gd": pd.DataFrame({
        "Ngày": [datetime(2026, 5, 19, 8, 30)], "Số tiền": [1500.0],
    })}

    healed = heal_missing_row_samples(spec, frame_row_samples(frames))
    json.dumps(healed)  # must not raise
    assert _entry(healed, "intake:GD")["row_sample"][0]["Ngày"].startswith("2026-05-19")
