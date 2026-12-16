# ADR-0114 — Guardian as the verdict engine behind the guard layer: an external service over its own HTTP client, with the legacy guard as fallback

**Status:** Accepted — signed by B 2026-12-16: deviations D1–D5, and the default proposals of spec OQ-1…OQ-6. B also accepts OQ-8 (unredacted text and the bearer token over plain HTTP between the two prod clusters). Every switch stays `off`; turning one to `enforce` needs its own sign-off (OQ-5).
**Date:** 2026-12-14
**Decider:** B (Builder). Proposed by the Guardian owner; the guard Maintainer reads it before B signs.
**BMAD Delegation Level:** not set — see spec OQ-9.
**Affected pillars / streams:** Security (guard layer, prompt-injection defence) · Validation · Governance (where guard policy lives) · Tool (`services/runtime/tools/`: MCP hub, tool catalog) · DevOps (egress, one secret per environment)
**Related plan(s):** `docs/specs/guardian-guard-engine.html` (R-1…R-13, OQ-1…OQ-20), `docs/specs/llm-guardrails.html`, GitLab #2673, #2674 (closed), #2878; repo `frt-public-projects/guardian` 0.1.0

> **Numbering.** `0112` is the highest number on `origin/ci` at 2026-12-14 (`9ad814f7`). `0113` is used on the unmerged branch `fix/2573-monitor-reassign-card`, so this ADR takes `0114`.

---

## Context

AgentOS has one guard layer, `services/runtime/ai/guard/` (spec `llm-guardrails`). Seven surfaces in `CONVERSATIONAL_SURFACES` call `check_input` / `check_output` (`services/runtime/ai/guard/__init__.py:21`), and `services/tests/test_guard_surfaces.py` keeps a surface from skipping the call. The verdict comes from the `guard` tier through `LLMService` (`guard/engine.py`, `_call_model`), under the policy rows of `guard_policy`.

Guardian (formerly Guard Plane) is a shared prompt-injection guard service for FRT agents. It runs outside the AgentOS cluster: CI at `https://uat-guardian.frt.vn`; prod is reached through an internal gateway over plain HTTP (port 80), whose address is set only in the prod helm values, as the aegis gateway is (ADR-0097 (`0097-mcp-http-internal-suffixes`)) and is not written in documents. Both run in the ADAS EKS clusters. It serves one route, `POST /v1/check`. Its repo holds seven patches for AgentOS and a Python client (`clients/python/guard_plane_client/`, built on `httpx`).

Three things on record make Guardian the place for this work:

- #2673 and #2674 were closed with the answer "to be done in Guardian code", not in the legacy guard.
- Text AgentOS did not write (MCP output, KB chunks, uploads, memory values, tool descriptions) has no shared injection check today.
- Tool descriptions and schemas are not pinned.

Putting Guardian behind the guard layer departs from AgentOS conventions in five places. Rules G4.1.7 ask for an ADR before code. This is that ADR. What each surface does, its switch and the rollout are in the spec.

## Decision

1. **One guard layer stays.** Every surface MUST keep calling `guard.check_input` / `guard.check_output`. The choice of engine sits behind `services/runtime/ai/guard/__init__.py`. A chat surface MUST NOT call Guardian directly. `CONVERSATIONAL_SURFACES` and `test_guard_surfaces.py` stay as they are.
2. **An external service may decide.** For a surface whose switch is `enforce`, the verdict MAY come from Guardian's `POST /v1/check`. The call is made by a vendored copy of Guardian's Python client, over its own `httpx` client, with a bearer token.
3. **The Check API is advisory.** AgentOS enforces the verdict. `require_approval` or an unknown action MUST become `block`. Guardian gives a content verdict only: the outbound guard, approval lookup and lineage stay in AgentOS.
4. **Guardian is stateless and session-unaware.** `tainted` goes in as AgentOS holds it and comes back ORed with the check's result. AgentOS keeps it.
5. **The legacy guard is the fallback and MUST NOT be modified.** On an engine fault the request cannot cause (no URL, transport, timeout, a 5xx, a refused token, a client exception, or an answer that is not Guardian's: `bad_response`, or a 400 without a Guardian error code, which is what a gateway error page gives), the legacy guard decides, and the fallback is counted (`agentos_guard_plane_input_fallback_total`, `agentos_guard_plane_output_fallback_total`, `agentos_guard_plane_catalog_fallback_total`). A refusal the request provoked (413, or Guardian's own `invalid_request` / `text_too_large` / `too_many_segments` / `body_too_large`) MUST NOT fall back: it takes the surface's error verdict.
6. **Fail modes equal the legacy `fail_closed`.** For the seven surfaces of the legacy guard, the error verdict is read from the legacy policy (`guard/policy_store.py`; default `fail_closed = true`, so `block` with `source="error"`). An engine fault MUST NOT leave a surface more open than it is today. The routing code MUST NOT raise to its caller.
7. **Untrusted data is flagged, isolated and tainted.** A block is for high confidence or for a write. On the two write paths that have no legacy guard, no verdict means no write: a memory write is refused, and a tool stays enabled only if it was enabled with a pin before the refresh.
8. **Every switch defaults to `off`.** With the URL empty, no client is built and nothing is sent. With a URL set, `off` does not mean no traffic: `kb_chat` is shadowed (every non-allow verdict and the sampled share of allows, text unredacted) even with every mode `off`. Rollback is the switch back to `off` and a restart of api and worker, plus an empty URL to stop all traffic; no code is reverted.
9. **No provider outside the company.** Guardian and its judge are self-hosted. An engine fault falls back to the legacy guard, never to an outside model.
10. **The token is a secret.** It comes from a Secret key, has `repr=False`, and MUST NOT appear in a log line. No log line carries checked text.
11. **Model use is kept low.** In `enforce` the Guardian call replaces the legacy guard-model call. The data hooks call no model.

### Deviations this ADR asks B to accept

| # | Convention | Deviation | Bound |
|---|---|---|---|
| D1 | All outbound HTTP goes through `services/runtime/tools/http_gateway.py` (rules G4.1.3, G4.1 "Integration"). | The vendored client calls `httpx` directly. It does not use the gateway's SSRF pinning, byte bound or redirect policy. | One base URL, from `AGENTOS_GUARD_PLANE_URL`, set by the operator. Timeout 2.1 s per phase. Every chat fallback, catalog fallback and failed data scan is counted. Only modules under `services/runtime/ai/guard/` may build the client. |
| D2 | Model calls go through `LLMService` only; the guard model is the `guard` tier; every call records tokens (rules P1.5, P5.5, G6). | In `enforce` the judge call is made by Guardian. AgentOS writes no `ai_invocations` row for it. | `guard_event` rows and the `agentos_guard_*` metrics are still written in AgentOS, with model `guard_plane`. Guardian writes its own decision record. With the switch `off` and on fallback, the legacy path is unchanged. |
| D3 | Guard policy is data in `guard_policy`; an admin edit takes effect at once on every replica (rules P5.5; `llm-guardrails` R-2). | In `enforce` the signed Guardian bundle decides content. An edit reaches the engine only after export, convert, sign and a Guardian restart. AgentOS has one token, so only one Guardian tenant's override applies. | `guard_policy` still decides the fail mode, every fallback and every surface that is `off`. The bundle MUST carry AgentOS's policy groups, so a block still names one. |
| D4 | Guard text stays inside AgentOS and the `guard` tier endpoint. | Chat text, as the legacy guard receives it, and data text (MCP output, KB chunks, uploads, memory values, tool definitions) go to a service in another cluster. | Guardian is self-hosted and stores no raw text: a decision record holds ids, tiers, scores, versions and a per-tenant keyed hash. With the URL empty nothing is sent. With a URL set, `kb_chat` is shadowed even with every mode `off`; only an empty URL stops all traffic, and rolling enforce back to `off` keeps the shadow traffic. In prod the hop is an internal gateway over plain HTTP (port 80), set only in the prod values: the bearer token and unredacted text cross clusters in clear. Whether that is acceptable is B's call (OQ-8); ADR-0097 (`0097-mcp-http-internal-suffixes`) is the precedent for the aegis gateway. |
| D5 | Code in `services/` is AgentOS's own and follows its size budgets (rules P2.3). | A copy of Guardian's Python client is vendored under `services/runtime/ai/guard/`. | It is split so no file passes the 500-line budget; no baseline row is asked for. It is changed only by copying a named Guardian release. |

Anything beyond these five (another outbound host, a surface calling Guardian outside the guard package, a default other than `off`, a fallback to an outside provider) needs a new ADR.

## Consequences

### Positive
- #2673 and #2674 close where a surface is in `enforce`, without touching the legacy guard.
- Untrusted data gets one check, with isolation and taint, on MCP output, KB retrieval and ingest, uploads, prompts and memory writes.
- Tool definitions are pinned; a changed or blocked tool is disabled until an admin approves it.
- Each surface is turned on alone and turned off alone. Shadow gives agreement numbers before any verdict changes.
- The guard no longer depends on one engine: when Guardian is down the legacy guard decides.

### Negative (residual risks)
- A second policy store. In `enforce` the signed bundle decides, and an admin edit in AgentOS does not reach it by itself. Under one token, the `guard_policy` rows of every other AgentOS tenant are inert in `enforce`.
- A fallback re-opens #2673 for that request, because the legacy guard decides it.
- A cross-cluster call sits on the chat turn in `enforce`, and on each hooked data path in `monitor` and `enforce`.
- AgentOS's own cost and audit trail (`ai_invocations`) has no row for the judge call.
- The catalog call runs off the event loop but inside the refresh's transaction, so a hung engine keeps that refresh's row locks for its whole timeout.
- The alerts on the three fallback counters are rendered by Guardian's chart, in a cluster that does not scrape AgentOS.
- Memory `enforce` with no URL blocks every memory write.

### Neutral
- With every switch `off`, AgentOS behaves as it does today.
- The env, metric and module names keep `guard_plane`, as in the seven patches (spec OQ-10).
- Rollback: set the surface's switch to `off`, or clear the URL (only an empty URL stops the `kb_chat` shadow), and restart api and worker. Three things stay behind: the scores stored on memory rows and the stamps on KB chunks, and quarantine, which lasts only until the next catalog refresh with the mode back at `off`: that refresh re-enables every quarantined tool (the upsert writes `enabled = TRUE`).
- AgentOS keeps its own redactor. Guardian's mask and seal rules are not applied to AgentOS text.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Fix #2673 and #2674 in the legacy guard and add the data checks inside AgentOS | Both issues were closed in favour of Guardian. It would build a second copy of checks other FRT agents also need. |
| A2 | Call Guardian through `http_gateway.py` | The gateway has one entry point, an async `fetch` built for URLs the platform does not control; the guard calls are synchronous, on the chat path. The client and its tests would have to be rewritten and would no longer match Guardian's release. Still open to B as the price of dropping D1. |
| A3 | Call Guardian as an `LLMService` tier | Guardian returns a verdict, isolated text and taint, not a completion. The tier contract does not fit. |
| A4 | Replace the legacy guard | No fallback and no rollback by switch. One central service would become a single point of failure for every chat surface. |
| A5 | Run Guardian's engine inside the AgentOS pods | It is a Rust service with its own policy, keys and judge client. It would give AgentOS a second deployment of a shared service to keep in step. |

## Implementation Tasks

Nothing here starts before B signs. The MR split is in the replay plan, not in this ADR.

### Backend (`services/api/`, `services/runtime/`)
- `services/runtime/ai/guard/__init__.py:21` — the one import every surface uses; route `check_input` / `check_output` by mode. `check_output` keeps `shown` (#2878).
- `services/runtime/ai/guard/` — new: the vendored client (split), the shadow module, the chat routing module, the data helper, the catalog module. `guard/engine.py` is not edited.
- `services/api/guard_plane_settings.py` — new settings class; `services/api/config.py:30` changes its base class only.
- `services/runtime/ai/injection_defense.py` (`defended_prompt`) and its callers — optional `surface`.
- `services/runtime/tools/mcp_client_hub.py`, `services/runtime/tools/mcp_catalog_sync.py`, `services/runtime/tools/mcp_schema_ddl.py`, `services/api/routes_mcp_servers.py` — MCP output scan, catalog pins, two nullable columns, one admin route.
- `services/runtime/knowledge/doc_ingest.py`, `services/runtime/knowledge/ingest.py`, `services/runtime/memory/store.py`, `services/runtime/memory/typed_store.py`, `services/runtime/workers/memory_hooks.py` — ingest stamps and memory writes.
- Several of these files sit at exactly 500 lines on `ci` (`kb_answer_progressive.py`, `kb_condition_audit.py`, `mcp_client_hub.py`, `mcp_catalog_sync.py`, `doc_ingest.py`): hooks there are net zero lines.

### Infra (`infra/helm/`)
- `infra/helm/agentos-api/` and `infra/helm/agentos-worker/` — the URL and modes as env, the token as a Secret key (`secret.yaml.example`), egress to Guardian (dev: HTTPS name on 443; prod: internal gateway over plain HTTP, port 80, address only in the prod values). Which file is the source for dev is spec OQ-11.

### Tests
- `services/tests/test_guard_surfaces.py` — unchanged and green.
- New `services/tests/test_guard_plane_*.py`, on the Postgres-only harness: off is byte-identical; shadow never changes a verdict; each fault class falls back and is counted; a request-provoked refusal takes the error verdict; the legacy guard raising never reaches the caller.

### Documentation
- `docs/specs/guardian-guard-engine.html` — the spec; §Tasks and §Reviewer Log move with the code.
- `.kiro/steering/rules.md` P5.5 — name Guardian as the second engine and this ADR (done in #3291).

## Open for B

OQ-1…OQ-6, OQ-8 and OQ-13 are decided (2026-12-16, spec §Open Questions). The others stay open and gate turning a switch on, not merging code that is `off`.

## References

- Spec: `docs/specs/guardian-guard-engine.html`; `docs/specs/llm-guardrails.html` (R-2, R-7, R-11).
- Rules: `.kiro/steering/rules.md` G4.1.3, G4.1.7, G6, P1.5, P1.6, P2.3, P5.5, P8.
- Code: `services/runtime/ai/guard/__init__.py`, `services/runtime/ai/guard/engine.py`, `services/runtime/ai/guard/policy_store.py`, `services/runtime/tools/http_gateway.py`, `services/tests/test_guard_surfaces.py`.
- GitLab #2673, #2674, #2878.
- Guardian, `frt-public-projects/guardian` at 0.1.0: `README.md`, `docs/threat-model.md`, `docs/gates.md`, `deploy/README.md`, `crates/guard-contract/src/lib.rs`, `clients/agentos/README.md` and `clients/agentos/0001…0007`.
- Related ADRs: `0095-frt-internal-mcp-via-aegis.md` (another shared FRT gateway in front of AgentOS calls), `0084-kb-derive-sonnet-exception.md` (a scoped exception to the model-routing rule).
