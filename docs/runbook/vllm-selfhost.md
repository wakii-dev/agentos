# Runbook — vLLM self-host serving (ADR-0057 / TD-0306)

> **Status: PREPARED, not deployed.** There is no GPU in this repo's dev loop, so the
> chart + overlays here are verified by `helm lint` / `helm template` only. Every runtime
> number below (cold-start time, VRAM split, max concurrent seqs, p95, throughput) is an
> **ESTIMATE to be measured on the GPU** at deploy time via the acceptance gate (§6).
>
> **Owner:** `KhoiPD@fpt.com` · **Chart:** `infra/helm/vllm` · **Related:** ADR-0057,
> spec `docs/specs/llm-cache-and-serving.html` (R-9…R-13, T-8), TD-0306, TD-0307, TD-0301.

The platform runs every `light`/`standard`/`vision`/`guard` LLM tier on a **self-hosted
open-weight model** so sensitive HR/finance text never leaves the company (ADR-0057). This
runbook stands up two in-cluster **vLLM** OpenAI-compatible endpoints on the company GPU and
points the API + worker at them with a config-only change (no code change).

---

## 1. Topology

```
ns ho-agentops                         ns ho-agentops-infra (GPU nodes)
┌───────────────┐                      ┌──────────────────────────────────────┐
│ agentops-api  │ ──LLM_BASE_URL_*──▶  │ agentops-vllm-composer  (Gemma 4       │
│ agentops-     │   /v1 (openai_compat)│   26B-A4B, FP8)  :8000  light/std/vis  │
│   worker      │ ──LLM_BASE_URL_GUARD▶│ agentops-vllm-guard     (Gemma 4 E4B)  │
└───────────────┘                      │   :8000  guard tier                    │
                                       └──────────────────────────────────────┘
```

- **One chart, two releases.** `infra/helm/vllm` is role-agnostic; `values-composer.yaml`
  and `values-guard.yaml` select the role. The **release name = the Service name** the
  api/worker point at.
- **Why two releases (R-13 / ADR-0057 OQ-5):** keep guard QPS off the composer's latency.
  Each is a separate Deployment + GPU request; guard (E4B) fits a MIG slice / small GPU.
- **Namespace:** both live in `ho-agentops-infra` (the GPU node pool). The api and worker
  NetworkPolicies already allow egress to `ho-agentops-infra`, so no app-side NP change is
  needed; the vLLM NetworkPolicy restricts **ingress** to `agentops-api` + `agentops-worker`
  pods only (verified against `infra/helm/agentops-{api,worker}/templates/networkpolicy.yaml`).

---

## 2. vLLM flags — Context7-verified (2026-10-11)

Verified against Context7 `/websites/vllm_ai_en_stable` (`docs.vllm.ai/en/stable`). The chart
maps each `serving.*` value to the flag in this table.

| Flag (chart value) | Status | Source |
|---|---|---|
| `--quantization fp8` (`serving.quantization`) — online dynamic per-tensor FP8 of a bf16 ckpt | ✅ verified | `/features/quantization/online` |
| `--kv-cache-dtype fp8` (`serving.kvCacheDtype`) — per-tensor or per-head FP8 KV; **per-head needs FlashAttention + llm-compressor**; per-tensor may need `--calculate-kv-scales` | ✅ verified | `/features/quantization/quantized_kvcache` |
| `--gpu-memory-utilization` (`serving.gpuMemoryUtilization`) | ✅ verified | `/features/quantization/inc` |
| `--max-model-len` (`serving.maxModelLen`) | ✅ verified | `/features/quantization/inc` |
| `--max-num-seqs` (`serving.maxNumSeqs`) — continuous-batching width (R-12) | ✅ verified (continuous batching is a core vLLM feature) | engine args |
| `--tensor-parallel-size` + `--distributed-executor-backend ray` (`serving.tensorParallelSize`) | ✅ verified | `/serving/parallelism_scaling` |
| prefix caching / APC (`serving.enablePrefixCaching`); hash algo `--prefix-caching-hash-algo {sha256,sha256_cbor,xxhash,xxhash_cbor}` | ✅ APC verified; **enabled by default in the V1 engine** (chart sets `--enable-prefix-caching` explicitly) | `/design/prefix_caching` |
| `/health` → **200 healthy / 503 engine dead** (probes) | ✅ verified | `/api/.../serve/instrumentator/health` |
| `/metrics` (Prometheus) + `/ping` | ✅ verified | `/examples/features/logging_configuration` |
| `--api-key` bearer / env `VLLM_API_KEY` (`apiKey.*`) | ✅ `--api-key` verified; `VLLM_API_KEY` env is the standard non-arg form | `/serving/online_serving/openai_compatible_server` |
| default port **8000**, base path **`/v1`** | ✅ verified | `/getting_started/quickstart` |
| Docker image `vllm/vllm-openai:<tag>` (NVIDIA) / `vllm/vllm-openai-rocm:<tag>` (AMD); `HF_TOKEN` env for gated models | ✅ verified | `/deployment/docker` |
| speculative decoding `--speculative-config '{"method":"mtp","num_speculative_tokens":N}'` (also `ngram`/`eagle`/`eagle3`/`draft_model`); MTP pulls the draft from the target model + aligns quantization | ✅ **mechanism verified** | `/features/speculative_decoding`, `/api/vllm/config/speculative` |
| `--reasoning-parser <name>` + server/request `chat_template_kwargs` (`enable_thinking`) | ✅ mechanism verified | `/api/.../parser/responses_parser`, `/api/.../engine/serving` |
| latest **stable docs snapshot = v0.26.0** (Context7 indexed) | ✅ snapshot; ⚠️ **confirm the exact Docker Hub tag at deploy** | `resolve-library-id` |

**⚠️ UNVERIFIED (model-specific — confirm against the Gemma 4 model card before enabling):**

- **Gemma 4 MTP support (R-11).** The vLLM `method: "mtp"` mechanism is verified, but whether
  the Gemma 4 26B-A4B checkpoint ships MTP weights is model-specific and could not be verified
  here. `serving.speculativeConfig` is **empty (OFF)** by default. Enable only after the model
  card confirms it, then measure acceptance rate + Δp95 (R-11 says auto-off on regression).
- **Reasoning-parser name for Gemma 4.** `serving.reasoningParser` is **empty** by default.
  Thinking is turned **off** by the api/worker via `LLM_EXTRA_BODY_<TIER>={"reasoning_effort":"none"}`
  (ADR-0057 §2 — maps to vLLM `enable_thinking=false`), so a parser is normally unnecessary for KB.
- **FP8 KV cache for Gemma 4.** `--quantization fp8` (weights) is the R-10 baseline and is ON
  for composer. `--kv-cache-dtype fp8` is left `auto` by default; turn it on as a measured
  optimization (more concurrent seqs) and re-run the golden gate.

---

## 3. Sizing — H100 80GB vs B200 (ESTIMATES, measure on GPU)

**Weights (ADR-0057):** Gemma 4 26B-A4B ≈ **26 GB FP8** (W8) / **52 GB bf16**. Guard E4B is a
few GB in bf16.

**VRAM split per GPU:** `usable = VRAM_total × gpu-memory-utilization`; `KV_budget = usable −
weights − overhead` (CUDA graphs + activations, ≈ 4–8 GB).

| GPU | VRAM | usable @0.90 | composer FP8 weights | KV budget (est.) |
|---|---|---|---|---|
| **H100 80GB HBM3** | 80 GB | ~72 GB | ~26 GB | **~40 GB** (bf16 KV) |
| **B200 (HBM3e)** | ~180–192 GB | ~162–172 GB | ~26 GB (FP8) or ~52 GB (bf16) | **~130–140 GB** (FP8) / ~110 GB (bf16) |

**KV cache per token (formula):**
```
kv_bytes_per_token = 2 (K,V) × num_hidden_layers × num_kv_heads × head_dim × kv_dtype_bytes
```
`num_hidden_layers / num_kv_heads / head_dim` come from the model `config.json` — **unknown for
this hypothetical model**, so the per-token figure below is illustrative only.

**Worked ESTIMATE** (assumed arch: 48 layers, 8 KV heads (GQA), head_dim 128, bf16 KV =
2 B) → `2×48×8×128×2 ≈ 192 KB/token` (≈ 96 KB/token at fp8 KV). Real KB turns measured in
`ai_invocations` average **~1,474 in / ~104 out ≈ 1.6k tokens** (spec §Context):

| Scenario | KV/seq (est.) | H100 (~40 GB KV) | B200 (~140 GB KV) |
|---|---|---|---|
| short KB turn (~1.6k tok) | ~0.3 GB | **~130 concurrent (est.)** | **~450 concurrent (est.)** |
| full 32k context | ~6 GB | ~6–7 concurrent (est.) | ~22 concurrent (est.) |

→ For KB's short turns `maxNumSeqs: 64` (composer) is a **scheduler cap**, not the memory
limit. **Ground truth:** vLLM prints the real KV size at startup —
`GPU KV cache size: … tokens` / `Maximum concurrency for … tokens per request: …x` /
`# GPU blocks: N` (block = 16 tokens). **Use those logged numbers, not this table.** Then set
`maxNumSeqs` + `gpuMemoryUtilization` from the load test (§6).

**Guard (E4B):** tiny KV (short prompts, `max_tokens=32`), so a **MIG slice (e.g. 1g.10gb)** or
a small GPU is enough — do not burn a full H100 on guard. `maxNumSeqs: 128` with short
completions.

**"Is a bigger model/GPU worth it?" (ADR-0057 §4, spec R-17):** decide by **measurement**, not
feeling — fill the decision table per config `(model × GPU × FP8/bf16)` with
`(verdict_accuracy, key_fact_recall, verify_failed, p95, $/1000)` from the golden gate + load
test, and only move up when ΔQuality clears the ΔCost/Δlatency bar.

---

## 4. Install

**Prereqs (DevOps):** GPU node pool labeled + tainted; NVIDIA device plugin installed
(`nvidia.com/gpu` schedulable); a GPU-capable StorageClass for the model-cache PVC;
`RuntimeClass nvidia` if the cluster requires it (`--set runtimeClassName=nvidia`); the
Prometheus Operator CRD if you enable `serviceMonitor`.

```bash
# 1) HF token for the gated Gemma weights — an EXISTING secret the chart references
#    (the chart never templates a Secret). Create once per namespace:
kubectl -n ho-agentops-infra create secret generic vllm-hf-token \
  --from-literal=token="$HF_TOKEN"

# 2) Composer (Gemma 4 26B-A4B FP8). Fill the GPU node pool + StorageClass per cluster.
helm install agentops-vllm-composer infra/helm/vllm -n ho-agentops-infra \
  -f infra/helm/vllm/values-composer.yaml \
  --set persistence.storageClass="<gpu-storageclass>" \
  --set-json 'nodeSelector={"nvidia.com/gpu.product":"NVIDIA-H100-80GB-HBM3"}' \
  --set-json 'tolerations=[{"key":"nvidia.com/gpu","operator":"Exists","effect":"NoSchedule"}]'

# 3) Guard (Gemma 4 E4B) — a MIG slice is enough.
helm install agentops-vllm-guard infra/helm/vllm -n ho-agentops-infra \
  -f infra/helm/vllm/values-guard.yaml \
  --set persistence.storageClass="<gpu-storageclass>" \
  --set-json 'nodeSelector={"nvidia.com/gpu.product":"NVIDIA-H100-80GB-HBM3-MIG-1g.10gb"}' \
  --set-json 'tolerations=[{"key":"nvidia.com/gpu","operator":"Exists","effect":"NoSchedule"}]'
```

> First boot downloads tens of GB from HF + loads to VRAM — the **startup probe budget is
> 20 min** (`probes.startup`, 120×10s). The pod stays `0/1` (not restarted) until `/health`
> returns 200.

**Verify (per vLLM endpoint):**
```bash
kubectl -n ho-agentops-infra get pods -l app=agentops-vllm-composer         # Running, 1/1
kubectl -n ho-agentops-infra logs deploy/agentops-vllm-composer | \
  grep -iE "GPU KV cache size|Maximum concurrency|# GPU blocks|Started server"   # real KV sizing
kubectl -n ho-agentops-infra port-forward svc/agentops-vllm-composer 8000:8000 &
curl -s -o /dev/null -w '%{http_code}\n' localhost:8000/health                 # 200
curl -s localhost:8000/v1/models | jq -r '.data[].id'                          # google/gemma-4-26B-A4B-it
curl -s localhost:8000/metrics | grep -c vllm                                  # Prometheus metrics present
curl -s localhost:8000/v1/chat/completions -H 'content-type: application/json' \
  -d '{"model":"google/gemma-4-26B-A4B-it","messages":[{"role":"user","content":"ping"}],"max_tokens":8}' | jq .
```

**Enable metrics scraping (optional):** set `serviceMonitor.enabled=true` **and**
`networkPolicy.monitoring.enabled=true` (+ `.namespace`/`.podLabels`) together — vLLM serves
`/metrics` on the inference port, so the scrape source must be allowed through the NetworkPolicy.

---

## 5. Point the API + worker at vLLM — env.ci keys (TD-0307)

The chart defaults ship **no** `light/standard/vision/guard` tier (TD-0301), so an unset
cluster falls back to the **code default (Anthropic)** — safe, but not self-host. Flip to
vLLM by setting these keys. **The CI/prod source of truth is DevOps `env.ci`** (deploy.md §12),
**not** the repo chart values — `infra/helm/agentops-{api,worker}/values-prod-selfhost.example.yaml`
document the exact keys; mirror them into `env.ci`.

**Set on BOTH `ho-agentops-api` AND `ho-agentops-worker` `env.ci` (same change window):**

```ini
# light / standard / vision → composer
LLM_PROVIDER_LIGHT=openai_compat
LLM_BASE_URL_LIGHT=http://agentops-vllm-composer.ho-agentops-infra.svc.cluster.local:8000/v1
LLM_MODEL_LIGHT=google/gemma-4-26B-A4B-it
LLM_EXTRA_BODY_LIGHT={"reasoning_effort":"none"}
LLM_PROVIDER_STANDARD=openai_compat
LLM_BASE_URL_STANDARD=http://agentops-vllm-composer.ho-agentops-infra.svc.cluster.local:8000/v1
LLM_MODEL_STANDARD=google/gemma-4-26B-A4B-it
LLM_EXTRA_BODY_STANDARD={"reasoning_effort":"none"}
LLM_PROVIDER_VISION=openai_compat
LLM_BASE_URL_VISION=http://agentops-vllm-composer.ho-agentops-infra.svc.cluster.local:8000/v1
LLM_MODEL_VISION=google/gemma-4-26B-A4B-it
LLM_IMAGE_MODE_VISION=url
LLM_EXTRA_BODY_VISION={"reasoning_effort":"none"}
# guard → guard  (guard tier has NO default base_url: unset = fail-loud, rules §4.5)
LLM_PROVIDER_GUARD=openai_compat
LLM_BASE_URL_GUARD=http://agentops-vllm-guard.ho-agentops-infra.svc.cluster.local:8000/v1
LLM_MODEL_GUARD=google/gemma-4-E4B-it
LLM_EXTRA_BODY_GUARD={"reasoning_effort":"none"}
```

If a vLLM endpoint requires auth (`vllm` chart `apiKey.enabled=true`), the matching
`LLM_API_KEY_<TIER>` is a **credential** → Vault `kv/agentops/llm` (property `api_key_<tier>`)
via each chart's ExternalSecret, **never** `env.ci`/ConfigMap (secrets-architecture.md §10).

**Rules (TD-0307 / deploy.md §12):**
1. Change **api and worker together** — the worker imports the same LLM config (scoring,
   agents, guard surfaces).
2. A `kubectl set env`/`patch` on the cluster is **ephemeral** — it is reverted on redeploy
   unless mirrored into `env.ci`.
3. Verify the pod env in 3 layers: ConfigMap `.data`, any direct-env override on the
   Deployment, and the live pod env:
   ```bash
   kubectl -n ho-agentops exec deploy/agentops-api -- sh -c 'echo $LLM_BASE_URL_STANDARD'
   kubectl -n ho-agentops exec deploy/agentops-worker -- sh -c 'echo $LLM_BASE_URL_GUARD'
   ```
4. `heavy` stays Anthropic on purpose (ADR-0057 §6) — do **not** unset it.

---

## 6. Acceptance gate (ADR-0057 Rollout §3)

Do **not** cut prod traffic to vLLM until the golden gate passes **on the vLLM endpoint through
the real ingress** (rules §7.1 — a `uvicorn`/`pytest`/`TestClient` run bypasses ingress/SSE/auth
= false-pass). No paid external API in the eval (ADR-0057).

```bash
# Golden full on the vLLM endpoint (real model, real retrieval + verifier through ingress):
python -m services.runtime.ai.eval.kb_golden_run \
  --limit <N> --sample-seed <S> --concurrency <C> --max-cost-usd <X> --out <run_dir>
python -m services.runtime.ai.eval.kb_golden_score \
  --golden <conversations.jsonl> --run <run_dir> --judge --judge-sample 40
python -m services.runtime.ai.eval.kb_golden_report --run <run_dir>
# Compare against the prior (ollama/Anthropic) run so a regression is visible:
python -m services.runtime.ai.eval.kb_golden_report --compare <run_prev> <run_vllm>

# Load test (spec R-16 / T-9): ramp concurrency through the ingress, find the saturation point.
python -m services.runtime.ai.eval.kb_load_test --help      # ramp 1→N, --duration-s, concurrency levels
python -m services.runtime.ai.eval.kb_load_test_report --run <load_run_dir>   # p50/p95/throughput ↔ concurrency
```

**Pass criteria (ADR-0057):** verdict accuracy ≥ the ADR number (fair-compare ≈ **91.4%**,
±1 point) · **0 leak** · **100% citations** · guard bake-off still meets R-7 (recall/false-block
thresholds, see `kb_bakeoff`) · load-test p95 within target and composer p95 stable while guard
QPS rises (R-13 isolation). **A (Approver) signs** before the cutover.

---

## 7. Rollback

**Fast (revert the tier flip, no vLLM teardown):** remove/blank the `LLM_*_{LIGHT,STANDARD,
VISION,GUARD}` keys in `env.ci` for api **and** worker → the code default (Anthropic) resumes →
redeploy. Or roll the Deployment back:
```bash
kubectl -n ho-agentops rollout undo deployment/agentops-api
kubectl -n ho-agentops rollout undo deployment/agentops-worker
```
> Caveat: reverting to Anthropic means sensitive text leaves the company again (ADR-0057) — a
> deliberate, documented fallback, not the steady state.

**vLLM itself:**
```bash
kubectl -n ho-agentops-infra scale deploy/agentops-vllm-composer --replicas=0   # free the GPU
helm uninstall agentops-vllm-composer -n ho-agentops-infra                      # full removal
helm uninstall agentops-vllm-guard    -n ho-agentops-infra
```
The model-cache PVC is retained by default (re-install reuses it; delete it manually to reclaim
storage).

---

## 8. Security notes

- The vLLM endpoint is **unauthenticated** unless `apiKey.enabled` — the NetworkPolicy
  (ingress from `agentops-api`/`agentops-worker` only) is the access control. Do **not** expose
  it via ingress. If you need bearer auth, set `apiKey.*` (existing secret) and the matching
  `LLM_API_KEY_<TIER>` on the api/worker secret.
- Egress stays default-allow (NetworkPolicy is Ingress-only) so vLLM can pull from HF on first
  boot. On a locked-down cluster, allow egress to the HF mirror only, or pre-seed the model PVC.
- `AGENTOPS_DEV_AUTH` is unrelated to vLLM but must stay `0` on any shared cluster (deploy.md §5.8).

---

## 9. Verification done in this prep (no GPU)

```bash
helm lint infra/helm/vllm                                                              # 0 failed
helm template agentops-vllm-composer infra/helm/vllm -f infra/helm/vllm/values-composer.yaml   # renders
helm template agentops-vllm-guard    infra/helm/vllm -f infra/helm/vllm/values-guard.yaml      # renders
```
Rendered checks: `nvidia.com/gpu: 1` in both requests+limits · `--quantization fp8` +
`--enable-prefix-caching` + `--max-model-len`/`--max-num-seqs`/`--gpu-memory-utilization` args ·
`HF_TOKEN` from secret `vllm-hf-token` · `/health` startup+readiness+liveness probes · model-cache
PVC · NetworkPolicy ingress limited to `agentops-api`/`agentops-worker`. The api/worker overlays
deep-merge their tier keys into the ConfigMap (heavy stays Anthropic).
