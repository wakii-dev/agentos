"""A recorded form submit on a person's machine asks before it sends (spec
mcp-enablement R-13, B 2026-10-21, closes OQ-R8-1).

Harness mapping (rules §0): **Governance / HITL** (a person — or the standing
approval they gave — decides each write), **Security** (the answer is a reference
signed with the Edge key; the machine verifies it itself), **Validation** (the
summary hash binds the decision to exactly what the machine filled), **Observability**
(every write leaves a confirmation row + audit — ``write_approvals_store``).

This module is the ONE place the confirmation is BUILT (one algorithm, never
re-implemented in Rust or TS — the host only compares):

* :func:`commit_point` — ``before_seq``: the recorder's ``submits`` marker after
  filling begins, else the first state-changing step after it (AD-R13-1). None ⇒
  ``recording_invalid`` at dispatch, never a guess.
* :func:`build_summary` / :func:`summary_hash` — the ``EdgeJobFormSummary`` the
  person sees, built from the SAME substituted steps the job carries, and its
  ``sha256(canonical_json)``.
* :func:`confirm_block` — ``payload.confirm`` for a ``replay_web`` job that reads a
  result back (``edge_dispatch``, ``expect=result``).
* :func:`workflow_fingerprint` — what a standing approval is bound to: the
  published definition + the step + its recording; any change ⇒ ask again.
* :func:`sign_ref` / :func:`verify_ref` — the ``EdgeWriteApprovalRef``, signed
  EXACTLY like a policy pack (``policy_pack.sign_pack``: Ed25519 over
  ``canonical_json`` of the object without ``signature``, Edge signing key + kid).

Storage, decisions and delivery live in ``write_approvals_store`` (size budget).
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from . import policy_pack
from .replay_payload import ReplayPayloadError, _json

#: Seconds a paused machine waits for a decision before it cancels the submit
#: (``payload.confirm.timeout_s`` → ``write_confirm_timeout``). Spec Autonomous
#: Decision (3): ten minutes, a documented constant — not a new setting. A
#: pending confirmation row never outlives it either.
CONFIRM_TIMEOUT_S = 600
#: Seconds a signed reference stays valid. Single use, short-lived: past this the
#: host refuses it even if every binding matches.
REF_TTL_S = 600
#: ``EdgeJobWriteConfirm.timeout_s`` lower bound (contract ``minimum``).
_MIN_TIMEOUT_S = 30

REF_VERSION = 1
MODE_MANUAL = "manual"
MODE_STANDING = "standing"

#: Recorded actions that put a value into the form.
FIELD_ACTIONS: frozenset[str] = frozenset({"input", "select"})
#: The recorder's explicit marker on the step that submits (AD-R13-1,
#: ``RECORDED_STEP_SCHEMA.submits``; set by ``record.ts`` on a submit-type control).
SUBMIT_MARKER = "submits"
#: Steps that can change state on the portal — the conservative rule pauses before
#: the first of these once filling has begun (a click, an Enter recorded as the
#: default button's click, a navigation, a download, a page opened/closed).
STATE_CHANGING_ACTIONS: frozenset[str] = frozenset(
    {"click", "navigate", "download", "new_page", "close_page"})
#: The sign-in boundary the recorder inserts (``record.ts::withLoginPhaseMarker``).
#: The extension never replays a step up to and including the FIRST marker
#: (``steps.ts::replayStartIndex``), so those steps are neither filled nor submitted
#: on the machine and must not be part of what the person confirms.
LOGIN_PHASE_END = "__login_phase_end"
#: The highest level a confirmation can lift a job to (host twin:
#: ``write_confirm.rs::CONFIRMABLE_LEVEL``). L4+ stays ``level_exceeded``.
CONFIRMABLE_LEVEL = 3

#: ``EdgeJobFormSummary`` bounds (contract ``maxItems`` / ``maxLength``).
MAX_FIELDS = 100
MAX_LABEL = 200
MAX_VALUE = 2000

#: Selector strategies whose value reads as a field label, in preference order.
_LABEL_STRATEGIES = ("aria-label", "role-name", "text")
#: ``${X}`` — the placeholder the extension resolves (``steps.ts::resolveValue``).
_PARAM_RE = re.compile(r"\$\{([a-zA-Z0-9_.-]+)\}")


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace(
        "+00:00", "Z")


def _seq_of(step: dict, recording_hint: str) -> int:
    seq = step.get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 0:
        raise ReplayPayloadError(
            "recording_invalid",
            f"Bản ghi thao tác{recording_hint} có bước thiếu số thứ tự (seq) — máy không "
            "thể dừng đúng trước bước gửi biểu mẫu.")
    return seq


def replayed_steps(steps: list[dict]) -> list[dict]:
    """The steps the extension actually replays: everything after the FIRST
    ``__login_phase_end`` (``replayStartIndex`` — same rule, same marker), else all.
    A sign-in field is typed by the person, not by the replay, so a summary that
    listed it would never match what the machine filled (``write_confirm_mismatch``
    on every run of a recording made behind a login)."""
    marker = next((i for i, s in enumerate(steps) if s.get("action") == LOGIN_PHASE_END),
                  None)
    return list(steps) if marker is None else list(steps[marker + 1:])


def _assert_ordered_seqs(steps: list[dict], hint: str) -> None:
    """The machine pauses by ``seq`` and the summary selects fields by ``seq``: a
    duplicate or out-of-order ``seq`` would let a step slip past the pause (or be
    summarised twice and refused on the host, which then fell back to a plain
    replay). Fail closed at dispatch."""
    seqs = [_seq_of(step, hint) for step in steps]
    if any(b <= a for a, b in zip(seqs, seqs[1:])):
        raise ReplayPayloadError(
            "recording_invalid",
            f"Bản ghi thao tác{hint} có số thứ tự (seq) trùng hoặc lộn xộn — máy không "
            "thể dừng đúng trước bước gửi biểu mẫu.")


def commit_point(steps: list[dict], *, recording_id: str = "") -> int:
    """``seq`` of the step the machine must NOT run before a signed reference
    (AD-R13-1 — never inferred from "the last field", fail closed):

    1. the FIRST step AFTER filling begins that the recorder marked ``submits`` (a
       click on a submit-type control, or the default button an Enter activated; a
       marker before the first field — a search submitted to find the record — is
       not this form's submit) — explicit, so a form with
       a field AFTER its submit button (a search box used to read the result back)
       still pauses before the submit;
    2. no marker (an older recording, the server recorder): the FIRST step after
       filling begins (the first ``input``/``select``) that can change state
       (:data:`STATE_CHANGING_ACTIONS`). A step after a submit can therefore never
       run unconfirmed; a multi-page form simply asks at its first "Tiếp".

    Raises ``ReplayPayloadError("recording_invalid")`` when the recording fills no
    field or nothing can change state after filling: a submit we cannot locate is
    refused at dispatch, never guessed at on the machine."""
    hint = f" {recording_id!r}" if recording_id else ""
    _assert_ordered_seqs(steps, hint)
    first_field = next((i for i, s in enumerate(steps) if s.get("action") in FIELD_ACTIONS),
                       None)
    after_fill = [] if first_field is None else steps[first_field + 1:]
    # A marker BEFORE filling begins (a search box submitted to find the record) is
    # not this form's submit: pausing there would confirm an empty form and let the
    # fill and the real submit run unasked.
    commit = next((s for s in after_fill if s.get(SUBMIT_MARKER) is True), None) or next(
        (s for s in after_fill if s.get("action") in STATE_CHANGING_ACTIONS), None)
    if commit is None:
        raise ReplayPayloadError(
            "recording_invalid",
            f"Bản ghi thao tác{hint} không có bước gửi sau khi điền biểu mẫu — không "
            "xác định được lúc gửi để hỏi xác nhận. Hãy ghi lại bước bấm "
            "\"Gửi\"/\"Tạo\".")
    return _seq_of(commit, hint)


def field_label(step: dict, seq: int) -> str:
    """description_user → description_auto → selector (aria-label / role-name /
    text) → ``"Ô <seq>"``. ``role-name`` is recorded as ``role|name`` (record.ts)
    — the name part is the label."""
    for key in ("description_user", "description_auto"):
        text = step.get(key)
        if isinstance(text, str) and text.strip():
            return text.strip()[:MAX_LABEL]
    selectors = [s for s in (step.get("selectors") or []) if isinstance(s, dict)]
    for strategy in _LABEL_STRATEGIES:
        for selector in selectors:
            value = selector.get("value")
            if selector.get("strategy") != strategy or not isinstance(value, str):
                continue
            if strategy == "role-name":
                value = re.split(r"[|=]", value, maxsplit=1)[-1]
            if value.strip():
                return value.strip()[:MAX_LABEL]
    return f"Ô {seq}"


def resolve_value(value: Any, params: dict[str, str]) -> str:
    """The value the extension will type: ``${X}`` → ``params[X]`` (``resolveValue``
    in ``steps.ts``, same rule: a missing name is an error, never an empty string)."""
    if value is None:
        return ""

    def _sub(match: re.Match) -> str:
        name = match.group(1)
        if name not in params:
            raise ReplayPayloadError(
                "param_missing", f"Ô trong biểu mẫu cần tham số {name!r} nhưng không có giá trị.")
        return str(params[name])

    return _PARAM_RE.sub(_sub, str(value))


def build_summary(
    steps: list[dict], *, dynamic_params: dict[str, str] | None, before_seq: int,
    workflow_id: str | None, workflow_name: str, step_name: str, origin: str,
) -> dict:
    """The ``EdgeJobFormSummary`` — every ``input``/``select`` before the submit, with
    the value the machine will fill (``null`` for a field recorded as sensitive)."""
    params = dict(dynamic_params or {})
    fields: list[dict] = []
    page_url: str | None = None
    for step in steps:
        seq = step.get("seq")
        if not isinstance(seq, int) or isinstance(seq, bool) or seq >= before_seq:
            continue
        url = step.get("url")
        if isinstance(url, str) and url.strip():
            page_url = resolve_value(url.strip(), params)
        if step.get("action") not in FIELD_ACTIONS:
            continue
        sensitive = step.get("sensitive") is True
        value = None if sensitive else resolve_value(step.get("value"), params)
        if value is not None and len(value) > MAX_VALUE:
            raise ReplayPayloadError(
                "param_invalid",
                f"Giá trị ô {seq} dài quá {MAX_VALUE} ký tự — không đưa ra xác nhận được.")
        fields.append({"seq": seq, "label": field_label(step, seq), "value": value,
                       "sensitive": sensitive})
    if len(fields) > MAX_FIELDS:
        raise ReplayPayloadError(
            "recording_invalid", f"Biểu mẫu có {len(fields)} ô, vượt {MAX_FIELDS} ô cho phép.")
    return {"workflow_id": workflow_id, "workflow_name": workflow_name,
            "step_name": step_name, "origin": origin, "page_url": page_url,
            "fields": fields}


def summary_hash(summary: dict) -> str:
    """``sha256`` hex of ``canonical_json(summary)`` — the ``decision_hash`` the
    machine must raise, and what the reference binds."""
    return _sha256_hex(policy_pack.canonical_json(summary))


# ── run context (names + fingerprint) ────────────────────────────────────────

def run_context(store: Any, connection: Any, *, run_id: str) -> dict:
    """The run's workflow row and its pinned version: ids, name, definitions."""
    record = store._fetchone(  # noqa: SLF001 — runtime store boundary
        connection,
        "SELECT r.workflow_id, r.workflow_version_id, w.name AS workflow_name, "
        "w.definition_json AS workflow_definition, v.definition_json AS version_definition, "
        "v.definition_hash FROM runs r JOIN workflows w ON w.id = r.workflow_id "
        "LEFT JOIN workflow_versions v ON v.id = r.workflow_version_id WHERE r.run_id = ?",
        (run_id,))
    if record is None:
        raise ReplayPayloadError("recording_invalid", f"Không tìm thấy ca làm {run_id!r}.")
    return dict(record)


def _definition(ctx: dict) -> dict:
    for key in ("version_definition", "workflow_definition"):
        value = _json(ctx.get(key), {})
        if isinstance(value, dict) and value:
            return value
    return {}


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def step_display_name(ctx: dict, step_id: str) -> str:
    """What the person is asked about: the TASK the step does, from the definition the
    run is pinned to — the graph node's ``data.desc`` ("Tạo tài khoản PPX"), with the
    digital worker's name after it when it differs ("… · An Dũng"). The executable
    step's ``title`` is the persona's name (``spec_workflow`` writes the node label
    there), which alone does not say which form is being sent. Falls back to the
    title / ``name``, then the id."""
    definition = _definition(ctx)
    task = ""
    for node in definition.get("nodes") or []:
        if isinstance(node, dict) and node.get("id") == step_id:
            task = _text((node.get("data") or {}).get("desc"))
    who = ""
    for step in definition.get("steps") or []:
        if isinstance(step, dict) and step.get("id") == step_id:
            who = _text(step.get("title")) or _text(step.get("name"))
    if task and who and who != task:
        return f"{task} · {who}"
    return task or who or step_id


def confirm_block(
    store: Any, connection: Any, *, run_id: str, step_id: str, material: dict,
    job_timeout_s: int,
) -> dict:
    """``payload.confirm`` (``EdgeJobWriteConfirm``) for a form-submit job, built from
    the material ``replay_payload.replay_web_material`` just produced."""
    steps = replayed_steps(
        [s for s in (material.get("steps") or []) if isinstance(s, dict)])
    recording_id = str(material.get("recording_id") or "")
    before_seq = commit_point(steps, recording_id=recording_id)
    ctx = run_context(store, connection, run_id=run_id)
    summary = build_summary(
        steps, dynamic_params=material.get("dynamic_params"), before_seq=before_seq,
        workflow_id=ctx.get("workflow_id"),
        workflow_name=str(ctx.get("workflow_name") or ctx.get("workflow_id") or ""),
        step_name=step_display_name(ctx, step_id), origin=str(material.get("origin") or ""))
    timeout_s = max(_MIN_TIMEOUT_S, min(CONFIRM_TIMEOUT_S, int(job_timeout_s)))
    return {"before_seq": before_seq, "summary": summary,
            "summary_hash": summary_hash(summary), "timeout_s": timeout_s}


def workflow_fingerprint(
    store: Any, connection: Any, *, tenant_id: str, run_id: str, step_id: str,
    recording_id: str,
) -> str:
    """sha256 of ``canonical_json{definition, step_id, recording_id, recorded_steps,
    dynamic_param_config}`` — a new published version ("sửa bước") or a re-recorded
    form ("sửa biểu mẫu", which needs no re-publish) both change it.

    ``definition`` is ``workflow_versions.definition_hash``, else the version id
    (versions are immutable), else the hash of ``workflows.definition_json``. A
    recording that is gone hashes as ``null`` — it can never match a stored
    fingerprint, so a standing approval degrades to asking a person."""
    ctx = run_context(store, connection, run_id=run_id)
    marker = (str(ctx.get("definition_hash") or "") or str(ctx.get("workflow_version_id") or "")
              or _sha256_hex(policy_pack.canonical_json(
                  _json(ctx.get("workflow_definition"), {}) or {})))
    record = store._fetchone(  # noqa: SLF001
        connection,
        "SELECT recorded_steps, dynamic_param_config FROM skill_recordings "
        "WHERE id = ? AND tenant_id = ?", (recording_id, tenant_id))
    row = dict(record) if record is not None else {}
    document = {
        "definition": marker, "step_id": step_id, "recording_id": recording_id,
        "recorded_steps": _sha256_hex(policy_pack.canonical_json(
            {"v": _json(row.get("recorded_steps"), None)})),
        "dynamic_param_config": _sha256_hex(policy_pack.canonical_json(
            {"v": _json(row.get("dynamic_param_config"), None)})),
    }
    return _sha256_hex(policy_pack.canonical_json(document))


# ── Portal reads (the store module writes) ───────────────────────────────────

LIST_LIMIT = 100

_CONF_COLUMNS = (
    "c.confirmation_id, c.tenant_id, c.job_id, c.run_id, c.step_id, c.device_id, "
    "c.user_sub, c.workflow_id, c.workflow_fingerprint, c.level, c.summary, "
    "c.summary_hash, c.mode, c.standing_id, c.status, c.decided_by, c.decided_at, "
    "c.reason, c.approval_ref, c.expires_at, c.result_delivered_at, c.created_at"
)
_STATUS_NOW = ("CASE WHEN c.status = 'pending' AND c.expires_at <= NOW() THEN 'expired' "
               "ELSE c.status END AS status")
_STANDING_COLUMNS = (
    "s.standing_id, s.tenant_id, s.workflow_id, s.step_id, s.user_sub, s.device_id, "
    "s.workflow_fingerprint, s.status, s.created_from, s.created_by, s.created_at, "
    "s.ended_by, s.ended_at, s.end_reason, s.last_used_at"
)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _ts(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str) and value.strip():
        try:
            return _ts(datetime.fromisoformat(value.strip().replace("Z", "+00:00")))
        except ValueError:
            return None
    return None


def _iso_or_none(value: Any) -> str | None:
    moment = _ts(value)
    return moment.isoformat().replace("+00:00", "Z") if moment else None


def list_confirmations(store: Any, connection: Any, *, tenant_id: str,
                       user_sub: str | None, pending_only: bool,
                       confirmation_id: str | None = None) -> list[dict]:
    """Newest first, capped. ``user_sub`` None ⇒ the whole tenant (devices.manage).
    A ``pending`` row past ``expires_at`` reads as ``expired`` even before the sweep."""
    where, params = ["c.tenant_id = ?"], [tenant_id]
    for column, value in (("c.user_sub", user_sub), ("c.confirmation_id", confirmation_id)):
        if value is not None:
            where.append(f"{column} = ?")
            params.append(value)
    if pending_only:
        where.append("c.status = 'pending' AND c.expires_at > NOW()")
    rows = store._fetchall(  # noqa: SLF001
        connection,
        f"SELECT {_CONF_COLUMNS.replace('c.status,', _STATUS_NOW + ',')}, "
        "d.display_name AS device_name "
        "FROM edge_write_confirmations c LEFT JOIN edge_devices d ON d.device_id = c.device_id "
        f"WHERE {' AND '.join(where)} ORDER BY c.created_at DESC LIMIT {LIST_LIMIT}",
        tuple(params))
    return [dict(r) for r in rows]


def _standing_rows(store: Any, connection: Any, where: list[str], params: list) -> list[dict]:
    rows = store._fetchall(  # noqa: SLF001
        connection,
        f"SELECT {_STANDING_COLUMNS}, w.name AS workflow_name, "
        "c.summary ->> 'step_name' AS step_name, d.display_name AS device_name "
        "FROM edge_standing_approvals s LEFT JOIN workflows w ON w.id = s.workflow_id "
        "LEFT JOIN edge_write_confirmations c ON c.confirmation_id = s.created_from "
        "LEFT JOIN edge_devices d ON d.device_id = s.device_id "
        f"WHERE {' AND '.join(where)} ORDER BY s.created_at DESC LIMIT {LIST_LIMIT}",
        tuple(params))
    return [dict(r) for r in rows]


def list_standing(store: Any, connection: Any, *, tenant_id: str, user_sub: str | None,
                  active_only: bool) -> list[dict]:
    """Standing approvals with the workflow / step / machine names joined."""
    where, params = ["s.tenant_id = ?"], [tenant_id]
    if user_sub is not None:
        where.append("s.user_sub = ?")
        params.append(user_sub)
    if active_only:
        where.append("s.status = 'active'")
    return _standing_rows(store, connection, where, params)


# ── the signed reference ─────────────────────────────────────────────────────

def sign_ref(
    *, approval_id: str, tenant_id: str, job_id: str, run_id: str, step_id: str,
    device_id: str, level: int, summary_hash_hex: str, mode: str,
    standing_id: str | None = None, now: datetime | None = None,
) -> dict:
    """An ``EdgeWriteApprovalRef``, signed with the Edge key exactly like a pack."""
    issued = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    document = {
        "v": REF_VERSION, "approval_id": approval_id, "tenant_id": tenant_id,
        "job_id": job_id, "run_id": run_id, "step_id": step_id, "device_id": device_id,
        "level": int(level), "summary_hash": summary_hash_hex, "mode": mode,
        "standing_id": standing_id, "issued_at": _iso(issued),
        "expires_at": _iso(issued + timedelta(seconds=REF_TTL_S)),
    }
    return policy_pack.sign_pack(document)


def verify_ref(
    ref: Any, *, expect: dict | None = None, public_key_b64: str | None = None,
    now: datetime | None = None,
) -> bool:
    """Does this reference verify, unexpired, with every binding in ``expect``
    equal? The production verifier is the host (Rust); this is its server-side twin
    for tests and diagnostics — one disagreeing with the other is a red test."""
    if not isinstance(ref, dict) or ref.get("v") != REF_VERSION:
        return False
    if not policy_pack.verify_pack(ref, public_key_b64=public_key_b64):
        return False
    try:
        expires = datetime.fromisoformat(str(ref.get("expires_at")).replace("Z", "+00:00"))
    except ValueError:
        return False
    if expires <= (now or datetime.now(timezone.utc)):
        return False
    return all(ref.get(key) == value for key, value in (expect or {}).items())


__all__ = [
    "CONFIRMABLE_LEVEL",
    "LIST_LIMIT",
    "LOGIN_PHASE_END",
    "CONFIRM_TIMEOUT_S",
    "FIELD_ACTIONS",
    "STATE_CHANGING_ACTIONS",
    "SUBMIT_MARKER",
    "MODE_MANUAL",
    "MODE_STANDING",
    "REF_TTL_S",
    "REF_VERSION",
    "build_summary",
    "commit_point",
    "confirm_block",
    "field_label",
    "list_confirmations",
    "list_standing",
    "replayed_steps",
    "resolve_value",
    "run_context",
    "sign_ref",
    "step_display_name",
    "summary_hash",
    "verify_ref",
    "workflow_fingerprint",
]
