# ams-log-trace-multi-chain — stage 1c done (T-4: Log Center mocks per chain)

> Spec `docs/specs/ams-log-trace-multi-chain.html` — AD-1, AD-3, AD-9, AD-12, AD-14, AD-15, R-7, R-11.
> Worktree `tmp/wt-2034`, branch `feat/2034-ams-log-trace-multi-chain`. No commit.

## Files changed (only these)

| File | Change |
|---|---|
| `tools/mcp_mock/fixtures/ict-log-read.json` | 4 `search*ErrorLogs` tools **removed** (moved to `ict-log-errors`); `search*Logs` gain optional `scope` (enum `actions`/`all`, default `all`) in `input_schema` and optional `partial` (bool/null) in `output_schema`, plus mode `__timeout__`; NEW `profile*Logs` ×4 and `summarize*Views` ×4; HEAVY scenarios. Existing search tools, overrides and ids are unchanged. |
| `tools/mcp_mock/fixtures/ict-log-errors.json` | NEW: the 4 ICT error tools, copied over unchanged (same overrides 0002/0010/0020/0021/0022/0023), wire `/mcp/ict-log-errors`. |
| `tools/mcp_mock/fixtures/lc-log-read.json` · `lc-log-errors.json` | NEW (Long Châu): sources RsaOrder, Oms, PaymentGateway. |
| `tools/mcp_mock/fixtures/vac-log-read.json` · `vac-log-errors.json` | NEW (Vaccine): source RsaOrder. |
| `infra/eks/mcp-mocks.yaml` | 5 new Deployment + Service pairs (`mcp-mock-{ict-log-errors,lc-log-read,lc-log-errors,vac-log-read,vac-log-errors}`). Each is copied from the ict-log-read block: own pod, `--server <key>`, labels `app: mcp-mock, server: <key>, role: mock-only, mcp-transport: aegis`. The header comment lists them. |

`infra/helm/bootstrap/install-all.sh:468-473` (read only) applies the whole manifest and patches every Deployment, so no edit is needed there. The `--server all` pod also serves the new fixtures at `/<key>/mcp` automatically.

All files were written by a generator (kept outside the repo) that reads the original fixture. The JSON keeps the existing formatting (`indent=2`, `ensure_ascii=False`, round-trip checked byte-identical before the edit).

## Per-server tool list

| Server (wire `/mcp/<key>`, aegis wire: no annotations/outputSchema) | Tools |
|---|---|
| `ict-log-read` | searchRsaOrderLogs, searchRsaEcomLogs, searchEinvoiceLogs, searchPaymentGatewayLogs, profileRsaOrderLogs, profileRsaEcomLogs, profileEinvoiceLogs, profilePaymentGatewayLogs, summarizeRsaOrderViews, summarizeRsaEcomViews, summarizeEinvoiceViews, summarizePaymentGatewayViews |
| `ict-log-errors` | searchRsaOrderErrorLogs, searchRsaEcomErrorLogs, searchEinvoiceErrorLogs, searchPaymentGatewayErrorLogs |
| `lc-log-read` | searchRsaOrderLogs, searchOmsLogs, searchPaymentGatewayLogs, profileRsaOrderLogs, profileOmsLogs, profilePaymentGatewayLogs, summarizeRsaOrderViews, summarizeOmsViews, summarizePaymentGatewayViews |
| `lc-log-errors` | searchRsaOrderErrorLogs, searchOmsErrorLogs, searchPaymentGatewayErrorLogs |
| `vac-log-read` | searchRsaOrderLogs, profileRsaOrderLogs, summarizeRsaOrderViews |
| `vac-log-errors` | searchRsaOrderErrorLogs |

All tools are `effects: read`, `L0`, `idempotency: none`, `fixture_by_argument: phrase`, `verified_against: null`.

## Contract shapes (identical across chains, AD-3)

- `search<S>Logs` input: `phrase` (`^[A-Za-z0-9_-]{4,40}$`), `from`, `to` (ISO-8601, required), `size` (1..500), `scope` (`actions|all`, optional). Output: `{hits:[{id,index,ts,method,path,status,employee_code,trace_id,request_id,kind}], total, truncated, partial}`. The schema was copied from ICT so the fields match exactly; `kind`, `truncated` and `partial` are optional.
- `profile<S>Logs` input: `phrase, from, to, interval` (`1m|5m|15m|1h`), all required. Output: `{buckets:[{ts,count,writes,failed,reads}], total}`.
- `summarize<S>Views` input: `phrase, from, to` (required), `after` (string 1..512, optional). Output: `{groups:[{path,employee_code,count,first_ts,last_ts,max_status}], after (absent on the last page), missing_path_count}`.
- `search<S>ErrorLogs`: the ICT contract unchanged. For LC/VAC every error tool uses the ICT PaymentGateway schema (`message` + `detail`), so AD-3's field list `{id,ts,method,path,status,trace_id,message,detail}` holds. The `detail` description was made generic.

## Scenarios (phrases / args)

| Phrase | Server.tool | Answer |
|---|---|---|
| every existing `00000TEST000000xx` | `ict-log-read.profile*` / `summarize*Views` | **Derived from the same search rows** of that source: 5-minute cells; writes = method not GET/HEAD/OPTIONS; failed = status ≥ 400; reads = GET/HEAD/OPTIONS. Profile `total` = search `total`, and rows beyond the returned hits are added as reads to the last cell (e.g. 0014 ⇒ total 261). Views group the read rows by (path, employee_code). Existing goldens therefore see a profile that matches their rows. |
| `HEAVY-0001` | `ict-log-read.profileRsaOrderLogs` | 24 cells × 5 min from `2026-11-10T01:00:00Z`, total **5000**, one dense cell `01:30Z` = **1350** (> 300) |
| `HEAVY-0001` | `searchRsaOrderLogs` | 32 write rows (PUT order, DELETE promotion, POST cancel). Two of them are `PUT finish-order` → HTTP 500. ids are `mock-log-h00NN`, traces `trace-mock-h00NN`, employees `NV-TEST-0101/0102`, total 32 |
| `HEAVY-0001` | `summarizeRsaOrderViews` | Page 1: 3 groups (counts 1000 / 420 / 1492), `after: "HEAVY-0001:page-2"`, missing_path_count 6. Page 2 is fixture **mode** `heavy_page_2`: 2 groups, no `after`. View total 4962 + 6 = 4968 = reads of the profile. |
| `HEAVY-TIMEOUT-0001` | `profileRsaOrderLogs` | 2 cells, 280 + 310 rows (one dense), total 590 |
| `HEAVY-TIMEOUT-0001` | `searchRsaOrderLogs` | `$tool_error` `call failed, status: 504, response: {"error":"search timed out (allow_partial_search_results=false)","status":504}`, for **every** from/to |
| any | any `search*Logs` with mode `__timeout__` (`POST /__fixture`) | the same 504 tool error |
| `LC-TEST-0001` / `VAC-TEST-0001` | each source on `lc-/vac-log-read` | 3 rows per source (GET view, POST …/confirm, PUT …/cancel → 500, employees `NV-LC-TEST-0001/0002`, `NV-VAC-TEST-…`), with profile and views derived the same way. ids are `mock-log-lc-00NN` / `mock-log-vac-00NN`, traces `trace-mock-…` |
| `LC-TEST-0001` / `VAC-TEST-0001` | `*-log-errors` each source | the 500 row with a synthetic message (id = the read row's id) |
| `LC-TEST-0001-TIMEOUT` / `VAC-TEST-0001-TIMEOUT` | `search*Logs` | 504 tool error |
| any other | all | empty (`hits: []`, `buckets: []`, `groups: []`) |

All data is synthetic and PII-clean: no real names or phones, no 16+ digit codes, placeholder index names.

## Mock limitation (needs mock code — NOT edited, out of my file list)

`fixture_by_argument` selects on **one** argument (`tools/mcp_mock/answers.py::_base_output`, checked in `contract.py:389`). Two things therefore cannot be expressed as data:
1. **A timeout for one specific from/to range** (so a bisect can succeed on the halves). Today the choice is: a phrase that always times out (`HEAVY-TIMEOUT-0001`, which tests "bisect exhausts ⇒ log_incomplete"), or mode `__timeout__`, which affects all calls.
2. **Summarize page 2 by `after`**, while page 1 is selected by phrase. Page 2 is only reachable by setting mode `heavy_page_2`. A workflow that passes `after` back gets page 1 again, which exercises the page cap.

Proposed fix for stage 2 (owner of `tools/mcp_mock/`): let `fixture_by_argument` take a list, e.g. `["phrase","after"]`, with override key `"HEAVY-0001|HEAVY-0001:page-2"` and a fallback to the phrase-only key. The contract check must accept every listed name as an input. With that change, the two scenarios above become pure data.

## Exit gate output

```
python -m json.tool  → ok for all 6 fixtures
yaml.safe_load_all(infra/eks/mcp-mocks.yaml) → 52 docs; 6 log Deployments + 6 Services, mcp-transport: aegis
tools.mcp_mock.validate_server(k) → ok for all 6 keys
tools/mcp_mock/selftest.py → cannot run locally (needs the mcp SDK: ModuleNotFoundError 'mcp'); it runs in the image build
```

`.venv/bin/python -m pytest --noconftest -q -p no:randomly` over test_mcp_mock_{catalog,contract,credentials,list_tools,multi_server,records,reflects,verified_against}, test_ams_log_trace_{error_message,golden,pack,completeness}, test_ict_log_library_defs, test_mcp_arg_constraints, test_mcp_catalog_aegis, test_image_ships_tool_contracts:

- **After:** `34 failed, 773 passed, 10 skipped, 28 errors`.
- **Baseline:** the same files in a scratch copy with the original fixture and no new fixtures: **0 failed**, 16 errors. Those 16 errors (`pg_store` / `pg_conn` missing under `--noconftest`) are still present after the change.
- The **11 new errors** are all in `test_ams_log_trace_error_message.py` (golden setup: `pack 'ams-log-trace': server 'ict-log-read' tool 'searchEinvoiceErrorLogs' is unknown to the platform contract`).

### Expected failures stage 2 must fix (test / pack / catalog side)

| Test | Why | Fix (stage 2) |
|---|---|---|
| `test_mcp_mock_catalog.py::test_only_the_aegis_shaped_mocks_are_outside_the_contract` | set literal lacks the 5 new aegis keys | add `ict-log-errors, lc-log-read, lc-log-errors, vac-log-read, vac-log-errors` |
| `test_mcp_mock_catalog.py::test_every_fixture_tool_is_in_the_catalog`, `::test_every_catalog_tool_is_served_with_the_catalog_governance[ict-log-read]` | `docs/specs/_tools/dwf_catalog.py:320` still lists the 4 ErrorLogs under `ict-log-read` and does not have the new tools/servers | split the ict row into `ict-log-read` (search + profile + summarize) and `ict-log-errors`; add `lc-log-*`, `vac-log-*` rows |
| `test_ams_log_trace_pack.py::test_the_pack_lints_with_only_rai_left` + all 15 `test_ams_log_trace_golden.py` FAILED + the 11 `test_ams_log_trace_error_message.py` ERRORs + `::test_the_contract_carries_no_body_header_or_stack_field` | pack `ams-log-trace.json` (allow_tools of `ict-log-read`) and `library-ict-log.json` still bind the ErrorLogs to `ict-log-read`; `FIXTURE` constant points at ict-log-read for error tools | pack: new `mcp_servers` entry `ict-log-errors` (same `skill_owner_secret` / `X-Log-Api-Key` / aegis / L0), move the 4 error tools there (R-7); library defs `mcp_server: ict-log-errors`; tests read error tools from `ict-log-errors.json` |
| `test_ict_log_library_defs.py::test_definition_contract_on_the_mock[*ErrorLogs]` (4), `::test_the_pack_ships_one_read_per_log_source_and_is_auto_loaded` | SERVER/FIXTURE fixed to ict-log-read; tool list order now includes profile/summarize | per-tool server/fixture map; expect the new tool list |
| `test_ict_log_library_defs.py::test_the_definition_is_one_aegis_read_with_the_platform_labels[search*Logs]` (4) | definition's arguments must equal input_schema props, which now include `scope` | library defs add `scope` (stage 2 binds it per tier A) or the test excludes optional `scope` |
| `test_ams_log_trace_pack.py::test_mock_paths_are_synthetic`, `::test_every_mock_log_line_resolves_to_exactly_one_catalog_row`, `::test_unknown_endpoint_stays_unidentified` | `_all_mock_hits` reads `answer["hits"]` for every override; `HEAVY-TIMEOUT-0001` is a `$tool_error` (KeyError 'hits') | skip tool-error answers (`answer.get("hits") or []`). The HEAVY rows already follow `mock-log-` / `trace-mock-` and use catalog paths (`PUT /api/v1/order/<code>`, `DELETE …/promotion`, `POST /api/v1/order/cancel`, `PUT finish-order/<code>`) |
| `test_ams_log_trace_completeness.py::test_page_size_stays_inside_the_contract_and_the_expression_ceiling` | loops every non-Error tool and reads `size`; profile/summarize have none | only check `search*Logs` (`name.startswith("search")`) |

Not touched: the pack JSON, library defs, dwf_catalog, the tests, the mock code. Each is listed above for its stage-2 owner.

## Not checked
- Deploy to EKS / `install-all.sh` apply of the new pods: not run. This is temporarily waived from G13 under local-overrides and will run at the checkpoint before commit/MR.
- `tools/mcp_mock/selftest.py` (image build step): not run locally because the mcp SDK is not in `.venv`.
