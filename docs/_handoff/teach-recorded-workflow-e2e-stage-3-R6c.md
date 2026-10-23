# teach-recorded-workflow-e2e — golden round 6 · R6c (Context / Orchestration) — group G

Agent `teach_r6c`. Not committed. No deploy, no golden (orchestrator measures).

## 1. §13.3 write-up (before code)

* **Reproduce.** `compose_team_from_analysis` on a grounded analysis with two device sources
  `Doanh thu Miền Bắc` / `Doanh thu Miền Nam` (`fixed_params` `{region: MB|MN, kind: x}`, no
  `recording_group`, no `iterate`, no URL) ⇒ nodes `doanh_thu_mien_bac (fetch)`,
  `doanh_thu_mien_nam (fetch)`, `op_0_merge`, `report_output` — two single device steps, no map
  (`scratchpad/r6c_probe.py`). Same shape as R5 §7 group G (tc23 g2: `device_map 0 vs 1`,
  `device_single 2 vs 0`).
* **All failures of the group.** One case in g2 (tc23); R2X groups B (tc05 r2, tc06 r5) were the
  same mechanism and were fixed only for the shapes that carry evidence (group / iterate /
  address / item-numbered name template). The remaining member: per-item sources whose names
  differ by a WORD (`Bắc` / `Nam`), no group, no iterate.
* **Root by layer.** Context/Orchestration — `_device_map.fold_iterate_groups` has evidence only
  from what the analyzer wrote (`recording_group`, `iterate`, `target_url`, a numbered name).
  When the model emits none of it, nothing structural says "same recording" at compose time.
  The strongest evidence appears LATER and is data: the person binds both steps to the SAME
  recording (`teach_step_recordings`, `POST /devices/recordings/{id}/attach`). That binding is
  applied only to the proposal cards (`_teams_trial_binding.bind_recordings_into_proposal`,
  read-time on GET draft / propose / trial / activate); it never reaches the composer, and
  `/propose` recomposes only when the analysis hash changes (binding does not change it).
* **Why not caught before.** Round 2 closed the evidence the ANALYZER can give; no rule
  consumed the evidence the PERSON gives at teach time. Name similarity (`Bắc`/`Nam`) is
  deliberately not evidence (§0: no text guessing).
* **Fix once, at the right layer (no name similarity anywhere).**
  1. *Bound recording (data).* Read-time, every draft surface computes `fold_proposals` from the
     bound cards: ≥ 2 device steps whose `recording_id` is the SAME real recording and that are
     not already a map ⇒ one proposal card (`kind: map_fold`, rows = each step's fixed param
     values that differ, `map_step_id` = `<first step>_map`). Not applied silently (the cached
     team may carry the person's edits; the `device_recon` lane binds one recording to two
     steps on purpose). Accepting it is an explicit propose directive
     `{"accept_map_folds": [recording_id]}` → ONE `mutate_draft` (`accept_map_fold`, target
     `analysis`) stamps `bound_recording_id` on the matching analysis sources → the analysis hash
     changes → the ordinary deterministic recompose folds the group into one map
     (`fold_iterate_groups`: group `r:<recording id>`, folds with or without the grounding
     stamp, first step keeps its id ⇒ its binding still matches the map body).
  2. *Compose time, no binding.* Plain sources fold by STRUCTURAL equality of declared data:
     the same normalised address AND the same declared run-param keys AND the same fixed-param
     key set, differing only in fixed-param values. Same address with different declared keys
     is no longer one recording (nothing differing still folds and asks for items, AD-R6c-2).
  Rows come from the differing fixed params (every differing key goes into the row's values;
  the first differing key is the map's iterate key); those keys leave the body's fixed params.

## 2. Where the re-fold happens (found, claimed)
* Binding is applied ONLY to proposal cards, read-time: `services/api/_teams_trial_binding.py::
  bind_recordings_into_proposal` (GET draft `routes_teams_drafts.get_draft`, propose cached + fresh
  paths, trial, activate contract). It never re-composes; `/propose` recomposes only when
  `_analysis_input_hash` changes. ⇒ the fold is surfaced there as a proposal card and applied
  through the propose door after explicit acceptance (INV-1: one writer `mutate_draft`).
* Note: on the read path (`reconcile_provisional=False`) `teach_step_recordings` was not consulted
  at all, and a recording adopts only its FIRST step's skill — so the cards alone cannot show a
  second step bound to it. The proposal derivation reads `step_recordings.bindings_for_session`
  (read-only) itself.

## 3. Contracts / shapes
* `team_proposal.fold_proposals: list` (read-time, recomputed on every bind; also in the
  `POST /teach/{sid}/propose` response `data.fold_proposals`). Item:
  `{kind: "map_fold", reason: "shared_recording", op_index: null, recording_id, step_ids: [..],
  sources: [analysis source names], map_step_id: "<first step id>_map",
  rows: [{label, values: {key: value, …}}], question: str≤300 (vi)}` — same card vocabulary as
  `rule_questions` (`kind`, `question`, `op_index`).
* Accept: `POST /teach/{sid}/propose` body `{"accept_map_folds": ["<recording_id>", …]}` (≤ 20,
  non-empty strings). Malformed list ⇒ 422 `WORKFLOW_CONTRACT_INVALID`; a recording id that is not a
  CURRENT proposal ⇒ 422; a proposal whose sources were renamed/removed ⇒ 422. On success: one
  `mutate_draft(action="accept_map_fold", target="analysis", invalidate_trial=True)` stamping
  `bound_recording_id` on the analysis `data_sources`, then the normal recompose (hash changed).
  A body without the key / non-JSON body ⇒ unchanged behaviour.
* Analysis data source (internal, not analyzer schema): optional `bound_recording_id: str`.
* `_device_map.iterate_of` rows may carry `extra: {key: value}`; iterate dict may carry
  `extra_keys`; `param_set_proposal` rows = `{label, values: {iterate key, **extra}}`;
  `param_proposals` adds one `enum`/`iterate` param per extra key (rows are validated against
  iterate params by `workflow_param_sets_store.validate_rows`, so each per-row key needs one).
* `_device_map.fold_iterate_groups`: group precedence `r:<bound recording>` (folds with or without
  `plain`) › `g:<recording_group>` › same iterate key + address › (`plain`) `_plain_group_key` =
  `u:<site_of(url)>|<run keys>|<fixed keys>` or the numbered-name template. Folding drops every
  per-item key from the body's `params` and `fixed_params` (row values replace them; shared fixed
  values stay).

## 4. Tests (PG 5434, `-n 0`, worker `teach_r6c`)
* New `services/tests/test_teach_rec_r6c_fold.py`: **10 passed** (structural address+keys fold,
  other keys not folded, word-named items not folded, all differing keys per row, `site_of`,
  proposal from bound recording, no proposal for different/pending, accepted proposal folds an
  unstamped analysis keeping the first id, stamp fails loud, PG: draft read surfaces the proposal
  + refusal writes nothing + accept stamps and recompose folds).
* Red-when-reverted (`scratchpad/r6c/mut.py`, in place + restored): **7/7 RED** — M1 declared keys
  dropped from the address key, M2 `site_of` → raw URL, M3 single differing key only, M4 `r:`
  needs `plain`, M5 no `fold_proposals` wiring, M6 no refusal, M7 binding rows ignored (4 fail).
* Regression — 89 files (every test importing `_device_map|_compose_sources|team_compose|
  team_composer|_teams_trial_binding|routes_teams_propose|_provisional_recording_binding|
  routes_teams_drafts|/propose` + all `test_teach_rec*.py`): **1222 passed, 4 failed**. None mine:
  * `test_teach_rec_notify_routes.py` ×2 and `test_teach_rec_s2l_activation.py::
    test_activation_persists_param_sets_extras_and_timezone` — `recipient_domain_not_allowed`
    from the concurrent notify-recipient allow-list work (files not mine, uncommitted in tree).
  * `test_rc6_recording_bind_trial.py::test_mode_b_trial_replays_taught_recording` — still red
    with ALL three of my modified files restored to HEAD (other agents' tree changes present);
    not caused by R6c.
* Lane fixture `test_teach_rec_compose.py::test_r2_eight_step_description_gives_eight_nodes_wired_correctly`
  (8 top nodes) and `test_teach_rec_s3m_compose.py` device_recon legacy shape: green.
* `ruff` clean; sizes `_device_map.py` 438, `_bound_recording_fold.py` 107 (new),
  `_teach_bound_fold.py` 95 (new), `_teams_trial_binding.py` 272, `routes_teams_propose.py` 370
  (≤ 400), test 221; no env reads; no production name with `tax|hoadon|reconciliation`;
  `secret-scan.sh` on changed paths: BLOCK 0 WARN 0 CLEAN. Stdlib only (`urllib.parse`) — no
  Context7 needed.

## 5. Decisions (autonomous)
* AD-R6c-1: accept door = optional JSON body of the EXISTING `POST /teach/{sid}/propose`
  (its v2 wrapper already forwards the raw body "for optional proposal directives") — no new
  route. The acceptance is DATA on the analysis, so a later re-propose keeps the fold and the
  existing hash cache stays the one recompose trigger.
* AD-R6c-2: same address + identical fixed values (nothing differs) still folds into a map that
  asks for its items (unchanged from R2X); only the declared-KEY equality was added.
* AD-R6c-3: an intake-built proposal (`source == "intake"`) is never recomposed by `/propose`;
  accepting a fold there stamps the analysis but changes nothing visible (intake lane composes
  no device sources from the analysis today). Not refused — listed as debt.

## 6. Debt (for the ledger — orchestrator writes it)
| Sev | Area | Description | Fix |
|---|---|---|---|
| P2 | ui | Portal does not render `team_proposal.fold_proposals` nor send `accept_map_folds` | T-9 owner: proposal card in the device-step list ("Gộp thành một bước lặp") → `teachApi.propose(id, {accept_map_folds:[rid]})` → reducer HYDRATE |
| P3 | api | `accept_map_folds` on an intake-built proposal is a silent no-op (AD-R6c-3) | refuse with 409 when `team_proposal.source == "intake"` |
| P3 | contracts | propose response `data.fold_proposals` + request `accept_map_folds` not in OpenAPI | orchestrator adds to the contract + regenerates clients |

## 7. REQUESTS TO OTHER OWNERS
* Orchestrator/contracts: add `fold_proposals` (response) + `accept_map_folds` (request body) to
  the propose operation (§3 shapes).
* T-9 (Portal teach): render `fold_proposals` cards; accept = propose with the directive.
* Analyzer owner (job_analyzer schema — not mine): `DATA_SOURCE_ITEM_SCHEMA` has no `target_url`
  for data sources, so the compose-time address rule (2) fires only when an address reaches the
  source another way (`url`/`target_url` from intake or a refined analysis). Consider adding
  `target_url` ("device_recording only: the site address, if the user gave it") so (2) has data.

## 8. Expected golden effect (not measured — orchestrator runs it)
* tc23 (no binding in the golden, no address in the analysis): rule (2) does not fire without a
  declared address; rule (1) needs a binding the golden does not make ⇒ **tc23 likely still
  `device_map 0 vs 1`** unless the analysis carries an address. This is the honest residual: the
  golden has no teach-time binding, and name similarity is deliberately not evidence.

## 9. Files changed (this agent)
| File | Change |
|---|---|
| `services/runtime/ai/_device_map.py` | `site_of`, `_declared_keys`, structural `_plain_group_key`, `rows_from_fixed`, `_plain_iterate` via it, `_group_of` (`r:` bound group), `fold_iterate_groups` (`r:` folds without `plain`, per-item keys leave body params/fixed), `iterate_of` row `extra`, `param_proposals` extra iterate params, `param_set_proposal` extra values, docstring |
| `services/runtime/ai/_bound_recording_fold.py` | **new** — `fold_proposals`, `stamp_bound_recordings`, `MapFoldNotApplicable` |
| `services/api/_teach_bound_fold.py` | **new** — `requested_folds`, `accept_map_folds` |
| `services/api/_teams_trial_binding.py` | `bind_recordings_into_proposal` wraps `_bind_recordings` + derives `fold_proposals` (reads `teach_step_recordings`) |
| `services/api/routes_teams_propose.py` | accept directive before the hash check; `fold_proposals` in both responses |
| `docs/adr/adr-map-step-fan-out.html` | Addendum 2026-10-22 |
| `services/tests/test_teach_rec_r6c_fold.py` | **new** (10) |
| `docs/_handoff/teach-recorded-workflow-e2e-stage-3-R6c.md` | this handoff |

Not committed. Scratch: `scratchpad/r6c/` (mut.py, files.txt, regr.log), `scratchpad/r6c_probe.py`.
