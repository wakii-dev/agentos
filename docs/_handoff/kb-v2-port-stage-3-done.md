# kb-v2-port — Stage S3 done (2026-10-21)

Per-agent detail: `kb-v2-port-s3-t15.md`, `-s3-t16.md`, `-s3-t16b.md`, `-s3-t17.md`, `-s3-t18.md`; ETL: `kb-v2-port-t9b.md`.

| Task | Result |
|---|---|
| T-15 | 69 KB operations on 58 paths in `contracts/openapi/agentos-core.yaml` (67 `/kb*` + 2 `/admin/kb-settings`), generated clients, route-coverage test `test_kb_openapi_route_coverage.py`. Responses are untyped dicts described from code (TD-0711). |
| T-16 / T-16b | "Kho văn bản" panel on `/admin/settings` (13 editable, 2 read-only); `parent_slug` on `/admin/tenants` (unknown, self, cycle, >8 deep refused); audited. Every reader resolves through the store's `effective()` (DB first, env seed); the worker binds the store; the rerank timeout is part of the provider cache key. |
| T-17 | KbAdmin 11 tabs, KbChat v2 deltas, guides VN/EN; v3-only FE kept (IntentCards, confirm, `/bff/api`). Playwright specs ported, not run. |
| T-18 | 23 gates in `ai/eval/thresholds.yaml`; release-check exits non-zero on a miss. The S4 commands are in `-s3-t18.md`. |
| T-9b | KB ETL through `etl_id_map` + per-entity watermark; `pham_vi` → `admin_area` (migration + ETL). |

## Exit gate (orchestrator, by command)
- **Python:** the KB/ETL/eval/guard/admin subset on PG 5434 with `-n 0`: **7633 passed, 6 failed**.
  - 5 fail identically on a clean base worktree: `test_config_owner_split_4p` (TD-0703), `test_retrieval_eval::test_real_provider_is_not_mock` (environment-gated), `test_diagnosis_goals_api::test_scope_all_admin_only` and `test_provision_ain_realm` ×2 (TD-0713).
  - 1 was a branch regression: `test_browser_tls_inventory_4a` flagged PyMuPDF `doc.new_page(width=, height=)` in `ai/eval/kb_golden_synth_parse.py` as a Playwright `Browser.new_page`. Fixed at the scanner: a receiver bound in the same function from a known non-browser constructor (`pymupdf.open`, `fitz.open`) is exempt; every other receiver keeps the fail-safe default. 2 new tests; reverting the exemption turns 3 red. TLS suites 146 passed.
- **FE:** `npm run check:fe` OK, vitest 972/972.
- **Contracts:** `make contracts-check` OK.
- **Guardrails:** `scripts/lint-guardrails.sh` whole-repo has no BLOCK.

## For S4
- Add a Playwright project `kb-admin`, and seed users `hr.operator`, `hr.lead`, `hr.approver` into realm `agentos` (T-17 note).
- Reranker: FPT AI Marketplace fallback per `kb-v2-port.md` §RERANK FALLBACK (TD-0709); the key comes from the gitignored chart `secret.yaml`.
- T-22 must fix TD-0710 (`tenant_id` in KB responses against R-21; missing FAQ approval checks) and TD-0708 (`hybrid.py` split).
