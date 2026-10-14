"""Intake / publish / dry-run GATE helpers for the teams wizard.

Extracted from ``routes_teams.py`` (endpoint-file size guardrail): pure helpers
with no router and no module-load dependency on the route modules, so the
propose / trial / activate / drafts routers can all import them without a cycle.

Each helper reads a flag/verdict through the SAME single owner the rest of the
system uses (``routes_intake._intake_structured_enabled`` for structured-intake,
the ``config_flags`` door for the publish gate, ``_intake_dry_run`` for the
durable dry-run signature) so the FE detail bit and the endpoint gates can never
drift apart. All third-party imports are lazy AT CALL TIME — cycle-free and
monkeypatch-friendly (tests patch the owner symbol, not a re-bound copy here).
"""
from __future__ import annotations

# tenant_config key for the activate/publish gate (read via the config_flags door —
# no scattered os.environ here). Default OFF so existing one-click flows are
# unaffected until a tenant opts into the strict two-stage publish gate.
_PUBLISH_GATE_FLAG = "teams.publish_gate"


def _intake_structured_enabled_flag(tenant_id: str) -> bool:
    """Thin lane to ``routes_intake._intake_structured_enabled`` (the flag's single
    owner) so the GET-detail bit and the intake endpoints' 404-when-OFF gate read the
    SAME resolver. Imported lazily AT CALL TIME (module attribute lookup) — cycle-free
    and monkeypatch-friendly (tests patch the routes_intake symbol). Fail-safe: any
    import/resolve error → ON, matching the owner's new opt-out default — otherwise the
    detail bit could report OFF (panel hidden) while the endpoints' gate resolves ON
    (200), a split-brain. Structured intake is additive + low-risk, so the front door
    must not silently drop on a transient flag-read blip."""
    try:
        from . import routes_intake

        return bool(routes_intake._intake_structured_enabled(tenant_id))
    except Exception:  # noqa: BLE001 - opt-out flag: never crash resume on a flag read
        return True


def _publish_gate_enabled(tenant_id: str) -> bool:
    """Whether the strict two-stage publish gate is enforced for this tenant.

    Reads the per-tenant ``tenant_config`` override through the existing config_flags
    door (no os.environ in this routes module). Fail-safe: any resolution error →
    OFF (the gate is opt-in and must never fail a deploy). When OFF, activate keeps
    its prior validation-only behavior (back-compat with one-click teams)."""
    try:
        from .config_flags import _tenant_flag_override
        override = _tenant_flag_override(_PUBLISH_GATE_FLAG, tenant_id)
    except Exception:  # noqa: BLE001 - opt-in gate: never crash activate on a flag read
        return False
    return bool(override)


def _publish_gate_block_reason(trial_status: dict | None) -> dict | None:
    """Evaluate the two-stage publish gate against the persisted trial status.

    Returns ``None`` when publish is allowed, else a structured 4xx detail naming
    exactly what is missing. The gate (R-11 / R-13):
      1. A REAL (Mode B) trial must have run AND be a real green (``real_pass``):
         overall pass with ZERO simulated agents. A "simulated" status never qualifies.
      2. When a sample (Mode A) run happened, it must show NO failures FIRST.
         Mode A is fetch-free BY DESIGN: a recording/LLM-backed agent always reports
         "simulated" there, so stage 1 accepts overall "pass" OR "simulated" (clean
         logic, expected simulations) and blocks only on fail/error/partial.
         Demanding zero-simulated here would make publish PERMANENTLY impossible for
         any recording-backed team that ever ran Mode A — the simulated-never-green
         invariant is enforced where it is meaningful: stage 2 (Mode B, real run).

    Reads only the persisted ``{status, mode, real_pass, any_simulated}`` summary —
    it never trusts a bare ``overall_status``; ``real_pass`` is already False unless
    Mode B ran with nothing simulated, so a simulated agent can never satisfy it."""
    status = trial_status or {}
    mode_a = status.get("mode_a") or {}
    mode_b = status.get("mode_b") or {}

    # Stage 1: a sample run, if it happened, must show no failures before publish.
    # "pass" = all-real green; "simulated" = clean but with by-design Mode-A
    # simulations (recording fetch / mocked LLM) — both acceptable HERE; the
    # real-green requirement lives in stage 2.
    if mode_a and mode_a.get("overall_status") not in ("pass", "simulated"):
        return {
            "error": "TRIAL_MODE_A_NOT_GREEN",
            "message": "Chạy thử trên dữ liệu mẫu (Mode A) phải xanh trước khi xuất bản.",
            "trial_status": status,
        }

    # Stage 2: the definitive REAL (Mode B) green is mandatory.
    if not mode_b:
        return {
            "error": "TRIAL_REAL_REQUIRED",
            "message": "Cần chạy thử THẬT (Mode B, phát lại phiên ghi) xanh trước khi xuất bản.",
            "trial_status": status,
        }
    if not mode_b.get("real_pass"):
        # any_simulated or a fail/error → an honest non-green; never bypass.
        reason = "có tác tử ở trạng thái giả lập (simulated)" if mode_b.get("any_simulated") \
            else "lần chạy thử THẬT chưa đạt (pass)"
        return {
            "error": "TRIAL_REAL_NOT_GREEN",
            "message": f"Không thể xuất bản: {reason}. Mode B phải xanh thật (không giả lập).",
            "trial_status": status,
        }
    return None


def _intake_dry_run_gate_satisfies(sess: dict, definition: dict | None) -> bool:
    """Whether a fetch-less team's GREEN golden dry-run satisfies the publish gate for the
    EXACT op-chain being activated.

    The intake dry-run persists ``intake_dry_run_gate.signature`` (the signature of the
    runnable op-chain it verified GREEN against the golden — only for a FETCH-LESS team; a
    recording-fetch team never gets the marker, so it still requires the real Mode-B trial).
    This returns True iff that signature matches ``definition``'s chain signature — making
    the verdict DURABLE across the wizard's propose/graph-op resets of ``trial_status`` while
    staying tied to the verified chain (a REAL edit changes the signature → False → the
    standard trial gate applies; no stale-green). Fail-closed: no marker / no definition /
    mismatch → False."""
    gate = sess.get("intake_dry_run_gate")
    if not isinstance(gate, dict):
        return False
    sig = gate.get("signature")
    if not sig:
        return False
    from ._intake_definition import dry_run_gate_signature, dry_run_verification_fingerprint

    if sig != dry_run_gate_signature(definition):
        return False
    # Older sessions had only the chain signature. They remain valid only when
    # there is no persisted sample manifest to bind to the verdict.
    fingerprint = gate.get("fingerprint")
    spec = sess.get("intake_spec")
    if not fingerprint:
        return not isinstance(spec, dict) or not spec.get("source_samples")
    return fingerprint == dry_run_verification_fingerprint(definition, spec, gate.get("golden"))


def publish_gate_block_for_session(sess: dict, definition: dict | None) -> dict | None:
    """A dry-run Mode-B summary is valid only with its matching source fingerprint."""
    blocked = _publish_gate_block_reason(sess.get("trial_status"))
    verified = _intake_dry_run_gate_satisfies(sess, definition)
    mode_b = ((sess.get("trial_status") or {}).get("mode_b") or {})
    if mode_b.get("via") == "intake_dry_run" and not verified:
        blocked = {"error": "TRIAL_REAL_REQUIRED"}
    return blocked if blocked is not None and not verified else None
