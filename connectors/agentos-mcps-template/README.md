# agentos-mcps — template

Skeleton for the `agentos-mcps` monorepo: one folder per company system, a shared SDK, one conformance checker, and CI that only builds what changed. It lives in the agentos repo until the monorepo is created. It is the R-10 deliverable of `docs/specs/mcp-enablement.html`.

**The contract every server follows** is in `docs/conventions/tool-mcp-protocol.md`, section "MCP server contract" (in agentos). `conformance/mcp_conformance.py` checks that contract from the outside.

## Which type is system X?

| Type | System X has… | What you build | Where |
|---|---|---|---|
| **1** | An OpenAPI **3.0.x** spec with unique `operationId`s, JSON bodies and one `servers` URL | Nothing. agentgateway generates the tools from the spec. You add one target to the gateway values. | `gateway/openapi-target-example.yaml` |
| **2** | An HTTP API without a usable spec, or a tool that needs several calls | A thin MCP server copied from `servers/example-hr` | `servers/<system>/` |
| **3** | A web UI only (e.g. PPX) | **No MCP.** A recording replayed through the Cowork browser extension. | Web-enabler team, not this repo |

Decision rule: try type 1 first. If the spec breaks any precondition listed in `gateway/openapi-target-example.yaml`, or a tool needs more than one API call, use type 2. If there is no API at all, use type 3.

Type 1 tools come with **no read/write annotations**. They enter the AgentOS catalog as `write`/L3 until an admin labels them under "Kết nối hệ thống" (R-12).

## Layout

```
sdk/agentos_mcp_sdk/      contract.py (catalog file, names, error codes)
                          server.py   (stateless MCP app: bearer, validation, error shape, /metrics)
                          upstream.py (the one HTTP door to system X: token passthrough, retry, metrics)
conformance/              mcp_conformance.py (runner + CLI, ANY server URL) · contract_checks.py (pure checks)
servers/example-hr/       catalog.json · server.py · Dockerfile · requirements*.txt
                          deploy/gateway-target.yaml · tests/ (unit + conformance)
gateway/                  openapi-target-example.yaml (type 1)
CODEOWNERS · .gitlab-ci.yml · pytest.ini · run-tests.sh (every system, one venv each)
```

## Add system X (type 2) in 8 steps

1. **Copy the template.** `cp -r servers/example-hr servers/<x>`. The key `<x>` uses lowercase letters, digits and `-`, and no `_`. It is the agentgateway target name, and the tools surface in AgentOS as `mcp:<x>.<tool>`.
2. **Write `catalog.json`.** Set `server_key: "<x>"` and one entry per tool:
   - `name`: snake_case verb_noun, for example `get_employee`.
   - `description`: Vietnamese, at least 10 characters. Dạy việc grounds on it.
   - `effects`: `read` or `write`. This becomes `readOnlyHint` and decides L0 versus L3.
   - `idempotency`: `none`, `key` or `run_step`.
   - `input_schema`: closed, with `additionalProperties: false`.
   - `output_schema`.
   - `fixtures.default`: synthetic data only, no PII.
3. **Write one handler per tool** in `server.py`.
   - Call system X only through `upstream.request(...)`, passing `token=call.token`.
   - Raise `ToolFailure(code, message)` for business errors. The codes are listed in the contract.
   - Never log the token. Never fall back to a service account.
4. **Run it as a mock**: `python servers/<x>/server.py --mock`. The platform team can wire Dạy việc and workflows against it before system X is reachable.
5. **Test it.** Run `python -m pytest servers/<x>`.
   - Unit tests with a faked upstream (`httpx2.MockTransport`).
   - The shared `test_conformance.py` runs the checker in `--strict` mode against your server, in mock mode and in real mode. It must pass unchanged.
   - `bash run-tests.sh [<x>]` runs every system (or one), each in its own venv and pytest process. Never run a bare `pytest` across all of `servers/`: each system imports its own `server` module, so one process mixes them up. While the template lives in agentos, the CI job `mcps-template-tests` runs this script.
6. **Check it against a running instance**, for example after a deploy:
   ```bash
   python conformance/mcp_conformance.py --url http://<host>:8000/mcp --server-key <x> \
       --token-file ./dev-token --strict [--probe-writes] [--call 'get_employee={"employee_id":"E1"}']
   ```
   Use `--probe-writes` only on a mock or a test system. It sends schema-violating calls to write tools.
7. **Wire CI and ownership.**
   - Copy the two `example-hr` jobs in `.gitlab-ci.yml`, renamed to `<x>`.
   - Add `/servers/<x>/ @<owner>` to `CODEOWNERS`.
8. **Register with agentgateway.**
   - Merge `deploy/gateway-target.yaml` (the target, `backendAuth` and per-tool CEL rules) into the environment overlay: `values-local.yaml` on kind, `env.ci` on CI.
   - Then an admin clicks "Làm mới" under "Kết nối hệ thống".
   - The tools appear in the AgentOS catalog, and Dạy việc can propose them.

## Auth: which `backendAuth`?

- **`passthrough`**: the gateway re-sends the user's validated Keycloak JWT. Use it when system X trusts the AgentOS realm.
- **`oauthTokenExchange`** (RFC 8693, at Keycloak): system X gets a token minted for its own audience.
- Which one Inside and SSC accept is still the open R-6 spike.
- Either way the server only sees `Authorization: Bearer …`. It must reject a request without one: the SDK returns HTTP 401 with `WWW-Authenticate: Bearer`.

## Versions (verified 2026-10-21, Context7 + `pip index versions`)

| Package | Version | Note |
|---|---|---|
| `mcp` | 2.3.0 | Low-level `Server(on_list_tools=…, on_call_tool=…)`; `streamable_http_app(stateless_http=True, json_response=True)`; protocol 2026-07-28 |
| `jsonschema` | 4.26.0 | Draft 2020-12 validation of the catalog, arguments and results |
| `uvicorn` | 0.54.0 | ASGI server |
| `prometheus-client` | 0.26.0 | `/metrics` |
| `httpx2` | 2.15.1 | Comes with `mcp`. Used for upstream calls, so there is one HTTP stack per image. |
| `pytest` | 9.1.1 | dev |

The SDK lives **only** in connector images. It conflicts with the agentos services starlette pin (TD-0042), so `services/` must never import it.

## Creating the real `agentos-mcps` repo

- Copy this folder as the repo root.
- Vendor `services/runtime/tools/mcp_schema.json` from agentos as `conformance/mcp_schema.json`. The checker validates the projected AgentOS descriptor against it; without the file, `--strict` fails.
- Bump that copy whenever agentos changes the schema.
