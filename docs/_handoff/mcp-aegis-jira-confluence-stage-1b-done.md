# mcp-aegis-jira-confluence — Stage 1B (T-4b · R-11, R-12) — handoff

## Design note (§13.1 — written BEFORE code)

**Harness component:** Security (#4) — which person's PAT a call presents; Governance (#5) — the
approver of the gating approval decides the identity of a governed write. Validation/Governance
"degrade-to-resolvable" reused for a missing PAT (`awaiting_login`).

**Canonical path (no second path):** every call still goes `mcp_call` activity →
`mcp_client_hub.call_tool` → `_resolve_token` → `_dial`. The new identity is ONE more branch in
`_resolve_token` (like `skill_owner_secret` → `mcp_credentials_call.resolve_owner_identity`).
PAT read only through `api_credentials.load_api_secret` (the vault door), PAT sent only in
`CallIdentity.headers` (`repr=False`), error text masked by the existing `scrub_secrets`.

**Example mirrored:** `skill_owner_secret` (`mcp_credentials_call.resolve_owner_identity`,
`mcp_credentials_resolve.credential_headers/build_credential_headers`) for the identity;
BYOT O-5 (`session_resume.park_and_raise_awaiting_login` + `routes_sessions_resume
.resume_shifts_awaiting_login`) for wait/resume; `mcp_user_token` for the run-scoped bearer slot.

**Decision — who acts is declared per (workflow, server) through the EXISTING AD-S5-1 usage
strategy (`mcp_usage_strategies`, written from the pack's `mcp_servers[].token_strategy`):**
two new token strategies
- `runner_pat` — the PAT of the person the run acts for (`resolve_run_actor`: initiator / schedule
  creator) + that person's own bearer (the run-scoped slot the dispatch already vaults).
- `approver_pat` — the PAT of the person who APPROVED the approval step that gates this step
  (`mcp_gate._gating_approvals` over the run's own definition → `approvals.decided_by`, newest
  human decision) + the approver's bearer, vaulted at `POST /approvals/{id}/decide` under the
  run-scoped key (variant `approver:<approval_id>`).

Why not "every write after an approval ⇒ approver" (purely structural): the owner decided the
ticket COMMENT (a write, L3, therefore behind the same approval) uses the RUNNER's PAT, while the
grant steps use the APPROVER's. A structural rule cannot tell them apart; a declaration can, and
aegis already splits servers by role (`jira-write` vs `jira-admin`), so per-server-per-workflow
declaration is exact for this use case and generic for the next.

**One connection per system (R-12):** new nullable column `mcp_servers.credential_system`
(slug, e.g. `jira`). A person's credential registered against ANY server whose row declares
system S serves every server declaring S (join through the credential's own server row — no
column on `mcp_credentials`). NULL ⇒ the credential serves only its own `server_key` (today's
behaviour). Revoke the one credential ⇒ every server of that system stops.

**Missing PAT ⇒ resolvable wait:** the hub raises `PersonPatMissing` (reason `auth`, code
`pat_missing`) BEFORE the network; the `mcp_call` activity parks the run with the existing
`park_and_raise_awaiting_login` (inbox task assigned to THAT person, run status `awaiting_login`,
message "đăng ký mã truy cập <system> ở Kết nối của tôi"), source key `mcp-pat:<system>`.
Smallest generic extension: `park_and_raise_awaiting_login` / `raise_awaiting_login` /
`park_login_wait` take an optional `message` / `title` (default = today's login text). Resume:
`POST /mcp/credentials` (and rotate) call the existing `resume_shifts_awaiting_login` with
`source_system=mcp-pat:<system>` — same API-side resume path as a session capture.

**403 with a PAT ⇒ stop:** an `auth`/`not_permitted` failure of a `runner_pat`/`approver_pat`
call is re-raised naming the system + person, marked final ⇒ the activity raises
`McpCallActivityError(non_retryable=True)` (no Temporal retry; writes already never retried by
`_dial`).

**Never another person's PAT:** lookup is `owner_sub = acting person` only; no fallback to the
skill owner's binding, the runner (for approver steps) or anyone else.

### Files (create / modify)
| File | Change |
|---|---|
| `services/runtime/tools/mcp_person_pat.py` | NEW — strategies, acting person, approver lookup, PAT lookup by system, identity, 403 wrap, park helper, approver-bearer vault |
| `services/runtime/tools/mcp_schema_ddl.py` | `TOKEN_STRATEGIES` + 2 values; `credential_system` column (+ slug CHECK) |
| `services/runtime/tools/mcp_credentials_ddl.py` | widen `mcp_usage_strategies` CHECK on an existing table (DROP/ADD) |
| `services/runtime/tools/mcp_client_hub.py` | one branch in `_resolve_token`; 403 wrap after scrub |
| `services/runtime/tools/mcp_credentials_resolve.py` | `pat_server_keys` (servers a person may register for) |
| `services/runtime/tools/mcp_credentials.py` | `register_credential` gate uses `pat_server_keys` |
| `services/runtime/tools/mcp_user_token.py` | approver bearer slot (store/load) |
| `services/runtime/tools/mcp_credential_gate.py` | `acting_identity`: `runner_pat` ⇒ requester |
| `services/runtime/session_runner_gate.py`, `session_resume.py` | optional `message`/`title` |
| `services/runtime/activities/mcp_call.py` | park on `PersonPatMissing`; final ⇒ non-retryable |
| `services/runtime/workforce_seed/writers.py` | pack key `credential_system` → column |
| `contracts/schemas/worker-pack.schema.json` (+ generated) | enum + `credential_system` |
| `services/api/routes_approvals.py` | vault approver bearer on a terminal APPROVE |
| `services/api/_mcp_credentials_view.py`, `routes_mcp_credentials.py` | list registrable servers collapsed per system; resume after register/rotate |
| tests | `test_mcp_person_pat.py` (new, next to `test_mcp_credentials_call.py`), DDL twice |

### Boundary contracts
- Pack ↔ seed: `mcp_servers[].token_strategy ∈ {…, runner_pat, approver_pat}`,
  `mcp_servers[].credential_system` (slug), `credential_headers` (names) — see "Pack keys".
- API ↔ UI (`GET /mcp/credentials`): `servers[]` items keep their shape
  `{server_key, display_name, enabled, zone}` + `credential_system` (nullable); servers of one
  system collapse to ONE entry (representative server_key) — the existing register form and
  credential list need no change.
- Approval decide (API) ↔ mcp_call (worker): vault key `api_cred:<tenant>:mcp_user.<run_id>:
  access_token:approver:<approval_id>` (via `mcp_user_token`), bound to the run's worker.

---

## Result (2026-10-26)

### Files changed
| File | What |
|---|---|
| `services/runtime/tools/mcp_person_pat.py` (NEW, ~300 LOC) | `runner_pat`/`approver_pat`, `approver_of` (gating approval of the run's own definition → newest human `decided_by`), `person_credential` (own PAT only, by system), `person_identity`, `refused_by_system` (final 403), `park_if_pat_missing`, `vault_approver_bearer`, user-facing copy `missing_message` / `refused_message` |
| `services/runtime/tools/mcp_schema_ddl.py` | `TOKEN_STRATEGIES` += `runner_pat`, `approver_pat`; `CREDENTIAL_SYSTEM_PATTERN`; column `mcp_servers.credential_system TEXT NULL` + CHECK slug |
| `services/runtime/tools/mcp_credentials_ddl.py` | DROP/ADD `chk_mcp_usage_strategies_token_strategy` (widen on an existing table) |
| `services/runtime/tools/mcp_client_hub.py` | +1 branch in `_resolve_token`; dial errors pass `refused_by_system(scrub_secrets(...))` |
| `services/runtime/tools/mcp_credentials_resolve.py` | `PAT_STRATEGIES`, `pat_server_keys` (`owner_secret_server_keys` unchanged → bind UIs unchanged) |
| `services/runtime/tools/mcp_credentials.py` | `register_credential` gate uses `pat_server_keys` |
| `services/runtime/tools/mcp_user_token.py` | `store_approver_token` / `load_approver_token` (run-scoped slot, variant `approver:<approval_id>`) |
| `services/runtime/tools/mcp_credential_gate.py` | `acting_identity`: `runner_pat` ⇒ requester |
| `services/runtime/session_runner_gate.py`, `session_resume.py` | optional `message` / `title` (default = byte-identical old text) |
| `services/runtime/activities/mcp_call.py` | `park_if_pat_missing` before the generic raise; `non_retryable = external or exc.final` |
| `services/runtime/workforce_seed/writers.py` | pack key `credential_system` → column (stated ⇒ written; silent ⇒ row kept; non-slug ⇒ pack error) |
| `contracts/schemas/worker-pack.schema.json` + `contracts/generated/{ts,python,rust}` | enum + `credential_system` on both server defs (regenerated with `scripts/contracts/gen.sh`) |
| `services/api/routes_approvals.py` | on a terminal APPROVE: `_vault_approver_bearer` (only if the run's workflow has an `approver_pat` usage) before signalling |
| `services/api/_mcp_credentials_view.py` | `registrable_servers` (one entry per system), `registered` (resume PAT waits, then wire shape) |
| `services/api/routes_mcp_credentials.py` | `GET /mcp/credentials` uses `registrable_servers`; register + rotate return `await view.registered(row)` (still 400 LOC) |
| `services/ui-v2/src/lib/mcpCredentialsApi.ts` | type only: `credential_system?: string \| null` |
| `services/tests/test_mcp_person_pat.py` (NEW) | 18 tests |

### Schema / migration
`mcp_servers.credential_system` (nullable, `^[a-z0-9][a-z0-9-]{0,62}$`), widened strategy CHECKs on
`mcp_servers` and `mcp_usage_strategies`. All `ADD COLUMN IF NOT EXISTS` / `DROP … IF EXISTS` + `ADD`;
applied twice in `test_ddl_is_idempotent_and_widens_the_strategy_checks`. No new table, no
column on `mcp_credentials` (system match = join through the credential's own server row). No delete.

### HOW A PACK OPTS IN (stage 2 — exact keys, `mcp_servers[]` entry)
```json
{"server_key": "jira",             "token_strategy": "runner_pat",   "credential_system": "jira",
 "credential_headers": ["X-Jira-Token"],       "transport": "aegis", "display_name": "Jira"}
{"server_key": "jira-write",       "token_strategy": "runner_pat",   "credential_system": "jira",
 "credential_headers": ["X-Jira-Token"],       "transport": "aegis"}
{"server_key": "jira-admin",       "token_strategy": "approver_pat", "credential_system": "jira",
 "credential_headers": ["X-Jira-Token"],       "transport": "aegis"}
{"server_key": "confluence",       "token_strategy": "runner_pat",   "credential_system": "confluence",
 "credential_headers": ["X-Confluence-Token"], "transport": "aegis", "display_name": "Confluence"}
{"server_key": "confluence-admin", "token_strategy": "approver_pat", "credential_system": "confluence",
 "credential_headers": ["X-Confluence-Token"], "transport": "aegis"}
```
- `token_strategy` of the pack goes to `mcp_usage_strategies` for the pack's workflows (AD-S5-1) AND
  is the row default on first insert. `runner_pat` = person the run acts for; `approver_pat` = approver
  of the approval step that is an ANCESTOR (`depends_on`) of the calling step — so the grant steps must
  depend (transitively) on the AMS approval step; the comment step (`jira-write`) uses the runner.
- The display name users see for a system = `display_name` of the server with the SHORTEST key of that
  system ⇒ set `"display_name": "Jira"` on `jira` and `"Confluence"` on `confluence`.
- Note: `WorkerPackV2McpServer` in the JSON schema has no `transport` property (pre-existing gap; the
  writer accepts it on v2). Not changed here.

### API / UI contract
- `GET /mcp/credentials` → `servers[]`: `{server_key, display_name, enabled, zone, credential_system}`;
  servers of one system appear ONCE (representative key + its display name, e.g. "Jira"), never
  `jira-admin`. Existing form already is "Hệ thống → Tên gợi nhớ → PAT → Hạn dùng → đồng ý → Lưu kết
  nối" — no new page/nav/component; only the TS type gained `credential_system`.
- `POST /mcp/credentials` / `PUT /mcp/credentials/{id}`: unchanged shapes; side effect = resume of that
  person's runs parked on `mcp-pat:<system>`.
- `POST /approvals/{id}/decide`: unchanged shape; reads the caller's bearer (`HTTPBearer`, optional).

### Copy the person sees (run status message + step error + inbox task — existing surfaces)
- Missing PAT (run → `awaiting_login`, inbox task "Cần đăng ký PAT Jira" assigned to THAT person,
  `target_url=/my-connections`):
  "Anh/chị {person} chưa đăng ký PAT {Jira} (hoặc PAT đã hết hạn/bị thu hồi). Vào Kết nối của tôi →
  {Jira} để đăng ký; quy trình sẽ tự chạy tiếp từ bước này. Quy trình không dùng PAT của người khác."
  (Owner's example said "rồi bấm Chạy tiếp" — there is no such button for this wait: registering
  resumes the run automatically, so the copy says that.)
- 403 / `upstream_forbidden` (step failed, not retried):
  "Tài khoản {Jira} của anh/chị {person} không có quyền thực hiện bước này nên chưa làm được. Nhờ
  quản trị {Jira} cấp quyền rồi chạy lại quy trình. Chi tiết từ {Jira}: {upstream text, PAT masked}".
  The project/space name appears only via the upstream detail (generic code cannot know which argument
  is a project — no per-case parsing).
- Approver step with no human approval / no approver bearer / no runner identity: final, readable
  refusal (no wait — nobody can fix it by registering).

### Prod-like (owner req. 3)
No mock-only path: the identity is built from DB rows + vault + the caller's bearer; the wire is the
existing aegis `_dial` at the row's `base_url` (`AGENTOS_MCP_AEGIS_BASE_URL/mcp/<server>`). Mock → real =
config + the person's real PAT only.

### Tests (`source tmp/test-env.sh && .venv/bin/python -m pytest <files> -n 0 -q`)
- `test_mcp_person_pat.py` — **18 passed**: initiator PAT for read; approver PAT + approver bearer
  after approval; never another person's PAT (runner, approver); one Jira-style connection serves 3
  servers + revoke stops all; server without system keeps its own; no human approval ⇒ refused;
  missing approver bearer ⇒ stop; 403 ⇒ final named reason, PAT masked, not repeated; activity parks
  (`AwaitingLoginError`, inbox task to the person, `mcp-pat:<system>`, run `awaiting_login`); activity
  403 ⇒ `non_retryable`; approver bearer vaulted only when an `approver_pat` usage exists; decide door
  vaults it; registering resumes only that person's wait; pack `credential_system` seeding; registrable
  servers collapse; DDL twice + CHECK widened.
- Existing strategies unchanged — 175 passed: `test_mcp_credentials_call, test_mcp_client_hub,
  test_mcp_credentials_store, test_mcp_user_token, test_routes_mcp_credentials, test_tb_byot_awaiting_login,
  test_tb_byot_resume, test_dwf_usage_token_strategy, test_dwf_worker_pack_schema` (+ the new file).
- 137 passed: `test_dwf_gate_identity, test_dwf_lib_pack_v2, test_ext_t10_hub,
  test_ext_t10_bindings_and_seed, test_mcp_aegis_transport, test_mcp_catalog_aegis,
  test_tb_byot_session_runner, test_approvals_separation_of_duties, test_gating_sse_approvals_tenant,
  test_governance_policy_enforcement`.
- ruff: clean on changed .py. `scripts/lint-guardrails.sh`: PASSED (warnings only, none new BLOCK).
  `secret-scan.sh` on new files: CLEAN. ui-v2 `npm run check:ts` OK; `connections.test.tsx` 7 passed.
  `scripts/contracts/gen.sh` OK (ts/py/rs).

### Open items / conflicts (for orchestrator / B)
1. **Consent text** ("…nhân viên số của tôi dùng mã… chỉ trong các bước tôi gắn kết nối",
   `CONSENT_TEXT_VERSION=mcp-owner-consent-v1`) is written for owner binding; for a personal PAT the
   accurate wording is "dùng khi tôi chạy hoặc duyệt quy trình". Changing a consent version is a
   compliance decision ⇒ OQ for B; not changed.
2. **Approver bearer lifetime**: vaulted at decide (24h vault TTL) but the JWT itself expires per
   Keycloak (minutes). A write that runs long after approval stops with "Không còn phiên đăng nhập của
   {approver}" (final). Same limitation already exists for the runner's bearer.
3. **Vault binding at call time**: the person's PAT key is bound to the run's worker on use
   (`vault.bind_worker`, same door as `bind_credential`/`store_user_token`). Legacy "newest binding"
   session fallbacks (`session_binding_resolver` Priority 3) do not filter by key kind — pre-existing
   for `mcp_user`/`mcp_cred` keys; worth a TECHDEBT line at commit.
4. Admin server door (`routes_mcp_servers` Literal) does not offer `runner_pat`/`approver_pat` or
   `credential_system` — packs are the declaring path; extend only if B wants admin editing.
5. Temporal retries an `AwaitingLoginError` up to the default 3 attempts before the workflow parks
   (idempotent re-park; same as recording_fetch today).
