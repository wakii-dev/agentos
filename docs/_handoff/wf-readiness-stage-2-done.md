# wf-readiness — Stage 2 done (orchestrator aggregate, 2026-10-30)

> Detail: `wf-readiness-stage-2d-done.md` (T-4 tests), `wf-readiness-stage-2e-done.md` (T-5 HR-12 authoring). T-6 docs done by the orchestrator. Not committed.

## Verified by command
| Gate | Result |
|---|---|
| `test_wf_readiness.py` (offline) | **48 pass · 1 not run (needs PG)**: `test_db_and_endpoints_export_give_the_same_gaps` (R-4 parity) |
| `test_s1d_finish.py test_s2_h6_pack.py test_s2c_data.py test_dwf_pack_lint.py` | 89 pass · 2 skipped (xlsx not on machine) · 1 fail pre-existing (`test_an_omitted_last_step_is_dropped_and_nothing_else_moves`, same before T-5) · 1 error needs PG |
| `wf_readiness.py --workflow wf_hr_12` | exit 1 · missing 6 = 5 `declared_gaps` (structure/builder, skill/agentos, table/data_owner ×2, file/business) + `test/e2e_lane` · unknown 7 (registry/aegis/verified_against) · ok 15 |
| `pack_lint.py hr-h6-social-insurance.json` | OK, 0 findings |
| `git diff --stat` pack files | 3 files, +97/−5: authoring (table `provenance: synthetic`, `owner: "HR QHLĐ"`, 5 declared_gaps), finished pack regenerated through `pack_from_template.finished()` (13 other packs byte-identical through the same path), +1 case in `test_s1d_finish.py` |
| ruff on all touched .py | clean |

## Orchestrator patches (from 2D findings, G4.3 fix-once)
- `scripts/_wf_readiness_sources.py::read_e2e_texts` — key now falls back to `str(path)` when the path is not under the repo (bug reproduced by the test with `tmp_path`).
- `build_sources(..., env_ci_dir=, e2e_dir=, e2e_fixture_dir=)` overrides for tests (defaults unchanged). Module 302 LOC.

## Accepted-as-is (B may revisit)
- No `--rai-checklist` flag: a pack at level ≥ L3 only reaches exit 0 with a signed RAI record (`ctx.rai_records`) — matches spec `governance` row.
- MD "việc còn mở" counts rows, not distinct subjects (`_wf_readiness_report.py:141`).
- A tool unknown to the catalog also triggers pack_lint `check_approvals` ⇒ an extra `governance` gap (both reported; test accepts ⊆ {tool, governance}).
- Not tested: "recording unbound" (needs a device step fixture).

## Docs (T-6)
`docs/integrations/README.md` new section "How far is one workflow from a real E2E on CI?"; `CLAUDE.md` key command line.

## For stage 3 (skill)
Input contract = the JSON of `wf_readiness.py --json` (`gaps[]`, `summary`, `sources`). HR-12 already has an approved spec ⇒ OQ-1 default: skill writes `docs/_handoff/wf-hr-12-readiness-2026-10-30.md` only.
