# ams-inc-02-3 — stage 1a done: `web_page_screenshot` (generic platform capability)

GitLab #2895 · branch `feat/2895-ams-inc-02-3-aegis` · not committed, not pushed. No `ams-*` pack, UI or W1 file touched.

## Files changed

| File | Change |
|---|---|
| `services/runtime/activities/web_page_screenshot.py` | NEW. `@register("web_page_screenshot")`, ~300 LOC. Pure helpers: `validate_page_url`, `host_allowed`, `internal_host`, `route_decision`, `check_filename`, `resolve_run_input`, `take_png`. |
| `services/runtime/activities/__init__.py` | +2 lines: import (registers the activity). |
| `services/api/config_infra.py` | +3 getters (config home): `get_page_shot_allowed_hosts`, `get_page_shot_timeout_ms`, `get_page_shot_settle_ms`. |
| `services/runtime/specs/live_capabilities.py` | New `LiveCapability` `web_page_screenshot`: `needs_session=False`, `allow_empty=False`, `generic_resolvable=True`, `records_key="shots"`, params `url` + `filename` (both required). |
| `services/runtime/workforce_seed/packs/library-report.json` | `pack_version` 1.10.0 → **1.11.0**, `_comment` line, new skill `web_page_screenshot@1.0.0`. |
| `services/runtime/workforce_seed/packs/trials/library-report.json` | Contract case (`fetch_data.shoot` snapshot) + `_comment`. |
| `services/tests/_golden_fake_web_shot.py` | NEW. Golden double `WebShotStore` (no browser). |
| `services/tests/_golden_fake_engine.py` | Generic hook: store `web-page-shot` registered in `GoldenMocks.state`; the portal branch became a 2-entry loop `(PORTAL_STORE, live_portal_ops), (WEB_SHOT_STORE, live_shot_ops)`. File is exactly 800 LOC (budget). |
| `services/tests/test_web_page_screenshot.py` | NEW, 58 tests. |

Another agent edited `skill_types/__init__.py`, `_golden_fake_engine.py` (`MODEL_KINDS`), `library-text.json` etc. in the same worktree (the `ui_issue_check` work). I did not touch those lines.

## Skill

`web_page_screenshot@1.0.0` in `library-report` (published, `skill_type: fetch`, L0, credential `none`, no library key, no `data_classes`: library skills do not carry them, only workflows calling external-zone tools do). Op `shoot` = `{"kind":"fetch","params":{"source":"live","access_method":"web_page_screenshot","params":{"url":"${url}","filename":"${filename}"}}}` (same wiring as `portal_session_read@1.0.0`). Output: table `shots`.

## Step JSON a workflow uses

Literal values (compile-time, like every other library skill):

```json
{
  "id": "s02_shot",
  "title": "Chụp ảnh trang sản phẩm",
  "type": "ai_generated",
  "depends_on": [],
  "skill_ref": {"skill_id": "web_page_screenshot", "version": "1.0.0"},
  "params": {"url": "https://fptshop.com.vn/dien-thoai/xyz", "filename": "product-page.png"}
}
```

Per-run values (a URL / name that comes from the ticket): put a whole `${name}` token in `params` and give the step an input of that name; the activity reads it from the step's resolved inputs. Live ops are resolved before the interpreter's own `${param}` substitution, so the activity does this itself (`resolve_run_input`).

```json
"params": {"url": "${page_url}", "filename": "${shot_name}"},
"inputs": {"page_url": "${s01_ticket.product_url}", "shot_name": "product-page-${s01_ticket.key}.png"}
```

Unverified end to end: whether the pack loader/validator accepts a step `inputs` entry that is not a declared skill input. Unit tests cover the activity side only (`test_activity_reads_run_input_tokens`). The stage that builds the pack should check this with `pack_lint` + the golden; the fallback is a literal `params` URL.

## Output shape

The activity returns `{"shots": [row]}`; the live resolver turns it into a one-row table, so a later step reads (checked with `executor._resolve_value`):

- `${s02_shot.shots.0.ref}` → `minio://<bucket>/tenants/<tenant>/runs/<run>/browser/<uuid12>-<filename>` (under the run's tenant and run id, so `mcp_file_input._require_own_file` accepts it for `jira_add_attachment`)
- `${s02_shot.shots.0.filename}`, `.size_bytes`, `.sha256`, `.url`, `.status`, `.title`, `.clipped`
- row = `{name, ref, filename, size_bytes, sha256, url, status, title, clipped}`. `name` = filename without `.png`. `clipped=true` ⇒ the full page was over 5 MB and the first screen was taken instead.

## Behaviour

URL: `https` only, no user-info, port 443, host on the allowlist by exact or dot-suffix, not an internal name or non-public IP literal (decimal/hex IP forms refused), then `ssrf_check_url` (every resolved IP public). Browser: `acquire_browser` + `apply_tls_opts`, viewport 1366x900, `page.route("**/*")` guard (non-http(s) scheme, internal/private target, main-frame navigation or redirect off the allowlist → abort). Sub-resources from public hosts load. `goto(domcontentloaded)` → settle → `screenshot(full_page=True)`; over `MAX_SCREENSHOT_BYTES` → retaken `full_page=False`, `clipped=True`; still over → error. Browser and context always closed.

Errors (`PageShotError(OperationError)`, Vietnamese, name host + reason, no query string, never retried): `invalid`, `host_not_allowed`, `ssrf`, `blocked`, `timeout`, `http_status` (>= 400), `empty`, `too_large`, `no_store` (no run/tenant, or the upload failed), `error`.

Metrics: `agentos_page_shot_total{outcome}`, `agentos_page_shot_seconds`. Audit event `page_shot.capture` (host, status, size, clipped; no URL) when the run has a store.

## Settings (env, read at call time in `config_infra`)

| Getter | Env | Default | Range |
|---|---|---|---|
| `get_page_shot_allowed_hosts()` | `AGENTOS_PAGE_SHOT_ALLOWED_HOSTS` | `fptshop.com.vn` | comma list, suffix match; empty ⇒ nothing allowed |
| `get_page_shot_timeout_ms()` | `AGENTOS_PAGE_SHOT_TIMEOUT_MS` | 40000 | 1000–120000 |
| `get_page_shot_settle_ms()` | `AGENTOS_PAGE_SHOT_SETTLE_MS` | 2500 | 0–15000 |

Default allowlist already covers `ci-estore-v2.fptshop.com.vn`. Any other host needs `env.ci` (P3.5 SoT: `ci-configuration/bo/<worker repo>/env.ci`) plus the env on the worker deployment. Not done here.

## Golden fixtures (no browser)

The golden declares the double as a mock server and a case seeds it after `/__reset`, like MCP records:

```json
"golden_config": {"mock_servers": {"web-page-shot": "http://mock/web-page-shot"}}
...
"mock": {"records": {"web-page-shot": [
  {"url": "https://fptshop.com.vn/dien-thoai/xyz",
   "row": {"name": "page", "ref": "minio://test/tenants/fptshop/runs/<run>/browser/x-page.png",
           "filename": "product-page-<run>.png", "size_bytes": 1, "sha256": "x",
           "url": "https://fptshop.com.vn/dien-thoai/xyz", "status": 200, "title": "t", "clipped": false}}
]}}
```

Failure: `{"url": "<page url>", "error": "trang trả mã 404"}` ⇒ the step raises `PageShotError` `"<host>: trang trả mã 404"`. Omit `url` in a record to answer any page not matched exactly. A record must carry exactly one of `row` (all 9 keys) or `error`. A page with no record is an `AssertionError` (test bug). The double runs the platform's own `validate_live_config`, filename rule, URL rule and `${name}` resolution; the file name and URL in the step must satisfy them. The row's `filename` is whatever the fixture says, so seed it to match the step's `filename`. Counted in `__stats` as `web-page-shot.<host>`. Note `test_workflow_golden_run.PUBLISHED_OFFLINE_EXEMPT` lists non-MCP mock servers per workflow (e.g. `("wf_hr_07b","portal-session")`); the AMS pack stage should check whether `web-page-shot` needs an entry there.

## Exit gate (run)

- `pytest --noconftest ... services/tests/test_web_page_screenshot.py` → 58 passed. With `test_live_capabilities.py test_live_resolver.py test_s3_w6_sr10_pack.py` → 145 passed. `test_s2a_library_defs.py` + `test_library_versions_no_major_bump.py` → 84 passed; the one error is `test_s2a_definitions_are_trialled_and_published_in_both_tenants`, which needs the `pg_store` fixture (PG, not run).
- `scripts/pack_lint.py .../library-report.json` → 0 findings.
- `scripts/check_pack_versions.py --base origin/ci` → exit 0.
- `ruff check` on all my .py files → clean.

Command: `$env:PYTHONIOENCODING="utf-8"; $env:PYTHONUTF8="1"; D:\FRT\agentos\.venv\Scripts\python.exe -m pytest --noconftest -p no:cacheprovider -q -o addopts="" -W ignore services/tests/test_web_page_screenshot.py`

## Not done / caveats

- No real browser or network run: the playwright package is not in the local venv; the route guard's use of `request.is_navigation_request()` / `request.frame.parent_frame` is tested only on fakes. First proof is a run on the worker pod (EKS), as in the 08–09/12 measurements.
- The PG-backed library trial test was not run.
- Per-run `${name}` tokens in step `params` (see above) are unverified through the pack loader.
