# kb-v2-port — S0 · T-4 / T-4b / T-5 done

> Spec `docs/specs/kb-v2-port.html` (T-4, T-4b, T-5; R-5, R-6, R-7, R-31, R-32) · orchestrator `docs/_handoff/kb-v2-port.md` · 2026-10-21 · not committed, not deployed

## Files changed
| File | Change |
|---|---|
| `infra/helm/vllm/values-guard.yaml` | `gpuMemoryUtilization` 0.90 → **0.45**; header/nodeSelector comments now describe card #2 sharing (no MIG) |
| `infra/helm/vllm/values-reranker.yaml` | **new** — `BAAI/bge-reranker-v2-m3` rev `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`, 0.08, `--runner pooling`, ctx 2048, seqs 64, no quantization, no HF token, PVC 10Gi |
| `infra/helm/vllm/values-embedding-bge-m3.yaml` | **new** — `BAAI/bge-m3` rev `5617a9f61b028005a4858fdac845db406aefb181`, 0.08, pooling, seqs 32 (phase 2) |
| `infra/helm/vllm/values-embedding-qwen3-0-6b.yaml` | **new** — `Qwen/Qwen3-Embedding-0.6B` rev `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3`, 0.08, pooling, seqs 32 (phase 2) |
| `infra/helm/agentos-{api,worker}/values-local.yaml` | commented placeholders only: `AGENTOS_RERANK_{BACKEND,BASE_URL,MODEL}` (+ `_API_KEY` → secret.yaml), `AGENTOS_EMBEDDING_{BACKEND,BASE_URL}` (+ `_API_KEY`) |
| `docs/devops-deployment/agentos-v3-environment.md` | §5 head, 5.1, 5.2 (card #1), **5.3 rewritten** (card #2 budget table, phases, sequential boot, compute sharing, no-MIG), 5.5 (card #2 label + device-plugin sharing, PVC), 5.6 (rerank/embedding vars), 5.7 (card #2 gate), checklist C, OQ #5 reopened for DevOps, OQ #15, 12.2 #1 |
| `docs/devops-deployment/agentos-v3-environment.html` | same as MD in §8 + **Sơ đồ 3 redrawn** (memory bar 0.45/0.08×3/headroom, 4 vLLM boxes, boot order strip) + Sơ đồ 1 GPU zone + header tag + §1 table |
| `docs/roadmap/decisions/0074…0081-*.md` | **new** — v2 0067, 0068, 0070–0075 ported: v2 body verbatim, ADR refs renumbered (0067→0074 … 0075→0081; v2 0069 → "v2 ADR-0069"), env/metric/ns/path renames; a "v3 port notes" block with "Ported from v2 ADR-00xx (`frt-aix-bo` @ `a51e47ba`)" and the §Design-9 delta |
| `docs/roadmap/decisions/0082-kb-convergence-v3-only-kb.md` | **new** — v3 only KB + freeze/cutover, card #2 multi-process layout, embedding bake-off rule, numbering |

## Contracts / shapes
- Release = Service names: `agentos-vllm-reranker` (`/v1/rerank`, Cohere-compatible), `agentos-vllm-embedding-bge-m3`, `agentos-vllm-embedding-qwen3-0-6b` (`/v1/embeddings`), port 8000, ns `agentos-infra`.
- Env names: `AGENTOS_RERANK_*` match T-3's diff (`BACKEND, BASE_URL, MODEL, API_KEY, TOP_K, TIMEOUT_S, MAX_DOC_CHARS`). **`AGENTOS_EMBEDDING_BASE_URL` / `_API_KEY` are proposed**, not declared by T-3 → T-8 must declare (or rename in both values-local files + env doc §5.6/§8.6).
- Card #2 budget: guard 0.45 + reranker 0.08 + 2 × embedding 0.08 = **0.69** (phase 1 = 0.53). Estimates.

## Gates (run)
- `helm template` on `infra/helm/vllm` with each of values-guard / reranker / embedding-bge-m3 / embedding-qwen3-0-6b → 5 objects each, args checked (`--gpu-memory-utilization`, `--runner pooling`, `--revision`, `--no-enable-prefix-caching`, no `--quantization`); `helm lint` OK.
- `helm template` agentos-api / agentos-worker with values-local (+ dummy DSN) → render OK.
- HTML: `python3 -I` `html.parser` → 0 tag mismatches; all 3 SVGs parse as XML; headless render of Sơ đồ 3 reviewed by a sub-agent, then the arrow/label overlap fixed (not re-rendered).
- `grep "mỗi card đúng 1 model"` → 0 in MD and HTML.
- `scripts/secret-scan.sh` on all touched files → CLEAN (2 INFO placeholders that were already there).
- ADR numbers re-checked: 0073 is used by wt-mcp, 0072 by main checkout; 0074–0082 free in all three.

## Freshness
- vLLM (Context7 `/vllm-project/vllm`): `--runner pooling`, `/v1/rerank`, `/v1/embeddings`, `--revision`, `--gpu-memory-utilization` confirmed. Whether `gpu_memory_utilization` is a fraction of the whole card per instance is **from memory, unverified** in the docs I got. The chart image tag stays `v0.26.0`; spec says `pip index` 0.32.0, not changed (out of T-4 scope).
- HF revisions from the HF API (2026-10-21). The `multilingual-e5-base` SHA matches `infra/docker/api.Dockerfile`. bge-m3 size and 1024-d are **unverified** (safetensors total missing).

## Findings for the orchestrator (ledger is single-writer)
1. **P1 infra:** with `nvidia.com/gpu: 1` per pod, the default device plugin gives card #2 to **one** pod. Card #2 needs device-plugin **time-slicing or MPS** on its node, which reopens env-doc OQ #5 for DevOps. This is written into the docs and ADR-0082 but not decided.
2. **P2:** the CI H100 endpoint (`10.206.137.95:8090`) serves only the two chat models; reranker/embedding there is DevOps work, so R-31 "kind uses the CI endpoints" is blocked until then.
3. **P3:** the node label `agentos.fpt/gpu-card` in the comments is an example; DevOps picks the real name.
4. **P3:** the spec's §Design-4 budget (0.55/0.12/0.10) and §Tasks T-5 text (0073–0081) are stale vs the B/orchestrator numbers (0.45/0.08/0.08, 0074–0082). Spec owner should sync.
5. No ADR index file exists to "reserve" the range (OQ-5); the files themselves now hold 0074–0082.
