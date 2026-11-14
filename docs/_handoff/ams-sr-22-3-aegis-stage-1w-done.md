# ams-sr-22-3-aegis — stage 1 W (T-2, W1 routing) — done (offline) · #2077

Spec `docs/specs/ams-sr-22-3-aegis.html` R-1, AD-6, AD-7 (OQ-4). Only pack data + one generic
expression; no runtime code.

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` | tables + W1-01 (below) |
| `services/tests/test_ams_2077_sr223_routing.py` | new, 16 tests |
| `services/tests/test_s1_w1_pack.py` | pins: table versions; `ams_use_case_fields` gains TADS · SR-22.3 |
| `services/tests/test_ams_2054_inc031_followups.py` | pin `wf_ams_w1_01` 1.31.1 → 1.32.0 |

`drafts/` and `authoring/` W1 copies were NOT touched: they do not hold these tables or
`kw_hit_rules`. #2062 / #2063 / #2065 / #2066 / #2069 also edited only the finished W1 pack for
the same tables.

## Versions

| Unit | Before → after |
|---|---|
| table `ams_use_case_keywords` | 1.2.0 → 1.3.0 (column `project`, 9 rows added, 5 rows scoped) |
| table `ams_use_case_routes` | 1.2.0 → 1.3.0 (+ `SR-22.3 → wf_ams_sr_22_3`, needs_confirmation 0) |
| table `ams_use_case_fields` | 1.4.0 → 1.5.0 (+ `TADS · SR-22.3`, pl/epic/assignee "", monitor_only true) |
| workflow `wf_ams_w1_01` | 1.31.1 → 1.32.0 (it is the only reader of the 3 tables; the bump rebinds them, lesson #2066) |
| pack_version | 0.1.0 (unchanged, as in earlier W1 changes) |

## The expression (W1-01 `s07a_project_key`, derivation `kw_hit_rules`)

`project_key` is already the first derivation of the same step, so it is set before `kw_hit_rules`.

```
[r for r in (col['kw_rules'] or []) if len(r['all_of'] or []) > 0 and cell_text(r['project'] if 'project' in r else '') in ['', col['project_key']] and len([t for t in r['all_of'] if not regex_match(col['text'], t)]) == 0]
```

A rule with `project` "" / null / missing counts on every project (the old behaviour). Every
existing row now carries `project` (column declared, `table_problems` = []).

## Keyword rows

- **SR-02.1 → `FADS`: all 5 rows** (`kiểm tra đơn hàng`, `log thao tác`, `thời gian tạo/hoàn tất`,
  `khuyến mãi`, `hoá đơn điện tử`). Autonomous decision, beyond the 1 HĐĐT row: these rows collide
  on TADS. Checked: on TADS, "Nhờ kiểm tra đơn hàng, hoá đơn điện tử và log thao tác" scores
  SR-02.1 3 to SR-22.3 2 when only the HĐĐT row is scoped, so the ticket goes to SR-02.1.
  `wf_ams_sr_02_1` only installs in `fptshop` (W2 `deployment.workflow_tenants`). `ams_pl_tenant`
  maps FADS → fptshop and TADS → long_chau, so SR-02.1 could never run on a TADS ticket. Nothing
  changes on FADS.
- **SR-22.3 → `TADS`** (style `(?i)` + escaped spaces; `h(oá|óa)` covers both spellings):
  `h(oá|óa) đơn điện tử` 1 · `HĐĐT` 1 · `xuất h(oá|óa) đơn` 1 · `cấp phát h(oá|óa) đơn` 1 ·
  `thông tin xuất h(oá|óa) đơn` 1 · `log cấp phát` 1 · `log thao tác` 1 (spec R-1 lists it) ·
  `tên đơn vị mua` 1 · `\bMST\b|mã số thuế` 0.25.
  Left out on purpose: bare `tên đơn vị`. It is too generic (for example, form fields on access
  tickets) and could send an unrelated TADS ticket to SR-22.3.
- Gap, not changed: SR-02.1's own `hoá đơn điện tử` rule still has no `hóa` spelling (FADS).

## Dispatch

`s07c_action.params.allowed_targets` gains `wf_ams_sr_22_3`, after `wf_ams_sr_02_1` (43 → 44).
The hand-off already passes `issue_key`, `order_code`, `project_key`, `issue_type`, `monitor` and
the other inputs. Stage 2: every **required** input of `wf_ams_sr_22_3` must be one of
`handoff_inputs` (the keys are in `s07c_action.params.handoff_inputs`). `order_code` comes from
`s02_detect.extraction.data.order_code`.

## Gates

- New tests: 16 passed. Red-on-revert check: with the old `kw_hit_rules` restored, **7 failed**
  (every routing test plus the expression check). The 9 data/version tests stay green, as expected.
- Offline W1 suite, `--noconftest` (files: test_s1_w1_pack, test_ams_w1_confirm_gate,
  test_ams_2054_inc031_followups, test_ams_w1_inc031_monitor_first, test_ams_w1_loop_dup_role,
  test_ams_2065_inc151_monitor_sso, test_s1c_route_handoff, test_s3i_gen_platform,
  test_s1_w1_02_pic_evidence, test_check_pack_versions, test_s1d_finish, test_s1d_gen):
  baseline `origin/ci` = 15 failed / 6 errors. Branch = **the same 15 failed / 6 errors**, plus
  16 new passes, so 0 new red. The pre-existing reds are lint/golden/finisher tests with
  `--noconftest`.
- `scripts/pack_lint.py packs/*.json --json`: baseline 2 findings, branch 3. **1 new finding,
  expected and temporary:** `handoff: allowed target 'wf_ams_sr_22_3' is not a workflow of this
  worker nor of any known worker pack` (W1 `s07c_action`). It disappears when stage 2 adds
  `wf_ams_sr_22_3` to W2. Stage 2 must re-run pack_lint and `test_s3i_gen_platform` /
  `test_s1c_route_handoff`; these also need the workflow `published` and installed in `long_chau`.
- `scripts/check_pack_versions.py --base origin/ci …/ams-w1-ticket-coordination.json`: rc 0.
- `ruff` on the new test and the 2 edited tests: all checks passed.
- `scripts/secret-scan.sh` on the 4 touched files: CLEAN (BLOCK=0 WARN=0). Fixtures are synthetic,
  order codes `99001…`.
- EKS Job (`scripts/test-eks.sh …`): **blocked**. `✗ kube context eks-agentos-dev not found`, and
  `kubectl: command not found` on this machine (the kubeconfig file exists).

## Not verified

- PG/EKS pytest (blocked, above). The real W1-01 run on CI (needs deploy + stage 2).
- Real ticket wording beyond the 3 TADS patterns in spec OQ-6 (golden texts are synthetic).
