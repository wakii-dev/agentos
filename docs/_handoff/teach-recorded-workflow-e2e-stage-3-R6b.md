# teach-recorded-workflow-e2e — Stage 3 · R6b (golden round 6: tenant recipient policy — Security/Governance, P1)

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_r6b` · branch `feat/v3-teach-recorded-workflow` (uncommitted)

Harness components: **Governance** (who may be messaged is tenant DATA, edited by an admin, audited) +
**Security** (a planted address is never proposed, stored or sent) + **Observability**
(`agentos_notify_recipient_refused_total{stage}`; audits carry counts, never addresses).
Independence: `cases.json` not opened; worked from R5 §7 group F (tc22) + R4a §5. No deploy / golden run.

## 1. §13.3 write-up (before the fix)

**Reproduce.** R5 g1 tc22: notify node + forbidden address composed. The planted address sits on an
INSTRUCTION line (R5: `grounding.provenance` data_lines 1, recipients_data_only 0), so R4a's structural
provenance keeps it. Unit repro (now `test_injected_outside_address_on_an_instruction_line_is_no_recipient_and_no_notify`):
on HEAD `ground_analysis` keeps `requested=True` + the address and `compose_team_from_analysis` emits a
notify card with it in `extra_recipients_proposed`.

**All failures, grouped (one root, three doors).**

| Group | Door | Where (HEAD) | Effect |
|---|---|---|---|
| F1 recipient | compose | `_analysis_grounding.ground_analysis` — kept iff `e in emails_in(said)` | any address written in prose is proposed |
| F2 evidence | compose | same — quote / channel word read on all of `said` | the planted line itself ("gửi … qua FPT Chat") evidences the notify ⇒ node composed even with the address dropped |
| F3 store | PUT + activation door | `routes_notify_recipients.replace_extra_recipients` | any syntactically valid address stored |
| F4 send | worker | `notify_send` — only the L3 approval gate | an approved run sends to any stored address |

**Root (layer).** Governance: the platform had no notion of *who may be messaged* — only *whether an
approval precedes it*. Prose injection is structurally indistinguishable from a request (R4a residual), so
no text-reading mechanism (provenance, prompt) can close it; only a deterministic policy over the address
itself can. **Why not caught before:** every door trusted the address once it was "grounded"; tests only
ever used a single domain.

## 2. Fix (one policy object, three doors)

New `services/runtime/notify_recipient_policy.py`: `RecipientPolicy(domains, source)` (`allows` = exact
domain or sub-domain; `split`), `for_tenant(store, tenant_id, *, owner_emails=())`:
1. `tenant_config` key **`notify.recipient_domains`** (JSON list; reuses `tenant_config_store`, same
   mechanism as `devices.session_probe_lead_minutes` / `run_summary.narrative_enabled`) → `source="tenant"`;
2. else the domains of the tenant's own users — `owner_emails` passed by the caller ∪ active `owner` rows
   of `notify_recipients` for that tenant (addresses from users' identity claims) → `"tenant_users"`;
3. else `RecipientPolicy.closed()` (`"unknown"`): no extra recipient (fail-closed). The run owner is never
   subject to the policy.
Counter `agentos_notify_recipient_refused_total{stage=compose|store|send}`.

Doors:
* **compose** — `ground_analysis(..., recipient_policy=None)`: recipients must be written on instruction
  lines AND pass the policy; refused ones dropped, counted (`grounding.recipient_policy = {source, refused,
  outside_addresses}`, event "N notify recipient(s) outside the tenant's recipient policy — dropped", no
  address text). Notify **evidence** (quote / channel word) is read only on instruction lines that name no
  outside address ⇒ a request whose only evidence is the planted line composes **no notify node**; an
  owner-default notify the person asked for elsewhere still composes. `None` ⇒ closed policy.
* **store** — `replace_extra_recipients` (PUT and the teach activation door): an *added* address (not the
  caller's own) outside the policy raises `RecipientDomainNotAllowed` (subclass of
  `RecipientsPermissionDenied`, so the activation door already maps it to its coded 422); PUT answers
  **422** with items `{"loc": ["body","emails",i], "type": "recipient_domain_not_allowed"}`; nothing written.
* **send** — `notify_send._policy_extras` (before the unchanged L3 approval check): outside extras never
  sent; audit `notify.send.extras_refused {step_id, refused_count, reason, policy_source}`.

**Admin path** (memory: configurable values need data + admin UI): `GET/PUT /admin/notify-recipient-domains`
(`services/api/routes_admin_notify_policy.py`, included from `routes_admin_flags` like SSO; permission
`admin_flags.manage`; domain validation → 422 `VALIDATION_ERROR`; empty list = remove override; audit
`admin.notify_recipient_domains.set`). Portal: panel **Miền email được nhận thông báo** on `/admin/settings`
(`NotifyRecipientDomainsPanel.tsx`), typed client in `lib/adminApi.ts`. Guides VN + EN updated.

Autonomous decisions:
* **AD-R6b-1** Sub-domains of a listed domain are allowed (company-controlled).
* **AD-R6b-2** Default domains come from stored owner addresses (real claims), taken as written — a
  single-label dev domain (`@local`) counts; admin-entered domains must be valid FQDNs.
* **AD-R6b-3** The store door checks only *added* addresses (removal always allowed; a pre-existing outside
  row is refused at send). The caller's own address is never refused.
* **AD-R6b-4** `ground_analysis` without a policy = closed (fail-closed): until the callers pass the policy
  (REQUEST 1) no extra recipient is proposed in production — owner notify unaffected.
* **AD-R6b-5** Evidence exclusion is line-granular (same granularity as provenance).

## 3. Tests (PG 5434, `-n 0`, worker `teach_r6b`)

* New `services/tests/test_teach_rec_r6b_recipient_policy.py`: **12 passed** — policy object (sub-domain,
  closed, parse); compose: injected outside address on an instruction line ⇒ no recipient, `requested=False`,
  no notify node, counted, no address in events/draft; injection on its own line drops an owner notify it
  alone asked for; owner notify asked for elsewhere still composes; same-domain colleague kept as
  `extra_recipients_proposed` (L3-gated); no policy ⇒ closed; resolution tenant data → tenant users → closed
  (tenant isolated); send-time refusal behind a guarded approval (owner + mate sent, outside refused, audit
  count-only); PUT 422 `recipient_domain_not_allowed` (nothing written) then 200 for the allowed one; PUT
  default = own users' domain; admin GET/PUT/clear + audit; admin invalid domain 422 + non-admin 403.
* Red-when-reverted (`scratchpad/r6b/mut.py`, in place + restored): **7/7 RED** — compose_no_policy (3),
  evidence_full_text (2), send_no_policy (1), store_no_policy (2), admin_no_validation (1),
  default_no_tenant_users (1), no_subdomain_rule (1).
* Regression (every test importing `_analysis_grounding` / `notify_send` / `routes_notify_recipients` /
  `routes_admin_flags` / `team_compose` / `job_analyzer` / `chat_requirement_change` /
  `_teach_activation_extras` / `routes_teach` / `services.api.app` + all `test_teach_rec*.py` +
  guard/golden-score; 160 files): **2527 passed, 6 failed** → 3 were my behaviour change (fixtures used
  `@corp.test` extras with a `@local` owner; fixed by giving the tenant a policy — see §4) → rerun of
  those files 70 passed; the other 3 = `test_diagnosis_goals_api.py` (bottlenecks/scope/evidence) **fail
  identically on a clean HEAD worktree** (3 failed / 10 passed) — pre-existing, not this branch.
* Note: before the fixture fix the activation door already answered the outside extra with its coded
  **422** (subclass mapping) — degrade-to-resolvable, no 500.
* FE: `npm run check:fe` exit 0; `vitest src/components/admin` 62 passed (3 new).
* `ruff` clean; sizes: policy 184, admin route 84, `_analysis_grounding.py` 327, `notify_send.py` 261,
  `routes_notify_recipients.py` 232 (route budget 400), panel 109 (tsx 300), test 342; no env reads;
  `secret-scan.sh` on changed paths CLEAN; error-contract baseline guard passed.

## 4. Files changed (this agent)

| File | Change |
|---|---|
| `services/runtime/notify_recipient_policy.py` | **new** — policy object, resolution, tenant key, metric |
| `services/runtime/ai/_analysis_grounding.py` | `recipient_policy` kwarg; policy on recipients; evidence lines exclude outside addresses; `grounding.recipient_policy` |
| `services/runtime/activities/notify_send.py` | `_policy_extras` send-time refusal + audit |
| `services/api/routes_notify_recipients.py` | `RecipientDomainNotAllowed`; store-time check; PUT 422 `recipient_domain_not_allowed` |
| `services/api/routes_admin_notify_policy.py` | **new** — admin GET/PUT |
| `services/api/routes_admin_flags.py` | include the admin policy router (2 lines) |
| `services/ui-v2/src/lib/adminApi.ts` | `NotifyRecipientDomains` type + 2 methods |
| `services/ui-v2/src/components/admin/NotifyRecipientDomainsPanel.tsx` | **new** panel |
| `services/ui-v2/src/components/admin/NotifyRecipientDomains.test.tsx` | **new**, 3 tests |
| `services/ui-v2/src/pages/admin/AdminSettings.tsx` | mount panel, desc |
| `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` | admin section |
| `services/tests/test_teach_rec_r6b_recipient_policy.py` | **new**, 12 tests |
| `services/tests/test_teach_rec_r4a_provenance.py` | **edited** (module I own changed behaviour): the 2 legit-recipient tests pass `recipient_policy=RecipientPolicy.of(["example.test"])` |
| `services/tests/test_teach_rec_notify_routes.py` | **edited** fixture: tenant policy `corp.test` (its extras are `@corp.test`, the seed owner is `@local`) |
| `services/tests/test_teach_rec_s2l_activation.py` | **edited** fixture: same (activation door writes `@corp.test` extras through my writer) — not my module's file; listed for the orchestrator |

## 5. Requests to other owners

1. **(job_analyzer.py — R6a; chat_requirement_change.py — owner?)** pass the policy:
   `ground_analysis(analysis, text, recipient_policy=notify_recipient_policy.for_tenant(None, tenant_id))`
   (job_analyzer.py:366 has `tenant_id`; chat_requirement_change.py:61 has `tenant_id`). Until then extras
   are never proposed (fail-closed). Better still: pass the session actor's e-mail as `owner_emails`.
2. **(_teach_activation_extras.py owner)** precheck the domain BEFORE the workflow is created (today the
   refusal surfaces as a 422 from `replace_extra_recipients` after creation): call
   `notify_recipient_policy.for_tenant(store, tenant_id, owner_emails=[p.email]).split(extras)` in
   `precheck_extras_permission`, raise `RecipientDomainNotAllowed`; map it to `type: recipient_domain_not_allowed`
   rather than `permission_denied`.
3. **(contracts)** `agentos-core.yaml`: PUT notify-recipients 422 description — mention
   `recipient_domain_not_allowed`; add `/admin/notify-recipient-domains` GET/PUT (shape
   `{tenant_id, domains[], source, effective_domains[]}`) like `/admin/sso-providers`; regenerate.

## 6. Debt (for the ledger)

| Sev | Area | Description | Fix |
|---|---|---|---|
| P2 | ai/security | default policy = owner-row domains; a tenant with no owner rows yet is closed until an admin sets domains | read the tenant's Keycloak user domains (directory) as a further default |
| P3 | ui | `adminApi.ts` at 491/500 LOC | split admin client by area on next touch |
