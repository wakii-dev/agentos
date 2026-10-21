# kb-v2-port S4 — restore the `tei` rerank backend + local kind wiring (done, not committed)

> Branch `feat/v3-kb-v2-port` (worktree `tmp/wt-kb`) · 2026-10-21 · no commit, no kubectl writes.

## Why
On kind the FPT Marketplace key has no rerank entitlement (`403 Model 'bge-reranker-v2-m3' is
not allowed for this API key`), so every KB turn degraded to RRF. v2 (`frt-aix-bo` @ `a51e47ba`)
runs `AGENTOPS_RERANK_BACKEND=tei` against a host TEI reranker. v3 had dropped `tei` (port gap).

## Files
| File | Change |
|---|---|
| `services/runtime/knowledge/rerank_adapters.py` | `TeiRerankProvider` (v2 wire: `{query, texts, raw_scores:false, truncate:true, truncation_direction:"right"}` → bare `[{index, score}]`), through the canonical `post_model_json` / `http_gateway` (host-pinned, no redirects, same retry rule); `_scores_by_index(score_field=…)`; factory builds `tei` with **no Bearer key**. |
| `services/runtime/knowledge/rerank.py` | `RERANK_BACKENDS = ("off","mock","vllm","tei")`; docstrings. `_redacted` already runs before `provider.score` for every backend — TEI included (pinned by test). |
| `services/runtime/kb_settings_store.py` | `RERANK_ADMIN_BACKENDS = ("off","vllm","tei")` (admin panel choices come from the API; no ui-v2 change). Equality with `RERANK_BACKENDS - {mock}` pinned by test. |
| `services/api/config_tunables.py` | docstring only (TEI base-url example). |
| `infra/kind/host-reranker.yaml` | NEW — selector-less Service + EndpointSlice `host-reranker.agentos:8081` → 192.168.65.254 (template: host-ollama.yaml). |
| `infra/helm/agentos-{api,worker}/values-local.yaml` | local → `tei`, `http://host-reranker.agentos.svc.cluster.local:8081`, `BAAI/bge-reranker-base`, timeout `6.0` (v2 kind value; CPU p95 ~3.1 s); TD-0709 comment rewritten (local stays on the machine; vLLM H100 + Marketplace documented as CI path); new extraEgress `192.168.65.254/32` TCP 8081. |
| `services/tests/test_kb_rerank_tei.py` | NEW — 15 tests (wire shape, no key, vLLM-shape rejected, hole/index faults, 413 not retried, connect retried once, timeout never retried, config selection, admin=backends−mock, tier E2E with redaction, outage → RRF). |
| `services/tests/test_kb_rerank.py`, `test_kb_settings_admin.py` | backend-set / choices assertions updated (`tei` no longer "unknown"). |

## Evidence
- `pytest -n 0` (PG 5434): test_kb_rerank{,_tei,_unaccented}, test_kb_hybrid_rerank, test_kb_settings_{admin,readers}, test_kb_v2_port_config_metrics → **150 passed**.
- Red-when-reverted: with HEAD `rerank.py`/`rerank_adapters.py`/`kb_settings_store.py` restored, `test_kb_rerank_tei.py` → **14 failed / 1 passed**.
- Live wire (real adapter → canonical gateway → host TEI `cpu-arm64-1.9.4`, `BAAI/bge-reranker-base`): answer passage 0.999 vs decoy 0.00004.
- ruff clean; `helm template` api+worker with values-local renders (`AGENTOS_RERANK_BACKEND: "tei"`, egress port 8081); `kubectl apply --dry-run=client` OK; `lint-guardrails.sh` 0 BLOCK; `secret-scan.sh` CLEAN.
- `docker start tei-reranker` was run (container was Exited); it now answers on host :8081.

## Orchestrator — deploy steps
```bash
docker start tei-reranker            # if stopped; curl -s localhost:8081/health
kubectl --context kind-agentos apply -f infra/kind/host-reranker.yaml
./scripts/deploy-fast.sh --helm api worker      # values-local env + NetworkPolicy changed
kubectl --context kind-agentos exec -n agentos deploy/agentos-api -- python -c \
  "import httpx;print(httpx.get('http://host-reranker:8081/info').text[:120])"
```
Check: the KB admin panel can hold a DB override for `kb.rerank.backend` (DB beats env, R-23) —
if an earlier save set `vllm`, switch it to `tei` (or clear it) in Admin → KB settings.
After a chat turn: `agentos_kb_rerank_degraded_total` must not rise; `agentos_kb_rerank_seconds{backend="tei"}` should.

## Not done / follow-ups
- TECHDEBT TD-0709 row + spec §Tasks not edited (orchestrator owns them) — local no longer sends
  anything to the Marketplace; CI still uses it until card #2.
