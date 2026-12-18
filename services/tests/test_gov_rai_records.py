"""Signed RAI records (factory T-14/T-22, pack_lint OQ-L1) — docs/governance/rai/<pack_id>.json.

The lint reads the ONE canonical store by default; a record covers a pack only for its signed
pack_version, signer, date, level and the 10 AIMS-RAI-001 items (``validate_checklist``).
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _pack_lint_rai as rai  # noqa: E402
import pack_lint  # noqa: E402
from _pack_lint_context import build_context  # noqa: E402

from services.runtime.ai.responsible_ai_check import REQUIRED_ITEMS, validate_checklist  # noqa: E402

PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
SIGNED = ("ams-w1-ticket-coordination", "ams-w6-access-config-admin", "ams-w7-data-export",
          "hr-h4-payroll-data-control", "hr-h6-social-insurance")
AMS_FINISHED = ("ams-w1-ticket-coordination", "ams-w7-data-export")


def _pack(pack_id: str) -> dict:
    return json.loads((PACKS / f"{pack_id}.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def records() -> dict[str, dict]:
    return rai.load_rai_records()


@pytest.fixture(scope="module")
def ctx():
    return build_context()


def _rai(findings) -> list:
    return [f for f in findings if f.check == "rai"]


#: Pilot records A re-signed for a later pack_version (the first signature stays quoted).
RESIGNED = {"hr-h6-social-insurance": ("hungnt49", "2026-11-28"),   # 1.6.0, #2540
            }


def test_every_pilot_worker_has_one_signed_record(records):
    assert set(SIGNED) <= set(records)
    for pack_id in SIGNED:
        r = records[pack_id]
        assert validate_checklist(r["items"]) == (True, [])
        if pack_id in RESIGNED:
            assert (r["signed_by"]["sub"], r["signed_at"]) == RESIGNED[pack_id]
            assert "A (Approver)" in r["signed_by"]["capacity"]
        else:
            expected = {"ams-w7-data-export": ("dieppnn", "DiepPNN@fpt.com", "2026-12-15"),  # #3205
                        "ams-w6-access-config-admin": ("dieppnn", "DiepPNN@fpt.com", "2026-12-14")}.get(pack_id, ("khoipd", "KhoiPD@fpt.com", "2026-10-25"))  # #3179: W6 re-signed
            assert (r["signed_by"]["sub"], r["signed_by"].get("email"), r["signed_at"]) == expected
        assert "đại diện BOD ký hết các yêu cầu" in r["authority"]
        assert set(r["evidence"]) == set(REQUIRED_ITEMS)


def test_unevidenced_items_are_stated_conditions_not_passes(records):
    for r in records.values():
        for item, entry in r["evidence"].items():
            assert entry["status"] in ("pass", "conditional"), item
            if entry["status"] == "conditional":
                assert entry["conditions"], (r["pack_id"], item)
        assert r["decision"] == "approved_with_conditions"
        assert r["conditions_before_real_data"]


@pytest.mark.parametrize("pack_id", AMS_FINISHED)
def test_finished_l3_packs_lint_without_rai_finding_by_default(ctx, pack_id):
    assert ctx.rai_checklist is None  # no override: the canonical store decides
    assert _rai(pack_lint.lint_pack(_pack(pack_id), ctx)) == []


@pytest.mark.parametrize("pack_id", AMS_FINISHED)
def test_no_record_keeps_the_rai_finding(ctx, pack_id):
    bare = copy.copy(ctx)
    bare.rai_records = {}
    found = _rai(pack_lint.lint_pack(_pack(pack_id), bare))
    assert found and "docs/governance/rai/" in found[0].message


def test_a_new_pack_version_needs_a_new_signature(ctx):
    pack = _pack("ams-w7-data-export")
    pack["pack_version"] = "1.0.1"
    found = _rai(pack_lint.lint_pack(pack, ctx))
    assert any("pack_version" in f.message for f in found)


def test_unsigned_draft_version_is_not_covered(ctx):
    draft = json.loads((PACKS / "drafts" / "hr-h6-social-insurance.json").read_text("utf-8"))
    assert draft["pack_version"] != ctx.rai_records[draft["pack_id"]]["pack_version"]
    assert any("pack_version" in f.message for f in _rai(pack_lint.lint_pack(draft, ctx)))


@pytest.mark.parametrize("breakage, needle", [
    (lambda r: r["signed_by"].update(sub=""), "signer"),
    (lambda r: r.update(signed_at="25/10/2026"), "signing date"),
    (lambda r: r.update(effective_level="L2"), "pack is effective L3"),
    (lambda r: r["items"].update(rollback_plan_ready=False), "rollback_plan_ready"),
    (lambda r: r["items"].pop("data_privacy_verified"), "data_privacy_verified"),
    (lambda r: r["evidence"]["performance_baselined"].pop("conditions"), "without a stated"),
    (lambda r: r["evidence"]["data_quality_validated"].update(status="todo"), "pass|conditional"),
    (lambda r: r.update(pack_id="other"), "not 'ams-w7-data-export'"),
])
def test_record_problems_fail_loud(records, breakage, needle):
    record = copy.deepcopy(records["ams-w7-data-export"])
    breakage(record)
    problems = rai.record_problems(record, _pack("ams-w7-data-export"), 3)
    assert any(needle in p for p in problems), problems


def test_override_still_wins(ctx):
    over = copy.copy(ctx)
    over.rai_checklist = {**{k: True for k in REQUIRED_ITEMS}, "rollback_plan_ready": False}
    assert _rai(pack_lint.lint_pack(_pack("ams-w6-access-config-admin"), over))


def test_store_refuses_two_records_for_one_pack(tmp_path):
    for name in ("a.json", "b.json"):
        (tmp_path / name).write_text(json.dumps({"pack_id": "p"}), encoding="utf-8")
    with pytest.raises(ValueError, match="second record"):
        rai.load_rai_records(tmp_path)


def test_cli_default_reads_the_store():
    paths = [str(PACKS / f"{p}.json") for p in AMS_FINISHED]
    assert pack_lint.main(paths + ["--json"]) == 0
