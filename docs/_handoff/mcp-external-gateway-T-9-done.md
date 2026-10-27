# mcp-external-gateway — T-9 done (EB-zone, Stage B)

> Owner KhoiPD@fpt.com · 2026-10-25 · branch `feat/mcp-external-gateway` · **not committed** · no kind used.
> Also closes T-5 integration request 1 (`test_mcp_mock_catalog.py` zone filter).

## Harness location (§13.1)
- Components:
  - **Tool**: one catalog with a `zone` per server.
  - **Governance**: an external-zone write is gated at L3 or higher.
  - **Security**: no second path to a vendor.
- Templates I followed:
  - `dwf_catalog.gated_writes`, the shared generator/lint rule;
  - `_pack_lint_sensitive.py` / `_pack_lint_follow_up.py` for the shape of a lint module;
  - `mcp_catalog_sync.sync_registry` for the throttled DB read with degrade (`get_db_url` + `pooled_connection`);
  - `test_ext_t4_endpoint_zone.py` and `test_http_gateway_resolve.py` for the tests.
- Canonical paths reused:
  - `mcp_policy.assert_approval_ancestor`;
  - `mcp_schema_ddl.ZONES`;
  - `vendor_profiles._urls`;
  - `mcp_endpoints.upsert_endpoint`;
  - `http_gateway._resolve_pinned`. The refusal runs inside its off-loop, budgeted check.

## Files
New:
- `services/runtime/tools/mcp_catalog_zone.py` (71 LOC). Holds `ensure_server(..., zone)` (moved out of `mcp_catalog_sync`) and `disable_missing(..., zone)`.
- `services/runtime/tools/external_zone_hosts.py` (126 LOC): the host list that `http_gateway` refuses.
- `scripts/_pack_lint_zone.py` (96 LOC): `check_zone` and `check_internal_gateway`.
- Tests: `services/tests/test_ext_t9_{zone_lint,catalog_sync_zone,http_gateway_refusal}.py`.

Edited:
- `docs/specs/_tools/dwf_catalog.py`;
- `scripts/pack_lint.py` (zone check + `--gateway-values`);
- `scripts/_pack_lint_workflow.py` (`check_approvals` uses `gate_level`);
- `services/runtime/tools/mcp_catalog_sync.py` (`apply_refresh(zone=…)`, now 491 LOC, was 499);
- `services/runtime/tools/http_gateway.py` (`refuse_external_zone`);
- `services/tests/test_mcp_mock_catalog.py`;
- spec: the T-9 row and **AD-T9-1**.

`_pack_lint_*` helpers are part of `pack_lint` (EB-zone). `mcp_catalog_sync.py` is named in the spec's T-9 row, and no other Stage B agent owns it. I edited no file owned by another agent, and nothing reserved for T-10.

## Exact catalog lines added (for the merge with `tmp/wt-factory-lib`)
`docs/specs/_tools/dwf_catalog.py`:
1. After `PLANNED_SERVERS = frozenset({"survey-tool"})`, a 3-line comment plus:
   ```python
   ZONE: dict[str, str] = {}
   ```
   **Merge: keep the factory's `ZONE = {"facebook": "external"}` and drop my empty line.** Both use the same name and shape.
2. Before `def gated_writes`:
   - `INTERNAL_ZONE, EXTERNAL_ZONE = "internal", "external"`;
   - `def zone_of(server)` → `ZONE.get(server, INTERNAL_ZONE)`;
   - `def gate_level(server, tool)` → the catalog level, floored at `"L3"` for a write on an external-zone server.
3. In `gated_writes`, the docstring is reworded and the condition becomes `gate_level(k, t) in ("L3", "L4")` (was `TOOL_LEVEL[(k, t)][:2] in …`).

`services/tests/test_mcp_mock_catalog.py`:
- adds `_internal_keys()` (fixture `zone`);
- `test_every_fixture_tool_is_in_the_catalog` compares only internal fixtures with the catalog servers whose `CATALOG.zone_of(...) == "internal"`;
- `test_the_gateway_registers_every_mock_server` loops over `_internal_keys()`;
- new test `test_the_internal_gateway_registers_no_external_zone_server`.

**Merge conflict:** the factory branch also edits `test_the_gateway_registers_every_mock_server` (it skips `CATALOG.ZONE` external keys). Take mine. The new test covers the "external server not on the internal gateway" assertion.

## Contracts / shapes
- `apply_refresh(conn, *, tenant_id, tools, endpoint, actor, zone="internal")`:
  - an unknown zone raises `ValueError`;
  - a new server row gets `zone` and `base_url=endpoint`;
  - a row already in the other zone is left alone, and its tools go into `report.skipped` with reason `"zone_mismatch: …"`;
  - the disable step touches only servers of `zone`.
- `http_gateway.fetch`, on every hop and before DNS: a host in `external_zone_hosts.external_hosts()`, or a subdomain of one, raises `ApiFetchError(reason="ssrf")` with the message "…thuộc vùng ngoài…".
- The host list is `seed_hosts()` (shipped `workforce_seed/vendor_profiles/**`) ∪ `registry_hosts(conn)`:
  - `mcp_endpoints.allowed_hosts` of `zone='external'` rows, in every environment;
  - the URL hosts of every `vendor_profiles` row.

  It is cached for 30 s. A failed DB read keeps the last known set plus the seed floor and logs a warning. `reset_cache()` clears it.
- `pack_lint`, check `zone`:
  - a workflow that calls an external-zone tool must have a non-empty `data_purpose` and `data_classes`;
  - the catalog zone and the contract zone must agree;
  - a server counts as external if either source says so;
  - `--gateway-values <yaml>`: every external-zone target on that (internal) values file is a finding, and the exit code is 1.
- An external-zone write without an approval ancestor gets an `approval` finding at L3. This applies to template rows (`dwf_catalog.check_approvals`) and pack steps alike.

## Tests (run for real, PG :5434, `-n 0`)
- `test_ext_t9_*`: **27 passed** (zone_lint 13, catalog_sync_zone 5, http_gateway_refusal 9).
- **Red on revert: 12 of 12 mutations went red.** The mutation script is at `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/t9_mutate.py`. It reverts each of these and checks the tests go red:
  - the `gate_level` floor;
  - the data-classes check;
  - the contract fallback;
  - zone agreement;
  - lint wiring;
  - the gateway-values check;
  - the zone set by `ensure_server`;
  - the zone-mismatch skip;
  - the disable scope;
  - the fetch refusal;
  - subdomain matching;
  - the mock-catalog filter.
- **Regression:** `test_mcp_mock*`, `test_dwf_*`, `test_wl_*`, `test_api_fetch*`, `test_http_gateway*`, `test_mcp_wire`, `test_mcp_teach_proposal`, `test_mcp_catalog_sync` and `test_ext_t*`: **1359 passed**.
  - The only errors in that run were `test_ext_t6_egress_guard.py`: 27 errors, all from an FK error in its own fixture (`runs_workflow_id_fkey`). That is EB-guard's in-progress file, not code I touched.
  - Rerun alone afterwards, the file showed 29 passed.
- Ruff (line length 100) is clean. `secret-scan.sh` is CLEAN on every file. `legacy_name_gate.py` reports 0.

## Versions
No new dependency. `pyyaml` 6.0.3 and `httpx` 0.28.1, both already in the venv; `pip index versions` lists both as latest. `pack_lint.py` now imports `yaml`, which the test suite already used. I did not need Context7: the work uses no new library API.

## Decisions
See AD-T9-1. In short:
- Packs carry no zone. Routing comes from the `mcp_servers` row that the external gateway's refresh creates.
- External-zone writes have an L3 floor in one shared rule.
- Lint is fail-safe across its two zone sources.
- The fetch refusal list is the registry, with the seed as floor.
- **Worker NetworkPolicy: keep public 443 egress.**
  - The worker's live-fetch activities (CQT/BI/e-invoice portals) and `api_fetch` need it.
  - NetworkPolicy cannot filter by FQDN, so dropping 443 would break those features without closing the gap more precisely than the app-layer refusal does.
  - The remaining risk is code that bypasses `http_gateway` (a raw httpx client or an SDK); see IR-3.

## Integration requests
1. **T-10 (hub / config):**
   - Add `get_mcp_external_gateway_url()` (`AGENTOS_MCP_EXTERNAL_GATEWAY_URL`).
   - The external refresh = `mcp_wire.list_tools(<ext url>)` → `apply_refresh(..., endpoint=<ext url>, zone="external")`. `refresh_catalog` today only pulls the internal gateway. Suggested change: add `zone=` to it and pick the URL by zone, failing loud when it is missing.
   - The hub chooses the gateway from `mcp_servers.zone`.
   - Call `external_zone_hosts.reset_cache()` after an admin writes `vendor_profiles` or `mcp_endpoints` (T-8 routes).
2. **Owner of `services/runtime/workforce_seed/writers.py` (T-10 or the orchestrator):** `_server_base_url` gives a NEW v2 server row `AGENTOS_MCP_GATEWAY_URL` (internal) and zone default `internal`. For an external-zone server (contract fixture `zone: external`), that row would be silently wrong. It must write `zone='external'` and the external gateway URL, or fail loud.
3. **T-3 / T-12 (chart, E2E):**
   - Keep the worker's 443 egress. Do not edit the worker NetworkPolicy in T-3.
   - T-12 should add a test that `grep`s `services/` for raw `httpx.AsyncClient(`/`requests.` calls to vendor hosts outside the adapter and tests (spec R-12 grep).
   - **Phase 2 option:** route the worker's public egress through a forward proxy that has a deny-list = `external_zone_hosts`. This is the T-2 proxy pattern with an inverted rule, and it would make the refusal network-level.
4. **CI / pre-commit:** add `python scripts/pack_lint.py <packs> --gateway-values infra/helm/agentos-mcp-gateway/values-local.yaml` to the lint lane.
5. **Factory merge:**
   - (a) `facebook` (factory catalog, ZONE external) has no mock fixture. `test_every_catalog_tool_is_served_with_the_catalog_governance` parametrizes over every `CATALOG.SERVERS` entry, so after the merge it goes red on `facebook` unless the factory adds a fixture (`zone: external`) or excludes PLANNED servers.
   - (b) Once its workflow calls `facebook.get_post_comments`, that workflow needs `data_purpose` + `data_classes` (new lint check).
6. **T-7:** the §Design lint rule "no write step whose guard/condition depends only on an `external_untrusted` value without approval" is not in T-9. It needs the provenance tags.
