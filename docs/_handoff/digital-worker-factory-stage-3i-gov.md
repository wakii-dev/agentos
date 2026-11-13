# digital-worker-factory — Stage 3i slice S3i-gov (governance, docs, intent golden) — 2026-10-25

> Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` · **not committed** · no kind.
> Harness: **Governance** (DPIA v1.2 signed khoipd 2026-10-25, conditions C-7..C-14) · **Validation** (intent golden relabel,
> scenario test red on revert) · docs ↔ code sync (spec §Tasks, ledger, tracker).
> Parallel agent S3i-gen owns all code / packs / library / catalog / mock / tests / gateway values; none touched here.

## Files changed (mine only)
| File | Change |
|---|---|
| `docs/governance/dpia/hr-pilot-2026-10.md` | v1.2: header, §1/§2 rows for WF-HR-15/04/07/10/11/13/14, new **§9A** (H1, H2, H5, H7, H8), risks R9–R14, conditions C-7..C-14, §10 signature row 1.2 (khoipd, 2026-10-25), §11 changelog row. v1.0/1.1 text kept. |
| `services/tests/fixtures/intent_golden/factory.jsonl` | f-0067..f-0071, f-0096: `workflow:wf_hr_05` / `status:wf_hr_05` → `kb:default`, family `question`, `wants_action: false`, note cites B's decision. Texts unchanged (blind-written turns kept). |
| `services/tests/fixtures/intent_golden/factory_scenario.json` | `wf_hr_05` entry removed (the H7 draft no longer has it). |
| `docs/specs/digital-worker-factory.html` | Changelog row; §Design "Autonomous Decisions" Stage 3 block (≤5-day rule = definition param `max_days`, stand-in roles, held vs tested rule, run-input-or-degrade); "Quyết định của owner" + HR-05 → KB, survey applied to WF-HR-06; §Tasks T-30..T-33, T-40, T-41 🟡 with per-worker counts marked *trước tích hợp*; OQ-7 notes v1.2; pointer to the consolidated OQ doc. No Reviewer Log pass. |
| `docs/integrations/open-questions-hr-ams.md` | **new** — 58 business data gaps, Vietnamese, grouped: TA (11), C&B (3), QHLĐ/BHXH/CBNV (12), HRBP (6), AMS (20), Pháp chế (6); each: question · workflow blocked · interim value · owner team · source OQ. Sources: every factory handoff (Stage 1/1a–1e/2/2a–2c/3, Wave L, GOV2, E2E, MCP req). Technical/system questions stay in `mcp-requirements.xlsx`. |
| `docs/techdebt/TECHDEBT.md` | **TD-1980..TD-2026** (47 rows; last id before = TD-1979, origin/ci = TD-1906): every "new debt" item of Wave L (config, gen, hr, orders), MCP requirements and Stage 3 (H1, H2, H5, H7, H8, W2, W4, W5, W6); duplicates across handoffs merged into one row each. TD-1985 / TD-1986 recorded `Done` with evidence (closed by mcp-requirements / H2). |
| `docs/project/tracker.md` + `tracker.html` | one §6 Nhật ký row; HTML regenerated (`gen-tracker-html.py`). |

## Stage 3 status recorded in §Tasks (from the handoffs, before integration)
| Task | Worker | Published | Tested | Held (`deploy:false`) |
|---|---|---|---|---|
| T-30 | W2 | 10 (12 instances) | 3 (INC-10.1, 15.1, 15.2) | 0 |
| T-31 | W4 | 1 (INC-18.1) | 0 | 7 |
| T-32 | W5 | 10 | 1 (SR-01.1) | 0 |
| T-33 | W6 | 7 (pack 1.1.0) | 0 | 0 |
| T-40 | H1 / H5 / H7 / H8 | H5 `wf_hr_07` | H1 `wf_hr_15`, H7 `wf_hr_10/11`, H8 `wf_hr_13/14` | H1 WF-HR-01/03, H5 WF-HR-06 |
| T-41 | H2 | 0 | `wf_hr_04` | 0 |
"Published" = requested status, gate proven on :5434 after binding; CI seeding leaves `tested`. S3i-gen to refresh the counts after integration.

## Gates (real output)
- Intent fixture (PG :5434 mutex, `-n 0`): `pytest services/tests/test_intent_router_golden.py services/tests/test_s3_h7_route.py` → **`19 passed in 22.02s`**.
- **Red on revert**: HEAD fixtures restored → `test_the_factory_scenario_is_the_packs_text` **1 failed** (`ValueError: factory scenario: wf_hr_05 is not in pack hr-h7-employee-support`), 2 passed; my fixtures restored afterwards. (The scenario test also depends on S3i-gen's packs; it was green at the time of my run.)
- HTML well-formed: `html.parser` tag-balance check on `digital-worker-factory.html` and `tracker.html` → `errors: [] open: []` for both.
- `scripts/secret-scan.sh` on all 9 changed files → `BLOCK=0 WARN=0 INFO=1 CLEAN` (the INFO is the old TD-0434 row with known local-dev creds, line 468, not from this change).
- No model, no kind, no commit, no credential files read.

## Decisions (autonomous, within the slice)
- DPIA: candidate data basis **proposed** as consent + notice (NĐ 13 Đ.11/Đ.13) with Legal confirmation as a condition (C-8); children's data basis Đ.20 with Legal confirmation — recorded as conditions, not as met.
- Retention aligned with RAI H2: `candidate_cv`/`children_data` = sensitive 30 days; `labor_contract` currently falls back to `personal` 90 days — C-11 requires `sensitive` (code change = S3i-gen / IR-4 H5).
- H7 children's data: DPIA approves **2 fields** only; the template's 3rd OCR field needs a DPIA revision (C-12, OQ QH-12).
- H8 min group 5 = DPIA condition C-13; WF-HR-13/14 stay `tested` until the definitions suppress small groups.
- HR-05 relabel: question family (`kb:default`), `wants_action: false` (the KB answers how to self-serve).

## Integration requests (not my files)
1. RAI records H1/H2/H5/H7 still say "DPIA extension required" in their conditions — the owner of those records may now cite DPIA v1.2 §9A (conditions C-7..C-14 still open, so the records stay `conditional`).
2. `services/runtime/data_classes.py`: `labor_contract` → `sensitive` (DPIA C-11); H1 pack classes `hr_ticket_metadata`, `headcount_aggregate` are not in `CLASS_CATEGORY` (fall back to `personal`) — classify them.
3. `docs/integrations/README.md`: add a row for `open-questions-hr-ams.md`.

## Open questions
All business gaps are in `docs/integrations/open-questions-hr-ams.md`. No new design OQ.

## Versions
No dependency; Context7 not used — `unverified` (none needed).

## Round 2 — merge of S3i-gen (`digital-worker-factory-stage-3i-gen.md`), 2026-10-25
| File | Change |
|---|---|
| `docs/techdebt/TECHDEBT.md` | **TD-2027..TD-2034** (8 rows from S3i-gen; its `ssc` mock row merged into TD-1997 instead of a duplicate). Closed with evidence: list→table, min group size, HR-10 OCR, fake-engine for_each, `todo_input` names, Bước 8 reply → `Done`; W4 generator gaps → `In-progress` (duplicate `get_return_order` read still open). |
| `docs/specs/digital-worker-factory.html` | §Tasks T-30..T-33, T-40, T-41 = post-integration counts (no "trước tích hợp" left); Stage 3 header: published 34 → 42; §Design: `find_vouchers_by_phone` = new skill via reviewed binding pin (R-20), 47 workflow definition version bumps with pack versions unchanged (RAI valid), placeholder/device/planned-tool rules; owner decision on external-system channels (Facebook via external MCP gateway, FPTShop web = planned internal MCP, device replay only for NVC). |
| `docs/governance/dpia/hr-pilot-2026-10.md` | synced with code: WF-HR-10/13/14 `published` (synthetic), C-13 met in code, OCR WF-HR-10 = exactly 2 fields (C-12 OCR part met), R13 residual Low; §11 1.2 row notes it. |
| `docs/integrations/open-questions-hr-ams.md` | rewritten as a **checklist of data to provide** (55 lines). Removed scope questions (2-field confirmation, per-person transfer list, H8/W3 tenant scope, SR-16/18 verify-only, DSMS write allowed, never-logged-in handling, SR-12/17 conclusion owner). Added: QH-12 360 evaluator mails + rule-file columns, AM-16 NVC portal recording, SY-01 FPTShop web MCP, SY-02 Facebook app/credential for the external gateway, SY-03 DSMS not-found contract. Updated interim values (TA-08, TA-10, QH-11). |
| `docs/project/tracker.md` + `.html` | the S3i entry rewritten with the post-integration numbers; HTML regenerated. |
