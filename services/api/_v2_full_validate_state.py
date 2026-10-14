"""Transaction-scoped state for portal-v2 full validation jobs."""
from __future__ import annotations

import hashlib
import json
from typing import Any
from uuid import uuid4


def validation_signature(session: dict[str, Any]) -> str:
    """Identify every persisted input that determines the validation result."""
    setup = session.get("v2_setup") or {}
    spec = session.get("intake_spec") or {}
    payload = {
        "definition": spec.get("definition"),
        "input_slots": setup.get("input_slots"),
        "expected_slot": setup.get("expected_slot"),
        "output_config": setup.get("output_config"),
        "upload_bindings": session.get("upload_bindings"),
        "sample_columns": setup.get("sample_columns"),
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode()
    return hashlib.sha256(encoded).hexdigest()


def begin_validation(store: Any, session_id: str, tenant_id: str) -> tuple[dict, bool]:
    """Start once for the current inputs; a changed input gets a new job token."""
    with store.locked_session(session_id, tenant_id) as locked:
        setup = dict(locked.data.get("v2_setup") or {})
        signature = validation_signature(locked.data)
        current = setup.get("full_validation") or {}
        if (current.get("status") == "running"
                and current.get("input_signature") == signature):
            return current, False
        running = {
            "status": "running", "progress": {"phase": "starting"},
            "job_id": uuid4().hex, "input_signature": signature,
        }
        setup["full_validation"] = running
        locked.merge({"v2_setup": setup})
        return running, True


def complete_validation(store: Any, session_id: str, tenant_id: str,
                        job_id: str, signature: str, result: dict) -> bool:
    """Discard a completion after rebuild, input edit, retry, or invalidation."""
    try:
        with store.locked_session(session_id, tenant_id) as locked:
            setup = dict(locked.data.get("v2_setup") or {})
            current = setup.get("full_validation") or {}
            if (current.get("status") != "running" or current.get("job_id") != job_id
                    or current.get("input_signature") != signature
                    or validation_signature(locked.data) != signature):
                return False
            from ._v2_full_validate import _gate_updates_for_passed

            spec = locked.data.get("intake_spec") or {}
            setup["full_validation"] = {**result, "input_signature": signature}
            patch = {"v2_setup": setup, **_gate_updates_for_passed(spec.get("definition"), result)}
            locked.merge(patch)
            return True
    except KeyError:
        return False  # deleted draft; never recreate its result


def invalidate_for_upload(store: Any, session_id: str, tenant_id: str) -> None:
    """A changed bound file invalidates both the displayed verdict and publish marker."""
    with store.locked_session(session_id, tenant_id) as locked:
        setup = dict(locked.data.get("v2_setup") or {})
        setup.pop("full_validation", None)
        locked.merge({"v2_setup": setup, "intake_dry_run_gate": None})
