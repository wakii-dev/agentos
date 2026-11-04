# access-request-chat-self-service R-21 — Stage 1 (data, T-25) — done

> Agent: data · 2026-11-04 · branch `feat/1832-access-request-chat-self-service` · GitLab #1832.
> Orchestrator decision: option A, a new server key `jira-requester-read` added the way
> `jira-files` was added. `hosts_config` is `"jira"`. SR-10.1 keeps OQ-7 through an overlay
> `null`. W1 is out of scope (no envelope; its inputs come by hand-off).

## Server declaration (once, generator config `workflow_inputs.read_servers`)
```json
"jira-requester-read": {"display_name": "Jira — đọc ticket bằng PAT của người hỏi",
  "transport": "aegis",
  "base_url": "http://mcp-mock-jira-requester-read.agentos.svc.cluster.local:8000/mcp/jira-requester-read",
  "token_strategy": "runner_pat", "credential_system": "jira",
  "credential_headers": ["X-Jira-Token"], "delegation_level": "L0"}
```
- `allow_tools` = the reads that the input data makes. The generator computes it, and the result
  is `["jira_get_issue"]`.
- On CI, this server row's `base_url` must point at the aegis **jira** read path (`/mcp/jira`,
  client-pat). That is env/Console config, outside this repo.
- The existing servers used by the owner's connection are unchanged (OQ-4 A).

## Envelope data (`workflow_inputs.ticket_envelope`)
- `issue_key`: `from_url {hosts_config: "jira", path: ["/browse/{value}"]}`. Its pattern and reason
  are kept.
- `project_key`: `from_slot {slot: "issue_key", pattern: "^(?P<value>[A-Z][A-Z0-9_]*)-"}`.
- `issue_type`: `from_tool [{server: "jira-requester-read", tool: "jira_get_issue", args: {issue_key: "{slot.issue_key}"}, take: "/issuetype"}]`.
- The config `_comment` documents both the derives and `read_servers`.

## Files changed (this agent)
| File | Change |
|---|---|
| `scripts/_pack_from_template_config.json` | Envelope derives and `read_servers`, plus a `_comment` line. |
| `scripts/_pack_from_template_flow.py` | `_CONTRACT_KEYS` gains `x-agentos-derive`. Phrase entries now carry it; envelope items were already copied whole. |
| `scripts/_pack_from_template_build.py` (493 LOC) | New `_read_servers(pack, cfg)`. A draft declares the config read servers that its inputs read with no step, with exactly the tools read, sorted by key. As a result a draft passes the loader's derive check on its own. |
| `scripts/_pack_from_template_finish.py` (481 LOC) | **`_servers(…, read_servers)`:** a read on a server no step calls is accepted only if that server is declared in config. It is installed with exactly the tools read. A declared read server that a step also calls is refused. Any other stray read still fails loud. **`_merge_inputs`:** an authored `null` value removes that key from the input. |
| `tools/mcp_mock/fixtures/jira-requester-read.json` | New fixture. `jira_get_issue` is a byte copy from `jira.json`. Own wire path `/mcp/jira-requester-read`, `X-Jira-Token`. |
| `docs/specs/_tools/dwf_catalog.py`, `dwf_server_notes.py` | Server entry (runner_pat, `jira_get_issue` read L0) and its note. |
| `infra/eks/mcp-mocks.yaml` | Key added to the `mcp-mock-atlassian` `--server` list (and the header comment); new Service `mcp-mock-jira-requester-read`. |
| `services/tests/test_mcp_mock_catalog.py` | Aegis-shaped key set extended. New test: the requester server serves exactly the `jira` `jira_get_issue` contract, read L0, and nothing else. |
| `services/tests/test_mcp_mock_multi_server.py` | `ATLASSIAN` / `PAT` hard-coded sets extended (same kind of set as the catalog one). |
| `services/tests/test_s1d_finish.py` | +2 tests. **Null removal:** SR-10.1 `issue_key` keeps no derive, pattern or `null`, while `project_key` / `issue_type` keep theirs; plus a `_merge_inputs` unit case. **Read-server rule:** installed from config with `[jira_get_issue]`; an undeclared server is refused; a declared server that a step also calls is refused. |
| `services/tests/test_dwf_pack_from_template.py` | `test_mcp_usages_carry_the_owner_credential_requirement`: a config read server keeps its declared `token_strategy`; every server a step calls is still `skill_owner_secret`. |
| `services/tests/test_s3_w2_pack.py`, `test_s3_w6_pack.py` | Version pins INC-08.1 1.4.1 → 1.4.2 and SR-09.1 1.1.3 → 1.1.4, with docstring lines. Same as !317 did. |
| Packs: drafts, authoring overlays and finished packs for W2–W7 | Regenerated, see below. |

## Regeneration (the !317 path; the HR workbook is missing, TD-2232)
!317 (`afb855cc`, #1825) has no documented command. Its diff applied the generator's envelope rule
to the checked-in drafts, bumped the overlay `version`s, and wrote the finished packs as
`--finish` writes them. I reproduced that path:
1. **Drafts W2–W7.** Every workflow whose draft inputs start with the envelope gets each envelope
   item replaced by `dict(item, required=True)` from config. This is exactly what
   `FLOW.workflow_inputs` does. The script asserted that the old item equals the config item
   without the derive. Then `mcp_servers = sorted(servers + build._read_servers(pack, cfg))` and
   output goes through `build.dump`. The W1 draft is untouched: its checked-in file is not in
   `dump` format, and it has no envelope.
2. **Overlays W2–W7.** Patch `+1` on every envelope workflow. W6 SR-10.1 `issue_key` gets
   `"x-agentos-derive": null`. One `pack._comment` line per overlay, citing "spec
   access-request-chat-self-service R-21 (#1832)". `pack_version` is not bumped, as in !317. The
   overlays round-trip byte-identically through `json.dumps(indent=2, ensure_ascii=False)`.
3. **Finished packs.**
   - **W2, W3, W4, W5, W7:** written as `_dwf_finish_support._finished()` (the `--finish` code).
     Before this change, each finished pack equalled `_finished()` byte for byte.
   - **W6:** the finished pack already drifts from draft + overlay (#1830 / TD-2232: `s00_jira_username`,
     `jira-write` `approver_pat`, SR-10.1 1.16.0 vs overlay 1.9.4). Writing `_finished()` would
     revert that work, so I applied only this change's delta: the derives from `_finished()`, the
     versions, the new server and `_comment`.
   - **Proof that nothing else moved:** comparing HEAD with the new pack, with the new server,
     `_comment`, versions and the three envelope derives removed from both, gives equality for all
     six packs.
4. `tool_index` passes for W2–W7. `check_derive_declarations` passes on every finished workflow,
   so the core's `parse` accepts `from_slot`. Derived inputs per pack: W2 39, W3 18, W4 24, W5 33,
   W6 23 (SR-10.1 `issue_key` has none), W7 9.

`pack_from_template.py --check` cannot run: there is no HR workbook (exit 2, TD-2232). The
closest check that does run passes: `test_draft_is_schema_valid_and_passes_loader_offline_checks`
for all six drafts. `test_the_shipped_finished_packs_are_a_fresh_finish` is **skipped** (it needs the
xlsx), so no command proves the drafts equal a fresh generator run.

## Versions (old → new)
- **W2:** INC-03.1 1.2.3→1.2.4 · INC-03.2 1.2.3→1.2.4 · INC-07.1 1.1.3→1.1.4 · INC-08.1 1.4.1→1.4.2 ·
  INC-10.1, INC-11.1, INC-14.1, INC-15.1, INC-15.2, SR-02.1, SR-03.1 1.1.3→1.1.4 · INC-20.1,
  SR-13.1 1.2.3→1.2.4
- **W3:** INC-01.1, INC-05.1, INC-16.1, INC-16.2 1.2.3→1.2.4 · INC-12.1, INC-19.1 1.0.3→1.0.4
- **W4:** INC-02.1/02.2/02.3/04.1/04.2/06.1 1.0.1→1.0.2 · INC-09.1 1.0.3→1.0.4 · INC-18.1 1.1.3→1.1.4
- **W5:** SR-01.1/01.2/04.1/04.2/11.1/15.1/16.1/18.1/18.2 1.2.3→1.2.4 · SR-14.1, SR-19.1 1.1.3→1.1.4
- **W6:** INC-17.1, INC-17.2, SR-05.1, SR-09.1, SR-17.1 1.1.3→1.1.4 · SR-12.1 1.2.3→1.2.4 ·
  **SR-10.1 1.16.0→1.16.1**. I also set the overlay's SR-10.1 version to 1.16.1; it was 1.9.4,
  behind the shipped pack. R-16 requires a number higher than both CI and the branch.
- **W7:** SR-06.1, SR-07.1, SR-08.1 1.1.3→1.1.4
- `test_pack_workflow_version_bump` is green.

## Exit gate (no PG, `--noconftest`)
Run: `test_dwf_pack_from_template`, `test_s3_w2_pack`, `test_s3_w6_pack`, `test_s1_w6_pack`,
`test_s1d_finish`, `test_pack_workflow_version_bump`, `test_s3_w2_golden`, `test_s3_w6_golden`,
`test_mcp_mock_catalog`, `test_mcp_mock_contract`, `test_mcp_mock_multi_server`,
`test_image_ships_tool_contracts`, `test_intent_slot_derive`.

Result: **805 passed, 13 skipped, 10 failed, 8 errors.**
- **All 10 failures were failing before this change; none is new.**
  - `test_dwf_pack_from_template`: `test_fifteen_drafts_cover_every_template_row` and
    `test_generator_code_names_no_use_case` (expects 12 generator files, finds 13).
  - `test_s3_w6_pack`: five SR-10.1 tests (`only_author_data…[sr_10_1]`, `sr10_ships…`,
    `sr10_the_one_suggestion…`, `sr10_reads…`, `sr10_each_system…`).
  - `test_s1d_finish`: `test_the_finished_packs_merge…` and `keeps_the_draft_structure[w1, w6]`.
  - The assertions name `s00_jira_username`, `jira-write` `approver_pat` vs `runner_pat`, and the
    W1 steps: the #1830 drift.
  - `test_s1_w6_pack::test_servers_are_cut…`, which failed before, now passes.
- **All 8 errors are `pg_store` fixtures**, which need PG: 4 pack installs, 1 mock registry, and 3 in
  the core agent's `test_intent_slot_derive`.
- **"Expected until core lands": none.** `from_slot` already parses.
- `ruff`: clean on every changed script and test. Changed files stay within the size budget
  (build 493, finish 481, flow 484).

## Open for the orchestrator
- **CI wiring:** a `jira-requester-read` server row pointing at aegis `/mcp/jira` (client-pat), and
  users need their Jira PAT in "Kết nối của tôi". This is for T-26.
- **Docs:** `docs/integrations/mcp-tool-contracts.html` / `mcp-requirements.html` do not list the
  new key yet; I did not touch them.

## Review fixes (2026-11-04, senior review P1 + P3s)

**P1 — `jira-requester-read` would be dialled at an aegis path that does not exist.** On CI the
row would have resolved to `<AGENTOS_MCP_AEGIS_BASE_URL>/mcp/jira-requester-read`. aegis serves
Jira reads only at `/mcp/jira`. That path is client-pat (the caller's own PAT in
`X-Jira-Token`), so one aegis path serves both identities.

Fix: the server now declares the aegis key it is served at. The fix is generic, declared as data,
and needs no migration.
- **Pack field** `aegis_server` (v2 server, optional): the aegis server key. When it is absent,
  the key is `server_key`.
  - Schema `WorkerPackV2McpServer.aegis_server` uses `WorkerPackSlug`. `dependentRequired` makes
    it require `transport`, whose enum is only `aegis`.
  - `contracts/generated/{python,ts,rust}` were regenerated with `scripts/contracts/gen.sh`.
    The diff is +4/+5/+3 lines: the field only.
- **Load check:** `mcp_aegis_result.declared_aegis_server` raises when the field sits on a
  non-aegis server or when its key breaks the grammar (`AEGIS_KEY_RE`, the same grammar as
  `WorkerPackSlug`, `fullmatch`). `writers._check_transport_zone` calls it for every server, so
  the pack install fails loud with `PackValidationError`.
- **Seed:** `writers._aegis_base_url` writes `<base>/mcp/<aegis_server or server_key>`.
- **Dial:** `aegis_endpoint(server_key, row_base_url, aegis_server=None)`, with the deployment
  base set:
  1. If a declared key is passed (the seed), it returns `<base>/mcp/<key>`.
  2. Otherwise, if the row's `base_url` is already `<base>/mcp/<one key>`, it returns the row's
     URL. That URL carries the declared key the seed wrote.
  3. Otherwise it returns `<base>/mcp/<server_key>`, as before.

  With no base set, it returns the row's URL, as before. The callers that dial (hub
  `mcp_client_hub`, catalog refresh `mcp_catalog_aegis`, readiness `mcp_run_readiness`) all pass
  the row's URL and are unchanged.
- **Backward compatible:** the following rows still dial `<base>/mcp/<server_key>`, proved in
  `test_rows_without_a_declared_key_dial_as_before`:
  - a row with no URL;
  - a row at the kind mock URL;
  - a row the seed wrote before this fix;
  - a row on an old base;
  - a row whose path is not a single key.

  One behaviour does change: an operator-written row that already reads `<current base>/mcp/<other
  key>` is now dialled at that key. Before, it was dialled at its `server_key`.
  `pack_sync.fingerprint_document` is unchanged, because the field is in the pack JSON, so
  declaring it already re-installs the pack.
- **Generator config:** `read_servers.jira-requester-read.aegis_server = "jira"`, plus one
  `_comment` clause. The mock `base_url` (EKS Service `mcp-mock-jira-requester-read`) is
  unchanged.
- **Packs:** regenerated by the same path as in §Regeneration (scratch script, not committed):
  - **Drafts W2–W7:** the `jira-requester-read` entry is recomputed by
    `build._read_servers(pack minus that server, cfg)`.
  - **Finished W2, W3, W4, W5, W7:** written as `_dwf_finish_support._finished()`.
  - **Finished W6:** delta only (drift from #1830 / TD-2232). Its server entry is replaced by the
    `_finished()` one.
  - **"Nothing else moved":** for all 12 files, the new pack minus `aegis_server` equals the
    file before, asserted in the script. W2/3/4/5/7 also equal a fresh `_finished()` byte for
    byte.
  - **Versions:** no workflow definition changed, so there is no version bump. The bump from this
    branch stands.

**P3 (a):** `_merge_inputs` now drops only the keys an authored entry sets to `null`. A generated
`null` stays for the loader to judge. Test: the second case of the null-removal test in
`test_s1d_finish.py`.

**P3 (b), docs:** `docs/integrations/mcp-tool-contracts.html` and `mcp-requirements.html` (and
`.xlsx`) were regenerated by their generators (`docs/integrations/_tools/build_mcp_*.py`). They
are generated files, and `test_mcp_tool_contracts_doc::test_build_is_deterministic…` checks the
committed bytes, so I did not hand-edit them.
- They now list `jira-requester-read` / `jira_get_issue`:
  - contracts doc, "served on aegis" row: "Đã có trên aegis CI (pack gọi thẳng qua transport
    aegis)";
  - deferred row in both docs: read L0.
- The contracts doc also picked up drift that `ci` already had (the W1 JQL `created >=` clause,
  `*_name` fixture fields). That test was red before the regeneration and is green after.
- **Gap, not fixed (outside the allowed files):** the requirements generator
  (`build_mcp_requirements._workflow_use`) does not count authored derive or options reads as a
  use. The deferred row therefore gives the reason "chưa có … quy trình nào gọi", not "R-21 slot
  derive, aegis key `jira`, the asker's PAT". Counting those reads also exposes three
  options-from tools that have no catalog or fixture entry (`confluence.confluence_get_page`,
  `confluence.confluence_list_groups`, `jira.jira_list_groups`), and the generator then exits.
  This needs its own issue.

**P3 (c), CI step (T-26):** after the deploy and pack sync on CI, the `jira-requester-read` row
must read `<AGENTOS_MCP_AEGIS_BASE_URL>/mcp/jira`. Verify it inside the api pod; the command prints
no host:
```bash
kubectl --context <ci-context> -n <ci-namespace> exec deploy/agentos-api -- python -c '
import psycopg
from services.api.config import get_db_url
from services.api.config_integrations import get_mcp_aegis_base_url
from services.runtime.tools.mcp_aegis_result import aegis_endpoint
want = f"{get_mcp_aegis_base_url()}/mcp/jira"
with psycopg.connect(get_db_url()) as c:
    rows = c.execute("SELECT tenant_id, base_url FROM mcp_servers "
                     "WHERE server_key = %s", ("jira-requester-read",)).fetchall()
assert rows, "no jira-requester-read row: pack sync did not install it"
for tenant, url in rows:
    ok = url == want and aegis_endpoint("jira-requester-read", url) == want
    print(tenant, "OK" if ok else "MISMATCH (row is not <aegis base>/mcp/jira)")'
```
`MISMATCH` or no row means the pack sync did not run with this pack version, or
`AGENTOS_MCP_AEGIS_BASE_URL` is unset on the api. In both cases the hub would not dial aegis
`jira`.

**Exit gate (no PG, `--noconftest`):** the earlier list plus `test_mcp_aegis_server_key.py`
(new, 16 cases), `test_dwf_worker_pack_schema.py` (+3 cases), `test_mcp_aegis_transport.py`,
`test_pack_sync_plan.py`, `test_mcp_run_readiness.py`, `test_mcp_catalog_aegis.py` and
`test_s1_w6_pack.py`.
- Result: **579 passed, 13 skipped, 10 failed, 54 errors.**
- **The 10 failures are exactly the known-red list** (two in `test_dwf_pack_from_template`, five
  SR-10.1 in `test_s3_w6_pack`, three in `test_s1d_finish`). None is new.
- **All 54 errors are `pg_conn` / `pg_store` fixtures** (37 + 13 in the aegis transport,
  catalog and readiness modules, plus 4 pack installs). The PG-backed aegis dial and seed tests
  were not run; they need `scripts/test-eks.sh`.
- `test_mcp_tool_contracts_doc.py` + `test_mcp_requirements_doc.py`: 10 passed.
- `ruff` is clean. Sizes: `mcp_aegis_result` 194, `writers` 456, `_pack_from_template_finish`
  481 lines.
