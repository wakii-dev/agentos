"""T-14 — a rule recorded AFTER the team was built still reaches the steps.

Spec: ``docs/specs/v3-stage3-unblock.html`` §Open Questions câu 10 = **A** (B chọn
2026-10-19) · ledger ``TD-0554``. Code under test: ``services/runtime/ai/_reground_ops.py``
wired into the ONE transactional write door ``services/api/teams_draft_mutations.mutate_draft``.

The measured failure these pin (real teach sessions ``ts_a4689bd5a0a6`` /
``ts_b3a66f48bba2``, E2E 2026-10-18 → O-1 3/5): the team was composed BEFORE the model
recorded ``business_rules[].check``, so ``reconcile.tolerance`` stayed 0,
``compare_fields`` stayed empty and the check step kept its ``expr: True`` scaffold — the
activation gate blocked ``NEEDS_REFINEMENT`` forever, because nothing recomputed them.

Groups, each with its REVERT-FIX DETECTOR named in the test:

1. the rule arriving late reaches tolerance + the rename bridge + the predicate, and the
   activate gate stops refusing (exit gate a);
2. a step the user/model edited by hand is left exactly as it was (exit gate b);
3. a pre-T-14 session with no stamp is re-grounded only when its params ARE the composer's
   output for the old rules, never when they differ (exit gate c);
4. deleting the rule returns the scaffold and the gate blocks again — no silently-kept
   threshold (exit gate d);
5. a second pass changes nothing (exit gate e);
6. the write door wires it: one transaction, one version bump, on real Postgres.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from typing import Any

import pytest

from services.api.teams_draft_mutations import mutate_draft
from services.runtime.ai._reground_ops import (
    SYNTH_KEY,
    op_is_pristine,
    params_fingerprint,
    reground_draft,
)
from services.runtime.ai.sample_source_binding import UploadedSample
from services.runtime.ai.team_compose import compose_team_from_analysis

TENANT = "fptshop"

# The real failing session's two CSVs: the money column is spelled DIFFERENTLY, which is
# why ``compare_fields`` came back empty and why the new rules need a rename step.
BANK_COLUMNS = ("ref", "ngay", "dien_giai", "so_tien")
LEDGER_COLUMNS = ("ref", "ngay_ghi", "tai_khoan", "so_tien_ghi")
#: The same job with the money column spelled the SAME on both sides — no rename step is
#: needed, so the re-ground has to work WITHOUT a structural change too.
LEDGER_SAME_SPELLING = ("ref", "ngay_ghi", "tai_khoan", "so_tien")

PROSE_ONLY_RULE = {
    "id": "br_1", "condition": "chỉ báo chênh lệch trên 1.000 đồng",
    "action": "báo cáo", "priority": 1,
}
STRUCTURED_RULE = {
    **PROSE_ONLY_RULE,
    "check": {"column_role": "amount_diff", "op": "gt", "value": 1000, "unit": "VNĐ"},
}
RAISED_RULE = {
    **PROSE_ONLY_RULE,
    "check": {"column_role": "amount_diff", "op": "gt", "value": 50000, "unit": "VNĐ"},
}


def _analysis(rules: list[dict]) -> dict:
    """The teach-session analysis shape: two input files + one produced deliverable."""
    return {
        "domain_detected": "finance", "confidence": 0.9,
        "data_sources": [
            {"name": "Sao kê ngân hàng", "type": "file", "role": "input",
             "description": "Tệp sao kê ngân hàng."},
            {"name": "Sổ kế toán nội bộ", "type": "file", "role": "input",
             "description": "Sổ kế toán nội bộ."},
            {"name": "Báo cáo chênh lệch", "type": "file", "role": "output",
             "description": "Báo cáo chênh lệch."},
        ],
        "business_rules": rules, "decision_points": [], "human_gates": [],
        "summary": "Đối soát sao kê ngân hàng với sổ kế toán nội bộ.",
        "detailed_operations": [
            {"kind": "reconcile", "description": "Đối soát hai nguồn", "source_br": ["br_1"]},
            {"kind": "detect", "description": "Kiểm tra chênh lệch", "source_br": ["br_1"]},
        ],
    }


def _samples(ledger: tuple[str, ...]) -> list[UploadedSample]:
    return [UploadedSample("upload_1", "sao-ke.csv", BANK_COLUMNS),
            UploadedSample("upload_2", "so-ke-toan.csv", ledger)]


def _sample_columns(ledger: tuple[str, ...]) -> dict[str, Any]:
    """The session's persisted upload inventory — what ``read_uploaded_samples`` reads."""
    return {"upload_1": {"filename": "sao-ke.csv", "columns": list(BANK_COLUMNS)},
            "upload_2": {"filename": "so-ke-toan.csv", "columns": list(ledger)}}


def _built_draft(rules: list[dict], ledger: tuple[str, ...] = LEDGER_COLUMNS) -> dict[str, Any]:
    """A session blob exactly as the chat ``build_team`` door persists one: the composer's
    specs + graph + the historic proposal shape, plus the uploaded samples."""
    result = compose_team_from_analysis(
        _analysis(rules), tenant_id=TENANT, samples=_samples(ledger))
    assert result["ok"], result.get("issues")
    data = result["data"]
    graph = deepcopy(data["current_graph"])
    return {
        "session_id": "ts_a4689bd5a0a6", "tenant_id": TENANT, "name": "đối soát",
        "draft_version": 3, "analysis": _analysis(rules),
        "sample_columns": _sample_columns(ledger),
        "skill_specs": deepcopy(data["skill_specs"]), "current_graph": graph,
        "team_proposal": {"skills": deepcopy(data["skills"]), "new_types_needed": [],
                          "orchestration": {"edges": deepcopy(graph.get("edges") or []),
                                            "parallel_groups": []}},
    }


def _ops(specs: list[dict]) -> dict[str, dict]:
    """``{op kind: the op}`` across every spec — each composed skill carries exactly one."""
    return {str(op.get("kind")): op for spec in specs for op in spec.get("operations") or []
            if spec.get("skill_id", "").startswith("op_")}


def _op_of(specs: list[dict], skill_id: str) -> dict:
    spec = next(s for s in specs if s.get("skill_id") == skill_id)
    return spec["operations"][0]


def _skill_ids(specs: list[dict]) -> list[str]:
    return [str(s.get("skill_id")) for s in specs]


def _gate_codes(specs: list[dict], graph: dict, ledger: tuple[str, ...]) -> list[str]:
    """The activation gate's codes — the SAME validator pair the activate route calls."""
    from services.runtime.ai.contract_validator import contract_validate
    from services.runtime.ai.spec_workflow import build_workflow_definition

    definition = build_workflow_definition(
        graph, specs, workflow_id="wf_t14", name="Đối soát", domain="finance")
    known = sorted(set(BANK_COLUMNS) | set(ledger))
    return sorted({issue["code"] for issue in contract_validate(definition, known_columns=known)})


def _apply(draft: dict, patch: dict) -> dict:
    return {**draft, **patch}


# ── The write-door fake (same khuôn as test_teams_draft_coherence) ───────────


class _Locked:
    def __init__(self, data: dict):
        self.data = data

    def merge(self, patch: dict) -> int:
        self.data.update(patch)
        return 1


class _Store:
    def __init__(self, data: dict):
        self.data = data

    @contextmanager
    def locked_session(self, session_id: str, tenant_id: str):
        assert session_id == self.data["session_id"]
        assert tenant_id == self.data["tenant_id"]
        yield _Locked(self.data)


def _write_analysis(draft: dict, rules: list[dict], **kw: Any):
    """Commit a new analysis through the real write door, as the chat refine tool does."""
    store = _Store(draft)
    receipt = mutate_draft(
        store, draft["session_id"], draft["tenant_id"],
        action="submit_refined_analysis", target="analysis",
        build_patch=lambda _fresh: ({"analysis": _analysis(rules)}, ["analysis"]), **kw,
    )
    return store.data, receipt


# ── 1. The rule arriving late reaches the steps (exit gate a) ───────────────


def test_rule_recorded_after_the_build_reaches_tolerance_rename_and_predicate():
    """The ts_a4689bd5a0a6 shape: team built with the rule in PROSE only, then the model
    records the structured ``check`` through the chat write door. The three composer-owned
    params must follow, and the activation gate must stop refusing.

    REVERT-FIX DETECTOR: drop the ``reground_analysis_change`` call from ``mutate_draft``
    (or make ``reground_draft`` return ``{}``) and every assertion below fails — tolerance
    stays 0, there is no rename step, the predicate stays ``expr: True`` and the gate keeps
    answering NEEDS_REFINEMENT."""
    draft = _built_draft([PROSE_ONLY_RULE])
    before_ops = _ops(draft["skill_specs"])
    assert before_ops["reconcile"]["params"]["tolerance"] == 0
    assert before_ops["reconcile"]["params"]["compare_fields"] == []
    assert before_ops["detect"]["params"]["checks"][0]["predicate"] == "expr: True"
    assert _gate_codes(draft["skill_specs"], draft["current_graph"],
                       LEDGER_COLUMNS) == ["NEEDS_REFINEMENT"]

    after, receipt = _write_analysis(draft, [STRUCTURED_RULE])

    specs = after["skill_specs"]
    reconcile = _op_of(specs, "op_0_reconcile")
    detect = _op_of(specs, "op_1_detect")
    assert reconcile["params"]["tolerance"] == 1000
    assert reconcile["params"]["compare_fields"] == ["so_tien"]
    assert detect["params"]["checks"][0]["predicate"] == "expr: col['_match'] != 'match'"
    # The differently-spelled money column is bridged by the VISIBLE rename step, and the
    # reconcile reads ITS output (not the raw source) — the boundary the user can correct.
    align = _op_of(specs, "op_0_align")
    assert align["params"]["rules"] == [{"type": "rename", "map": {"so_tien_ghi": "so_tien"}}]
    assert reconcile["params"]["right_ref"] == "op_0_align_out"
    assert "op_0_align" in {n["id"] for n in after["current_graph"]["nodes"]}
    # …and activation is no longer refused.
    assert _gate_codes(specs, after["current_graph"], LEDGER_COLUMNS) == []
    # One commit: the re-ground rides the analysis write, it does not add a version.
    assert receipt.before_version == 3 and receipt.after_version == 4
    assert set(receipt.changed_fields) == {
        "analysis", "skill_specs", "current_graph", "team_proposal", "trial_status"}
    assert after["trial_status"] == {}  # trial marked stale like any other spec change


def test_raising_the_threshold_later_moves_only_the_number():
    """A rule that was already structured, with a NEW number: same steps, new tolerance.
    REVERT-FIX DETECTOR: without the params-only branch the tolerance stays 1000."""
    draft = _built_draft([STRUCTURED_RULE])
    assert _op_of(draft["skill_specs"], "op_0_reconcile")["params"]["tolerance"] == 1000
    after, _ = _write_analysis(draft, [RAISED_RULE])
    assert _op_of(after["skill_specs"], "op_0_reconcile")["params"]["tolerance"] == 50000
    assert _skill_ids(after["skill_specs"]) == _skill_ids(draft["skill_specs"])


def test_params_only_when_the_steps_do_not_change():
    """Same money-column spelling ⇒ no rename step is needed, so the chain membership and
    the canvas stay untouched while tolerance + predicate still follow the rule.
    REVERT-FIX DETECTOR: a re-ground that always rebuilds would change ``skill_specs``
    membership and replace ``current_graph`` here."""
    draft = _built_draft([PROSE_ONLY_RULE], LEDGER_SAME_SPELLING)
    patch = reground_draft(draft, old_analysis=_analysis([PROSE_ONLY_RULE]),
                           new_analysis=_analysis([STRUCTURED_RULE]))
    assert sorted(patch) == ["skill_specs", "team_proposal"]  # graph untouched
    assert _skill_ids(patch["skill_specs"]) == _skill_ids(draft["skill_specs"])
    reconcile = _op_of(patch["skill_specs"], "op_0_reconcile")
    assert (reconcile["params"]["tolerance"], reconcile["params"]["compare_fields"]) == (
        1000, ["so_tien"])
    assert _op_of(patch["skill_specs"], "op_1_detect")["params"]["checks"][0][
        "predicate"] == "expr: col['_match'] != 'match'"
    assert _gate_codes(patch["skill_specs"], draft["current_graph"],
                       LEDGER_SAME_SPELLING) == []
    # The embedded proposal card follows the spec, so the Đề xuất view cannot show stale ops.
    card = next(a for a in patch["team_proposal"]["skills"] if a["id"] == "op_0_reconcile")
    assert card["skill_spec"]["operations"][0]["params"]["tolerance"] == 1000


# ── 2. A hand-edited step is left exactly as it was (exit gate b) ───────────


def test_hand_edited_step_keeps_the_users_params():
    """The user set their own tolerance on the reconcile. A later rule change may move the
    OTHER (still composer-owned) steps, never theirs.

    REVERT-FIX DETECTOR: drop the stamp check in ``op_is_pristine`` and the user's 777
    is overwritten by the composer's 1000."""
    draft = _built_draft([PROSE_ONLY_RULE], LEDGER_SAME_SPELLING)
    edited = _op_of(draft["skill_specs"], "op_0_reconcile")
    edited["params"]["tolerance"] = 777              # a hand edit: params ≠ the stamp
    assert op_is_pristine(edited) is False

    patch = reground_draft(draft, old_analysis=_analysis([PROSE_ONLY_RULE]),
                           new_analysis=_analysis([STRUCTURED_RULE]))

    assert _op_of(patch["skill_specs"], "op_0_reconcile")["params"]["tolerance"] == 777
    # The untouched check step still follows the new rule — one hand edit does not freeze
    # the whole team.
    assert _op_of(patch["skill_specs"], "op_1_detect")["params"]["checks"][0][
        "predicate"] == "expr: col['_match'] != 'match'"


def test_a_hand_edited_step_blocks_the_structural_rebuild_instead_of_losing_it():
    """Differently-spelled columns NEED a new rename step, but one step is hand-edited, so
    rebuilding the chain would discard that edit. The honest outcome: no rebuild, the edit
    survives, and nothing is paired behind the user's back — the reconcile keeps its empty
    ``compare_fields`` (its documented honest degrade: present/missing per key, the user
    pairs the amounts in the step's form) instead of being pointed at a column the right
    source does not have.

    REVERT-FIX DETECTOR: make ``_is_rebuildable`` ignore pristineness and the hand-edited
    tolerance disappears."""
    draft = _built_draft([PROSE_ONLY_RULE])
    _op_of(draft["skill_specs"], "op_0_reconcile")["params"]["tolerance"] = 777

    patch = reground_draft(draft, old_analysis=_analysis([PROSE_ONLY_RULE]),
                           new_analysis=_analysis([STRUCTURED_RULE]))

    specs = patch.get("skill_specs", draft["skill_specs"])
    assert "op_0_align" not in _skill_ids(specs)                     # no step added
    reconcile = _op_of(specs, "op_0_reconcile")
    assert reconcile["params"]["tolerance"] == 777                   # the user's number stands
    assert reconcile["params"]["compare_fields"] == []               # no silent pairing
    assert reconcile["params"]["right_ref"] == "so_ke_toan_noi_bo_data"   # wiring untouched


def test_params_are_not_copied_onto_a_chain_that_lacks_the_new_step():
    """The user edited the CHECK step, so the chain may not be rebuilt — yet the reconcile
    is still the composer's own. Copying the freshly composed reconcile params onto it
    would aim ``compare_fields`` at ``so_tien`` while the right source still spells it
    ``so_tien_ghi``, and bind ``right_ref`` to an ``op_0_align_out`` that does not exist:
    a run-time break nobody asked for. The wiring comparison skips that op instead, so the
    step keeps showing — in its own form, where the user fixes it — that it carries no
    threshold yet.

    REVERT-FIX DETECTOR: drop the ``_wiring(op) != _wiring(fresh)`` guard in
    ``_params_patch`` and this reconcile is pointed at a column + an output that are not
    there."""
    draft = _built_draft([PROSE_ONLY_RULE])
    hand_written = "expr: col['so_tien'] > 1"
    _op_of(draft["skill_specs"], "op_1_detect")["params"]["checks"] = [
        {"id": "chk_1", "predicate": hand_written, "severity": "warn"}]

    patch = reground_draft(draft, old_analysis=_analysis([PROSE_ONLY_RULE]),
                           new_analysis=_analysis([STRUCTURED_RULE]))

    specs = patch.get("skill_specs", draft["skill_specs"])
    assert "op_0_align" not in _skill_ids(specs)
    reconcile = _op_of(specs, "op_0_reconcile")
    assert reconcile["params"]["right_ref"] == "so_ke_toan_noi_bo_data"
    assert reconcile["params"]["compare_fields"] == []
    assert reconcile["params"]["tolerance"] == 0
    assert _op_of(specs, "op_1_detect")["params"]["checks"][0]["predicate"] == hand_written


def test_a_user_added_step_is_never_replaced_by_a_rebuild():
    """Membership the user changed (an extra skill) rules out the wholesale rebuild.
    REVERT-FIX DETECTOR: drop the baseline-membership check in ``_is_rebuildable`` and the
    extra skill is dropped by the rebuild."""
    draft = _built_draft([PROSE_ONLY_RULE])
    extra = deepcopy(_op_of(draft["skill_specs"], "op_1_detect"))
    draft["skill_specs"].append({
        "skill_id": "my_own_step", "name": "An Tự Thêm", "skill_type": "detect",
        "mission": "bước của tôi", "inputs": [], "outputs": [{"name": "mine_out", "type": "table"}],
        "operations": [extra], "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": None}, "version": 1})

    patch = reground_draft(draft, old_analysis=_analysis([PROSE_ONLY_RULE]),
                           new_analysis=_analysis([STRUCTURED_RULE]))

    assert "my_own_step" in _skill_ids(patch.get("skill_specs", draft["skill_specs"]))


# ── 3. Pre-T-14 sessions: the baseline decides, nothing is guessed (exit gate c) ──


def _strip_stamps(draft: dict) -> dict:
    """A session built before the stamp existed: provenance keeps its lineage, no synth."""
    for spec in draft["skill_specs"]:
        for op in spec.get("operations") or []:
            if isinstance(op.get("provenance"), dict):
                op["provenance"].pop(SYNTH_KEY, None)
    return draft


def test_legacy_session_without_a_stamp_is_regrounded_when_params_are_the_composers():
    """No stamp, but the params ARE what the composer writes for the old rules ⇒ it is the
    composer's op and is re-grounded.

    REVERT-FIX DETECTOR: remove the baseline fallback from ``op_is_pristine`` and every
    pre-T-14 session stays stuck on NEEDS_REFINEMENT (the TD-0554 failure, unfixed)."""
    draft = _strip_stamps(_built_draft([PROSE_ONLY_RULE], LEDGER_SAME_SPELLING))
    assert op_is_pristine(_op_of(draft["skill_specs"], "op_1_detect")) is False  # no stamp

    patch = reground_draft(draft, old_analysis=_analysis([PROSE_ONLY_RULE]),
                           new_analysis=_analysis([STRUCTURED_RULE]))

    assert _op_of(patch["skill_specs"], "op_0_reconcile")["params"]["tolerance"] == 1000
    # Re-stamped, so the NEXT rule change needs no baseline at all.
    reconcile = _op_of(patch["skill_specs"], "op_0_reconcile")
    assert reconcile["provenance"][SYNTH_KEY]["params_hash"] == params_fingerprint(
        reconcile["params"])


def test_legacy_session_without_a_stamp_is_left_alone_when_params_differ():
    """No stamp AND params that are not the composer's output ⇒ somebody wrote them. Hands
    off, exactly as câu 10's design says.

    REVERT-FIX DETECTOR: let ``op_is_pristine`` default to True without a baseline match
    and this hand-written predicate is overwritten."""
    draft = _strip_stamps(_built_draft([PROSE_ONLY_RULE], LEDGER_SAME_SPELLING))
    hand_written = "expr: col['so_tien'] > 123"
    _op_of(draft["skill_specs"], "op_1_detect")["params"]["checks"] = [
        {"id": "chk_1", "predicate": hand_written, "severity": "warn"}]

    patch = reground_draft(draft, old_analysis=_analysis([PROSE_ONLY_RULE]),
                           new_analysis=_analysis([STRUCTURED_RULE]))

    specs = patch.get("skill_specs", draft["skill_specs"])
    assert _op_of(specs, "op_1_detect")["params"]["checks"][0]["predicate"] == hand_written


def test_no_old_analysis_means_only_stamped_ops_move():
    """Without a previous analysis there is no baseline, so an un-stamped op cannot be
    proven to be the composer's — it is left alone rather than guessed at."""
    draft = _strip_stamps(_built_draft([PROSE_ONLY_RULE], LEDGER_SAME_SPELLING))
    patch = reground_draft(draft, old_analysis=None,
                           new_analysis=_analysis([STRUCTURED_RULE]))
    assert patch == {}


# ── 4. Deleting the rule returns the scaffold (exit gate d) ─────────────────


def test_deleting_the_check_returns_the_scaffold_and_the_gate_blocks_again():
    """Removing the structured threshold must NOT silently keep the old number: the steps
    go back to the rule-less scaffold and the activation gate refuses again, which is what
    tells the user the rule is gone.

    REVERT-FIX DETECTOR: re-ground only when a check is PRESENT and the stale
    ``tolerance=1000`` survives the rule's deletion — a silently-wrong team."""
    draft = _built_draft([STRUCTURED_RULE])
    assert "op_0_align" in _skill_ids(draft["skill_specs"])

    after, _ = _write_analysis(draft, [PROSE_ONLY_RULE])

    specs = after["skill_specs"]
    assert "op_0_align" not in _skill_ids(specs)              # the bridge step is withdrawn
    reconcile = _op_of(specs, "op_0_reconcile")
    assert (reconcile["params"]["tolerance"], reconcile["params"]["compare_fields"]) == (0, [])
    assert reconcile["params"]["right_ref"] == "so_ke_toan_noi_bo_data"   # rewired back
    assert _op_of(specs, "op_1_detect")["params"]["checks"][0]["predicate"] == "expr: True"
    assert _gate_codes(specs, after["current_graph"], LEDGER_COLUMNS) == ["NEEDS_REFINEMENT"]


# ── 5. Idempotence + inertness (exit gate e) ────────────────────────────────


def test_running_twice_changes_nothing_the_second_time():
    """REVERT-FIX DETECTOR: forget to re-stamp in ``_params_patch`` and the second pass
    keeps rewriting (and would eventually look hand-edited to itself)."""
    draft = _built_draft([PROSE_ONLY_RULE])
    first = reground_draft(draft, old_analysis=_analysis([PROSE_ONLY_RULE]),
                           new_analysis=_analysis([STRUCTURED_RULE]))
    assert first
    second = reground_draft(_apply(draft, first), old_analysis=_analysis([STRUCTURED_RULE]),
                            new_analysis=_analysis([STRUCTURED_RULE]))
    assert second == {}


def test_a_patch_without_an_analysis_is_untouched():
    """A graph/spec-only commit must not drag a re-ground along."""
    draft = _built_draft([PROSE_ONLY_RULE])
    store = _Store(draft)
    receipt = mutate_draft(
        store, draft["session_id"], TENANT, action="apply_draft_operations", target="team",
        build_patch=lambda _f: ({"current_graph": {"nodes": [], "edges": []}}, ["current_graph"]),
    )
    assert set(receipt.changed_fields) == {"current_graph", "trial_status"}


def test_a_draft_with_no_team_yet_is_untouched():
    """Before the team exists the build itself reads the new rules — nothing to re-ground."""
    assert reground_draft({"tenant_id": TENANT}, old_analysis=_analysis([PROSE_ONLY_RULE]),
                          new_analysis=_analysis([STRUCTURED_RULE])) == {}


def test_the_canvas_the_user_arranged_survives_a_rebuild():
    """A rebuild re-composes the steps, not the user's canvas: dragged positions and node
    config are carried over for every surviving node."""
    draft = _built_draft([PROSE_ONLY_RULE])
    for node in draft["current_graph"]["nodes"]:
        if node["id"] == "op_1_detect":
            node["position"] = {"x": 999.0, "y": 42.0}
            node.setdefault("data", {})["config"] = {"mine": True}
    after, _ = _write_analysis(draft, [STRUCTURED_RULE])
    moved = next(n for n in after["current_graph"]["nodes"] if n["id"] == "op_1_detect")
    assert moved["position"] == {"x": 999.0, "y": 42.0}
    assert moved["data"]["config"] == {"mine": True}


# ── 6. Boundary shapes the re-ground crosses ───────────────────────────────


def test_the_stamp_validates_against_the_op_schema():
    """``provenance.synth`` rides the op schema's OPEN lineage object, so a stamped spec
    still validates — no op-level key was minted against ``additionalProperties: false``.

    REVERT-FIX DETECTOR: move the stamp to a top-level ``op['_synth']`` and this fails with
    an additional-properties error."""
    from services.runtime.specs.validator import validate_skill_spec

    for spec in _built_draft([STRUCTURED_RULE])["skill_specs"]:
        result = validate_skill_spec(spec)
        assert result.ok, [(e.path, e.message) for e in result.errors]
    stamped = _op_of(_built_draft([STRUCTURED_RULE])["skill_specs"], "op_0_reconcile")
    assert stamped["provenance"]["entry_mode"] == "analysis"     # lineage preserved
    assert stamped["provenance"][SYNTH_KEY]["by"] == "composer"


def test_the_stamp_describes_the_params_that_were_persisted():
    """The hash must cover the FINAL params (the wiring refs are merged in after synthesis),
    otherwise every freshly composed op would read as hand-edited."""
    for spec in _built_draft([STRUCTURED_RULE])["skill_specs"]:
        for op in spec["operations"]:
            if SYNTH_KEY in (op.get("provenance") or {}):
                assert op_is_pristine(op), (spec["skill_id"], op["kind"])


def test_hand_edits_committed_with_the_analysis_are_seen_as_hand_edits():
    """``apply_requirement_change`` writes the analysis AND the user's spec edits in ONE
    commit. The re-ground runs on that patched state, so the edit in the same commit is
    respected while the other steps still follow the new rule.

    REVERT-FIX DETECTOR: compute the re-ground from ``before`` instead of ``before+patch``
    and this commit's own spec edit is overwritten in the same transaction."""
    draft = _built_draft([PROSE_ONLY_RULE], LEDGER_SAME_SPELLING)
    edited_specs = deepcopy(draft["skill_specs"])
    _op_of(edited_specs, "op_0_reconcile")["params"]["tolerance"] = 777
    store = _Store(draft)
    mutate_draft(
        store, draft["session_id"], TENANT, action="apply_requirement_change",
        target="requirement",
        build_patch=lambda _f: ({"analysis": _analysis([STRUCTURED_RULE]),
                                 "skill_specs": edited_specs}, ["analysis", "skill_specs"]),
    )
    assert _op_of(store.data["skill_specs"], "op_0_reconcile")["params"]["tolerance"] == 777
    assert _op_of(store.data["skill_specs"], "op_1_detect")["params"]["checks"][0][
        "predicate"] == "expr: col['_match'] != 'match'"


# ── 7. The write door, on real Postgres (one transaction, one version) ─────


def test_write_door_commits_the_reground_in_the_same_transaction(pg_store):
    """The hook lives inside ``mutate_draft``'s row lock, so the analysis and the
    re-grounded specs land in ONE commit at ONE new version — never a half-updated draft
    another reader could see.

    REVERT-FIX DETECTOR: move the re-ground outside the lock (a second ``store.update``)
    and the version bumps twice / the blob is observable half-written."""
    from services.api.teams_session_store import TeamsSessionStore

    store = TeamsSessionStore(pg_store.dsn)
    session_id = store.create_session(TENANT, owner="u", name="đối soát")
    draft = _built_draft([PROSE_ONLY_RULE])
    store.update(session_id, analysis=draft["analysis"], sample_columns=draft["sample_columns"],
                 skill_specs=draft["skill_specs"], current_graph=draft["current_graph"],
                 team_proposal=draft["team_proposal"], draft_version=3)

    receipt = mutate_draft(
        store, session_id, TENANT, action="submit_refined_analysis", target="analysis",
        build_patch=lambda _f: ({"analysis": _analysis([STRUCTURED_RULE])}, ["analysis"]),
    )

    assert receipt.after_version == 4                       # exactly one bump
    stored = store.get(session_id)
    assert stored["draft_version"] == 4
    assert _op_of(stored["skill_specs"], "op_0_reconcile")["params"]["tolerance"] == 1000
    assert "op_0_align" in _skill_ids(stored["skill_specs"])
    assert _gate_codes(stored["skill_specs"], stored["current_graph"], LEDGER_COLUMNS) == []


def test_write_door_respects_the_version_cas(pg_store):
    """A stale writer is still rejected fail-loud — the re-ground does not weaken the CAS."""
    from services.api.teams_draft_mutations import DraftStaleError
    from services.api.teams_session_store import TeamsSessionStore

    store = TeamsSessionStore(pg_store.dsn)
    session_id = store.create_session(TENANT, owner="u", name="đối soát")
    draft = _built_draft([PROSE_ONLY_RULE])
    store.update(session_id, analysis=draft["analysis"], sample_columns=draft["sample_columns"],
                 skill_specs=draft["skill_specs"], current_graph=draft["current_graph"],
                 team_proposal=draft["team_proposal"], draft_version=6)
    with pytest.raises(DraftStaleError):
        mutate_draft(
            store, session_id, TENANT, action="submit_refined_analysis", target="analysis",
            build_patch=lambda _f: ({"analysis": _analysis([STRUCTURED_RULE])}, ["analysis"]),
            expect_version=5,
        )
    stored = store.get(session_id)
    assert stored["draft_version"] == 6
    assert _op_of(stored["skill_specs"], "op_0_reconcile")["params"]["tolerance"] == 0


# ── 7. The re-ground never costs the user their write (senior review, P1) ───


def test_a_malformed_analysis_is_still_written_and_does_not_reground():
    """An analysis the COMPOSER cannot read must still be persisted.

    ``chat_requirement_change.prepare_analysis`` only asserts "analysis is an object" plus
    the required KEYS — never the value shapes — so a model that writes ``data_sources`` as
    prose instead of a list reaches ``mutate_draft``. The composer then raises
    (``spec_inputs._is_generated_source`` does ``src.get(...)`` on a str), and because the
    re-ground runs INSIDE the row lock that exception used to fail the user's analysis
    edit — a best-effort enhancement breaking a write that succeeded before T-14.

    REVERT-FIX DETECTOR: remove the ``except Exception`` boundary in ``reground_draft``
    and this raises ``AttributeError`` out of the write door instead of committing."""
    draft = _built_draft([PROSE_ONLY_RULE])
    malformed = {**_analysis([STRUCTURED_RULE]), "data_sources": "sao kê và sổ kế toán"}

    store = _Store(draft)
    receipt = mutate_draft(
        store, draft["session_id"], draft["tenant_id"],
        action="submit_refined_analysis", target="analysis",
        build_patch=lambda _fresh: ({"analysis": malformed}, ["analysis"]),
    )

    # The write lands, and ONLY the analysis changed: degrade-to-resolvable, not fail-loud,
    # because the activate gate still refuses the un-grounded ops with a cause the user sees.
    assert receipt.after_version == 4
    assert store.data["analysis"]["data_sources"] == "sao kê và sổ kế toán"
    assert set(receipt.changed_fields) == {"analysis", "trial_status"}
    assert _op_of(store.data["skill_specs"], "op_0_reconcile")["params"]["tolerance"] == 0
    assert _gate_codes(store.data["skill_specs"], store.data["current_graph"],
                       LEDGER_COLUMNS) == ["NEEDS_REFINEMENT"]
    # The door itself answers "nothing to re-ground" rather than propagating.
    assert reground_draft(_apply(draft, {"analysis": malformed}),
                          old_analysis=draft["analysis"], new_analysis=malformed) == {}


def test_a_malformed_previous_analysis_does_not_disable_the_reground():
    """Only the BASELINE is unreadable here — the stored ``analysis`` a team was built from
    is historical data that may be junk, and a stamped op needs no baseline at all. Losing
    the whole re-ground over it would resurrect TD-0554 for exactly those sessions.

    REVERT-FIX DETECTOR: narrow ``_compose``'s catch back to a type list and the composer's
    AttributeError escapes to ``reground_draft``'s boundary, which (correctly, at that
    level) declines EVERYTHING — so the tolerance stays 0 instead of following the rule."""
    draft = _built_draft([PROSE_ONLY_RULE], LEDGER_SAME_SPELLING)
    new_analysis = _analysis([STRUCTURED_RULE])

    patch = reground_draft(_apply(draft, {"analysis": new_analysis}),
                           old_analysis={"data_sources": "prose", "business_rules": "prose"},
                           new_analysis=new_analysis)

    assert sorted(patch) == ["skill_specs", "team_proposal"]
    assert _op_of(patch["skill_specs"], "op_0_reconcile")["params"]["tolerance"] == 1000
    assert _gate_codes(patch["skill_specs"], draft["current_graph"],
                       LEDGER_SAME_SPELLING) == []


def test_a_corrupt_draft_blob_declines_the_reground_instead_of_failing_the_write():
    """The boundary also covers the paths BELOW the composer. A legacy/corrupt session whose
    persisted ``team_proposal`` is not an object makes the structural rebuild raise
    ``TypeError`` ( ``{**proposal}`` ), and that must cost the re-ground, not the write.

    REVERT-FIX DETECTOR: remove the ``except Exception`` boundary in ``reground_draft`` and
    the ``TypeError`` escapes the write door."""
    draft = _built_draft([PROSE_ONLY_RULE])
    new_analysis = _analysis([STRUCTURED_RULE])
    corrupt = _apply(draft, {"analysis": new_analysis, "team_proposal": "đề xuất"})

    assert reground_draft(corrupt, old_analysis=draft["analysis"],
                          new_analysis=new_analysis) == {}

    store = _Store({**draft, "team_proposal": "đề xuất"})
    receipt = mutate_draft(
        store, draft["session_id"], draft["tenant_id"],
        action="submit_refined_analysis", target="analysis",
        build_patch=lambda _fresh: ({"analysis": new_analysis}, ["analysis"]),
    )
    assert receipt.after_version == 4
    assert set(receipt.changed_fields) == {"analysis", "trial_status"}


def test_the_rebuilt_graph_orders_parallel_groups_like_the_graph_write_door():
    """``parallel_groups`` keeps GRAPH order — the order ``build_graph_operations_patch``
    produces — so the same graph cannot serialize two different groupings depending on which
    write door last touched it. (The composed reconciliation chain is linear, so the
    difference only shows on a fan-out; the carry-over helper is exercised directly.)

    REVERT-FIX DETECTOR: feed ``sorted(...)`` node ids to ``_find_parallel_groups`` in
    ``_carry_node_state`` and the two doors disagree on the group member order below."""
    from services.runtime.ai._reground_ops import _carry_node_state
    from services.runtime.ai.orchestration_designer import _find_parallel_groups

    # Two siblings whose GRAPH order is the reverse of their sorted order.
    fresh = {
        "nodes": [{"id": "src"}, {"id": "zeta"}, {"id": "alpha"}],
        "edges": [{"source": "src", "target": "zeta"}, {"source": "src", "target": "alpha"}],
        "parallel_groups": [],
    }
    carried = _carry_node_state(fresh, {"nodes": [{"id": "src", "position": {"x": 5, "y": 6}}]})

    door_groups = _find_parallel_groups(
        [n["id"] for n in fresh["nodes"]],
        [{"source": e["source"], "target": e["target"]} for e in fresh["edges"]],
    )
    assert carried["parallel_groups"] == door_groups == [["zeta", "alpha"]]
    assert carried["nodes"][0]["position"] == {"x": 5, "y": 6}  # canvas state still carried
