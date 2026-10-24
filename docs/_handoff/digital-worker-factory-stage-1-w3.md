# digital-worker-factory — Stage 1 slice S1-W3 "Đối soát tài chính" (T-11 + T-12) — 2026-10-25

> Worktree `tmp/wt-factory-s1`, branch `feat/digital-worker-factory-s1` @ `78d3366c`. Nothing committed. No kind.
> Harness: **Validation** (rule tables = deterministic `detect`; golden R-8 gates) · **Governance** (publish only via
> `set_published` + credential gate; INC-13.1 write guarded on the mismatch) · **Orchestration** (08:00 schedule trigger).

## Files (all new, all owned)
| File | What |
|---|---|
| `services/runtime/workforce_seed/packs/ams-w3-finance-reconciliation.json` | finished pack, 5 pilot workflows |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_{01_1,05_1,13_1,16_1,16_2}.jsonl` (+ `_broken.jsonl` each) | 17 synthetic cases + 5 broken |
| `services/tests/test_s1_w3_fakes.py` (340, no tests) | offline harness that EXECUTES the pack |
| `services/tests/test_s1_w3_golden.py` (131) · `test_s1_w3_pack.py` (193) | 14 + 4 tests |

## How the draft was promoted (structure byte-identical to the draft — pinned by `test_the_pack_only_fills_the_generated_draft`)
- Filled: `requested_by` (B), `worker.owner_sub` = `finance.lead` (seeded demo owner; **R-18 B's CI username at T-14**), per workflow
  `data_purpose`, `data_classes`, `intent` (8 vi positives / 3–4 confusable negatives), `golden`, `definition.inputs`, every step `params`.
- INC-13.1: `schedule` trigger `0 8 * * *` Asia/Ho_Chi_Minh, input `report_date` = relative `D`; guard
  `s01b_get_daily_fund_compare.mismatch_count > 0` on notify / create ticket / conclusion ⇒ 0 lệch ⇒ no message, no ticket.
  Ticket = `TADS` / `Incident` / summary with date + count (Use case sheet).
- Rule tables from sheet Bước "Nếu đúng/Nếu sai"; PL values verbatim (`PL1`, `'1 Payment'`, `'PL1 : Payment'`, `'PL1 : Trả hàng'`).
- **INC-12.1 / INC-19.1 not deployed:** schema has no not-deployed status and they still hold `todo_new_skill` (would not install)
  ⇒ left out of the finished pack, kept in the draft (the source). `mcp_servers` pruned to the 5 used (ar, pim, rsa-ecom dropped; entries unchanged).
- Approver role: none needed (no approval step in the draft); `finance.approver` (exists in realm) used for golden/approval tests.

## Gates (real output)
- `pack_lint.py <pack> --json` → `ok: true`, 0 findings.
- PG :5434: 7 library packs install → maintainer trial → publish; `seed_worker_pack.py --pack ams-w3-finance-reconciliation --tenant fptshop`
  rc 0; all 5 `tested`; `set_published` raises `PublishRefused` for INC-05.1 and INC-13.1, binding the owner credential to every usage ⇒ `published`;
  unbound INC-01.1 stays `tested`; INC-13.1 08:00 schedule armed (1 schedule, row cron/tz checked).
- Golden (B-golden runner + scorer, offline): INC-01.1, 05.1, 16.1, 16.2 **PASS all R-8 gates** (strict 1.0, evidence 1.0, 0 writes, 0 PII);
  every `_broken` set exits 1. **INC-13.1 exits 1 on `unapproved_writes`** (see G-1) — passes once an approval precedes the ticket (in-test mutation).
- Tests: `test_s1_w3_golden.py test_s1_w3_pack.py` → `18 passed`. With neighbours (`test_workforce_seed_pack`, `seed_worker_pack_cli`,
  `dwf_pack_lint`, `dwf_s1_library_defs`, `workflow_golden_run/score`, `dwf_pack_from_template`, `dwf_s1b_gen`) → `1 failed, 237 passed`;
  the 1 = `test_dwf_pack_from_template::test_drafts_are_not_discovered_by_the_loader` — **caused by Stage 1 itself** (a promoted pack has the
  draft's stem, as the brief requires; W1/W6/W7 packs trigger it too). Integration request I-1.
- ruff clean; `secret-scan.sh` on all files → `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Red-on-revert (pack edited, run, restored → 17 passed)
| Revert | Result |
|---|---|
| INC-13.1 guards removed | 4 failed |
| `in` condition value as a JSON list | 1 failed (INC-16.2 golden) — lint stays green, see P-3 |
| finished pack absent (= HEAD) | 17 failed |
| INC-01.1 decision rules swapped (in-test) | golden strict 0.0, exit 1 |

## Generator / platform issues (NOT hand-fixed; structure stays the generator's)
- **G-1 (P1, generator)** INC-13.1 writes `jira_create_issue` (L2) with no approval ancestor; R-8 "0 ghi trước duyệt" + template "Đề xuất – AMS xác nhận"
  ⇒ generator must emit an approval before writes of "Đề xuất" rows. Also: no `labels` param on `mcp_jira_confluence_jira_create_issue` ⇒ "Label: Payment" cannot be set (library).
- **P-1 (P1, platform)** a v2 skill-usage step cannot declare `inputs` (closed schema) and nothing wires a `source: skill` table input
  (`rule_table_decision.facts`, `table_lookup.rows/reference`) ⇒ on the real engine every rule/lookup step fails "unresolved input_ref".
  The offline harness feeds them via `WIRING` (stand-in). Needs loader wiring (e.g. `spec_workflow._wire_inputs`) or step `inputs` in schema v2.
- **G-2 (P1, generator)** "Đối chiếu" rows map to a bare fetch: no step computes the RSA ↔ BCQ ↔ Bravo comparison row the rules need
  (`facts_*` in the harness), and no step supplies the masterdata reference table of `table_lookup` (`MASTERDATA` in the harness).
  INC-05.1 has no decision step before its mapping; INC-16.2 4.3 ("chỉ double ở Bravo ⇒ Data") needs a Bravo read the draft lacks.
- **P-2 (P2, schema↔writer)** `credential_headers`: schema = array of names, `writers._seed_servers` = object `{name: "secret"}` (test sets it as the admin door would).
- **P-3 (P2, Validation)** `filterCondition` `op: "in"` with a JSON-array value is `str()`-ed and silently matches nothing (`_conditions_vectorised._one_mask`); lint passes. Pack uses the string form.
- **M-1 (P3, mock contract)** no fixture mode for a duplicated RSA payment line, a BCQ `chi` line or a double refund ⇒ golden cannot cover INC-16.1 `PL1 : Payment` / INC-16.2 matching refund.
- **S-1 (P3, scorer)** `resolve_path` cannot index lists ⇒ expectations compare whole `decisions` rows; an integer segment (`decisions.0.check_id`) would make goldens robust.

## Integration requests
- I-1 `test_dwf_pack_from_template.py::test_drafts_are_not_discovered_by_the_loader`: assert the loader never globs `drafts/` instead of "stem not shipped" (promoted packs share the stem).
- I-2 handoff from W1: W1-01#7 `allowed_targets` must name W3 ids, but `check_handoffs` limits them to the pack's own workflows and `instance_view` re-points only same-pack ids ⇒ cross-pack handoff needs a design; W3 keeps a `chat` trigger only.

## Open questions (B)
- OQ-W3-1 monitor mailbox for INC-13.1 (`monitor_mailbox` input; golden uses `monitor-bcq@example.test`); schedule inputs carry only `report_date`.
- OQ-W3-2 template sheet says W3 = long_chau, pack deploys `ho_shared [fptshop, long_chau]` (generator); golden runs on the fptshop instance (demo users are fptshop).
- OQ-W3-3 INC-16.1 4.2 wording ("BCQ ghi double giống chi tiết đơn"): read as "BCQ same as order ⇒ Data, else '1 Payment'" (template asks AMS to clarify); INC-16.2 4.2 vs 4.3 conflict kept as 4.1–4.2 only.
- OQ-W3-4 RSA refund "line chi tiền bị double" proxied by duplicated (sku, amount) return lines — the mock contract has no refund payment lines.
- OQ-W3-5 notify recipients = owner only; "group monitor BCQ + tag DEV trực Payment" needs extras (R-15 gate).

## Versions
No new dependency; Context7 not used — `unverified`.
