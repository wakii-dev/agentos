# ams-w2-handoff-item-version — Stage 1a done (T-1: R-1 + R-3, pack agent)

> Spec `docs/specs/ams-w2-handoff-item-version.html` · Issue #2239 · branch `fix/2239-ams-w2-handoff-item-version` (base `ci` 5de1d7c7) · not committed.

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json` | 5 handoff steps: `params.item_version = "${s00a_jira_get_issue.updated?}"` (next to `item_key`) + `skill_ref` `workflow_handoff` 1.1.0 → **1.2.0**; versions INC-07.1 2.0.2 · INC-14.1 2.0.2 · INC-15.1 1.7.1 · INC-15.2 2.2.3; `_comment` #2239 appended |
| `services/runtime/workforce_seed/packs/authoring/ams-w2-order-payment-investigation.json` | same 5 steps / 4 versions in the overlay; `pack._comment` #2239 appended |
| `services/tests/test_ams_2239_w2_handoff_item_version.py` | new, 146 LOC, 16 tests |
| `services/tests/test_ams_2177_inc071_aegis.py` · `test_ams_2171_inc141_aegis.py` · `test_s3_w2_pack.py` · `test_ams_2231_payment_history_types.py` · `test_ams_2055_inc152_aegis.py` | version pins (07.1 2.0.2, 14.1 2.0.2, 15.1 1.7.1) and `s03d/s04e_handoff` → `workflow_handoff` 1.2.0 |

`packs/drafts/ams-w2-…json` has none of these steps' `item_key` (0 hits) — untouched.

## Where `item_version` lives and why

- Pack step (`type: ai_generated`, `skill_ref: workflow_handoff`) → `skill_library.apply_params(spec, step.params)` fills the skill's op `workflow_call.params` → `handoff_compile._handoff_inputs` → handoff step `inputs` → `${}` resolved → `triggers/workflows.py::handoff_payload` reads `resolved["item_version"]`. So it lives in **`params`**, next to `item_key` (W1-01 `s07c_action` template).
- **Surprise:** `workflow_handoff@1.1.0` (what all 5 steps pinned) declares no `item_version` and its op does not map one — adding the param alone would never reach the handoff. Only **1.2.0** (#2190) carries it, so the 5 steps now pin 1.2.0 (same L1 governance; W1-01 did the same in #2190).
- `s00a_jira_get_issue` exists in all 4 workflows (`mcp_jira_jira_get_issue` 1.0.3 in 07.1/15.1/15.2, 1.1.0 in 14.1); both library versions declare output `updated`. `?` ⇒ a missing `updated` resolves empty ⇒ `handoff_payload` drops the key ⇒ pre-#2190 behaviour.
- `s03f_handoff` (INC-14.1 → W1-04, `item_key ${issue_key}:reply`) included as the brief/spec list it.

## Tests (offline, `--noconftest`, venv of the main checkout)

- New file: **16 passed**; on a clean `origin/ci` copy the same file is **13 failed / 3 passed** (the 3 `reuse_reason` cases test the existing #2190 rule) ⇒ red when reverted.
  - (a) generic scan over every workflow of the finished pack AND the overlay: any `workflow_handoff` step with a non-empty `item_key` needs a non-empty `item_version` containing `.updated` and `workflow_handoff@1.2.0`; asserts the 5 known steps are found (not vacuous).
  - each known step: version from the run's own `s00a_jira_get_issue`, whose library output declares `updated`; the step compiles (apply_params → compile_handoff_step → handoff_payload) to a payload carrying the Jira timestamp, and none when `updated` is missing.
  - (c) `handoff_version.reuse_reason` with a fake chain store on a Jira-format `updated`: after chain end ⇒ `None`, before ⇒ `not_newer`, empty ⇒ `no_version`.
  - (b) versions in pack + overlay, pack_version 0.4.0, `#2239` last `_comment` in both.
- Related suite (14 files + new): branch **280 passed, 4 failed, 2 errors**; `origin/ci` **264 passed, 4 failed, 2 errors** — identical red list, same assertion lines (pre-existing):
  - `test_s3_w2_pack::test_the_finished_pack_is_the_draft_plus_the_overlay` — overlay/drafts drift on `ci` (#2213/#2218 `_comment`, `jira_get_user_access`, input order …). `finished_text()` vs pack diff is byte-identical on branch and base (528 lines) ⇒ this change adds no drift.
  - `test_ams_2055_inc152_aegis` ×2 (pins 2.2.0 and table 1.17.0; already stale on `ci`), `test_ams_2065…::test_every_aegis_lookup…` (does not list INC-07.1 from #2177).
  - ERROR `test_s3_w2_pack::test_installs…` / `test_w2_w3_w4_install…` — fixture `self_hosted_llm` (conftest; `--noconftest`).
- Broader run (51 test files naming the W2 pack / the 4 workflows / `workflow_handoff`, `-n 8`): branch and `origin/ci` both **1326 passed, 24 failed, 57 errors** — the failing/erroring LIST is identical (`diff` empty). The 57 errors are PG/conftest fixtures absent under `--noconftest` (e.g. `test_dwf_handoff.py`, `test_s1c_data_pilot.py`); the 24 failures are pre-existing drift on `ci` (`test_s1d_finish`, `test_s1d_handoff_contract`, `test_s1_w1_pack`, `test_ams_2055/2065/2077/2108/2126/2132`, …). The branch tree also holds stage 1b's runtime edits.
- `ruff check` on the new test: clean (the changed lines add no finding; `test_ams_2177…` has a pre-existing E741 on line 30).

## Golden (`_golden_fake_engine.run_golden`, tenant long_chau)

| Workflow | origin/ci | branch |
|---|---|---|
| wf_ams_inc_07_1 | 9 cases, 0 red | 9 cases, 0 red |
| wf_ams_inc_14_1 | 13 cases, 0 red | 13 cases, 0 red |
| wf_ams_inc_15_1 | 23 cases, 0 red | 23 cases, 0 red |
| wf_ams_inc_15_2 | 12 cases, 0 red | 12 cases, 0 red |

## Notes for the orchestrator

- Overlay `pack._comment` lacked the #2213/#2218 lines already (pre-existing drift) — #2239 was appended to both lists, nothing reordered.
- The overlay file has one pre-existing mis-indented `_comment` line (#2158 item 2); the round-trip would re-indent it, so it was kept as is to keep the diff to intended lines only.
- T-3 (E2E, after merge): CI needs INC-15.1 ≥ 1.7.1, INC-15.2 2.2.3 published over the hand-published 1.7.0 / 2.1.0.
