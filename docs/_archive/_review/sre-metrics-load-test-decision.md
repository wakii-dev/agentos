# D15 Decision Proposal — SRE Metrics Load-Test Gate for Production Hardening Sign-Off

**Proposed:** 2026-05-18 18:30 +07
**Decision owner (to ratify):** SRE Lead + Technical Architect
**Status:** PROPOSED — awaiting SRE + TA sign-off
**Related:** D13 (CORS PROD_HOST), Production Hardening 100% implementation, master-timeline §5 action 5

## 1. Background

Production hardening implementation is 100% complete and verified at the code, render, and local-apply layers (commit chain `b67381d`/`8db87c8`/`baada99`/`acea595`/`d7367ac`; tests 20/20 PASS; render gate PASS with `PROD_HOST=agentops.frt.example.com`; local kind apply created HPA + PDB at `minReplicas=2`).

**The remaining gate is metrics-driven validation:** the local kind cluster does not expose `pods.metrics.k8s.io`, so the HPA reports CPU/memory utilisation as `<unknown>` and cannot validate threshold behaviour (CPU 70 %, memory 80 %, replica budget 2–5, PDB minAvailable 1) under realistic load.

Production go-live cannot be signed off until this gate is closed.

## 2. Options

### Option A — Run load-test on a metrics-enabled staging cluster (RECOMMENDED)

Stand up or reuse a staging cluster that mirrors production posture (Bitnami Postgres / Temporal / Keycloak / MinIO / OTel) **plus** `metrics-server` (or the approved managed metrics pipeline). Run the load-test there.

- **Effort:** ~2–3 days SRE work (cluster reuse) or 1 week (greenfield staging) + 1 day load-test execution + 1 day report.
- **Risk:** medium — staging behaviour may diverge from prod if node sizing / network topology differ.
- **Signal quality:** high — directly exercises the same Helm charts, autoscaling pipeline, and PDB logic that production will use.
- **Cost:** cluster compute for the test window only.

### Option B — Install `metrics-server` on the existing kind cluster and run a scaled-down load-test locally

Add `kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml` (with `--kubelet-insecure-tls` for kind) and run a smaller load-test against the local kind cluster.

- **Effort:** ~half a day SRE work.
- **Risk:** high — kind is single-node, lacks realistic node pressure, has no real ingress LB, and HPA scale-up will not be representative under co-tenancy.
- **Signal quality:** low/medium — confirms HPA *plumbing* responds to CPU/memory metrics, but cannot validate production-scale thresholds, scheduling, or PDB drain behaviour.
- **Cost:** none.

### Option C — Run load-test directly on production during a maintenance window

Provision tenant-isolated workloads on production, run a controlled load-test, then disable.

- **Effort:** low operationally, high coordination (security review, change window, rollback plan).
- **Risk:** very high — touches production traffic; PDB or HPA misconfiguration could cause user-visible disruption.
- **Signal quality:** very high — production-identical environment.
- **Cost:** maintenance window + on-call SRE + risk premium.

### Option D — Defer until first production rollout, monitor in soak

Skip the explicit load-test. Roll out to production with HPA/PDB enabled, monitor first day metrics, tune thresholds reactively.

- **Effort:** zero up-front.
- **Risk:** unacceptable — no signed evidence that thresholds are correct before users hit production. Violates `production-readiness-checklist.md §5 Capacity` and `§6 Backup/Rollback` "RTO/RPO" sign-off intent.
- **Signal quality:** none pre-rollout.
- **Cost:** potential incident cost if thresholds wrong.

## 3. Recommendation

**Option A — staging cluster with `metrics-server` + load-test.**

Rationale:

- Option A is the only one that produces **production-grade signal without production-grade risk**.
- Option B is acceptable as a *first-pass smoke* (does the HPA scale at all when metrics are present?) but is not sufficient evidence to sign off `production-readiness-checklist.md §5 Capacity`. SRE may run B as a sanity step before A.
- Option C is overweight for a first sign-off; reserve for re-validation after major capacity changes.
- Option D is rejected as it shifts risk onto end users.

## 4. Gate Criteria (acceptance for Option A)

The load-test must demonstrate, on the staging cluster, with `metrics-server` (or approved pipeline) returning real numbers:

| # | Criterion | Pass condition |
|---|---|---|
| LT1 | HPA reads CPU and memory metrics for `agentops-api` and `agentops-worker` | `kubectl top pod` returns numeric values; HPA `currentMetrics` non-`<unknown>` for ≥ 5 min |
| LT2 | Scale-up trigger | Sustained synthetic load drives API CPU > 70 % for ≥ 3 min → HPA scales replicas from 2 toward 5 within 90 s |
| LT3 | Scale-down trigger | After load removed, HPA scales back to `minReplicas=2` within the configured stabilisation window (≥ 5 min) without flapping |
| LT4 | Memory threshold respected | Memory utilisation > 80 % alone (without CPU pressure) is sufficient to trigger scale-up |
| LT5 | PDB respected during voluntary disruption | `kubectl drain` of a node hosting both replicas does not reduce ready replicas below `minAvailable=1`; rolling restart of the deployment respects the same |
| LT6 | Worker queue progress under load | Temporal `agentops-default` task queue does not develop unbounded backlog; worker scale tracks load |
| LT7 | Resource limits honoured | No pod OOMKilled or evicted at peak load; observed CPU/memory at peak ≤ 90 % of configured limits |
| LT8 | Latency SLO at peak | API `/healthz` p99 ≤ 500 ms; business endpoint (`/runs` create) p99 ≤ 2 s at sustained peak |

**Sign-off requires LT1–LT8 all PASS.** Any FAIL produces either (a) a threshold revision PR with re-run, or (b) a documented exception with TA + Security sign-off.

## 5. Load Profile

Suggested synthetic load (SRE may revise):

- **Phase 1 — warm-up (10 min):** 2 RPS to `/healthz` + 0.5 RPS to `/runs` create with sample workflow.
- **Phase 2 — ramp (15 min):** linearly ramp `/runs` create from 0.5 RPS to 10 RPS; concurrent `/runs/{id}` polling at 5 × creation rate.
- **Phase 3 — sustained peak (30 min):** hold 10 RPS create + 50 RPS poll + 1 large upload / minute.
- **Phase 4 — disruption (10 min):** during Phase 3, drain one node, then re-cordon, observe PDB.
- **Phase 5 — cooldown (15 min):** drop to baseline, observe scale-down.

Tool of choice: `k6` (preferred for HTTP + scripted scenarios) or `vegeta`. Scenario script lives at `scripts/load/sre-prod-hardening.k6.js` (to be created by SRE).

## 6. Out of Scope (this gate)

- Live portal egress (CQT / BI / e-invoice) — covered separately by Sprint 2 Live exit.
- Database migration sizing — covered by D14 Postgres gate.
- Long-soak (24h+) — defer to first prod rollout monitoring window.

## 7. Decision Owners and Sign-off

| Role | Sign-off scope | Required |
|---|---|---|
| SRE Lead | Option choice, gate criteria, load profile, execution | Yes |
| Technical Architect | Threshold values (CPU 70 / mem 80 / 2–5 replicas / PDB 1), latency SLO | Yes |
| Security | Confirms staging cluster isolation, no production data | Yes |
| Product Owner | Acknowledge scale-down stabilisation window UX impact | Acknowledgement |

## 8. Action Once Ratified

1. SRE provisions / reuses staging cluster with `metrics-server` (target: this week).
2. SRE writes `scripts/load/sre-prod-hardening.k6.js` per Section 5 profile.
3. SRE runs LT1–LT8, captures evidence into `docs/verification/sre-load-test-evidence.md` (output of `kubectl top`, HPA `describe`, PDB `describe`, k6 summary, latency CDF).
4. Update `docs/plans/_archive/pm/pm-action-board.html` item 4: strike through "SRE load-test pending" → DONE with commit hash.
5. Update `docs/deployment/production-readiness-checklist.md §5 Capacity` row to Pass with SRE signature + date.
6. Replace TBD threshold comment in `infra/helm/agentops-{api,worker}/values.yaml` with reference to evidence doc.

## 9. Decision Log

- 2026-05-18 18:30 — proposed by Senior PM + platform architect reviewer (this memo).
- _____ — ratified / revised by SRE Lead + Technical Architect.
