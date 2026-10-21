#!/usr/bin/env python3
"""device_e2e_policy.py — the simulated Cowork host ENFORCES its policy pack.

Spec ``docs/specs/mcp-enablement.html`` R-13 / T-15. The ``Machine`` of
``device_e2e_lib`` used to take every job it was handed; a lane on it could
therefore never prove that a form submit above the pack's ceiling is refused
without a server-signed reference. This module is the host's rule, mirrored from
the code that owns it — one rule per function, each naming its source:

* :func:`verify_pack` — ``apps/cowork/src-tauri/src/policy.rs::verify_pack`` +
  ``PolicyState::apply`` (Ed25519 over ``canonical_json(pack − signature)`` with the
  key pinned at enrolment, unexpired, device scope).
* :func:`decide` — ``enforcer.rs::decide``: a ``replay_web`` job whose ``payload.confirm``
  reads and hashes right (:func:`read_confirm` = ``write_confirm.rs::read_confirm``) runs
  in CONFIRM mode up to ``max_level+1`` (≤ L3); any other job runs at ≤ ``max_level``;
  anything else is ``level_exceeded``. No pack ⇒ ``policy_invalid``.
* :func:`filled_values` / :func:`check_filled` — what the host fills before the commit
  step and ``write_confirm.rs::check_filled``.
* :func:`verify_ref` — ``write_confirm.rs::verify_ref`` (shape, v, signature with the
  pinned key, job/run/step/device/level/summary_hash bindings, expiry).
* :func:`run_confirm` — ``write_confirm_run.rs::run``: ask (``approval_request``), wait
  for ``approval_result``, submit only on a reference that verified HERE; every other
  branch reports ``degraded`` with the named reason.

The canonical form is ``policy_pack.canonical_json`` (sorted keys, compact, UTF-8 kept)
— re-spelled here, not imported, because this script runs outside the app; the
cross-language fixture ``services/tests/fixtures/write_approval_ref.json`` pins it
(:func:`selftest`).
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

#: ``enforcer.rs::LEVEL_EXCEEDED`` / ``PolicyError::DEGRADE_REASON``.
LEVEL_EXCEEDED = "level_exceeded"
POLICY_INVALID = "policy_invalid"
#: ``write_confirm.rs`` named reasons.
WRITE_NOT_CONFIRMED = "write_not_confirmed"
WRITE_CONFIRM_TIMEOUT = "write_confirm_timeout"
WRITE_REF_INVALID = "write_ref_invalid"
WRITE_CONFIRM_MISMATCH = "write_confirm_mismatch"
#: ``write_confirm.rs::CONFIRMABLE_LEVEL`` — L4+ is never lifted.
CONFIRMABLE_LEVEL = 3
#: ``write_confirm.rs`` bounds the generated type leaves out.
TIMEOUT_RANGE = (30, 3600)
MAX_FIELDS = 100
SUMMARY_MAX_CHARS = 1024
_PARAM_RE = re.compile(r"\$\{([a-zA-Z0-9_.-]+)\}")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_canonical(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _when(text: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def signature_ok(document: dict, public_key_b64: str) -> bool:
    """Ed25519 over ``canonical_json(document − signature)`` — pack and ref alike."""
    signature = (document or {}).get("signature") or {}
    if signature.get("alg") != "Ed25519" or not signature.get("sig") or not public_key_b64:
        return False
    body = {k: v for k, v in document.items() if k != "signature"}
    try:
        Ed25519PublicKey.from_public_bytes(_b64d(public_key_b64)).verify(
            _b64d(str(signature["sig"])), canonical_json(body).encode("utf-8"))
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True


def verify_pack(pack: Any, *, public_key_b64: str, device_id: str) -> str | None:
    """``None`` when the pack may be held, else why not (``policy.rs``)."""
    if not isinstance(pack, dict):
        return "pack_missing"
    if not signature_ok(pack, public_key_b64):
        return "pack_signature"
    expires = _when(pack.get("expires_at"))
    if expires is None or expires <= datetime.now(timezone.utc):
        return "pack_expired"
    scoped = (pack.get("scope") or {}).get("device_id")
    if scoped and scoped != device_id:
        return "pack_scope_device"
    if not isinstance(pack.get("max_level"), int):
        return "pack_shape"
    return None


# ── the confirm block ────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Confirm:
    before_seq: int
    summary: dict
    summary_hash: str
    timeout_s: int


def read_confirm(payload: dict) -> Confirm:
    """``payload.confirm`` parsed and hash-checked, or ``ValueError(detail)``."""
    raw = (payload or {}).get("confirm")
    if not isinstance(raw, dict):
        raise ValueError("confirm_missing")
    summary, digest = raw.get("summary"), raw.get("summary_hash")
    before, timeout = raw.get("before_seq"), raw.get("timeout_s")
    if (not isinstance(summary, dict) or not isinstance(digest, str)
            or not _HEX64.match(digest) or not isinstance(before, int)
            or not isinstance(timeout, int) or not isinstance(summary.get("fields"), list)):
        raise ValueError("confirm_shape")
    if not TIMEOUT_RANGE[0] <= timeout <= TIMEOUT_RANGE[1]:
        raise ValueError("confirm_timeout_range")
    fields = summary["fields"]
    if len(fields) > MAX_FIELDS:
        raise ValueError("confirm_too_many_fields")
    seen: set[int] = set()
    for field in fields:
        seq = field.get("seq") if isinstance(field, dict) else None
        if not isinstance(seq, int) or not isinstance(field.get("label"), str):
            raise ValueError("confirm_shape")
        if seq >= before:
            raise ValueError("confirm_field_after_commit")
        if seq in seen:
            raise ValueError("confirm_field_twice")
        seen.add(seq)
    if sha256_canonical(summary) != digest:
        raise ValueError("confirm_hash_mismatch")
    return Confirm(before, summary, digest, timeout)


@dataclass(frozen=True)
class Decision:
    verdict: str            # "run" | "confirm" | "deny"
    reason: str = ""
    confirm: Confirm | None = None


def decide(pack: dict | None, job: dict) -> Decision:
    """``enforcer.rs::decide`` — the level rule (the only rule R-13 changes)."""
    if pack is None:
        return Decision("deny", POLICY_INVALID)
    payload = job.get("payload") or {}
    level = payload.get("level")
    level = level if isinstance(level, int) and not isinstance(level, bool) else 5
    max_level = max(int(pack.get("max_level") or 0), 0)
    confirm = None
    if job.get("kind") == "replay_web" and level <= CONFIRMABLE_LEVEL:
        try:
            confirm = read_confirm(payload)
        except ValueError:
            confirm = None
    if level > max_level and (confirm is None or level != max_level + 1):
        return Decision("deny", LEVEL_EXCEEDED)
    # A form submit with a confirm block ALWAYS pauses for a signed reference, also
    # under the ceiling (enforcer.rs; B 2026-10-21: never a write decided alone).
    return Decision("confirm", confirm=confirm) if confirm else Decision("run")


def filled_values(payload: dict, before_seq: int) -> list[dict]:
    """What the host types before the commit step: every input/select with
    ``seq < before_seq``, ``${X}`` resolved from ``dynamic_params`` (``steps.ts``
    ``resolveValue``), ``None`` for a sensitive one. Like the extension
    (``replayStartIndex``), nothing up to the first ``__login_phase_end`` is replayed."""
    params = {str(k): str(v) for k, v in (payload.get("dynamic_params") or {}).items()}
    steps = list(payload.get("steps") or [])
    marker = next((i for i, s in enumerate(steps)
                   if s.get("action") == "__login_phase_end"), None)
    filled = []
    for step in steps if marker is None else steps[marker + 1:]:
        seq = step.get("seq")
        if not isinstance(seq, int) or seq >= before_seq \
                or step.get("action") not in ("input", "select"):
            continue
        if step.get("sensitive") is True:
            filled.append({"seq": seq, "value": None})
            continue
        value = _PARAM_RE.sub(lambda m: params[m.group(1)], str(step.get("value") or ""))
        filled.append({"seq": seq, "value": value})
    return filled


def check_filled(confirm: Confirm, filled: list[dict]) -> str | None:
    """``write_confirm.rs::check_filled`` — ``None`` or the failed check."""
    by_seq: dict[int, Any] = {}
    for entry in filled:
        if entry["seq"] in by_seq:
            return "filled_twice"
        by_seq[entry["seq"]] = entry["value"]
    for field in confirm.summary["fields"]:
        present = field["seq"] in by_seq
        typed = by_seq.pop(field["seq"], None)
        if field.get("sensitive"):
            if not present or typed is not None:  # filled, and reported as null
                return "filled_differs"
            continue
        if field.get("value") != typed:
            return "filled_differs"
    return "filled_unannounced" if by_seq else None


def verify_ref(ref: Any, *, public_key_b64: str, binding: dict,
               now: datetime | None = None) -> str | None:
    """``write_confirm.rs::verify_ref`` — ``None`` or the failed check."""
    if not isinstance(ref, dict):
        return "ref_missing"
    if ref.get("v") != 1:
        return "ref_version"
    if not signature_ok(ref, public_key_b64):
        return "ref_signature"
    if any(ref.get(k) != binding[k] for k in ("job_id", "run_id", "step_id")):
        return "ref_other_job"
    if ref.get("device_id") != binding["device_id"]:
        return "ref_other_device"
    if ref.get("level") != binding["level"]:
        return "ref_level"
    if ref.get("summary_hash") != binding["summary_hash"]:
        return "ref_summary_hash"
    expires = _when(ref.get("expires_at"))
    if expires is None or expires <= (now or datetime.now(timezone.utc)):
        return "ref_expired"
    return None


def binding_for(job: dict, device_id: str, confirm: Confirm) -> dict:
    return {"job_id": job["job_id"], "run_id": job["run_id"], "step_id": job["step_id"],
            "device_id": device_id, "level": (job.get("payload") or {}).get("level"),
            "summary_hash": confirm.summary_hash}


def summary_text(confirm: Confirm) -> str:
    """The plain line of the ``approval_request`` (≤ 1024 chars; sensitive hidden)."""
    s = confirm.summary
    parts = [f"{f['label']}: {'(ẩn)' if f.get('sensitive') else f.get('value')}"
             for f in s.get("fields") or []]
    text = f"Gửi biểu mẫu — {s.get('workflow_name')} · {s.get('step_name')} · " \
           f"{s.get('origin')} · " + "; ".join(parts)
    return text[:SUMMARY_MAX_CHARS]


# ── the flow (write_confirm_run.rs) ──────────────────────────────────────────

@dataclass
class ConfirmOutcome:
    status: str                       # "approved" | "degraded"
    reason: str = ""                  # the named degrade reason
    detail: str = ""                  # which check failed (diagnostic)
    result: dict | None = None        # the approval_result frame
    pending_seen: bool = False        # no answer came back at once


async def run_confirm(machine: Any, job: dict, confirm: Confirm, *,
                      while_waiting: Callable[[], Any] | None = None,
                      immediate_s: float = 8.0,
                      answer_within: float | None = 120.0) -> ConfirmOutcome:
    """Fill → check → ask → wait → verify. A non-approval is REPORTED here
    (degraded + reason); an approval returns and the caller submits (upload + report
    ``succeeded``), which ``Machine.report_job`` only allows after this verified.

    ``while_waiting`` is a blocking callable (a Portal decision through the API or a
    Playwright run) executed in a thread so the channel keeps its keepalive.
    ``answer_within`` bounds the wait AFTER it returned (a lane must not idle out the
    full ``timeout_s`` when its decision step failed); expiry is the host's own
    ``write_confirm_timeout``."""
    from device_e2e_lib import report_job  # the lib imports this module

    async def degrade(reason: str, detail: str, **extra: Any) -> ConfirmOutcome:
        await report_job(machine, job, status="degraded", degrade_reason=reason)
        return ConfirmOutcome("degraded", reason, detail, **extra)

    mismatch = check_filled(confirm, filled_values(job.get("payload") or {},
                                                   confirm.before_seq))
    if mismatch:
        return await degrade(WRITE_CONFIRM_MISMATCH, mismatch)
    level = job["payload"]["level"]
    expires = datetime.now(timezone.utc).timestamp() + confirm.timeout_s
    machine.seq += 1
    await machine.send({
        "v": 1, "t": "approval_request", "seq": machine.seq, "job_id": job["job_id"],
        "kind": job["kind"], "level": level, "effect": "write",
        "summary": summary_text(confirm), "origin": confirm.summary.get("origin"),
        "decision_hash": confirm.summary_hash,
        "expires_at": datetime.fromtimestamp(expires, timezone.utc).isoformat()
        .replace("+00:00", "Z")})
    waiter = asyncio.create_task(machine.expect_approval(job["job_id"],
                                                         timeout=confirm.timeout_s))
    pending_seen = False
    try:
        await asyncio.wait_for(asyncio.shield(waiter), timeout=immediate_s)
    except asyncio.TimeoutError:
        pending_seen = True
    if while_waiting is not None:
        await asyncio.to_thread(while_waiting)
    try:
        result = await (asyncio.wait_for(waiter, answer_within) if answer_within
                        else waiter)
    except (TimeoutError, asyncio.TimeoutError):
        return await degrade(WRITE_CONFIRM_TIMEOUT, "no_answer", pending_seen=pending_seen)
    decision = result.get("decision")
    if decision == "rejected":
        return await degrade(WRITE_NOT_CONFIRMED, str(result.get("reason")), result=result,
                             pending_seen=pending_seen)
    if decision != "approved":
        return await degrade(WRITE_CONFIRM_TIMEOUT, str(decision), result=result,
                             pending_seen=pending_seen)
    echoed = result.get("decision_hash") in (None, confirm.summary_hash)
    failed = "decision_hash_echo" if not echoed else verify_ref(
        result.get("approval_ref"), public_key_b64=machine.server_pubkey,
        binding=binding_for(job, machine.device_id, confirm))
    if failed:
        return await degrade(WRITE_REF_INVALID, failed, result=result,
                             pending_seen=pending_seen)
    machine.confirmed.add(job["job_id"])
    return ConfirmOutcome("approved", result=result, pending_seen=pending_seen)


def selftest() -> None:
    """The canonical form and the verifier against the cross-language fixture —
    the same file the Rust host's tests read. Raises on any disagreement."""
    root = Path(__file__).resolve().parents[2]
    fx = json.loads((root / "services/tests/fixtures/write_approval_ref.json")
                    .read_text(encoding="utf-8"))
    assert sha256_canonical(fx["summary"]) == fx["summary_hash"], "summary hash"
    ref = fx["ref"]
    binding = {k: ref[k] for k in ("job_id", "run_id", "step_id", "device_id", "level",
                                   "summary_hash")}
    issued = _when(ref["issued_at"])
    assert verify_ref(ref, public_key_b64=fx["public_key_b64"], binding=binding,
                      now=issued) is None, "fixture ref must verify"
    tampered = {**ref, "summary_hash": "0" * 64}
    assert verify_ref(tampered, public_key_b64=fx["public_key_b64"],
                      binding=binding, now=issued) == "ref_signature", "tamper"


if __name__ == "__main__":
    selftest()
    print("device_e2e_policy selftest ok", time.strftime("%H:%M:%S"))
