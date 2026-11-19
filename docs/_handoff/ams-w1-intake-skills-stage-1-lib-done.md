# ams-w1-intake-skills — Stage 1 · agent `lib` done (T-3 + skill half of T-2)

> Spec `docs/specs/ams-w1-intake-skills.html` · branch `feat/2275-ams-w1-intake-skills` · no commit.

## Files changed
| File | Why |
|---|---|
| `services/runtime/workforce_seed/packs/library-ams-intake.json` (new) | Library pack: 5 definitions. `pack_id library-ams-intake`, `pack_version 1.0.0`, `schema 2`, `deployment ho_shared [fptshop, long_chau]` (same shape as `library-table.json`). |
| `services/runtime/workforce_seed/packs/trials/library-ams-intake.json` (new, **required registry**) | Contract cases. Without one, `contract_trial.trial` falls back to `rule_trial` (binds a `rules` param) and fails → `test_library_packs_trial_green` red + pack_sync refuses the whole pack. |
| `services/runtime/workforce_seed/packs/sync/manifest.json` (+1 line, **required registry**) | `library-ams-intake` appended to `libraries` (every `packs/*.json` must be in exactly one list — `pack_sync.manifest_problems`, `test_pack_sync_plan`). |
| `services/tests/test_library_ams_intake.py` (new, 281 LOC) | Tests (a)(b)(c) below. |

Checked and NOT needing a change: `contracts/` (no list of library packs; `load_pack` validates the new pack), `scripts/_pack_from_template_library.load_library` (reads every `library-*.json`; the new entries carry **no `provenance.library_key`**, so they answer no template phrase and the generator never picks them — no finished pack changes until a workflow binds them).

## Definitions (all `@1.0.0`, `published`, `credential none`, `L0`, `parameters: []`, one op)
AD-1 verified: `validate_library_entries` + `validate_skill_spec` accept literal `fields` / `derivations` in `spec.operations[].params` with no parameters (precedent `comment_staleness@1.5.0`). A usage passing any param is refused by `apply_params` ("not inputs declared by the definition").

| skill_id | skill_type / op | Input | Output | Logic |
|---|---|---|---|---|
| `ams_use_case_detect` | extractor / `extract` | `document` (document): summary + description + attachment text | `extraction` (object: data / evidence / validation) | W1-01 `s02_detect.params` byte-identical (39 fields) |
| `ams_use_case_route` | transform / `derive_column` | `rows` table, 1 row: `key, text, use_case_code, target_user, comments, attachments, kw_rules` (= `${table.ams_use_case_keywords}`) | `rows_derived` (+ `project_key, kw_hit_rules, kw_scores, kw_top, kw_hits, use_case, route_reason, route_note, ticket_username, ticket_project, ticket_role, access_username, asks_jira, asks_confluence, check_jira, image_count`) | W1-01 `s07a_project_key.params` byte-identical |
| `ams_ticket_fields_plan` | transform / `derive_column` | `rows`: `key, project_key, use_case, route, ticket_monitor, fields_cfg, ticket_pl, ticket_assignee, status, ams_team, open_cfg, pl_hold_cfg` | `rows_derived` (+ `uc_rows, cfg, applies, monitor_only, status_open, monitor_in_ams, monitor_ams_required, monitor_reassign, monitor, monitor_prev, monitor_source, handoff_monitor, assignee, assignee_from_monitor, assign_pending, assign_only, pl_hold, ticket_pl_real, pl, pl_source, epic, fields_note`) | W1-01 `s07d_fields.params` byte-identical |
| `ams_requester_ask_text` | transform / `derive_column` | `rows`: `key, comments, body, ticket_monitor_email, reporter_name` | `rows_derived` (+ `posted_before, monitor_email, body` overwritten with `[~reporter]` prefix) | W1-01 `s05a_ask_text.params` byte-identical |
| `ams_ticket_required_check` | transform / `derive_column` | `rows`: `use_case, required` (rows of `ams_ticket_required_fields`: `use_case, field, label, pattern, source?`), `summary, description, comments [{body}], attachments [{filename, mime_type}], provided` (object of filled run inputs) | `rows_derived` (+ `rules, has_rules, ticket_raw, ticket_lines, text, key, provided_fields, has_image, invalid_sources, present, missing_list, missing_text, complete, missing_sentence`) | NEW, see below |

`ams_ticket_required_check` rules (deterministic):
- `rules` = table rows with `use_case == row.use_case` (table order). No rows ⇒ `has_rules 0`, `complete 1`, `missing_list []`.
- Text = non-empty parts of summary, description, comment bodies joined by `\n`, capped 10 000 chars, then the SR-22/23 `s00b_ticket_facts` normalisation copied verbatim (`ticket_lines` → `text` → `key = fold_text(text)[:10000]`). **Patterns must be written folded** (no accents, lower case) — e.g. `diem`, not `điểm`.
- A field is present when: its `field` is a key of `provided` with a non-blank value; OR `source == "image_attachment"` and an attachment is an image (INC-15.1 `s00c.has_image` expr verbatim: mime `image/*` or `.png/.jpe?g/.gif/.webp/.heic/.bmp`); OR `source` ∈ {`""`, `text`} and `pattern != ""` and `regex_match(key, pattern)`. Empty pattern + text source ⇒ only `provided` counts (matches the table's "pattern rỗng ⇒ bước tự tính").
- Unknown `source` ⇒ field counted missing + listed in `invalid_sources` (degrade-to-resolvable; an expr cannot raise). T-2 should add an enum check on the table column if the table schema supports it.
- `missing_sentence` = `Requester chưa cung cấp đủ thông tin trên ticket, còn thiếu: <missing_text>.` (same wording as 15.1 `s00c.requester_sentence`, so T-6 can keep the golden).

Usage wiring hint for T-5/T-6 (W2 15.1): `"provided": {"order_code": "${order_code}", "customer_phone": "${customer_phone?}"}`, `"required": "${table.ams_ticket_required_fields}"`. INC-15.1 rows used by the test (proposal for T-2, folded patterns): `order_code` (pattern `""`), `customer_phone` (s00c phone regex), `points` (s00c points regex folded: `điểm→diem`, `cần hoàn→can hoan`), `image` (`source: image_attachment`).

## Tests
- `services/tests/test_library_ams_intake.py` — 35 tests: (a) `load_pack` + `validate_library_entries`, entry metadata, manifest, contract trial per entry, usage override refused; (b) baked params deep-equal + byte-equal (json dump) to W1-01 steps — or, once a W1-01 step binds the skill (`skill_ref.skill_id`), asserts the pin version and no inline override; (c) `ams_ticket_required_check` through `bind_usage` + `Interpreter().run_skill_spec` (real `derive_column`, no DB): INC-15.1 complete, missing phone+image (table order + sentence), no rows (`has_rules 0`, `complete 1`), `provided.order_code` present/blank/None/absent, typed phone, unknown source; **parity with 15.1 `s00c_requester_info`** on its 13 test cases (missing_text, requester_ok, requester_sentence identical) and **parity with SR-23.1 `s00b_ticket_facts`** (real table rows, 4 tickets × goal given/not) + non-vacuity guard.
- Commands run (local, `--noconftest` because conftest needs PG; these tests touch no DB):
  - `PYTHONPATH=. .venv/bin/python -m pytest services/tests/test_library_ams_intake.py -o addopts='' -p no:cacheprovider --noconftest` → **35 passed**
  - `test_library_packs_trial_green.py` + `test_library_versions_no_major_bump.py` (all libraries) → **296 passed**
  - `test_pack_sync_plan.py -k "manifest or trial_case"` → **4 passed**
  - exit-gate `validate_library_entries(...)` → rc 0; `ruff check` test → clean; `scripts/secret-scan.sh` on both new JSON → CLEAN.

## Not verified / notes
- **EKS run failed before tests ran**: `scripts/test-eks.sh` → `ECR get-authorization-token failed (profile agentos-dev)` — the current AWS identity lacks `ecr:GetAuthorizationToken`. Orchestrator must rerun on EKS: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_library_ams_intake.py services/tests/test_library_packs_trial_green.py services/tests/test_pack_sync_plan.py -n 4`.
- `scripts/pack_from_template.py --check` not run (needs `--template TEAM=XLSX`); expected unchanged since the new entries have no library key.
- `validate_library_entries` emits Python `SyntaxWarning: invalid escape sequence` for 10 exprs of `ams_use_case_route` and 2 of `ams_requester_ask_text` — inherited verbatim from W1-01 (byte-identical rule), not new.
- 15.1 behaviour delta to watch at T-6: the new check also reads the ticket **summary** and caps text at 10 000 chars (s00c read description + comments, uncapped) — can only add matches from the summary; a phone/points value only beyond char 10 000 would now be "missing".
- Only `ams_ticket_required_check` was SR-23 normalisation-tested; its `ticket_raw` joins non-empty parts (identical to SR-23 `summary + '\n' + description` when both are non-empty).
