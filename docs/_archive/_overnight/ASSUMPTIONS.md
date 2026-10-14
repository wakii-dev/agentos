# Overnight Run — Assumptions & Defaults

Date: 2026-05-17 → 2026-05-18 overnight
Orchestrator: Kiro autonomous PM-delegate
Human PM (Phạm Đăng Khôi) asleep until ~07:00 Asia/Ho_Chi_Minh.

This file documents every assumption / default chosen during the overnight
run when no human reply is available. PM should review the morning after
and either confirm or override.

## Process assumptions

1. **Sub-agent execution model.** The available `subagent` tool only
   supports `mode=blocking` (parallel DAG, single round-trip). The
   orchestrator therefore spawns all 11 tracks as parallel stages within
   a single DAG invocation rather than staggering with 25-minute polls.
   Net effect: tracks run concurrently and the orchestrator does
   wrap-up after they all finish. No cadence-based status polling is
   used — sub-agents still write `track-N-*-status.md` for the morning
   report.

2. **Push policy.** To avoid push-race conflicts across 11 parallel
   tracks all touching `main`, sub-agents are instructed to **commit
   locally only**. The orchestrator performs a single consolidated
   `git push` during wrap-up. If 403 is hit, commits stay local and
   PM rebases manually next morning (per the prompt directive).

3. **Pre-existing uncommitted changes** (`.agentops/dev.db`,
   `services/api/app.py`, `services/runtime/activities/live_fetch.py`,
   `services/runtime/browser_session.py`, `services/runtime/browser_worker.py`,
   `services/domain/tax_reconciliation/bi_client.py`, helm/browser
   deployment files, `services/tests/test_browser_worker_evidence.py`)
   are **left untouched**. They are PM Action Board item #1 and must be
   committed by the human Platform Eng. The overnight run will not
   sweep them into commits via `git add .`. Sub-agents use targeted
   `git add <files>` only.

4. **`.agentops/dev.db` and any sample data marked ".env" or
   "credentials" are never committed** (hard rule #6).

5. **Template directory.** Existing `services/api/config.py` defines
   `TEMPLATE_DIR = <repo>/templates/`. The overnight prompt asked for
   `services/runtime/templates/...`. We follow the **codebase reality**
   — new workflow templates land at `<repo>/templates/` so the API
   discovers them. The prompt path is treated as illustrative.

6. **Branch.** All work on `main`. No feature branches (per the
   overnight prompt directive).

## Technology defaults (where Context7 verification was deferred)

7. **Polars version.** Latest stable per PyPI is pinned at sprint
   commit time; sub-agent verifies via Context7 before write.

8. **`@xyflow/react` v12.4.0+** (replaces React Flow 11) — verified in
   `docs/ux/fe-stack-assessment-2026-05.md` already.

9. **Tailwind 4.3 + React 19.2 + shadcn v3 (`npx shadcn@latest init -t vite`)**
   — pre-decided in `docs/ux/fe-stack-assessment-2026-05.md`.

10. **`vite-plugin-pwa ^0.21`, `idb-keyval ^6.2`, `@use-gesture/react ^10.3`,
    `@tanstack/query-async-storage-persister ^5.60`** — pinned at sprint
    commit time; sub-agent verifies via Context7.

## Business / scope defaults (TBD — PM/PO confirm)

11. **Bank reconciliation matching thresholds, fuzzy-match scoring,
    date-window tolerance** → set as **TBD: Finance confirm** in SDD §Open
    Questions; matcher methods raise `NotImplementedError("TBD: ...")`.

12. **Long Châu chain business rules** → all unknown rules raise
    `NotImplementedError("TBD: BU confirm")`. `rules.json` per chain is
    seeded with the known column conventions only; transformer/detector
    bodies are stubs with TBD docstrings.

13. **UAT scenario test data** → uses existing `sample_data/` files
    (CQT_File1_HDDT.xlsx, CQT_File2_MTT.xlsx, BI_FPTShop.csv). Any data
    marked sensitive in the originals is replaced with masked / synthetic
    values in `services/tests/uat/fixtures/`.

14. **Production hardening allowed origins** → reads from env var
    `AGENTOPS_CORS_ALLOWED_ORIGINS` (comma-separated). Default in
    helm `values.yaml` is the cluster ingress host only. Wildcard `*`
    is removed from the FastAPI middleware.

15. **JWT iss/aud strict validation** → enabled when
    `AGENTOPS_DEV_AUTH=0` (production). In dev, audience check stays
    on dev token's audience (`KEYCLOAK_AUDIENCE` setting).

16. **HPA targets** → CPU 70%, memory 80%, minReplicas 2, maxReplicas 5
    (industry-default starting point; PM/SRE adjust based on load tests).
    Marked TBD in chart values.

17. **PDB minAvailable** → 1 (minimum for non-blocking eviction).

18. **NetworkPolicy** → namespaced ingress allowing only ho-agentops
    namespace + ho-agentops-infra namespace traffic to API/worker pods;
    egress to ho-agentops-infra services + cluster DNS only. Stricter
    egress (no public internet) is held out as a future hardening note.

19. **Worker HTTP probe** → simple `/health` endpoint on port 9101,
    spawned via aiohttp in worker.py alongside Temporal worker run loop.
    Returns 200 if Temporal client is connected, 503 otherwise.

## Architecture defaults

20. **Domain registry / event bus / cross-domain correlator** → ABCs
    + Pydantic event schema only. No Kafka / RabbitMQ — scope per
    sprint-11 plan §8 explicitly excludes distributed bus.

21. **Polars backend selector env var** → `AGENTOPS_DF_BACKEND ∈ {pandas, polars}`,
    default `pandas`. Dual-write enabled with `AGENTOPS_DF_DUAL_WRITE=1`.

22. **Phase 4A registry SQL** → DDL stubs only, in
    `services/runtime/migrations/phase4_agent_tables.sql`. Migration
    runner wiring is TBD (Sprint 4A actual implementation).

## Documents created tonight (master list)

Tracked in `MORNING_REPORT.md` after wrap-up.
