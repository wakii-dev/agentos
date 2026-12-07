# kb-audience-directory-picker — Stage 2 (BE) handoff
> Spec: docs/specs/kb-audience-directory-picker.html · Issue #2737 · Deliverables: T-2 (R-1), T-3 (R-4, R-5),
> T-7 backend (R-7), pytest case of R-8. Not committed, not pushed. `services/ui-v2/**` untouched.

## Files (line counts after the change)

| File | Lines | Budget | |
|---|---|---|---|
| `services/runtime/keycloak_admin_groups.py` | 54 | 500 | new: mixin `KeycloakAdminGroups(KeycloakAdminIdpLinks).list_groups()` |
| `services/runtime/keycloak_client.py` | **500** | 500 | 2 lines changed (import + class line), count unchanged |
| `services/runtime/knowledge/kb_audience_directory.py` | 116 | 500 | new: `options(tenant)`, `AudienceOptions`, `unmatched`, `clear_cache`, TTL cache |
| `services/runtime/knowledge/kb_warnings.py` | 407 | 500 | `WARN_AUDIENCE_UNMATCHED`, SQL, `known_audience` param |
| `services/api/_kb_audience_directory.py` | 94 | 500 | new: `unavailable`, `audience_options`, `assert_audience_known`, `known_entries` |
| `services/api/routes_kb_audience.py` | 35 | 400 | new: `GET /kb/audience-options` |
| `services/api/routes_kb_admin.py` | **396** | 399 | upload + PATCH go through the check; import block compacted |
| `services/api/routes_kb_doc_link.py` | 274 | 400 | `_targeting` async + mount of `routes_kb_audience.router` |
| `services/api/routes_kb_warnings.py` | 121 | 400 | directory resolved once per request, `unavailable` |
| `contracts/openapi/agentos-core.yaml` | +~95 | — | route, schemas, enum, `unmatched`, `unavailable` |
| `contracts/generated/ts/openapi.ts`, `contracts/generated/python/openapi_models.py` | generated | — | see "contracts-gen" |
| `services/tests/_kb_directory.py` | 112 | 800 | new: `FakeDirectory` (a real `KeycloakAdminClient` with only `_request` faked), `install()` |
| `services/tests/test_kb_audience_options.py` | 195 | 800 | new |
| `services/tests/test_kb_audience_check.py` | 299 | 800 | new |
| `services/tests/test_kb_warnings.py` | 500 | 800 | +audience cases, helper `warnings()` uses `.get(kind, [])` |
| `services/tests/test_kb_routes.py` | 799 | 800 | `test_document_list_detail_and_patch` installs the fake directory and uses a real group path |

## Final API contract (as implemented)

```
GET /kb/audience-options                         (kb.admin; tenant = tenant_of(p))
200 {"groups":[{"value":"/kb/hr/lead","label":"/kb/hr/lead"}, …],
     "roles": [{"value":"hr.lead","label":"hr.lead"}, …]}          each list sorted by value
    groups: every realm group by full path (nested ones included), minus `/chains/<t>` of another tenant
            (`/chains/<t>/…` too). roles: (realm ∪ client `agentos-api` roles) ∩ VALID_ROLES − implicit roles.
    cached in-process 5 min per tenant (a new group can take ≤ 5 min to appear).
401 no token · 403 not kb.admin
503 application/problem+json {"code":"KEYCLOAK_UNAVAILABLE", …}   (workflow_problem; same code as _people_directory;
    also when only the client-role read fails — no realm-only fallback)

POST /kb/documents · POST /kb/documents/link · PATCH /kb/documents/{id} (only when `audience` is sent)
422 WIRE BODY: {"detail":{"error":"VALIDATION_ERROR","fields":{"audience":"<sentence>"},"detail":"<same sentence>"}}
      (the app's legacy HTTPException handler wraps the dict in "detail" — exactly like every other 422 of these
      routes, e.g. `fields.effective_to`; the FE must read `body.detail.fields.audience`, as the existing
      `fields` consumers do. The inner object is the one the handoff CONTRACT lists.)
      malformed row (no kind / unknown kind / empty value / not an object):
                       "Mỗi dòng quyền xem phải chọn một nhóm hoặc một vai trò."
      unknown entries: "Nhóm «ECOM» không có trong danh bạ" · "Vai trò «x» không có trong danh bạ"
                       several ⇒ joined with "; " (in the order sent)
503 application/problem+json {"code":"KEYCLOAK_UNAVAILABLE", …}   only when the audience has a group/role row;
      nothing is stored (no object, no ingest job, no workflow, no audience-row change)
    `all` only (or audience omitted ⇒ default `all`) never calls the directory.
    Order on upload: scope_ids shape → audience → category/department. On PATCH the audience check runs BEFORE
    the document/department guard (so 422/503 can precede 403/404 for a non-existent or foreign document).

GET /kb/warnings?kind=… · GET /kb/warnings/counts
200 adds "unavailable": []  or  ["audience_unmatched"]  (always present)
    directory down ⇒ the kind is ABSENT from `items`/`counts` and from `total`; the other 6 kinds are unchanged.
    The directory is only read when the requested kinds include `audience_unmatched` (or no `kind`).
item {"kind":"audience_unmatched","document_id","display_code","title","uploader_username","category_id",
      "department_slug","since":null,"unmatched":[{"kind":"group","value":"ECOM"}, …]}
    one item per non-terminal lifecycle document; department scope as the other kinds.
```

`kb_warnings.list_warnings(…, known_audience=None)`: `None` ⇒ the audience kind is skipped (absent, also when
asked for by name) — the daily job (`activities/kb_lifecycle.py`) passes nothing and never reaches Keycloak.
`counts()` forwards the parameter.

## Tests

Gate run on dev EKS, Job `agentos-test-20261206-230903-373` (`-n 4`), final tree:

```
======================= 230 passed, 4 warnings in 45.41s =======================
test_kb_audience_check 19 · test_kb_audience_options 17 · test_kb_doc_link 33 · test_kb_documents_admin 36 ·
test_kb_lifecycle_job 11 · test_kb_notify 28 · test_kb_openapi_route_coverage 5 · test_kb_routes 48 · test_kb_warnings 33
```
(0 failed, 0 skipped; per-file counts from the pod's junit.xml.) An earlier run of the same set on the tree before the
`test_kb_doc_link` edit (Job `…-225446-132`) was 1 failed / 229 passed — see deviation 7.

* `ruff check --line-length 100 --select E,F,W` on every changed .py: clean, except E501 at `routes_kb_admin.py:253`
  (a pre-existing docstring line, not touched).
* `bash scripts/lint-guardrails.sh` (whole repo): PASSED, no finding in a changed file.
* Line counts: routes_kb_admin 396 (≤ 399), keycloak_client 500 (≤ 500), all new files within budget (table above).
* Test-run environment on this Windows machine (nothing in the repo changed): `scripts/test-eks.sh` needs a `python3`
  shim because its context-sync snippet compares backslash paths with git's paths (deletes every non-root file) and the
  working tree's `*.sh` are CRLF (pod fails with `$'\r': command not found`). Shim: `D:\Data\Work\FPT\AgentOS\_k2737\shim2\python3`
  (normalises relpath, rewrites staged `*.sh` to LF). The host script also did not return after the pod finished
  (its `kubectl logs -f` hung), so the summary above was read with `kubectl logs` / `kubectl exec cat junit.xml`
  and the job was deleted by hand.

## contracts-gen

`make contracts-gen` could not run as is on this Windows machine: `scripts/contracts/install.sh` needs a
`python3.12+` venv at `scripts/contracts/.venv/bin`, and only Python 3.11 is installed (the `.venv` also uses the POSIX
`bin/` layout). The two artifacts that depend on the YAML I changed were therefore regenerated with the SAME tools,
versions and flags as `scripts/contracts/gen.sh`, step by step (not hand-edited):

* `npm ci` in `scripts/contracts` (pinned `package-lock.json`) → `openapi-typescript contracts/openapi/agentos-core.yaml
  --root-types --alphabetize` → banner ⇒ `contracts/generated/ts/openapi.ts` (+96 lines).
* `pip install -r scripts/contracts/requirements.txt` (datamodel-code-generator 0.83.0, pydantic 2.14.1) in a throw-away
  Python 3.11 venv outside the repo → `datamodel-codegen --input … --target-python-version 3.12 --disable-timestamp
  --formatters builtin --use-annotated --field-constraints --use-standard-collections --use-union-operator
  --use-schema-description --use-field-description` → banner ⇒ `contracts/generated/python/openapi_models.py`.
* NOT regenerated (do not depend on the YAML): `schemas.ts`, `schemas.py`, `schemas.rs`. A full `make contracts-check`
  on a machine with the toolchain (CI) should confirm there is no drift; expected: none. Helper script used:
  `D:\Data\Work\FPT\AgentOS\_k2737\be\gen-openapi.sh` (outside the repo).
* The diff of both generated files is only my change plus the generator's renumbering of the anonymous enums
  (`Kind12 … Kind18` → `Kind13 … Kind19`) and the reordering of `KbWarningItem`/`KbWarningList`. No CRLF, no unrelated churn.
* Gate `test_kb_openapi_route_coverage.py`: see the test results.

## Deviations from the brief (decided while reading the code)

1. **`kb_document_audience` has no `status` column** (columns: `document_id, tenant_id, kind, value`). The brief's
   `a.status = 'active'` was dropped; the join uses `a.tenant_id = %(tenant)s` instead.
2. `list_warnings` skipping the audience kind when `known_audience is None` makes the existing
   `test_pre_lifecycle_documents_are_never_listed` (it loops over `WARNING_KINDS` through the helper `warnings()` and indexes
   `[kind]`) raise `KeyError` for the new kind. The shared helper now reads `.get(kind, [])`. No assertion was
   changed; the 6 old kinds are exercised exactly as before.
3. `test_kb_routes.test_document_list_detail_and_patch` PATCHes the audience to a group: it now installs the fake
   directory and uses the real path `/kb/hr/lead` (was the free text `hr`, which can no longer be stored).
4. `keycloak_admin_groups.list_groups` does not ask for children of a group that reports `subGroupCount == 0`
   (measured on CI: 190 groups ⇒ ~15 child calls instead of 190); inline `subGroups` are honoured too.
5. An injected `client` in `kb_audience_directory.options` still goes through the cache (tests call `clear_cache()`).
7. `test_kb_doc_link.TestRoutes::test_the_path_carries_no_api_prefix` pinned `routes_kb_doc_link.router` to exactly
   one path. Mounting `routes_kb_audience.router` there (as briefed) adds `/kb/audience-options`, so the assertion is now
   `sorted(paths) == ["/kb/audience-options", "/kb/documents/link"]` (still checks no `/api` prefix).
8. Negative caching: errors are never cached (as briefed), so while Keycloak is down every `/kb/warnings*` read retries
   the directory (bounded retry of the admin client, up to ~30 s worst case per call) before reporting `unavailable`.
9. The 503 body is the canonical problem+json (`code`), not the `{"error": …}` envelope of 422; that is how
   `_people_directory.unavailable` already answers.
