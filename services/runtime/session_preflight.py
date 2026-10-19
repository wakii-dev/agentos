"""Pre-flight session liveness check before a workflow run (R-09).

Per the Q4 decision: BEFORE a flow runs, verify every login session it will
need is still live; if any is dead, do NOT start — fail fast and alert the
owner via FPTChat so they can re-login. This avoids a half-run that dies
mid-way on an expired portal session.

This module is the STABLE IMPORT SURFACE for that pre-flight. Its implementation
was split into three bounded modules in MR !394 Stage 10 (package 2A.1) because
the single file had grown past the 500-LOC budget; the split is structural only,
so every public name below keeps the exact signature, return shape and error
behaviour it had before:

* :mod:`services.runtime.session_requirements` — pure structural derivation of the
  portal logins a definition references (no DB, no vault).
* :mod:`services.runtime.session_gate` — the metadata liveness gate
  (:func:`check_liveness`) and the owner alert (:func:`alert_sessions_dead`).
* :mod:`services.runtime.session_binding_resolver` — store-backed, tenant-scoped
  session→worker binding resolution.

Import from HERE (or from the owning module directly, both work). Callers in the
API, runtime and worker keep using ``services.runtime.session_preflight``.
"""

from __future__ import annotations

from .session_binding_resolver import (
    browser_recording_bindings,
    collect_recording_session_keys,
    service_session_bindings,
)
from .session_gate import (
    _REASON_LABEL_VI,
    alert_sessions_dead,
    check_liveness,
)
from .session_requirements import (
    browser_recording_worker_ids,
    collect_session_capabilities,
    collect_session_keys,
    definition_fetch_capabilities,
    derive_required_sessions,
    portal_for_capability,
    required_sessions_for_inputs,
)

__all__ = [
    # structural requirement resolution (session_requirements)
    "browser_recording_worker_ids",
    "collect_session_capabilities",
    "collect_session_keys",
    "definition_fetch_capabilities",
    "derive_required_sessions",
    "portal_for_capability",
    "required_sessions_for_inputs",
    # liveness gate + owner alert (session_gate)
    "alert_sessions_dead",
    "check_liveness",
    # store-backed binding resolution (session_binding_resolver)
    "browser_recording_bindings",
    "collect_recording_session_keys",
    "service_session_bindings",
    # Legacy re-export: the Vietnamese reason labels are asserted directly by
    # services/tests/test_session_death_reason.py against this module path.
    "_REASON_LABEL_VI",
]
