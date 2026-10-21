# kb-v2-port S4: nginx 504s during the KB golden on kind (rules §13.3 diagnosis)

> Branch `feat/v3-kb-v2-port` · diagnosed 2026-10-22 while the seed-11 golden was still running (read-only on the
> cluster: get/describe/logs/exec-cat/py-spy `--nonblocking`; nothing restarted, patched or deployed) · no commit.

## TL;DR

The 504s do **not** come from the API's event loop or thread pool. Kind's CNI dataplane is dropping the
**first packet of new connections**. kindnetd enforces NetworkPolicy in userspace through NFQUEUE, and it runs
under kind's default limits of **cpu 100m and memory 50Mi**. During the run it was throttled in **73% of CFS
periods** and sat at its memory limit. The netlink queue overflowed (`recvmsg: no buffer space available`), so
SYNs and DNS datagrams that touch a policy-selected pod were lost. This is the same class as TD-0463 and
TD-0575, which so far were only "healed" by restarting kindnet. The fix is infra (see "Recommended change").

One latency regression that the port introduced *is* in code and is fixed here. The HTTP gateway resolved the
host **inline and outside the caller's timeout**. When DNS stalled, a rerank call with a 6 s timeout took
20 s or more.

## Groups (every error class found)

| # | Class | Count (seed 11) | Layer / root | Port-introduced? | Action |
|---|---|---|---|---|---|
| G1 | nginx `504 Gateway Time-out` at 15.0 s on `POST /api/kb/chat` | single_turn 49/259, multiturn 39/114, cold 46/257. nginx 6 h: 120×504 (116 kb/chat, 3 auth/login, **2 cowork-updates**) | **Infra, CNI.** The nginx upstream log shows `10.244.0.98:8000 ×3, 5.000/5.000/5.000, 504/504/504`, i.e. 3 tries × `proxy-connect-timeout` 5 s with the **TCP connect** failing. The 438 "upstream timed out … while connecting" errors are spread over api, cowork-updates (2 of 4 requests failed on an idle static pod) and edge-gateway. | No | Infra change below |
| G2 | API probes `/health` "context deadline exceeded" | 2 event types, repeated | Same as G1: kubelet → pod connects are dropped. `/health` measured from loopback inside the pod: 2–46 ms. | No | Infra |
| G3 | DNS `Temporary failure in name resolution` after **20.0 s** (api pod) | intermittent (reproduced 3/3 during a burst, then 0/60) | Same dataplane: UDP to CoreDNS dropped. CoreDNS logs are clean and there are no conntrack table-full events (2 366 / 262 144). | No | Infra |
| G4 | Outbound connect timeouts from the api pod to the H100 (`10.206.137.95:8090`) | `DecisionUnavailableError: … ConnectTimeout` ×55, `LLMUnavailableError … timed out` ×25, rerank `connection` ×21 | Same dataplane, egress side: the api pod is policy-selected. | No | Infra |
| G5 | Rerank latency tail: `getaddrinfo` stall inside the rerank call, beyond its 6 s budget | rerank `timeout` ×29, plus the p95 24.8 s / max 94 s tail | **Code: Tool/gateway.** `tools/http_gateway.fetch` called the blocking `ssrf_check_*` → `socket.getaddrinfo` inline. glibc retries about 5 s per query across the `ndots:5` search list, so a dropped packet costs 20 s, outside `httpx.Timeout(6)`. In v2 a51e47ba the same rerank used plain `httpx.Client`, where name resolution is inside the connect timeout. The port moved rerank onto the gateway, so this regression is **port-introduced**. As a latent issue it would also block the API's own event loop for any async route that awaits `fetch` (`_kb_upload`, `mcp_client_hub`). | **Yes** | **Fixed** (below) |
| G6 | `ai_audit: failed to record invocation`: `CheckViolation chk_ai_invocations_status` | 55 (every decision failure) | **Code: Observability, pre-existing on `ci`.** `ai/llm_decision.py:382/390/404` writes `status="error"`, but the v3 vocabulary (`migrations/_status_vocab.py:166`) allows only `success \| failure \| circuit_open`. As a result, decision-model failures are never audited. | No (unchanged since `0da0859`) | Out of scope. **Ledger it** (P2): map to `failure`, with a test against the CHECK |

Ruled out, with evidence:
- **Event-loop block / thread-pool exhaustion:** py-spy (×6) shows KB turns running in `asyncio.to_thread` workers and the loop idle. `/health` is fast from loopback.
- **Listen backlog:** in the pod's netns, `ListenOverflows=0` and `ListenDrops=0`, and the backlog sits at 0 under load.
- **API CPU throttling:** throttling exists (703 of 15 572 periods), but CFS throttling cannot stop the kernel from completing a handshake. It only adds a small amount of tail latency.
- **Conntrack table full:** no. There is a small `insert_failed`/`drop` count (about 2.3 k over 6 h), which is a symptom.
- **DB pool:** not involved (pool 10, parking turn connection).

Direct reproduction (while the golden ran):
- From **bff** (Node.js): connects to cowork-updates, edge-gateway and api were `T` for 18/18 tries each. Api recovered after about 25 s.
- From **api**: 50/150 connects to cowork-updates timed out in bursts. The node-external Service `host-reranker` was 60/60 OK.

## Root per layer

- **L1 infra (CNI): primary root of G1–G4.** Evidence:
  - `kube-system/kindnet-jtjmv`, image `kindnetd:v20251212-v0.29.0-alpha`, `cpu.max 10000 100000`
  - `cpu.stat`: `nr_throttled 26811 / nr_periods 36767`, `throttled_usec 7.59e9`, with 97% of CPU in system time (netlink/nfqueue)
  - `memory.current 51.9 MB` against a 50 Mi limit (`memory.events max 32661`)
  - kindnetd log: `Could not receive message … recvmsg: no buffer space available` repeating through the whole run, with 3 s gaps between its own trivial log lines

  NetworkPolicies exist for every app (`agentos-api` and others). Every new flow to or from these pods goes through the starved userspace verdict path. Established flows are unaffected, which is why traffic stalls in bursts rather than everything going down. Why it was not caught earlier: TD-0463 and TD-0575 treated this as a "kindnet stall" and healed it by restarting, which empties the queue and memory for a while. Nobody looked at kindnetd's cgroup.
- **L3 Tool gateway: G5** (fixed). **L3 Observability: G6** (ledger).

## Fix (G5): generic, at the gateway tier

`services/runtime/tools/http_gateway.py`
- New `_resolve_pinned(client, url, trusted, allow_public_http)`. It runs `ssrf_check_internal_url` or `ssrf_check_url` on a dedicated `ThreadPoolExecutor(max_workers=8, thread_name_prefix="http-gw-resolve")` under `asyncio.wait_for(…, timeout=client.timeout.connect)`.
- When the budget runs out it raises `ApiFetchError … from httpx.ConnectTimeout`. Every existing classifier (for example `rerank_adapters._classify`, which maps it to `"timeout"`) therefore sees exactly what plain httpx would have raised.
- **Why a dedicated pool, not `to_thread`:** `asyncio.run`, which the sync callers use as a bridge (`rerank_adapters._run_sync`), joins the loop's default executor on exit. That would wait out the hung lookup and undo the budget.
- The SSRF semantics are unchanged: same resolver, same vetting, same pinned IP.
- All `fetch` callers benefit: rerank/embedding wire, KB REST connector, document_fetch, api_fetch, MCP hub, `_kb_upload`.

Tests: `services/tests/test_http_gateway_resolve.py` (new, 3 tests):
1. A hung resolver fails within the connect budget, with `__cause__` set to `httpx.ConnectTimeout`.
2. Resolution does not freeze the awaiting loop (a ticker task keeps running).
3. The sync rerank bridge `post_model_json(timeout_s=0.2)` raises `reason="timeout"` in well under the 2 s hang.

Results:
- **Red when reverted:** with `HEAD:http_gateway.py` restored, 3/3 fail. With the fix, 3/3 pass (PG 5434, `-n 0`).
- **Regression:** all 27 test files that reference the gateway, rerank, api_fetch, document_fetch, MCP hub, `_kb_upload` or the REST connector: **592 passed, 1 skipped**.
- `ruff`: clean. `http_gateway.py` is 166 LOC.

Not deployed: the running golden must not be disturbed. Expected effect after `deploy-fast.sh api worker`: the rerank calls currently counted as `timeout` will degrade in about 6 s instead of 20 s or more. This fix does not remove any 504; only the infra change below does.

## Recommended change (not applied)

This is **not** a values-local change. The API's replicas, workers, CPU limit and DB pool are not the bottleneck. A second api replica would not help, because every replica sits behind the same starved dataplane.

1. **kindnet resources (the actual fix).** Make this an idempotent step in `infra/helm/bootstrap/install-all.sh`, after the cluster exists:
   ```bash
   kubectl --context kind-agentos -n kube-system patch ds kindnet --type=json -p='[
     {"op":"replace","path":"/spec/template/spec/containers/0/resources",
      "value":{"requests":{"cpu":"100m","memory":"64Mi"},"limits":{"memory":"256Mi"}}}]'
   kubectl --context kind-agentos -n kube-system rollout status ds/kindnet
   ```
   This removes the CPU limit (CFS throttling of an nfqueue consumer drops packets) and gives memory headroom. Verify with `cat /sys/fs/cgroup/cpu.stat` in the kindnet pod (`nr_throttled` ≈ 0), with no `no buffer space available` in its log, and with a golden at concurrency 3 meeting the infra-rate gate of 0.05. Kind recreates the ds only on `kind create cluster`, which is why it belongs in bootstrap.
2. If that is not enough, the alternative is a CNI with an in-kernel policy dataplane (Calico or Cilium). TD-0575 already mentions this.
3. Optional and secondary: give the rerank base URL a trailing dot (`host-reranker.agentos.svc.cluster.local.`) in `infra/helm/agentos-{api,worker}/values-local.yaml`. With `ndots:5`, today's name triggers up to 8 extra DNS queries per lookup (3 search suffixes × A+AAAA), and each one is a new UDP flow through the starved queue. It needs a check that the gateway's `allowed_hosts` and TEI accept the dotted host before you adopt it.

## For the orchestrator (ledger: I did not edit TECHDEBT/tracker/spec)

- **TD-0463 / TD-0575:** add the root cause (kindnetd 100m/50Mi + NFQUEUE netpol), and point both at the new bootstrap step instead of the heal-by-restart runbook.
- **New P2 (G6):** `llm_decision` audits `status="error"`, which the CHECK rejects. Map it to `failure`.
- **New P3:** the API pod runs an amd64 image under Rosetta (`py-spy`: `/run/rosetta/rosetta`), with in-process e5 embeddings at 1.6 GB RSS and a CPU limit of 1. This contributes to the latency tail and is unrelated to the 504s.
