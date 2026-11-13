# digital-worker-factory — MCP endpoint requirements for the external teams — 2026-10-25

> Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` · **not committed** · no kind.
> Harness: **Tool** (one requirements list derived from the catalog + library + tool contracts) · **Governance** (L3 after approval, L4 deferred, AgentOS-provided deferred) · **Security** (no URL/secret in the file; filled sheet goes through the registry's ONE row rule).

## Result
| Count | Value |
|---|---|
| Systems asked (sheet Hệ thống) | **32** |
| Tools asked (sheet Tools) | **91** (70 read / 21 write) |
| Workflows using them | 66 |
| Deferred (sheet Không làm đợt này) | **17** = 8 catalog tools (survey-tool.list_responses — AgentOS sub-system, B 2026-10-25; tool-87333 ×2 + rsa-vaccine.push_tcqg_dose — L4 human; 4 unused: get_confluence_page, submit_return, retry_order_payment, add_ticket_comment) + 9 external systems (Facebook, FPTShop web/app, … — Cowork device steps) |
| Môi trường rows | 96 (32 × ci/uat/prod), endpoint cells empty |
| Open questions | 12 |

## Files (new)
- `docs/integrations/_tools/build_mcp_requirements.py` (CLI + model, 372 LOC), `_mcp_req_xlsx.py`, `_mcp_req_html.py`, `mcp_requirements_content.json` (wording, questions, deferral reasons — data).
- `docs/integrations/mcp-requirements.xlsx`, `docs/integrations/mcp-requirements.html` (generated).
- `docs/integrations/README.md` (regenerate + import).
- `services/tests/test_mcp_requirements_doc.py` (6 tests).
- Replaces the local `tmp/mcp/build_mcp_requirements.py` (left untouched; it read `tmp/wt-dwf` and the xlsx templates — closes WL-gen P3).

## Design (derived, no per-system code)
- Needed tools = library skills with `mcp_server` (`packs/library-*.json`) ∪ `allow_tools` of shipped worker packs (brings in `inside.leave_balance/manager_of`, `ssc.ticket_create` of `hr-leave-request`). Workflows = steps' `skill_ref` in finished packs ∪ drafts.
- Alias = a server whose whole catalog contract is served by ≥2 others (derived ⇒ only `rsa-by-project`); its tools are asked of each of the 4 RSA systems, note "dùng qua bộ định tuyến"; it gets no endpoint row.
- Schema/read-write/idempotency/tenant scope from `tools/mcp_mock/fixtures`; meanings from the library inputs; level = max(catalog, fixture, library). Write ⇒ Idempotency-Key; dry-run = catalog "chạy thử". Tenant scope only `ssc.search_tickets.company_code`.
- Priority by workflow count (≥10 Cao, ≥3 Trung bình, ≥1 Thấp). Data classes = keyword cues on catalog text + workflow `data_classes` (indicative; teams confirm).
- Môi trường = `mcp_endpoint_sheet.COLUMNS` header + `HELP` row; the env rule rides in the help row's `notes` cell (the importer skips the help row by its first cell, so a separate note row would be read as data).
- Deterministic: sorted rows, fixed `docProps` dates (openpyxl re-stamps `modified` at save ⇒ patched in the zip) and fixed zip entry times.

## Gates (real output)
- Builder: `{"systems": 32, "tools": 91, "reads": 70, "writes": 21, "deferred": 17, "workflows": 66}`; two runs `cmp` identical (xlsx + html).
- `pytest services/tests/test_mcp_requirements_doc.py -n 0` (PG :5434 under the mutex — conftest needs the DSN; the tests themselves are pure): **6 passed**.
- Round-trip: shipped file → `import_mcp_endpoints.read_sheet` = 96 identity rows; filled copy (uat URL/pat/header, ci `cross_env_of=uat`) → every row passes `mcp_endpoints.normalize`. The DB dry-run (`plan`) is not run (needs PG rows; covered by `test_env_importer`).
- ruff clean; `secret-scan.sh` on all new text files: `BLOCK=0 WARN=0 INFO=0 CLEAN`. Only email in the outputs: the requester attribution `KhoiPD@fpt.com`; example values are `SAMPLE-*` / `@mock.example`; no URL/hostname in any cell.

## Red-on-revert (scratch copy, restored, `cmp` verified)
| Revert | Result |
|---|---|
| AgentOS-provided deferral off | 2 failed |
| alias expansion off | 2 failed |
| env rows reduced | 1 failed (round-trip) |
| zip/date fix off | 1 failed (determinism) |
Restored: 6 passed.

## Versions
openpyxl **3.1.5** installed = latest on `pip index versions openpyxl`. Context7 not queried (no new library API) — `unverified` for API best practice.

## Open / debt (orchestrator to ledger)
- **P3** The committed xlsx/html go stale whenever catalog/library/packs change (9 agents are editing packs now — the H7 finished pack changed one data-class cell between two of my runs). Regenerate after the Wave L merge; a `--check` drift gate could be added if B wants it.
- **P3** Alias attribution counts every RSA workflow against all 4 RSA systems (dispatch is per project at run time), so RSA priorities are upper bounds.
