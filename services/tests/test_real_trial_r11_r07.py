"""R-11 + R-07 — the trial must be REAL (no false-green) + recording-session derive.

These tests pin the two confirmed defects from trace ``wf_c2810450-7fc`` shut:

  * D1 (false-green) — a spec'd skill whose preview fixture only carries the SINGULAR
    ``"input"`` JSON sketch (the old dead ``fixture.get("inputs")`` branch) now runs
    the REAL interpreter (mode "executed"), not the blanket mock "pass". Backed by
    ``generate_spec_fixtures`` synthesizing real DataFrame inputs.
  * D2 (synthetic-by-design) — the REAL trial (Mode B) replays a taught browser
    recording for real (reusing ``resolve_browser_recording_fetch_data``); with NO
    recording/session the fetch op honestly shows "simulated" and NEVER satisfies the
    publish gate.

Plus R-07: ``spec_workflow.derive_required_sessions`` detects a recording-fetch op as a
session requirement so Mode B binds the right login session and the run form gates on it.
"""
from __future__ import annotations

import pandas as pd
import pytest

from services.runtime.ai import trial_runner
from services.runtime.ai.trial_runner import run_real_trial, run_trial
from services.runtime.ai.spec_workflow import derive_required_sessions
from services.api.routes_teams_trial import _inject_intake_sample_fixtures
from services.api._teams_trial_fixtures import (
    SampleFixtureResolutionError,
    sample_resolution_not_ready,
)


@pytest.fixture(autouse=True)
def _mock_env(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")


# ── spec builders ────────────────────────────────────────────────────────────
def _transform_spec(skill_id: str = "an_clean") -> dict:
    return {
        "skill_id": skill_id, "name": "An Clean", "skill_type": "transform",
        "mission": "Bỏ dòng trống",
        "inputs": [{"name": "raw", "type": "table", "source": "user"}],
        "outputs": [{"name": "cleaned", "type": "table"}],
        "operations": [{
            "id": "cleaned", "kind": "transform", "input_ref": "raw",
            "params": {"rules": [
                {"type": "drop_rows", "predicate": "expr: amount == null"},
            ]},
        }],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": ""},
        "provenance": {"source_br": [], "generated_by": "test", "confidence": 1.0},
        "version": 1,
    }


def _recording_fetch_spec(skill_id: str = "an_fetch", recording_id: str = "rec_real_123") -> dict:
    return {
        "skill_id": skill_id, "name": "An Tải Xuất", "skill_type": "fetch",
        "mission": "Phát lại phiên ghi để tải báo cáo",
        "inputs": [], "outputs": [{"name": "portal_raw", "type": "table"}],
        "operations": [{
            "id": "op_portal_fetch", "kind": "fetch",
            "params": {"source": "recording", "access_method": "browser_recording",
                       "recording_id": recording_id},
        }],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": ""},
        "provenance": {"source_br": [], "generated_by": "test", "confidence": 1.0},
        "version": 1,
    }


def _team(spec: dict) -> tuple[dict, dict]:
    aid = spec["skill_id"]
    team = {"skills": [{"id": aid, "name": spec["name"], "skill_spec": spec}]}
    graph = {"nodes": [{"id": aid}], "edges": []}
    return team, graph


# ── D1: false-green killed — spec'd skill runs REAL even on a singular-key fixture ──
class TestD1RealInterpreter:
    def test_singular_input_fixture_still_runs_real(self):
        """The old dead branch: preview fixture key is "input" (singular). The trial
        must NOT fall to the mock — it synthesizes real frames and executes for real."""
        team, graph = _team(_transform_spec())
        # ONLY the singular "input" JSON sketch — the exact shape generate_sample_data
        # emits that used to make fx_inputs None → mock "pass".
        fixtures = {"an_clean": {"input": {"foo": "bar"}, "expected_output": {}}}
        out = run_trial(team, graph, fixtures)
        r = out["data"]["results"][0]
        assert r["mode"] == "executed", "D1 regression: spec'd skill fell to the mock"
        assert r["status"] == "pass"

    def test_real_uploaded_sample_takes_precedence(self):
        """When the user uploads a real sample (plural "inputs"), it is used directly."""
        team, graph = _team(_transform_spec())
        raw = pd.DataFrame({"amount": [10.0, None, 30.0]})
        fixtures = {"an_clean": {"inputs": {"raw": raw}}}
        out = run_trial(team, graph, fixtures)
        r = out["data"]["results"][0]
        assert r["mode"] == "executed"
        assert r["status"] == "pass"

    def test_unspecd_skill_still_mocks(self):
        """A genuinely un-spec'd node is the ONLY place the mock remains — marked
        "simulated" so the gate never reads it as a real pass."""
        team = {"skills": [{"id": "a1", "name": "A", "config_draft": {}}]}
        graph = {"nodes": [{"id": "a1"}], "edges": []}
        out = run_trial(team, graph, {})
        r = out["data"]["results"][0]
        assert r["mode"] == "simulated"

    def test_intake_row_sample_overrides_synthetic_upload_fixture(self):
        spec = {
            "skill_id": "file_cqt", "name": "Upload", "skill_type": "form_upload",
            "inputs": [{"name": "file_cqt_upload", "type": "table", "source": "upload"}],
        }
        synth = {"file_cqt": {"inputs": {
            "file_cqt_upload": pd.DataFrame({"txn_id": [1], "amount": [10]})
        }}}
        sess = {"intake_spec": {"sample_columns": {
            "file_cqt_upload": {
                "filename": "cqt.xlsx",
                "columns": ["Nam sinh"],
                "row_sample": [{"Nam sinh": 1990}],
            }
        }}}

        assert _inject_intake_sample_fixtures(synth, [spec], sess) is True
        frame = synth["file_cqt"]["inputs"]["file_cqt_upload"]
        assert list(frame.columns) == ["Nam sinh"]

    def test_intake_row_sample_merges_and_wraps_folder_upload(self):
        spec = {
            "skill_id": "folder_cqt", "name": "Upload", "skill_type": "form_upload",
            "inputs": [
                {"name": "folder_cqt_upload", "type": "file[]", "source": "upload"},
                {"name": "keep", "type": "table", "source": "user"},
            ],
        }
        keep = pd.DataFrame({"keep": [1]})
        synth = {"folder_cqt": {"inputs": {"keep": keep}}}
        sess = {"intake_spec": {"sample_columns": {
            "folder_cqt_upload": {"row_sample": [{"real_col": "x"}]},
        }}}

        assert _inject_intake_sample_fixtures(synth, [spec], sess) is True
        assert synth["folder_cqt"]["inputs"]["keep"] is keep
        assert isinstance(synth["folder_cqt"]["inputs"]["folder_cqt_upload"], list)
        assert list(synth["folder_cqt"]["inputs"]["folder_cqt_upload"][0].columns) == ["real_col"]

    def test_intake_files_array_shape_is_read(self):
        """Boundary with MR !343: the intake layer now stores each slot as
        ``{__slot__, files: [{filename, columns, row_sample}], columns}`` —
        row_sample lives INSIDE files[], not at the slot top level. The injector
        must read it there (else sample_available wrongly stays False)."""
        spec = {
            "skill_id": "file_cqt", "name": "Upload", "skill_type": "form_upload",
            "inputs": [{"name": "file_cqt_upload", "type": "table", "source": "upload"}],
        }
        synth: dict = {}
        sess = {"intake_spec": {"sample_columns": {
            "intake:CQT": {
                "__slot__": "intake:CQT",
                "columns": ["Nam sinh"],
                "files": [{
                    "filename": "file_cqt_upload.xlsx",
                    "columns": ["Nam sinh"],
                    "row_sample": [{"Nam sinh": 1990}],
                }],
            }
        }}}

        assert _inject_intake_sample_fixtures(synth, [spec], sess) is True
        frame = synth["file_cqt"]["inputs"]["file_cqt_upload"]
        assert list(frame.columns) == ["Nam sinh"]


# ── TD-0053: ≥2 upload sources — each skill gets ITS OWN sample; no cross-assignment ──
class TestMultiSourceSampleIsolation:
    @staticmethod
    def _upload_spec(skill_id: str, input_name: str) -> dict:
        return {
            "skill_id": skill_id, "name": f"Nguồn {skill_id}", "skill_type": "form_upload",
            "inputs": [{"name": input_name, "type": "table", "source": "upload"}],
        }

    def test_two_sources_each_skill_gets_its_own_sample(self):
        """The regression: two ``intake:<source>`` slots, matched to ``<skill_id>_upload``
        inputs by the canonical slugify — source #2 must get ITS sample, not source #1's.
        The old code fell back to the FIRST dict-iteration sample for both."""
        specs = [self._upload_spec("cqt", "cqt_upload"),
                 self._upload_spec("frt", "frt_upload")]
        sess = {"intake_spec": {"sample_columns": {
            "intake:cqt": {"__slot__": "intake:cqt", "files": [
                {"filename": "a.xlsx", "columns": ["ColA"], "row_sample": [{"ColA": 1}]}]},
            "intake:frt": {"__slot__": "intake:frt", "files": [
                {"filename": "b.xlsx", "columns": ["ColB"], "row_sample": [{"ColB": 2}]}]},
        }}}
        synth: dict = {}
        assert _inject_intake_sample_fixtures(synth, specs, sess) is True
        assert list(synth["cqt"]["inputs"]["cqt_upload"].columns) == ["ColA"]
        # The crux: frt gets ColB, NOT ColA (no cross-assignment).
        assert list(synth["frt"]["inputs"]["frt_upload"].columns) == ["ColB"]

    def test_two_sources_resolve_by_raw_input_name_slot(self):
        """Slots keyed directly by the input name (the sample-columns ``input_name``
        fallback) also resolve to their own skill, not the first sample."""
        specs = [self._upload_spec("cqt", "cqt_upload"),
                 self._upload_spec("frt", "frt_upload")]
        sess = {"intake_spec": {"sample_columns": {
            "cqt_upload": {"row_sample": [{"ColA": 1}]},
            "frt_upload": {"row_sample": [{"ColB": 2}]},
        }}}
        synth: dict = {}
        assert _inject_intake_sample_fixtures(synth, specs, sess) is True
        assert list(synth["cqt"]["inputs"]["cqt_upload"].columns) == ["ColA"]
        assert list(synth["frt"]["inputs"]["frt_upload"].columns) == ["ColB"]

    def test_two_sources_partial_miss_leaves_that_input_absent_not_cross_assigned(self):
        """≥2 upload sources, source #2 has NO sample (spec trial-sample-grounding R-2 / 1-B).

        BEHAVIOUR CHANGE vs TD-0053: this no longer refuses the whole run. TD-0053 fired here
        only because the alternative back then was a silent first-sample fallback that would
        corrupt source #2's columns. That cross-assign is gone — the input is simply left
        ABSENT, and ``trial_runner`` reports THAT skill as ``simulated`` naming the source. The
        branch that DOES have a sample still earns a real verdict in the same run, which the
        old whole-run refusal made impossible."""
        specs = [self._upload_spec("cqt", "cqt_upload"),
                 self._upload_spec("frt", "frt_upload")]
        sess = {"intake_spec": {"sample_columns": {
            "intake:cqt": {"__slot__": "intake:cqt", "files": [
                {"filename": "a.xlsx", "columns": ["ColA"], "row_sample": [{"ColA": 1}]}]},
        }}}  # only cqt uploaded — frt has no sample
        synth: dict = {}
        assert _inject_intake_sample_fixtures(synth, specs, sess) is True

        # cqt got ITS OWN sample …
        assert list(synth["cqt"]["inputs"]["cqt_upload"].columns) == ["ColA"]
        # … and frt got NOTHING — never source #1's frame (the cross-assign this guards).
        assert "frt_upload" not in synth["frt"]["inputs"]

    def test_no_source_has_a_sample_refuses_the_run(self):
        """R-2 (b): when EVERY upload source is missing its sample there is nothing to verify,
        so the run is refused up front with one actionable verdict — not a screen of "Mô
        phỏng" rows carrying no signal."""
        specs = [self._upload_spec("cqt", "cqt_upload"),
                 self._upload_spec("frt", "frt_upload")]
        with pytest.raises(SampleFixtureResolutionError) as ei:
            _inject_intake_sample_fixtures({}, specs, {"intake_spec": {"sample_columns": {}}})
        assert ei.value.skill_id in ("cqt", "frt")
        verdict = sample_resolution_not_ready(ei.value, mode="sample")
        assert verdict["not_ready"] is True and verdict["real_pass"] is False
        assert verdict["blocking"][0]["code"] == "MISSING_SAMPLE_FOR_SOURCE"

    def test_fetch_only_team_is_untouched_by_the_upload_rules(self):
        """R-6: a team with no upload source keeps running exactly as before — no refusal, no
        injection, whatever samples happen to sit in the session."""
        assert _inject_intake_sample_fixtures({}, [_transform_spec()], {"intake_spec": {}}) is False

    def test_single_source_keeps_harmless_fallback(self):
        """One upload source is unchanged: a slot whose id does not match the input name
        (``intake:CQT`` vs ``file_cqt_upload``) still resolves via the single-frame fallback
        — no fail-loud, no regression to the existing 1-source flow."""
        spec = self._upload_spec("file_cqt", "file_cqt_upload")
        sess = {"intake_spec": {"sample_columns": {
            "intake:CQT": {"__slot__": "intake:CQT", "files": [
                {"filename": "x.xlsx", "columns": ["Nam sinh"], "row_sample": [{"Nam sinh": 1990}]}]},
        }}}
        synth: dict = {}
        assert _inject_intake_sample_fixtures(synth, [spec], sess) is True
        assert list(synth["file_cqt"]["inputs"]["file_cqt_upload"].columns) == ["Nam sinh"]


# ── D2 / Mode B: recording replay for real; no recording/session → simulated ──
class TestD2ModeB:
    def test_mode_b_without_context_is_simulated_not_green(self):
        team, graph = _team(_recording_fetch_spec())
        out = run_real_trial(team, graph, mode="B")  # no store/session/tenant
        r = out["data"]["results"][0]
        assert r["mode"] == "simulated"
        assert r["status"] == "simulated"
        assert out["data"]["real_pass"] is False
        assert out["data"]["any_simulated"] is True
        assert out["data"]["overall_status"] == "simulated"

    def test_mode_b_replays_recording_for_real(self, monkeypatch):
        """With a replay context, Mode B feeds the downloaded frame to the interpreter
        and the recording-backed skill executes for REAL (mode "executed")."""
        downloaded = pd.DataFrame({"sku": ["S1", "S2"], "price": [10.0, 20.0]})

        async def _fake_resolve(skill_spec, fetch, *, run_id, task_id, inputs, store):
            # Mirror the production return shape: {op_id: DataFrame} under fetch_data.
            return {"fetch_data": {"op_portal_fetch": downloaded}}

        monkeypatch.setattr(
            "services.runtime.activities.recording_fetch.resolve_browser_recording_fetch_data",
            _fake_resolve,
        )
        team, graph = _team(_recording_fetch_spec())
        out = run_real_trial(
            team, graph, mode="B",
            run_id="run_1", tenant_id="fptshop",
            session_worker_map={"sess_cqt": "an_fetch"}, store=object(),
        )
        r = out["data"]["results"][0]
        assert r["mode"] == "executed", "Mode B did not run the recording fetch for real"
        assert r["status"] in ("pass", "fail")  # real verdict, never "simulated"
        assert out["data"]["real_pass"] is True
        assert out["data"]["overall_status"] == "pass"

    def test_mode_b_replay_failure_is_honest_simulated(self, monkeypatch):
        """A fail-closed replay (no session / empty download) → simulated, never green."""
        async def _boom(skill_spec, fetch, *, run_id, task_id, inputs, store):
            raise RuntimeError("no bound login session")

        monkeypatch.setattr(
            "services.runtime.activities.recording_fetch.resolve_browser_recording_fetch_data",
            _boom,
        )
        team, graph = _team(_recording_fetch_spec())
        out = run_real_trial(
            team, graph, mode="B",
            run_id="run_1", tenant_id="fptshop",
            session_worker_map={"sess_cqt": "an_fetch"}, store=object(),
        )
        r = out["data"]["results"][0]
        assert r["mode"] == "simulated"
        assert out["data"]["real_pass"] is False

    def test_mode_a_never_real_pass(self):
        """Mode A is logic-only — even an all-green sample run is NOT a publish-pass."""
        team, graph = _team(_transform_spec())
        raw = pd.DataFrame({"amount": [10.0, 20.0]})
        out = run_real_trial(team, graph, mode="A", sample_fixtures={"an_clean": {"inputs": {"raw": raw}}})
        assert out["data"]["real_pass"] is False  # Mode A never satisfies the gate
        assert out["data"]["overall_status"] == "pass"  # logic is fine
        assert out["data"]["mode"] == "sample"

    def test_invalid_mode_rejected(self):
        team, graph = _team(_transform_spec())
        out = run_real_trial(team, graph, mode="C")
        assert out["ok"] is False
        assert out["error"] == "INVALID_MODE"


# ── R-07: derive_required_sessions detects a recording-fetch op ──────────────
class TestDeriveRequiredSessions:
    def test_real_recording_is_a_session_requirement(self):
        got = derive_required_sessions([_recording_fetch_spec(recording_id="rec_real_9")])
        assert got == [{
            "source_system": "browser_recording", "kind": "browser_replay",
            "skill_id": "an_fetch", "recording_id": "rec_real_9", "pending": False,
        }]

    def test_pending_recording_flagged_pending(self):
        got = derive_required_sessions([_recording_fetch_spec(recording_id="rec_pending_an_fetch")])
        assert len(got) == 1
        assert got[0]["pending"] is True
        assert got[0]["recording_id"] == "rec_pending_an_fetch"

    def test_non_recording_spec_yields_empty(self):
        assert derive_required_sessions([_transform_spec()]) == []

    def test_from_built_definition_steps(self):
        spec = _recording_fetch_spec()
        definition = {"steps": [{"id": "n1", "config": {"skill_spec": spec}}]}
        got = derive_required_sessions(definition)
        assert len(got) == 1
        assert got[0]["source_system"] == "browser_recording"

    def test_deduped_across_steps_sharing_a_recording(self):
        spec = _recording_fetch_spec(recording_id="rec_shared")
        definition = {"steps": [
            {"id": "n1", "config": {"skill_spec": spec}},
            {"id": "n2", "config": {"skill_spec": spec}},
        ]}
        got = derive_required_sessions(definition)
        assert len(got) == 1  # one recording shared across two steps → counted once

    def test_malformed_input_is_fail_open_empty(self):
        assert derive_required_sessions({}) == []
        assert derive_required_sessions([]) == []
        assert derive_required_sessions({"steps": "not-a-list"}) == []
