# KB reranker — `env.ci` fix (kb-learning-loop R-6 / R-7)

**Audience:** DevOps (owner of `ci-configuration/bo/<service>.git`, file `env.ci`).
**Why:** on CI the KB reranker has been failing on every chat turn. The chatbot still
answers, but it uses the unreranked order, so it more often quotes the wrong document.
The log line is `kb rerank degraded … keeping RRF order`.

## Root cause (measured 2026-10-29)

| Key | Current CI value | Problem |
|---|---|---|
| `AGENTOS_RERANK_BACKEND` | `vllm` | The H100 rerank gateway speaks the **TEI** wire (`{"query","texts":[…]}`), not the vLLM wire (`{"documents":[…]}` returns 422). |
| `AGENTOS_RERANK_BASE_URL` | `http://<h100-gateway>:8090/rerank` | The adapter appends `/rerank` itself, so the call goes to `…/rerank/rerank` and gets a 404. |
| `AGENTOS_RERANK_MODEL` | `BAAI/bge-reranker-v2-m3` | Correct. The gateway hosts several models and needs the full id with its org prefix. A missing model returns 400, and an unknown id returns 404. |

After this release, a base URL that ends in `/rerank` is refused at configuration time.
The tier stays off for that pod and the health card shows `misconfigured / config`. The
code does not quietly rewrite the URL.

## What to set (BOTH services: `api` and `worker`)

Retrieval runs in the API pod (chat turns) and in the worker (jobs and the nightly
replay). Change the same three keys in **both** `env.ci` files:

```dotenv
AGENTOS_RERANK_BACKEND=tei
AGENTOS_RERANK_BASE_URL=http://<h100-gateway>:8090
AGENTOS_RERANK_MODEL=BAAI/bge-reranker-v2-m3
```

- Use the base URL **without** `/rerank`: the server root, or a path prefix if the
  gateway has one.
- Keep `AGENTOS_RERANK_TIMEOUT_S`, `AGENTOS_RERANK_TOP_K` and
  `AGENTOS_RERANK_MAX_DOC_CHARS` as they are.
- Do not set `AGENTOS_RERANK_API_KEY` for the TEI backend. It is never sent there.
- The values can also be overridden in the Portal KB settings (`kb.rerank.backend`,
  `kb.rerank.model`). If someone set one there, it beats `env.ci`, so check the
  settings page as well.
- Rules §5.10: `env.ci` is the source of truth. A `kubectl set env` without the matching
  `env.ci` commit is lost on the next redeploy. The pipeline can also render direct `env:`
  literals on the Deployment, and those beat the ConfigMap.

## How to verify (after the pipeline redeploys api + worker)

1. **Pod environment, for each of the api and worker pods:**
   `kubectl exec <pod> -- sh -c 'echo $AGENTOS_RERANK_BACKEND $AGENTOS_RERANK_BASE_URL $AGENTOS_RERANK_MODEL'`
   Expected: `tei http://<h100-gateway>:8090 BAAI/bge-reranker-v2-m3`, with no `/rerank`
   at the end.
2. **Health (Dashboard AI, or the API directly as a `kb.admin` user):**
   `GET /api/kb/quality/health?refresh=true`. Expected: top-level `"status": "ok"`, and
   the `rerank` component with `"status": "ok"`, `"backend": "tei"`,
   `"model": "BAAI/bge-reranker-v2-m3"`. If the status is `misconfigured`, the `reason`
   field says why:
   - `config`: missing base URL, or a base URL that ends in `/rerank`.
   - `http_404`: wrong path, or a model id the gateway does not serve.
   - `http_400`: no model was sent.
   - `http_422`: wrong wire shape, i.e. still `vllm`.
3. **Metrics (Prometheus, `/metrics` of the api pod):**
   - `agentos_kb_rerank_degraded_total{reason="endpoint"}` stays **flat** while people chat.
   - `agentos_kb_rerank_total{backend="tei"}` **increases**.
   - `agentos_kb_component_healthy{component="rerank"}` is `1`.
4. **Logs:** no new `kb rerank degraded` and no `kb rerank DISABLED by config fault` lines.

## Alerting (suggested)

Alert when `agentos_kb_component_healthy{component=~"rerank|embedding"} == 0` for 5 minutes.
The gauge is updated by every chat turn that reaches the reranker. When the health
endpoint is read, the pod also runs one fixed probe if its last observation is older
than 60 s (`PROBE_TTL_S`). The probe sends a fixed test string, never user text. A pod
that has had no turns and no health reads has no value yet.
