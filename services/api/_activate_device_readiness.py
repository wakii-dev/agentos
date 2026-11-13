"""Activate-time readiness of the machine steps (TD-1925; spec cowork-sheet-row-enrich R-10).

A step that runs on the person's own machine (a recorded download or form submit,
``device_step.is_device_recording_op``) is ready for a real run only when it replays a REAL
recording that a fresh "Chạy thử bước này" proved — the same evidence the Mode-B trial
feeds on (``trial_device_evidence``). Without this gate a draft whose step is still
``rec_pending_…`` (never taught) or never test-replayed activated fine and broke at its
first run (``recording_missing``) — silent until run. B 2026-10-28: "cần phải consistent,
chạy thử phải đạt như thật".

The rule itself lives in ONE place, ``trial_device_evidence.device_step_readiness`` (the
trial's own evidence selection); this module only turns its verdicts into contract-shaped
issues the always-on contract gate blocks on (``_teams_contract._HARD_CONTRACT_CODES``),
for the activate door AND the ``/validate`` checklist (no drift), like
``_intake_activate_sample_gate``:

* ``DEVICE_STEP_NOT_RECORDED`` — no real recording bound / the bound one cannot run;
* ``DEVICE_STEP_NOT_TESTED`` — no passing test replay of the CURRENT recording (missing or
  stale after a re-record / parameter change).

Call it AFTER ``_contract_issues_for_session``: that call binds the taught recordings into
the proposal in place (``bind_recording_context``), which is what is checked here.
"""
from __future__ import annotations

from typing import Any

_WHERE = "team_proposal.skills"


def _name(card: dict) -> str:
    return str(card.get("name") or "").strip() or "làm trên máy"


def _issue(code: str, card: dict, message: str) -> dict[str, Any]:
    return {"code": code, "severity": "error", "where": f"{_WHERE}.{card.get('id') or ''}",
            "message": message}


def device_readiness_contract_issues(
    sess: dict, tenant_id: str, session_id: str, store: Any,
) -> list[dict[str, Any]]:
    """Blocking issues for every machine step of the session's proposal that a real run
    could not replay (one issue per step, in card order). ``[]`` when there is none."""
    from services.runtime.ai.trial_device_evidence import device_step_readiness

    proposal = sess.get("team_proposal") if isinstance(sess, dict) else None
    cards = (proposal or {}).get("skills") if isinstance(proposal, dict) else None
    issues: list[dict[str, Any]] = []
    for card in cards if isinstance(cards, list) else []:
        if not isinstance(card, dict):
            continue
        verdict = device_step_readiness(card, store=store, tenant_id=tenant_id,
                                        teach_session_id=session_id)
        status = (verdict or {}).get("status")
        if verdict is None or status == "pass":
            continue
        name = _name(card)
        if status == "unrecorded":
            issues.append(_issue(
                "DEVICE_STEP_NOT_RECORDED", card,
                f"Bước “{name}” chưa có bản ghi thao tác dùng được — hãy ghi lại thao tác "
                "của bước này trên máy (Cowork), bấm “Chạy thử bước này” rồi kích hoạt lại."))
        elif status == "stale":
            issues.append(_issue(
                "DEVICE_STEP_NOT_TESTED", card,
                f"Bước “{name}” đã đổi sau lần chạy thử — bấm “Chạy thử bước này” trên máy, "
                "chờ kết quả đạt rồi kích hoạt lại."))
        else:
            issues.append(_issue(
                "DEVICE_STEP_NOT_TESTED", card,
                f"Bước “{name}” chưa chạy thử đạt — bấm “Chạy thử bước này” trên máy, chờ "
                "kết quả đạt rồi kích hoạt lại."))
    return issues


__all__ = ["device_readiness_contract_issues"]
