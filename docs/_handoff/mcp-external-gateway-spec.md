# mcp-external-gateway — spec handoff (2026-10-25)

> Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib` (branch `feat/digital-worker-factory-lib`) · **spec only, no code, not committed, no kind**.
> Spec: `docs/specs/mcp-external-gateway.html` · **APPROVED by B (khoipd) 2026-10-25** (chat reply "Approve" to the `approve spec mcp-external-gateway` request).

## Requested by B (CTO), 2026-10-25
"dựng 1 component MCP outside như này để call API/MCP hãng, tách ra khỏi MCP internal để đảm bảo security"; then: Ban công nghệ owns all vendor accounts/apps (checklist instead of an OQ); then: ENABLEMENT, data-driven — plug in vendor/page/OA by config + credentials, no code, no per-page decisions; legal basis = governance control, not a blocker.

## Key design decisions
- **Separate zone:** Helm release `agentos-mcp-external-gateway`, ns `agentos-external` (named `external`, not `outside`: `outside` is already an internal server_key). Same product as the internal gateway: **agentgateway standalone 1.6.0** (helm show chart = 1.6.0; GitHub latest stable v1.6.0, v1.7.0-alpha.1 not used; Context7 `/websites/agentgateway_dev` checked).
- **Three egress layers:** static targets + `upstream.py` host allow-list (app) → default-deny NetworkPolicy (gateway: ingress only from worker, egress only adapter; adapter: egress only proxy; proxy: 443 to public IPs, private/metadata CIDRs excepted) → FQDN allow-list at an in-cluster egress proxy rendered from the registry. No route into `agentos`/`agentos-infra`.
- **Data-driven (R-13):** one generic adapter `vendor-rest` driven by `vendor_profiles` rows (Portal, JSON Schema, audit); MCP-capable vendors = profile `kind: vendor_mcp` (relay). Accounts (page/IG/WABA/OA/shop/ad account) = OAuth "Kết nối" on the Portal ⇒ a `mcp_credentials` row; no deploy. New vendor = profile + catalog + fixture + one render. Acceptance: a fake vendor `acme-social` with 0 lines of code.
- **Tokens:** never in the gateway; hub injects the per-usage vendor token header (existing `skill_owner_secret` path), vault scope `mcp-ext`, loadable only by `mcp_call` for zone=external; refresh/rotate/revoke via hidden adapter tools so api/worker need no internet.
- **Outbound data guard** (new `mcp_egress_guard`, in the worker, before any byte leaves): data-class policy (public: no personal/internal-only; direct: only the recipient's own data) → redactor → `check_output` surface `external_publish` (fail-closed) → L3+ approval bound to a content hash.
- **Inbound:** read outputs tagged `external_untrusted`; cannot drive a write without approval.
- **One catalog:** `mcp_servers.zone`, `mcp_endpoints.zone` + `allowed_hosts`; `http_gateway.fetch` refuses external-zone hosts (the worker today has public 443 egress — closes a second path).
- **Phase 1 vendors (profiles, all `vendor_rest`):** meta-pages, meta-instagram, meta-whatsapp, tiktok-shop, tiktok-ads, zalo-oa. Meta's remote MCP (WhatsApp Business Tools, verified on Meta docs) and TikTok's hosted Ads MCP (third-party sources only, unverified) use interactive per-session OAuth ⇒ not used unattended; switching later = profile data change.
- **Webhooks/inbound:** phase 2, sketch only (separate public host, signature check, pull-based trigger).

## DAG (spec §Tasks)
Stage 0: T-1 vendor fact check with Ban công nghệ, T-2 egress proxy + kindnet NetworkPolicy spike · Stage 1: T-3 chart, T-4 migrations + `vendor_profiles`, T-5 generic adapter + 6 profiles + 7 mocks · Stage 2: T-6 egress guard, T-7 provenance, T-8 vendor OAuth + Portal, T-9 zone in catalog/lint/generator + http_gateway refusal · Stage 3: T-10 hub wiring, T-11 rate limit/alerts · Stage 4: T-12 E2E kind + security tests, T-13 review + scan, T-14 docs sync.

## Open questions
None blocking. Everything else is plug-in data (the "Yêu cầu chuẩn bị cho Ban công nghệ" checklist in §Design is the single input list) or a spike result with a default decision.

## Integration requests / things outside this spec's files
- **Factory spec owner:** amend factory R-5 ("external = Cowork; no HTTP connector to external sites") to: vendors with an official API ⇒ the external gateway; sites without an API ⇒ Cowork. W4 INC-04.1/04.2 (Facebook read) can then move off `deploy:false` via `meta-pages`.
- **mcp-enabler:** its G3 table marks agentgateway `unverified` on Context7; Context7 now has `/websites/agentgateway_dev`.

## Gate results
- `python html.parser`: sections in template order (Changelog · Context · Requirements · Design · Tasks · Verification · Open Questions · References · Reviewer Log); no unbalanced tags.
- Cited paths/symbols grep-confirmed; anything not yet present is marked "mới" (new) or is a future handoff/spike path.
- `scripts/secret-scan.sh docs/specs/mcp-external-gateway.html` → `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Unverified (to close in T-1/T-2)
Meta Page/IG scopes and App Review details, TikTok Shop/Ads hosts, sandboxes and token lifetimes, Zalo OA OAuth v4/refresh rules and hosts, the egress proxy product/version, and whether kindnet enforces egress `ipBlock`. `kubeconform`/`promtool` are not installed locally (gates use `kubectl --dry-run=server`; promtool is installed in T-11).
