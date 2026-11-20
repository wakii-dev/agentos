# lc-payment-read mock pod — done (GitLab #2092)

Branch `fix/2092-lc-payment-read-mock-pod`. Not committed, not deployed.

## What was missing

Pack W2 (`services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json` and its
`authoring/` overlay) points server `lc-payment-read` at
`http://mcp-mock-lc-payment-read.agentos.svc.cluster.local:8000/mcp/lc-payment-read`, but
`infra/eks/mcp-mocks.yaml` had no Deployment/Service of that name, so INC-03.1 on mock called a
host that does not exist. The fixture `tools/mcp_mock/fixtures/lc-payment-read.json` already
existed. A full scan of every pack file found **no other** dangling mock host (only this one).

## Files changed

- `infra/eks/mcp-mocks.yaml` — Deployment + Service `mcp-mock-lc-payment-read`, a copy of
  `mcp-mock-ict-order-read` (labels incl. `mcp-transport: aegis`, `--server lc-payment-read`,
  same probes/resources/securityContext); key added to the header list.
- `services/tests/test_mcp_mock_catalog.py` — `test_every_mock_host_a_pack_names_has_a_service`:
  scans every `*.json` under `services/runtime/workforce_seed/packs/` (incl. `authoring/`,
  `drafts/`) for `http://mcp-mock-<name>.agentos.svc.cluster.local` and requires a Service
  `mcp-mock-<name>` in the manifest; fails loud if the scan finds no host at all.

## Evidence

- Before fix: `FAILED ... test_every_mock_host_a_pack_names_has_a_service` —
  `{'mcp-mock-lc-payment-read': ['ams-w2-order-payment-investigation.json',
  'authoring/ams-w2-order-payment-investigation.json']}`.
- After fix: `test_mcp_mock_catalog.py` 314 passed; with `test_mcp_mock_multi_server.py` +
  `test_kind_aegis_egress.py` 338 passed, 10 skipped. Reverting only the manifest → 1 failed.
- `ruff check` clean; manifest parses with `yaml.safe_load_all`.

Not checked: `install-all.sh` apply + pod Ready on dev EKS, and INC-03.1 run on mock — temporary
G13 exemption (local-overrides), to run at the pre-commit/MR gate.
