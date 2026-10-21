# mcp-enablement — S0 technology spike (read-only, rules G3)

> Spec: `docs/specs/mcp-enablement.html` · ADR-0061 (Accepted — agentgateway) · Date: **2026-10-21** · Owner: KhoiPD@fpt.com
> No code changed in S0. Every fact below was read from a primary source on 2026-10-21 (URL in the table). Context7 was not needed:
> the vendor docs serve Markdown directly (`<url>.md`), and PyPI and the GitHub API were queried raw.

## 1. agentgateway

**Version.** Latest stable is **v1.6.0**, published 2026-10-02T16:26Z (GitHub releases API; the previous stable was v1.5.0 on 2026-08-27).
Artifacts were checked to resolve:
- `helm show chart oci://cr.agentgateway.dev/charts/agentgateway-standalone --version v1.6.0` resolves (appVersion v1.6.0).
- `docker manifest inspect cr.agentgateway.dev/agentgateway:v1.6.0` resolves, multi-arch amd64 + arm64.

v1.6.0 breaking changes are about LLM routing and the OIDC Helm flag. None touch the MCP features we use.

**Kubernetes deployment.** There are two supported paths. kgateway is not needed: v1.6 ships its own controller, `cr.agentgateway.dev/controller:v1.6.0`.
- **Standalone chart** `oci://cr.agentgateway.dev/charts/agentgateway-standalone`. It runs the same binary as the CLI. Helm values `config:` are rendered into ConfigMap `agentgateway-standalone-config` and mounted read-only at `/config`. The chart also supports `image.registry/repository/tag` (for a mirror), `imagePullSecrets` and an optional Postgres `database` storage mode.
- **Control-plane chart** `oci://cr.agentgateway.dev/charts/agentgateway` plus `agentgateway-crds`. This path needs Gateway API CRDs (docs use v1.6.0). Config is expressed as Gateway API and agentgateway CRDs.
- A plain binary or Docker install is also available.

**Config model.**
- **Simplified mode:** a top-level `mcp:` section with `targets[]`.
- **Routing mode:** `gateways` → `routes` → `backends[].mcp.targets[]`.
- Both modes build the same MCP backend. Target types include `mcp` (streamable HTTP host), `stdio`, and `openapi`.
- **Multiplexing:** several targets in one backend form one federated MCP server.
  - Tool names are prefixed `<target>_<tool>`. `prefixMode` can be `conditional` (default: prefix only when there is more than one target), `always`, or `never`.
  - Target names cannot contain `_`.
  - A per-target CEL `condition` selects which targets take part.
  - List pagination uses an encrypted combined cursor.

**OpenAPI → MCP.** Supported, with limits. Source: `crates/agentgateway/src/mcp/upstream/openapi/mod.rs` at tag v1.6.0 plus the docs page.
- **Parser:** Rust crate `openapiv3 = "2.2"`, which handles **OpenAPI 3.0.x only**. OpenAPI 3.1 and Swagger 2.0 are not supported as-is and must be converted first. Exactly what happens on a 3.1 document is `unverified`.
- **Tool mapping:** one tool per operation. The tool name is the `operationId`, which is **required**: a missing one is a parse error for the whole document. The description comes from `description`, then `summary`; the title is `summary` cut to 64 chars.
- **Arguments:** grouped into objects `path`, `query`, `header` and `body`.
  - `body` is the `application/json` request body only.
  - Cookie parameters are rejected.
  - Local `$ref`s are resolved.
  - Path params are always required, percent-encoded, and `.`/`..` segments are rejected.
- **Server URL:** a single `servers[0].url`. Multiple servers are rejected. If it is missing, `/` is used, which causes the documented `//` path bug, so set it to `/`.
- **Schema source:** `file`, inline string, or `url` (fetched at startup). `statefulMode: stateless` is recommended for this target type.
- **Annotations:** **none generated**. No `readOnlyHint`/`destructiveHint` comes from the HTTP method, so the R-2 admin override is mandatory for type-(1) systems.
- **Upstream auth:** per-target `policies.backendAuth`, which works the same as for `mcp` targets.

Config example:
```yaml
mcp:
  statefulMode: stateless
  targets:
  - name: inside                      # no "_" allowed
    openapi:
      schema: { url: http://inside-api.svc:8080/openapi.json }   # 3.0.x, servers: [{url: "/"}]
      host: inside-api.svc:8080
    policies:
      backendAuth: { passthrough: {} } # BYOT
```

**AuthN.**
- `jwtAuth`, with `mode` strict, optional or permissive. **The default is `optional`, so we must set `strict`.**
- Settings: `issuer`, `audiences` (from v1.5 `iss`/`aud` are enforced when configured), `jwks` (`url` or file), and multiple `providers` matched by `iss`+`kid`. `nbf` skew is 60 s.
- `mcpAuthentication` adds OAuth resource-server mode: RFC 9728 metadata, a 401 with `WWW-Authenticate`, and DCR proxying. It has a `provider: {keycloak: {}}` adapter that derives the JWKS URL `{issuer}/protocol/openid-connect/certs`.
- JWKS refresh/caching interval: `unverified`, not documented on the pages read.
- After validation the gateway **strips** the token before the upstream call.

**BYOT.**
- **Passthrough:** `backendAuth: { passthrough: {} }` re-sends the JWT that `jwtAuth` validated. It forwards a JWT only and can be set per target.
- **Exchange:** `backendAuth.oauthTokenExchange` supports RFC 8693 (with an optional actor token), RFC 7523 jwt-bearer, and Cross-App-Access (ID-JAG). Docs show it running against **Keycloak**.
- **Static credentials:** `backendAuth: { key: "$ENV" }` per target. Docs warn not to use `requestHeaderModifier`, because it would apply to every target.
- **Not possible in the gateway:** retrieving the user's *original* `frt-identity` token. That would be Keycloak broker-token storage, which is outside the gateway and `unverified`.

**AuthZ.**
- `mcpAuthorization.rules` are CEL expressions over `mcp.tool.name`, `mcp.tool.target`, `mcp.methodName` and `jwt.<claim>`, for example `"admin" in jwt.roles`.
- Tools a caller may not use are **filtered out of `tools/list`**.
- The policy applies at backend or route level only, not per target.
- `mcp.tool.arguments` is **not** available to `mcpAuthorization`. A route-level `authorization` can read it.

**Rate limit, audit, OTel.**
- Rate limit: `localRateLimit` (in-memory per replica) and remote (Envoy RLS gRPC). A denied `tools/call` returns HTTP 200 with `result.isError: true`.
- Metrics: Prometheus on `:15020/metrics`, including `mcp_requests_total` with a method label.
- Traces: OTLP via a frontend `tracing` policy.
- Access logs carry `mcp.method.name`, `mcp.target`, `gen_ai.tool.name` and `mcp.session.id`. CEL `add:` fields can be added, logs can be exported over OTLP, and there is an optional DB sink.
- The admin UI is on `:15000` and must not be exposed.

**Transport and protocol.**
- Streamable HTTP and SSE are supported, with an `sseKeepAlive` option.
- It targets MCP **2026-07-28** (supported since v1.4) and translates to older session-based peers automatically.
- On a federated endpoint the negotiated version is the **intersection** of what all targets support.

## 2. MCP Python SDK (`mcp` on PyPI)

**Latest version.** **mcp 2.3.0**, uploaded 2026-10-02, `requires_python >=3.10`. It supports protocols 2024-11-05 through **2026-07-28** (from `mcp_types/version.py` in the wheel).

**Dependencies.** `anyio>=4.9`, `starlette>=0.27` (for py<3.14), `sse-starlette>=3.0.0`, **`httpx2>=2.10.0`**, `pydantic>=2.12`, `pyjwt[crypto]`, `opentelemetry-api`, `uvicorn` and `mcp-types==2.3.0`.
- `httpx2` is a *separate* pydantic-maintained client package, not `httpx`.

**Conflict check.** Ran `pip install --dry-run -r services/requirements.txt mcp==2.3.0` on 2026-10-21.
- Result: **ResolutionImpossible**, *"mcp==2.3.0 and sse-starlette<3.0,>=2.1.3"*.
- The blocker is our own **`sse-starlette<3.0` pin**, not starlette directly.
  - sse-starlette 3.0.0–3.0.3 declares no runtime starlette dependency. 3.1.0+ requires `starlette>=0.49.1`.
  - Without that pin the resolver picks fastapi 0.115.2, starlette 0.38.6, sse-starlette 3.0.3 and mcp 2.3.0. Runtime compatibility of that set is `unverified`.
  - `services/api/routes_streams.py` and `routes_teams.py` use sse-starlette 2.x.
- The comment in `mcp_client_hub.py:21-26` is therefore imprecise but its conclusion still holds.
- Current FastAPI is 0.156.4 (`starlette>=0.46`); the latest starlette is 1.9.0. **TD-0042 remains Open.**
- Pulling in the SDK would also add a second HTTP client stack (`httpx2`) next to `http_gateway`, which breaks rules G4.1(3).

**Raw client is feasible** through `http_gateway.fetch(client, "POST", url, json_body=…, headers=…, cap=…, policy=…)`. Requirements by protocol version (streamable-HTTP transport spec):

- **2026-07-28 (stateless):**
  - **No `Mcp-Session-Id`** and no `initialize`.
  - Every POST carries `Content-Type: application/json`, `Accept: application/json, text/event-stream`, `MCP-Protocol-Version: 2026-07-28` (must equal `_meta`), `Mcp-Method: <method>`, `Mcp-Name: <params.name>` (for `tools/call`; base64 sentinel if non-ASCII), and `Authorization: Bearer <user JWT>`.
  - Body `params._meta` holds `io.modelcontextprotocol/protocolVersion`, `…/clientCapabilities` and (SHOULD) `…/clientInfo`.
  - Optional `server/discover` first.
  - The response is **either** `application/json` **or** `text/event-stream`, and the client MUST handle both. A small SSE frame parser is needed, bounded by `cap`.
  - Results carry `resultType`. A broken stream means re-issuing the request with a new id; there is no resumability.
- **≤ 2025-11-25 (handshake):** send `initialize` and read the `Mcp-Session-Id` response header, then `notifications/initialized` (202), then echo `Mcp-Session-Id` and `MCP-Protocol-Version` on every request.
- **Recommendation:** implement 2026-07-28 against the gateway. Fall back to the handshake flow if the gateway answers with `UnsupportedProtocolVersionError` (-32022) or method-not-found. This can happen because a federated endpoint negotiates the intersection of its targets' versions.

## 3. Tool annotations

- `ToolAnnotations` defines `readOnlyHint` (default false), `destructiveHint` (default true), `idempotentHint` (default false) and `openWorldHint`.
- They were introduced in **2025-03-26** (that changelog: *"Added comprehensive tool annotations"*) and are present in the `schema.ts` of 2025-03-26 and of the current **2026-07-28**.
- The spec says clients **MUST treat annotations as untrusted** unless the server is trusted. This supports the R-2 admin override and Governance keeping the final L-level.

## 4. Recommendation

1. **How AgentOS calls MCP.**
   - AgentOS knows **one endpoint**, the agentgateway federated backend.
   - Use a **raw streamable-HTTP JSON-RPC client** inside `mcp_client_hub._post_tool_call`, going through `http_gateway.fetch`. It speaks 2026-07-28 with a handshake fallback. Keep the existing SSRF, cap, metric and allow-list properties.
   - **Do not** import the SDK into `services/` until TD-0042 lands; the SDK stays in `tools/mcp_mock`.
   - Tool names from the gateway are `<target>_<tool>`. Map them to the catalog key `mcp:<server>.<tool>` (R-2) and use `prefixMode: always` so the mapping is stable when a backend has one target.
2. **Deploying agentgateway on kind and CI.**
   - Chart: **standalone** `oci://cr.agentgateway.dev/charts/agentgateway-standalone --version v1.6.0`, image `cr.agentgateway.dev/agentgateway:v1.6.0` (multi-arch).
   - Wrap it as `infra/helm/agentos-mcp-gateway` (ADR-0069 naming). Config lives in values / `env.ci`.
   - `jwtAuth` (`mode: strict`), Keycloak realm `agentos`, JWKS `…/protocol/openid-connect/certs`.
   - `backendAuth.passthrough` per user-token target and `key` per service-grant target.
   - `mcpAuthorization` CEL on `jwt.realm_access.roles`. The claim path in our tokens is `unverified`.
   - Admin `:15000` stays cluster-internal only.
   - Skip the control-plane chart: it needs Gateway API CRDs and adds a second ingress model. CI registry mirroring is `unverified`.
   - Open for S1-B: how R-12 admin edits reach the gateway (ConfigMap re-render vs `database` storage mode). Hot reload of a mounted ConfigMap is `unverified`.
3. **The three system types.**
   - **(2) custom MCP server** in `agentos-mcps`: fully supported. It is the safe default.
   - **(1) OpenAPI-generated:** realistic only for **OpenAPI 3.0.x** specs with unique `operationId`s, JSON bodies and one server URL. Every tool needs an admin read/write label because no annotations are generated. Anything else becomes type (2).
   - **(3) recording:** unaffected; it stays on the extension path outside the gateway.
   - **BYOT (R-6):** passthrough of the Keycloak `agentos` token is supported, and RFC 8693 exchange against Keycloak is supported. Whether Inside/SSC accept either token is still `unverified` and stays the R-6 spike on CI.

## Fact table

| Fact | Value | Source URL (read 2026-10-21) | Verified? |
|---|---|---|---|
| agentgateway latest stable | v1.6.0, 2026-10-02T16:26Z | https://api.github.com/repos/agentgateway/agentgateway/releases · https://github.com/agentgateway/agentgateway/releases/tag/v1.6.0 | yes |
| Image | `cr.agentgateway.dev/agentgateway:v1.6.0` (amd64+arm64) | release page + `docker manifest inspect` | yes |
| Standalone chart | `oci://cr.agentgateway.dev/charts/agentgateway-standalone` v1.6.0 → ConfigMap `agentgateway-standalone-config` | https://agentgateway.dev/docs/standalone/latest/documentation/setup/install/helm/ + `helm show chart` | yes |
| Control-plane chart | `agentgateway` + `agentgateway-crds` v1.6.0, Gateway API CRDs | https://agentgateway.dev/docs/kubernetes/latest/documentation/install/helm/ | yes |
| kgateway needed | no (own controller image) | release page v1.6.0 | yes |
| Multiplexing / prefix | `<target>_<tool>`, `prefixMode` conditional/always/never, no `_` in target | https://agentgateway.dev/docs/standalone/latest/integrations/mcp/servers/virtual/ · …/documentation/mcp/configuration-modes/ | yes |
| OpenAPI→MCP | supported; 1 tool per `operationId` (required) | https://agentgateway.dev/docs/standalone/latest/integrations/mcp/servers/openapi/ | yes |
| OpenAPI version | 3.0.x only (crate `openapiv3 2.2`) | https://github.com/agentgateway/agentgateway/blob/v1.6.0/crates/agentgateway/src/mcp/upstream/openapi/mod.rs · https://crates.io/crates/openapiv3 | yes (source); 3.1 runtime behaviour `unverified` |
| OpenAPI limits | single server; no cookie params; JSON body only; no annotations | same source file | yes |
| JWT authn | `jwtAuth` strict/optional(default)/permissive; issuer, audiences, jwks | https://agentgateway.dev/docs/standalone/latest/documentation/configuration/security/jwt-authn/ | yes |
| Keycloak adapter | `provider: {keycloak: {}}`, JWKS `{issuer}/protocol/openid-connect/certs` | https://agentgateway.dev/docs/standalone/latest/documentation/configuration/security/mcp-authn/ | yes |
| JWKS refresh interval | — | — | `unverified` |
| Token passthrough | `backendAuth.passthrough` (JWT only, per target) | https://agentgateway.dev/docs/standalone/latest/documentation/configuration/security/backend-authn/key/ | yes |
| Token exchange | RFC 8693 / RFC 7523 / ID-JAG, Keycloak example | https://agentgateway.dev/docs/standalone/latest/documentation/configuration/security/backend-authn/token-exchange/standard/ | yes |
| Per-target static creds | `backendAuth.key` per target | https://agentgateway.dev/docs/standalone/latest/documentation/mcp/mcp-target-policies/ | yes |
| Per-tool RBAC | `mcpAuthorization` CEL on `mcp.tool.*` + `jwt.*`; filters `tools/list`; backend-level only | https://agentgateway.dev/docs/standalone/latest/documentation/configuration/security/mcp-authz/ | yes |
| Rate limit | local (per replica) + remote (Envoy RLS) | https://agentgateway.dev/docs/standalone/latest/documentation/configuration/resiliency/rate-limits/ | yes |
| Metrics / traces / logs | `:15020/metrics` `mcp_requests_total`; OTLP tracing; MCP log fields | https://agentgateway.dev/docs/standalone/latest/documentation/mcp/mcp-observability/ | yes |
| MCP protocol targeted | 2026-07-28 (since v1.4) + auto-negotiation to older | https://agentgateway.dev/docs/standalone/latest/documentation/mcp/spec-compatibility/ · https://agentgateway.dev/blog/2026-08-03-new-mcp-spec-revision/ | yes |
| Current MCP spec | 2026-07-28 (stateless, no `Mcp-Session-Id`, `server/discover`) | https://modelcontextprotocol.io/specification/versioning · https://modelcontextprotocol.io/specification/2026-07-28/changelog | yes |
| Streamable HTTP headers | Accept json+SSE, `MCP-Protocol-Version`, `Mcp-Method`, `Mcp-Name` | https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http | yes |
| Tool annotations | readOnly/destructive/idempotent/openWorld hints, since 2025-03-26, untrusted by default | https://modelcontextprotocol.io/specification/2025-03-26/changelog · https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/schema/2026-07-28/schema.ts | yes |
| `mcp` SDK latest | 2.3.0 (2026-10-02), protocols ≤2026-07-28 | https://pypi.org/pypi/mcp/json + wheel `mcp_types/version.py` | yes |
| `mcp` deps | anyio≥4.9, starlette≥0.27, sse-starlette≥3.0, httpx2≥2.10 | https://pypi.org/pypi/mcp/json | yes |
| Conflict with repo pins | ResolutionImpossible vs our `sse-starlette<3.0` | `pip install --dry-run -r services/requirements.txt mcp==2.3.0` | yes |
| Runtime compat of starlette 0.38 + sse-starlette 3.0.3 | — | — | `unverified` |
| FastAPI / starlette latest | 0.156.4 (starlette≥0.46) / 1.9.0 | https://pypi.org/pypi/fastapi/json · https://pypi.org/pypi/starlette/json | yes |
| Inside/SSC accept passthrough/exchanged token | — | — | `unverified` (R-6) |
