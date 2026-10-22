"""Seed the browser-download demo (usecase6): a registered portal-fetch worker, a
TAUGHT recording that navigates the in-cluster mock portal and downloads a real CSV,
and an (empty-cookie) login session bound to the worker so the run-path replay resolves.

Run IN the api pod (uses the pod's own AGENTOS_DB_URL + AGENTOPS_VAULT_KEY; the pod
fs is read-only, so pipe via stdin):
    kubectl exec -i -n ho-agentos deploy/agentos-api -c api -- python3 - < scripts/seed_browser_download_demo.py

Prereq: the mock portal is deployed (deploy/k8s/mock-portal.yaml) and the worker is
real-mode (kubectl set env deployment/agentos-worker AGENTOS_BROWSER_MODE=real).

The ids here are STABLE (no random uuid) and MUST match builtin_usecase6_team.py:
``USECASE6_FETCH_SKILL_ID`` / ``USECASE6_RECORDING_ID`` — usecase6's fetch op references
the recording by id, and ``session_preflight.browser_recording_bindings`` resolves the
worker→session binding at run-start into ``_session_worker_map``. With a fixed id the seed
is idempotent and the team is one-click (no run-wizard upload/session gate).

After seeding, verify the LIVE replay+download two ways:
  - Test-Run a recording: POST /workers/<worker>/recordings/<rec>/test-run
  - One-click the whole team: POST /api/runs {"workflow_id": "usecase6_browser_download"}
"""
from __future__ import annotations

import json

from services.runtime.ai.builtin_usecase6_team import (
    USECASE6_FETCH_SKILL_ID,
    USECASE6_RECORDING_ID,
    USECASE6_TENANT_ID,
)
from services.runtime.session_vault import SessionVault
from services.runtime.store import Store

WORKER_ID = USECASE6_FETCH_SKILL_ID
RECORDING_ID = USECASE6_RECORDING_ID
TENANT = USECASE6_TENANT_ID
PORTAL = "http://mock-portal.ho-agentos.svc.cluster.local/"
# A stable session key (one open-portal login session, bound to the fetch worker). The
# value is the runtime SoT for the session ↔ worker binding; the cookies are empty
# because the mock portal is OPEN — the replay applies no cookies and still downloads.
SESSION_KEY = "uc6_portal_session_fptshop"

# A recording for an OPEN portal: navigate → click Export (data-testid=export-csv) →
# Playwright captures the download. session_phase_end=0 (no login phase) so the replay
# runs every step; no cookies needed for the open mock portal.
STEPS = [
    {"seq": 0, "action": "navigate", "url": PORTAL, "selectors": [],
     "timeout_seconds": 30, "page_index": 0, "description_auto": "Mở cổng nhà cung cấp"},
    {"seq": 1, "action": "download",
     "selectors": [{"strategy": "data-testid", "value": "export-csv"}],
     "filename_pattern": "price_report.csv", "timeout_seconds": 60, "page_index": 0,
     "description_auto": "Bấm Tải báo cáo (CSV) → tải file"},
]


def main() -> None:
    s = Store()
    now = s._now()
    with s._conn() as c:
        # 1. The registered fetch worker (recording.worker_id FK → workers).
        s._exec(
            c,
            # No skill-type column in v3 (OQ-22 / ADR-0058 §6).
            "INSERT INTO workers (worker_id, display_name, owner_role, version, "
            "status, risk_level, config_json, created_at, updated_at, tenant_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT (worker_id) DO UPDATE SET status='active', updated_at=EXCLUDED.updated_at",
            (WORKER_ID, "An Tải Xuất (Cổng NCC)", "finance.analyst", "1",
             "active", "low", s._json({"access_method": "browser_recording"}), now, now,
             TENANT),  # the demo tenant the recording belongs to (TD-1207: never '')
        )
        # 2. The taught recording, keyed by the STABLE id the team spec references.
        #    Re-seed by id (idempotent) so reruns don't accumulate duplicates.
        s._exec(c, "DELETE FROM skill_recordings WHERE skill_id=? AND tenant_id=?",
                (WORKER_ID, TENANT))
        s._exec(
            c,
            "INSERT INTO skill_recordings (id, skill_id, tenant_id, version, "
            "recorded_steps, status, recorded_at, recorded_by, session_phase_end) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (RECORDING_ID, WORKER_ID, TENANT, 1, s._json(STEPS), "active", now, "seed", 0),
        )

    # 3. An (empty-cookie) login session bound to the worker. The run-path replay reads
    #    the session via a SERVICE principal (caller_kind=service) which requires
    #    tenant match + a worker↔session binding — so both rows are needed even though
    #    the open portal needs no real cookies. Uses the pod's shared AGENTOPS_VAULT_KEY.
    vault = SessionVault(store=s)
    vault.put(
        SESSION_KEY,
        json.dumps({"cookies": [], "origins": []}).encode("utf-8"),
        actor="seed", source_system="mock_portal", tenant_id=TENANT,
    )
    vault.bind_worker(SESSION_KEY, WORKER_ID, bound_by="seed")

    print(
        f"seeded worker={WORKER_ID} recording={RECORDING_ID} "
        f"session={SESSION_KEY} bound→{WORKER_ID} (mock portal {PORTAL})"
    )


if __name__ == "__main__":
    main()
