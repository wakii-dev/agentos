# capability-registry-orchestrator — Stage R1-UI (T-4b review screen, T-19b EN review, R-3 curate)

> Wave 2 slice **R1-UI** · branch `feat/digital-worker-factory` (worktree `tmp/wt-factory`) · Owner KhoiPD@fpt.com · 2026-10-24 · not committed (orchestrator commits after the gate).
> Harness: **Governance** (human approve / reject / edit, every decision an `audit_events` row) + **Context** (only reviewed text reaches the router's corpus, through the existing writers `cards.upsert_draft` / `events.upsert_example`).

## Files

**New**
| File | What |
|---|---|
| `services/runtime/capabilities/review.py` (226) | `revise_card` (edit → next draft via `cards.upsert_draft`, stamps `en.reviewed_by`), `curation_queue`, `approve_suggestion` (`origin='curated'`, `owner_sub NULL`), `reject_suggestion`, `ReviewError`; metric `agentos_intent_curation_total{decision}` |
| `services/tests/test_capability_review.py` (4 tests) | edit/draft/EN stamp, refusals, queue → curate → reject, unpublished label refused |
| `services/ui-v2/src/lib/capabilitiesApi.ts` | typed client + `capabilityKeys` (separate module like `mcpCredentialsApi`; `api.ts` is 459 LOC) |
| `services/ui-v2/src/pages/admin/AdminCapabilities.tsx` | page `/admin/capabilities`, 3 tabs |
| `services/ui-v2/src/pages/admin/capabilities/{CardReviewPanel,CardReviewItem,CardLangView,CardEditForm,CurationQueuePanel,RegistryPanel,reviewShared}.tsx` | all ≤ 115 LOC |
| `services/ui-v2/src/pages/admin/capabilities/capabilities.test.tsx` (9 tests) | |
| `services/ui-v2/e2e/capability-review.spec.ts` | written, **not run** (no kind this stage) |

**Edited**: `services/api/routes_capabilities.py` (+4 routes, 194 → 285 LOC), `services/tests/test_capability_routes.py` (path-set pin +4 paths — required), `services/ui-v2/src/App.tsx` (+import, +route), `services/ui-v2/src/components/admin/AdminPage.tsx` (+1 `ADMIN_SECTIONS` row — the admin-area IA SoT), `docs/guide/user-guide.html` (§`admin-capabilities` + TOC), `docs/guide/agentops-user-guide.html` (§`s7-capabilities` + TOC). `lib/nav.ts` unchanged (no sidebar item; see IA).
Extra backend file outside the brief list: `review.py` (new module, keeps SQL out of the route and leaves R1's `cards.py` untouched). Flag for review.

## IA placement (rules §13.1, closes OQ-6 pending B)
| Surface | Where | Who | Comes from |
|---|---|---|---|
| **Năng lực & thẻ mô tả** `/admin/capabilities` | one screen of the **Quản trị hệ thống** area (`ADMIN_SECTIONS`, after "Kết nối hệ thống"); no new sidebar item | `capabilities.admin` (= `REVIEW_PERMISSION`, admin floor; pilot reviewer = B) | sidebar **Quản trị hệ thống** → area bar |
| Tabs: **Thẻ năng lực** · **Câu ví dụ đề xuất** · **Danh mục năng lực** | same page | same (registry tab calls `/capabilities/registry` gated `intent.route`, which admins hold) | — |

## Contracts (new routes; no `/api` prefix; all `capabilities.admin`)
| Verb path | Body | Result / errors |
|---|---|---|
| `PUT /capabilities/cards/{card_id}` | `{vi?, en?}` each `{name?, purpose? (≤500), keys? (≤20), examples? (≤3), not_this? [{hint, see?}] (≤2)}`, extra=forbid (slots/source/filters NOT editable ⇒ 422) | `{card_id, created, status, from_card}`; 404 `card_not_found`, 409 `card_retired`, 422 `card_name_required`. Unchanged text ⇒ `created:false`. Text normalised (whitespace collapsed, empty/duplicate list items dropped); EN with a name ⇒ `en.reviewed_by=<actor>`, `en.translated_by` kept or `<actor>`. Audit `capability_card.revised {card_id, from_card, label}` + the writer's `capability_card.generated` |
| `GET /capabilities/curation?cursor&limit` | — | `{items: [{event_id, turn_id, text, label, routed_target, verdict: confirmed\|corrected, created_at}], has_more, next_cursor}` — cursor = last `event_id` (string), newest first. Source: `intent_event` with `confirmed IS NOT NULL`, label = `COALESCE(confirmed_label, target)`, minus (label,text) already `curated` tenant-wide, minus (label,text) rejected |
| `POST /capabilities/curation/{event_id}/approve` | — | `{event_id, status:"curated", example_id, label}`; 404 `suggestion_not_found` (decided / other tenant), 409 `label_not_published`. Writes `intent_example` `origin='curated'`, `owner_sub NULL`, `source_ref='event:<id>'`, `confirmed_by=<actor>`, embedding = `router.embed`. Audit `intent_example.curated` |
| `POST /capabilities/curation/{event_id}/reject` | `{reason: 3..200}` | `{event_id, status:"rejected"}`; audit `intent_example.curate_rejected {event_id, label, text, reason}` (this row is also what keeps the pair out of the queue) |
FE types in `capabilitiesApi.ts` mirror these field-by-field (snake_case), plus R1's card row / page / coverage / registry shapes. Status filter = server `?status=`; kind filter = client-side over loaded pages (backend `list_cards` has no `kind`; see debt).

## Tests (real output)
- Backend (PG :5434, mutex): `test_capability_review.py` + `test_capability_routes.py` → `9 passed`; with `test_capability_cards`, `test_intent_events`, `test_api_route_prefixes`, `test_endpoint_auth` → **`87 passed, 1 warning in 16.53s`**. ruff: All checks passed.
- FE: `npm run check:fe` exit 0 (eslint, tokens `violations=0`, tsc, tsc e2e). `npm run test` → **`Test Files 159 passed (159) · Tests 1401 passed (1401)`** (new 9).
- `scripts/secret-scan.sh` on all new/changed code → `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Red-on-revert (each reverted, run, restored; `cmp` verified)
- Backend: rejected-pair exclusion off + `en.reviewed_by` stamp off + published-label check off → `3 failed, 1 passed` (`test_an_edit_becomes_the_next_draft_and_stamps_the_en_review`, `test_confirmed_turns_are_suggested_then_curated_tenant_wide`, `test_a_suggestion_for_an_unpublished_workflow_is_refused`).
- FE: 409 ⇒ regenerate hidden + kind filter off + vi-name check off + reason-length check off → `4 failed, 5 passed`.

## Autonomous decisions
- **AD-UI-1** Edit verb (OQ-R1-3) built as `PUT /capabilities/cards/{id}` → new draft through the one writer; approval stays explicit. Only text fields editable.
- **AD-UI-2** Curated examples are tenant-wide (`owner_sub NULL`) — that is the point of curation vs. the owner-scoped `events.confirm` row (R-3 "đề xuất…, không tự ghi").
- **AD-UI-3** Rejection state lives in `audit_events` (no new table/migration; `capability_cards` migration is R1's and finished).
- **AD-UI-4** Stale card (409) ⇒ UI offers "Sinh lại thẻ" = `generate {workflow_ids:[id]}` for that workflow; any 409 on a workflow card shows it (409 is also `card_retired`, which cannot happen for a live card in the list).
- **AD-UI-5** EN edit is sent only when the EN name is filled (sending EN = "reviewer checked EN").

## Integration requests
1. `services/ui-v2/playwright.config.ts` projects: `{ name: "capability-review", testMatch: /capability-review\.spec\.ts/, dependencies: ["kb-auth"], use: { ...devices["Desktop Chrome"] } },`
2. `scripts/e2e-local.sh`: lane `capability_review` → `--project=capability-review` (needs only the admin storage state; the spec seeds nothing, rejects what it edits).
3. IR-1 (R1) extended: add the 4 routes above + `CardRevision`, `CurationSuggestion`, `CurationPage` to `contracts/openapi/agentos-core.yaml` → `make contracts-gen`.

## Open questions / new debt
- OQ-6 (B): confirm IA "Quản trị hệ thống → Năng lực & thẻ mô tả" (no sidebar item).
- Debt P2: `intent.card_language_mode` (T-19b second half) not built — config key, not a screen.
- Debt P2: rejection lookup scans `audit_events` by `event_type` + JSONB payload per queue row; no index — fine at pilot volume; add an index or a `intent_curation` table if the queue grows.
- Debt P3: card kind filter is client-side over loaded pages; add `kind` to `cards.list_cards` + route when cards exceed one page per status.
- Debt P3: reviewer cannot edit the suggested text before curating (approve as-is or reject).
- Not done here: E2E on kind (spec written, not run); OpenAPI (IR-3).

## Versions
No new dependency. `@tanstack/react-query` `useInfiniteQuery` v5 API (`initialPageParam`, `getNextPageParam`) as already installed; vitest 3.2.7. Context7 not used (no new library) — `unverified` against latest.
