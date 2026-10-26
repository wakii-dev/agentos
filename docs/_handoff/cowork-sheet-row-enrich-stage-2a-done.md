# cowork-sheet-row-enrich — Stage 2a done (agent C2: second contract pass)

> Spec `docs/specs/cowork-sheet-row-enrich.html` · orchestrator `docs/_handoff/cowork-sheet-row-enrich.md`.
> Date 2026-10-25 · no commit / push / stash · `replay_payload.py` not touched.
> Harness components: **Validation** (card union, operation catalog) · **Governance** (read-only origins in the signed pack) · **Security** (read vs write origin separation).
> Stage 2b agents: every contract below is final — do NOT edit `contracts/**` or `chat_card_schema.py`.

## 1. Files changed (all inside my list)

| File | Change |
|---|---|
| `services/runtime/ai/chat_card_schema.py` | + `CARD_SHEET_PREVIEW`, `CARD_PERMISSION_REQUEST`, `CARD_ERROR_RECOVERY` appended to `CARD_KINDS` (14); vocabularies `SHEET_COLUMN_KINDS`, `SHEET_PREVIEW_MAX_SAMPLE_ROWS = 5`, `PERMISSION_REQUEST_LEVELS`, `PERMISSION_SCOPES`, `RECOVERY_ACTION_KINDS`; the hand validator now enforces `maxItems`. 407 → 466 LOC. |
| `contracts/schemas/chat-card.schema.json` | dump of `chat_card_schema()` (same format as Stage 0). |
| `contracts/schemas/policy-pack.schema.json` | `PolicyPackAllowlist.properties.read_origins` (optional, NOT in `required`). |
| `services/runtime/devices/policy_pack.py` | `build_pack(..., read_origins=None)`, `publish(..., read_origins=None)` (carry-forward). |
| `services/runtime/devices/enrolment.py` | both publishers pass `read_origins=read_grant_origins(...)` (enrol + `republish_owner_packs`, an explicit list so a revoke clears). |
| `services/runtime/specs/schemas/operation_kinds.schema.json` | report deliverable `template` (`mode`/`key`/`set`/`stamp`/`note`), fetch `page_reader`. |
| `contracts/openapi/agentos-core.yaml` | `/chat` (`ChatAttachmentMessage`, 404), new `/uploads` path, `/devices/site-grants` + `/devices/site-grants/{grant_id}`, 9 new component schemas. |
| `contracts/generated/**` | `make contracts-gen` (never hand-edited). |
| `services/tests/test_chat_cards_schema.py` | pin → 14 cards + 3 test functions (27 cases). |
| `services/tests/test_device_site_grants.py` | + 5 tests (pack carries the grants). |
| `services/tests/test_operation_kinds_row_enrich.py` | **new** — 26 cases. |

## 2. Final shapes

### 2.1 Chat cards (appended after `work_plan`; no existing generated type renamed)
```
sheet_preview      required: card, attachment_id, filename, sheet (str|null), sheets[str], row_count (int>=0),
                             columns[{name, kind ∈ url|number|date|text|empty, filled int>=0}],
                             link_column (str|null), sample_rows (≤5 arrays of strings)
permission_request required: card, request_id, level ∈ Q1|Q2, origin (^https?://[^/\s]+$), scope ∈ read|write, reason
error_recovery     required: card, title, reason_text, actions (minItems 1) [{id, label, kind ∈ retry_failed|open_login|reteach|dismiss}]
                   optional: run_id (str), failed_rows (int>=0)
```
All closed (`additionalProperties: false`). Choices I made (spec table gives names only):
- `sheet_preview.link_column` is **required + nullable** (same as `work_plan.file.link_column`; spec writes `link_column?`). `sheet` likewise (CSV ⇒ `null`). Producer: H5 `profile_sheet` gives `link_columns[]` — H picks one name or `null`.
- `sample_rows` cells are **strings** (the producer stringifies; empty cell = `""`).
- `permission_request.origin` uses the policy-pack origin pattern — send the `site_grants.normalise_origin` form.
- `error_recovery.actions` needs ≥1 action (a recovery card with no way out is a dead end — `dismiss` at least).
- `columns[].kind` = `sheet_profile._cell_kind` values verbatim (pinned by `test_sheet_preview_column_kinds_are_the_sheet_profile_kinds`).

### 2.2 Policy pack `allowlist.read_origins`
```json
"read_origins": {"type": "array", "items": {"type": "string", "pattern": "^https?://[^/\\s]+$"}}   // optional
```
- `build_pack`: `read_origins` minus `origins`, sorted, deduped; emitted **only when the machine may browse (`replay_web`/`record_web`) and the list is non-empty** ⇒ a pack without site grants is byte-identical to before.
- `publish`: `read_origins=None` ⇒ carries the scope's previous `allowlist.read_origins` forward (like `grants`); a list (even `[]`) replaces it. `routes_devices` PATCH and `routes_device_grants` PUT pass nothing ⇒ carry forward (tested). Enrolment + `republish_owner_packs` pass an explicit list.
- Rust: `PolicyPackAllowlist.read_origins: Vec<PolicyPackAllowlistReadOriginsItem>` with `#[serde(default, skip_serializing_if = "Vec::is_empty")]` ⇒ old packs still parse. **F2**: the host never reserialises the typed pack for the signature (verified on the raw value), so skip-if-empty does not matter for verification.

### 2.3 `operation_kinds.schema.json`
- deliverable `template`: `required: [input]`; `mode ∈ fill|update_by_key` (default `fill`); `sheet`, `sheet_pattern`;
  `key {header?: str|null, from, kind: const "sheet_row"}`; `set[≥1] {header, from, approx_from?, reason_from?, label?}`;
  `stamp {header}`; `note {header, create?: bool}`. `if mode == update_by_key` ⇒ `key` + `set` required; else ⇒ `sheet` required AND `key`/`set`/`stamp`/`note` refused (fail-loud instead of `capabilities._template` silently dropping them). All sub-objects closed.
- `max_drop_ratio` / `drop_check_min_base` are **not** template keys: `renderers._template_bytes` never reads them from the template (they are `update_cells_by_key` kwargs with defaults) ⇒ not added.
- fetch `params.page_reader`: string, `^[a-z0-9-]{2,64}$`.

### 2.4 OpenAPI
- `ChatTurnRequest.message` oneOf + discriminator mapping gain `ChatAttachmentMessage {kind: "attachment", attachment_id: ^att_[0-9a-f]{16}$, text?: string|null ≤4000}` (closed; = `chat_attachment_turn.AttachmentMessage`).
- `/chat` `404`: problem+json `KbProblem` (`CHAT_CONFIRMATION_NOT_FOUND` | `ATTACHMENT_NOT_FOUND`, `reason: attachment_not_found`) + legacy `Error`.
- **`/uploads` was not in the contract at all** — added `POST /uploads` (tag `uploads`): `UploadForm {file*, session_id?, input_name?, content_kind? ∈ table|document, conversation_id? (1–64)}` → `UploadResult {upload_id*, filename*, path*, size*, key?: str|null, attachment_id?, source_samples?, source_sample_revision?}`; 400/413/502 as `KbErrorEnvelope` (`{"detail": …}` legacy shapes), 403, 422. Covers all three branches of `routes_uploads.upload`.
- `GET /devices/site-grants` → `DeviceSiteGrantList {items: [DeviceSiteGrant]}`; `POST` body `DeviceSiteGrantCreate {origin 1–2048}` → `201|200 DeviceSiteGrantCreated {grant, created, policy_versions, applies_on_reconnect}`, 400/409/422; `DELETE /devices/site-grants/{grant_id}` → `200 DeviceSiteGrantRevoked {grant, changed, policy_versions, applies_on_reconnect}`, 404. `DeviceSiteGrant {grant_id ^dsg_[0-9a-f]{16}$, origin, scope: read, granted_at, revoked_at|null}`; `DevicePolicyVersions = {device_id: int>=1}`. `test_every_device_path_in_the_contract_is_actually_registered` + query-param test green.

## 3. Generated type names (for Stage 2b)
- **TS** `contracts/generated/ts/schemas.ts`: new members of the `ChatCard` union — use `Extract<ChatCard, {card: "sheet_preview" | "permission_request" | "error_recovery"}>`. `openapi.ts`: `components["schemas"]["ChatAttachmentMessage" | "UploadForm" | "UploadResult" | "DeviceSiteGrant" | "DeviceSiteGrantList" | "DeviceSiteGrantCreate" | "DeviceSiteGrantCreated" | "DeviceSiteGrantRevoked" | "DevicePolicyVersions"]`.
- **Python** `schemas.py`: `ChatCard12` (sheet_preview, `Column`, `Kind1`), `ChatCard13` (permission_request, `Level`, `Scope`), `ChatCard14` (error_recovery, `Action`, `Kind2`), `Card11..13`; `PolicyPackAllowlist.read_origins: list[ReadOrigin]` (RootModel — compare `.root`). `openapi_models.py`: same names as the OpenAPI schemas above. Note: the anonymous `KindN` enums in `openapi_models.py` after `ChatAttachmentMessage` were renumbered (`Kind5`→`Kind6`…`Kind11`→`Kind12`); `git grep` finds no consumer of any `KindN`.
- **Rust** `schemas.rs`: `ChatCardColumnsItem{,Kind}`, `ChatCardLevel`, `ChatCardScope`, `ChatCardOrigin`, `ChatCardActionsItem{,Kind}`, `PolicyPackAllowlistReadOriginsItem`. Generated diff removes 0 lines (`schemas.rs +376 −0`, `ts/schemas.ts +58 −0`).

## 4. Exit gate — real output
```
$ make contracts-gen   → ts typecheck ok · py import ok · rs parse ok · done — 3 languages generated
$ (sha of contracts/{generated,schemas,openapi} excl. *.pyc) before 2nd gen == after   → ef428a54… == ef428a54…  IN-SYNC
  (the only bytes that move between runs are the untracked __pycache__/*.pyc)
$ chat-card.schema.json == json.dumps(chat_card_schema(), indent=2, ensure_ascii=False)+"\n"  → True
$ git ls-files --others --exclude-standard -- contracts/generated   → (empty)

$ source tmp/test-env.sh && .venv/bin/python -m pytest services/tests/test_chat_cards_schema.py \
    services/tests/test_run_status_contract.py services/tests/test_operation_kinds_row_enrich.py \
    services/tests/test_skill_spec_validator.py services/tests/test_report_template.py \
    services/tests/test_template_update.py services/tests/test_device_site_grants.py \
    services/tests/test_de_grants.py services/tests/test_de_enrolment.py services/tests/test_de_gateway_contract.py \
    services/tests/test_de_devices_api.py services/tests/test_chat_attachments.py \
    services/tests/test_skill_spec_schema_sot.py services/tests/test_replay_payload_download_dir.py -q -n 0
396 passed, 1 warning in 50.79s
$ … test_de_channel_seq test_device_write_approvals test_device_write_approvals_api test_rbac_deny_envelope \
    test_kb_openapi_route_coverage test_chat_gateway_routes test_workforce_contract test_api_route_prefixes -q -n 0
125 passed, 1 warning in 22.55s

$ cd apps/cowork/src-tauri && cargo test --locked --lib policy      → 23 passed; 0 failed (lib compiles against new schemas.rs)
$ cargo test --locked --lib contracts                               → 3 passed; 0 failed
$ cd apps/cowork && npx tsc --noEmit                                 → exit 0
$ ruff check <6 changed .py>                                         → All checks passed!
$ scripts/secret-scan.sh <changed files>                             → BLOCK=0 WARN=0 INFO=0 CLEAN
```
Red-when-removed (each mutation → exactly the named test FAILED, then restored): `republish_owner_packs` passing `read_origins=None` → `…reaches_the_pack…_revoke_clears_it`; enrolment publisher without `read_origins` → `…linked_after_the_grant…`; `publish` not carrying forward → `…other_publishers_carry…`; `build_pack` emitting an empty list → `…only_when_there_is_one`; validator without `maxItems` → `preview-6-rows`.
Sizes: `chat_card_schema.py` 466, `policy_pack.py` 452, `enrolment.py` 288 (budget 500); tests 550 / 354 / 125 (budget 800).

## 5. For Stage 2b
- **H**: emit the 3 cards via `chat_card_schema.validate_card` (builders belong in `chat_cards.py`, not mine). The `/uploads` + `/chat` attachment contract is now published — no OpenAPI work left for H.
- **F2**: read `allowlist.read_origins` from the typed `PolicyPackAllowlist` (default empty); valid only for jobs whose **web** effect is `read` (stage-1F1 §3.2 pitfall: `download_dir` makes `JobRequest::effect()` `Write`). Consider a Rust test that a pack with `read_origins` verifies + parses (not added — `policy.rs` is F2's).
- **I (Cowork webview)**: `apps/cowork/src/cards.ts` `CARD_KINDS`/`isChatCard` must learn the 3 kinds (closed union: unknown kinds are skipped until then).
- Spec §Design "Registry thẻ" row for `sheet_preview` says `link_column?` — contract is required-nullable (see §2.1); orchestrator may sync the table.
