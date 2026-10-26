# mcp-external-gateway — T-13 senior review (Pass 1) · 2026-10-26

> Owner KhoiPD@fpt.com · Spec `docs/specs/mcp-external-gateway.html` (Reviewer Log Pass 1, AD-T13-1).
> Branch `feat/mcp-external-gateway`, reviewed from `e9fac15b` (includes origin/ci). Not pushed.
> Method (rules §8): 3 independent read-only reviewers (runtime/API security · adapter + chart ·
> boundaries + FE), then 5 fix agents on disjoint files (A runtime governance · B OAuth + server
> rows · C vendor data, seed, chart · D Portal card · E pack_lint). The orchestrator verified each
> by command, integrated the cross-slice requests, redeployed kind and re-ran the lane.
> No real vendor was called. Secrets were never read.

## Verdict
**SẴN SÀNG cho MR review (A).**
- 0 P0 and 0 P1 left open.
- Every P2 is fixed, except 5 that need a decision by B or another owner. They are ledgered as TD-2065…2068 and TD-2076.
- P3s are ledgered in TD-2069…2075 and TD-2077.
- `secret-scan` CLEAN.
- Kind lane `external` 35/35 after deploy.

## Commits (this pass)
| Commit | Content |
|---|---|
| `322bcc36` | B4/B5: aegis and the external zone are kept apart (DB CHECK, refresh filter, seed refusal). Seeded external rows get the profile token header |
| `12bdd9aa` | B1/B2/B3/B6: OAuth uses the profile token header; one-shot stash; orphaned tokens revoked on a failed connect; per-tenant refresh identity |
| `47a1948a` | A1: an external write's claim is committed before the dial; a re-attempt is `outcome_unknown` and non-retryable |
| `8251285f` | A2–A9: bindings stripped and rebuilt with arguments, audience and account hash; recipient_arg; numbers reach the redactor; step level; token header only; lineage over every ref alternative |
| `2a3a28d8` | C1–C4, C8: boot seed of the 6 profiles; every ci URL that is dialled goes to the mock; reverse allow-list check; authorize hosts leave egress; `recipient_arg` in the schema; contracts regenerated |
| `6ab7aa19` | C5–C7: adapter checks the gateway key (constant time); RBAC rules must constrain the target; extra CIDRs; `client_id` mount |
| `24df3b16` | E1: pack_lint knows external-zone contract tools (L3 floor) through one `tool_row` |
| `3c85713b` | D: approval card shows the bound write + the "Nội dung từ bên ngoài" badge; user guides VN + EN |
| `7d0f43a1` | Kind finding: the proxy NetworkPolicy no longer has `::ffff:0:0/96` (k8s rejects it). Chart test checks same-family strict subsets |
| `6b083134` | Kind finding: flat refs to declared inputs are trusted (A9 was too strict); lane N-1 follows C3 |
| (docs) | TD-2059 → TD-2064 renumbered (TECHDEBT, spec T-10 row, T-10 handoff); TD-2065…2077; spec rows T-7/T-13, AD-T13-1, Reviewer Log; this report |

## Findings
Severity: P0 = security / data loss / broken contract · P1 = wrong behaviour · P2 = smell / gap · P3 = minor.

| Id | Sev | Where | Finding | Action |
|---|---|---|---|---|
| (a) | P1 | `vendor_profiles.seed_profiles` (no caller) | Profiles were never seeded at boot | Fixed: `_app_bootstrap.seed_vendor_profiles`. Seed-owned rows upgrade, admin rows are kept and reported as drift, retired rows stay retired. Kind log: `vendor profiles seeded: {'unchanged': 6}` |
| (b) / A3 / D | P1 | `workflow.py`, `mcp_egress_guard.approval_binding`, ui-v2 approvals | The approver saw only a hash: no content and no external flag (R-7 acceptance) | Fixed: binding `{…, audience, arguments, arguments_truncated}`; `EgressBindingsPanel` + `ExternalContentBadge`; guides |
| (c) / C2 | P1 | profiles meta-pages / meta-instagram / meta-whatsapp / tiktok-shop | ci token/base URLs pointed at real vendor hosts | Fixed: every ci URL that is dialled = `vendor-mock.agentos-external.svc.cluster.local:8000/<key>`; mock answers OAuth; generic test |
| A1 | P1 | `activities/mcp_call.py` | A write could be re-sent after a non-McpCallError failure, a timeout or a crash (the claim rolled back) | Fixed: durable claim before the dial |
| A2 | P1 | `workflow.py` | An authored `egress_bindings` was kept when the computed list was empty (forgeable hash proof) | Fixed: stripped in the body and the activity |
| A4 | P1 | `mcp_external_call.guard_write` | `recipient_args` was never passed, so every direct message was blocked | Fixed: profile `recipient_arg` (C8 schema + data) |
| E1 | P1 | `_pack_lint_workflow`, `dwf_catalog` | Real vendor tools were reported as "not in catalog"; no L3 floor | Fixed: contract-derived `tool_row` |
| F-1 | P2 | adapter files vs DB `vendor_profiles` | Two sources of profiles | **TD-2065** (B chooses a render-from-DB design). Boot seed narrows the gap |
| A5 | P2 | `_strings` | Numbers skipped the redactor | Fixed |
| A6 | P2 | `egress_context_for` | The step delegation level was never used | Fixed |
| A7 | P2 | `egress_content_hash` | The hash did not bind the vendor account | Fixed (credential_id + account_ref on both sides; lane `approve()` updated) |
| A8 | P2 | `mcp_credentials_resolve` | The token could be put in the account header | Fixed |
| A9 | P2 | `mcp_provenance` | Lineage missed `${a \|\| b.x}` and flat refs | Fixed. Then relaxed for declared inputs after the kind lane refused a legitimate pack (TD-2077, P3 residual) |
| B1 | P2 | `vendor_oauth_ops/worker` | Hard-coded `X-Vendor-Token` | Fixed |
| B2 | P2 | `vendor_oauth.stash_callback` | A second callback overwrote the stashed code | Fixed (row lock + refuse). The column form is TD-2073 |
| B3 | P2 | `complete_connect` | Live tokens were orphaned on rollback | Fixed (`discard_tokens`) |
| B4 | P2 | `mcp_catalog_aegis`, DDL, seed | A row with external zone + aegis transport could get the admin bearer | Fixed |
| B5 | P2 | `writers.py` | External rows were seeded with `credential_headers={}` | Fixed |
| C3 | P2 | `profile_host_gaps`, registry | The ci allow-list held hosts nothing dials (R-11) | Fixed: `allowed_host_surplus`; render refuses |
| C4 | P2 | `vendor_profiles._urls` | Authorize hosts were on the egress allow-list | Fixed |
| C5 | P2 | SDK `require_bearer` | The metrics port reached the tools with any bearer | Fixed: constant-time key-file check |
| C6 | P2 | chart guard + values-local | The `platform.admin` RBAC rule had no target | Fixed: the guard refuses it; rule removed |
| K-1 | P1 | `templates/networkpolicy.yaml` | `::ffff:0:0/96` was rejected by the API server, so the upgrade failed (found on kind) | Fixed + test |
| L-1 | P2 | `scripts/e2e/external_e2e_security.py` N-1 | The positive control used a prod host no longer allowed on ci | Fixed: prod host must be 404, `.test` host passes the route |
| P2-5 | P2 | `guard_write` reads | Read arguments leave unguarded | **TD-2066** (OQ for B) |
| F-7/E2 | P2 | `facebook` server (ci catalog) | No profile; duplicates meta-pages | **TD-2067** (pack owner; exact migration in the E2 notes below) |
| — | P2 | `services/runtime/social_connector/*` (pre-existing on ci) | Per-vendor second path | **TD-2068** |
| — | P2 | env.ci / uat / prod registry | Authorize-only hosts must leave the rows; worker egress + URL | **TD-2076** |
| P3s | P3 | adapter, chart, OAuth, hub | In-memory idempotency store; signing over `json.dumps`; dead schema branches; SDK logs schema errors; object ownership; tenant header vs JWT; endpoint zone check; state on the Portal URL; `scrub_secrets` code; IP literal; rejected ⇒ `succeeded` | **TD-2069…2075** |
| C7 | P3 | chart | Missing CIDRs, `client_id` mount | Fixed |
| B6 | P3 | refresh tick | Identity of the first tenant | Fixed |

E2 (facebook → meta-pages), for the pack owner:
- In `ams-w4-channel-integration-check.json`, steps `s02_get_post_comments` of INC-04.1 and INC-04.2 move from `mcp_facebook_get_post_comments@1.0.0` to a library skill on `meta-pages.list_comments`.
  - `post_link` becomes `post_id`.
  - `since`/`until` become a `created_at` filter.
  - The output gains `provenance`.
- `dwf_catalog`: change SYSTEM_MAP, SERVERS, ZONE and PLANNED.
- Bindings: `INC-04.1#2` and `INC-04.2#2`.
- Retire `fixtures/facebook.json`, plus the asserts in `test_s3i_gen_planned`, `test_s3_w2_pack` and `test_s3_w4_pack`.
- Re-run `pack_from_template --check`.

## §8.2.5 must-answer
- **(a) Symptom patch / special case?** Yes, one, in the input code: T-12's retry fix only covered the `McpCallError` path. It is replaced by the durable claim (A1). The fixes in this pass are generic; no vendor branch was added. The A9 relaxation is a rule (declared inputs), not a case.
- **(b) File not traceable to the spec?** No. Every changed file maps to R-3/R-5/R-6/R-7/R-8/R-11/R-12/R-13 or T-7/T-8/T-12. The pre-existing `social_connector` is ledgered (TD-2068), not touched.
- **(c) Unconfirmed symbol?** None. The fix agents grep-confirmed their symbols, and the full regression imports them all.
- **(d) Template / canonical path?**
  - The boot seed follows the `seed_registries` fail-safe pattern.
  - Lint goes through `LintContext.catalog_tool` → `dwf_catalog.tool_row` (one source).
  - Vault revoke goes through the existing `revoke`.
  - The card reuses `GovernanceBadges` tokens.
  - Per-vendor grep: `grep -Ei 'facebook|tiktok|zalo' connectors/agentos-mcps-template/servers/vendor-rest/*.py` = 0.

## Scope (✅ = code + wired + test + usable E2E)
| T | | Evidence |
|---|---|---|
| T-1 | ✅ | `docs/integrations/external-vendors/*.md`. Remaining `unverified` cells have reasons (TD-2071) |
| T-2 | ✅ | spike handoff; kindnet enforces (N-1/N-2 on this pass's deploy) |
| T-3 | ✅ | chart 44 tests; helm upgrade on kind after K-1; 4 pods Ready |
| T-4 | ✅ | `test_ext_t4_*`; migrations twice (B4 scratch DB) |
| T-5 | ✅ | vendor-rest 19 passed (mcp 2.3.0) |
| T-6 | ✅ | `test_ext_t6_*` + T-13 A tests; lane G-2/P-1/P-2/P-3 |
| T-7 | ✅ (was 🟡) | Card badge + bound content (D); lane G-1 |
| T-8 | ✅ | `test_ext_t8_*` 29 + flow; lane U-1 Playwright, C-1, R-1, T-1 |
| T-9 | ✅ | `test_ext_t9_*`; E1 contract tools; lane P-8 |
| T-10 | ✅ | `test_ext_t10_*`; lane F-1…F-4 |
| T-11 | ✅ | `test_ext_t11_*`; lane P-5/P-7/G-4 |
| T-12 | ✅ | lane 35/35 again on this pass's build (`tmp/e2e-local/20261026-171545-51063/`). The meta-pages sandbox and the W4 golden remain mock-only (no sandbox; TD-2067) |
| T-13 | ✅ | this report |
| T-14 | ❌ | owned by the orchestrator: tracker row, factory R-5 request, chart README |

## Boundary table
| Contract | Side A | Side B | Match | Trace |
|---|---|---|---|---|
| Vendor token header | `mcp_external_call.vendor_token_header` (profile `token_header`) | `vr_auth` reads `auth.token_header` | ✅ (A8 refuses the account header) | lane F-2 |
| `X-Vendor-Account` | hub `auth.account_header = account_ref` | `vr_engine` same key | ✅ | lane F-2 |
| `X-AgentOS-Tenant` / acting-as | hub | adapter quota / idempotency key | ✅ (tenant not JWT-bound: TD-2072) | lane P-7 |
| Idempotency `_meta` → header | `mcp_wire` | `vr_asgi` strips the client copy | ✅ | lane P-2 `reused` |
| OAuth token header | `vendor_oauth_ops.secret_header` | `vr_oauth` `profile.auth.token_header` | ✅ (B1) | lane R-1 |
| Profile ↔ schema ↔ adapter | `vendor-profile.schema.json` (+ `recipient_arg`) | `vr_profile`, `vendor_profiles.validate_profile`, generated TS/Py/Rust | ✅ (dead branches TD-2069) | `make contracts-gen` |
| Profile DB ↔ adapter files | DB rows | ConfigMap files | ⚠️ two sources (TD-2065) | boot seed `unchanged: 6` |
| `egress_bindings[]` ↔ Portal card | `approval_binding` `{step_id, server, tool, content_hash, external_content, audience?, arguments?, arguments_truncated?}` | `approvalsApi.ts::EgressBinding`, `egressBindingsOf` | ✅ | lane F-1/F-4 binding in DB; vitest renders it; BFF relays payload unchanged |
| Vendor OAuth API ↔ Portal | `routes_vendor_oauth.py` | `vendorOAuthApi.ts` (21 keys) | ✅ | lane U-1 |
| Catalog zone ↔ lint ↔ seed | `dwf_catalog.tool_row` / `contract_zone` | `_pack_lint_*`, `writers._check_zone`/`_check_transport_zone` | ✅ | E1 test + lane S-3/S-5 |
| zone vs transport | `chk_mcp_servers_zone_transport` | hub zone-first `_dial` | ✅ | B4 tests |

## Freshness
| Dependency | In use | Latest (checked 2026-10-26) | Note |
|---|---|---|---|
| agentgateway-standalone | 1.6.0 | `helm show chart` → 1.6.0 / appVersion 1.6.0 | 1.7.0-alpha not stable |
| mcp (Python SDK) | 2.3.0 (connector venv) | `pip index versions mcp` → 2.3.0 | OK |
| httpx | 0.28.1 | `pip index versions httpx` → 0.28.1 | OK |
| httpx2 (adapter) | 2.16.0 | as T-5 | OK |
| New dependency | — | — | none added |

## Tests (real numbers)
- **Backend regression** (PG :5434, `-n 0`, mutex): `test_ext_* test_mcp_* test_dwf_* test_x1_* test_guard_surfaces test_s3_w2_pack test_s3_w4_pack`.
  - Run 1: 1967 passed, 3 failed. Two failures were integration follow-ups that were fixed: a tiktok-shop expiry epoch tripped the PII digit shape (narrow expiry exemption), and the t8 refresh URL expectation. The third is the pre-existing TD-2064.
  - Final run: see the addendum below.
- **vendor-rest adapter suite:** 19 passed.
- **Chart:** 44 passed. K-1 red-on-revert: 1 failed.
- **FE:** `npm run check:fe` rc 0; vitest 169 files / 1466 passed.
- **Kind** (`--context kind-agentos`, under lock):
  - `deploy-fast api worker ui-v2 mcp-external-gateway`.
  - Lane `external` run 1: 22/28 (K-1 upgrade failure, A9 pack refusal, N-1 control; the rest followed from these).
  - After the fixes: **35/35** (396 s), including the Playwright `external` project.
- **Red-on-revert:** every fix agent reverted each fix and saw its test fail (A 13 fixes, B 6, C 8, D 2, E 1). Orchestrator fixes: K-1 1 failed; A9-relax 1 failed.
- **Gates:** ruff clean; `secret-scan` BLOCK 0 / WARN 0; `legacy_name_gate` rc 0; `helm lint` 0 failed; `make contracts-gen` stable.
- **Pre-existing red:** `test_guard_surfaces::test_input_only_surfaces_make_no_model_call[intent]` (TD-2064, red on 66fd8b11).

## Addendum: final regression (after every commit above)
- PG :5434: **1970 passed, 1 failed, 9 skipped** (252 s).
- The only failure is the pre-existing TD-2064 (`test_guard_surfaces[intent]`). The branch adds no net-new failure.
