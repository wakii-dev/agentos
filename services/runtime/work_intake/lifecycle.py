"""The lifecycle doors of a work-intake ticket (spec work-intake R-4, R-14, R-15, T-9).

Split from :mod:`.store` for the 500-LOC budget (routes import both: ``store`` cannot
re-export these doors without a circular import); the read rule, the revision bump and
the redaction stay there (``store._load``, ``store._update``, ``store._redact``) — this
module adds no second path:

* :func:`ask` — "Gửi cho Oshin số" (AD-22): duplicate check + bank questions,
  ``draft → asking``; :func:`duplicate_check` — on-demand re-check (no revision bump);
* :func:`duplicate_ack` — the duplicate card answer (AD-29);
* :func:`submit` — the deterministic gate (checklist + required 6 RÕ + PII attestation
  ⇒ 422; a check for the CURRENT input, re-run when stale; its answer when needed ⇒
  409), then the ``OS-xxxx`` code and the ticket's embedding (duplicate source B);
* :func:`withdraw`, :func:`reply` (a message only, never a move — D29; owner while
  ``need_info`` or the team), :func:`patch`
  (team only: moves, lane, accounts, live link).

``need_info`` (D25): the owner may edit, ``/ask``, answer the duplicate card and
``/submit`` again — inside the spec's ONE table: ``/ask`` keeps ``need_info`` (no move),
a resubmit is ``need_info → triaging`` and keeps its code. ``/submit`` is the ONLY way
back to the team (D29): a reply is a message and never moves the ticket.
"""
from __future__ import annotations

from typing import Any, Mapping

from services.runtime.object_attachments import count

from . import (
    LANES, PRE_SUBMIT, WorkIntakeConflict, WorkIntakeDuplicateAckRequired,
    WorkIntakeIncomplete, WorkIntakeNotFound, WorkIntakeValidationError, duplicates, six_ro,
)
from . import story as _story
from .listing import as_json, serialize, serialize_event
from .store import (
    _TICK, EDITABLE, MAX_NOTE, MAX_REPLY, Embed, Viewer, _askback, _enum, _event, _files, _form, _load,
    _move, _need_rev, _need_status, _redact, _text, _update,
)

#: Statuses the team may set by PATCH (owner doors own the others).
TEAM_TARGETS = ("triaging", "need_info", "approved", "rejected", "duplicate", "in_build",
                "live")
NEEDS_REPLY = ("need_info", "rejected", "duplicate")
PATCH_KEYS = frozenset({"status", "lane", "reply", "assignee_sub", "teacher_sub", "pic_sub",
                        "duplicate_of", "workflow_id"})
CHOICES = ("proceed_different", "use_existing", "merge_into")
#: PATCH keys that name an account (each widens or narrows the read rule).
ACCOUNT_KEYS = ("assignee_sub", "teacher_sub", "pic_sub")
#: PATCH keys stored as given (a string ≤200, ``""`` / ``None`` clears); every change is
#: a timeline ``updated`` event + in the ``work_intake.updated`` audit (D22).
REF_KEYS = (*ACCOUNT_KEYS, "duplicate_of")
#: Statuses the owner sends from (duplicate card + submit): first send, or again after
#: the team asked for more (D25). ``/ask`` and the re-check also run from ``draft``.
SENDABLE = ("asking", "need_info")


def _ref(field: str, value: Any) -> str | None:
    """A PATCH account / reference: a string (≤200, one line) or empty — anything else is
    a 422, never a silent clear."""
    if value is not None and not isinstance(value, str):
        raise WorkIntakeValidationError(f"{field} phải là chuỗi")
    out = _text(field, value, 200, required=False)
    if out and ("\n" in out or "\r" in out):
        raise WorkIntakeValidationError(f"{field} chỉ một dòng")
    return out


def _result_files(files: list[dict]) -> list[str]:
    return _story.file_names(files, "result")


def _run_check(store, row: Mapping, files: list[dict], embed: Embed | None):
    with store._conn() as c:
        return duplicates.run_check(c, intake_id=row["intake_id"], tenant_id=row["tenant_id"],
                                    submitter_sub=row["submitter_sub"], title=row["title"],
                                    story=as_json(row["story"], {}),
                                    result_files=_result_files(files), embed=embed)


def _record_check(store, c, row: Mapping, check: dict, actor_sub: str, now) -> None:
    store._exec(c, "UPDATE work_intake SET duplicate_check = %s WHERE intake_id = %s",
                (store._json(check), row["intake_id"]))
    _event(store, c, row, actor_sub=actor_sub, actor_kind="system", kind="duplicate_checked",
           now=now, payload={k: check[k] for k in ("check_id", "level", "status")})


def _audit_check(store, row: Mapping, check: dict, actor: str) -> None:
    store.audit(event_type="work_intake.duplicate_checked", actor=actor,
                tenant_id=row["tenant_id"],
                payload={"intake_id": row["intake_id"], "check_id": check["check_id"],
                         "level": check["level"], "status": check["status"],
                         "candidates": len(check["candidates"])})


def ask(store, viewer: Viewer, intake_id: str, *, expected_revision: Any,
        embed: Embed | None = None) -> dict:
    """"Gửi cho Oshin số" (AD-22): duplicate check + bank questions, ``draft → asking``
    → ``{intake, askback, duplicate_check}``. Answers of a question asked again (same
    id) are kept."""
    from services.runtime.ai.work_intake import question_bank

    row = _load(store, intake_id, viewer, owner=True)
    _need_status(row, EDITABLE)
    _need_rev(row, expected_revision)
    with store._conn() as c:
        files = _files(store, c, intake_id)
    check = _run_check(store, row, files, embed).check
    with store._conn() as c:
        row = _load(store, intake_id, viewer, c=c, for_update=True, owner=True)
        _need_status(row, EDITABLE)
        _need_rev(row, expected_revision)
        now = store._now()
        questions = question_bank.build(mode=row["workplace_mode"],
                                        story=as_json(row["story"], {}), files=files)
        old = _askback(row)
        ids = {q["question_id"] for q in questions}
        askback = {**old, "questions": questions, "questions_stale": False,
                   "answers": [a for a in old["answers"] if a["question_id"] in ids]}
        _record_check(store, c, row, check, viewer.sub, now)
        sets: dict[str, Any] = {"askback": askback}
        if row["status"] == "draft":  # need_info stays need_info (D25): no move
            _move(store, c, row, "asking", actor_sub=viewer.sub, actor_kind="submitter",
                  now=now + _TICK)
            sets["status"] = "asking"
        row = _update(store, c, row, now, **sets)
    _audit_check(store, row, check, viewer.sub)
    return {"intake": serialize(row), "askback": askback, "duplicate_check": check}


def duplicate_check(store, viewer: Viewer, intake_id: str, *,
                    embed: Embed | None = None) -> dict:
    """On-demand re-check (rate-limited at the route) → ``DuplicateCheck``; ``revision``
    unchanged."""
    row = _load(store, intake_id, viewer, owner=True)
    _need_status(row, EDITABLE)
    with store._conn() as c:
        files = _files(store, c, intake_id)
    check = _run_check(store, row, files, embed).check
    with store._conn() as c:
        _record_check(store, c, row, check, viewer.sub, store._now())
    _audit_check(store, row, check, viewer.sub)
    return check


def duplicate_ack(store, viewer: Viewer, intake_id: str, *, check_id: str, choice: str,
                  target_ref: str | None = None, note: str | None = None) -> dict:
    """Answer the duplicate card (R-15, AD-29) → ``WorkIntake``. ``use_existing`` (a
    workflow candidate) withdraws the ticket; ``merge_into`` (a ticket candidate) makes it
    ``duplicate`` and adds "+1" to the target; ``proceed_different`` needs ``note`` when
    there were candidates and is the only choice of an ``unavailable`` check."""
    _enum("choice", choice, CHOICES)
    note = _text("note", note, MAX_NOTE, required=False)
    note = _redact({"n": note})["n"] if note else None
    with store._conn() as c:
        if choice == "merge_into" and isinstance(target_ref, str) and \
                target_ref.startswith("intake:"):
            # both rows locked in id order first: two tickets merging into each other at
            # the same moment cannot deadlock (each door then re-reads under its lock)
            store._exec(c, "SELECT intake_id FROM work_intake WHERE intake_id = ANY(%s) "
                           "ORDER BY intake_id FOR UPDATE",
                        (sorted({intake_id, target_ref.split(":", 1)[1]}),))
        row = _load(store, intake_id, viewer, c=c, for_update=True, owner=True)
        _need_status(row, SENDABLE)
        check = as_json(row.get("duplicate_check"), None)
        if not check or check.get("check_id") != check_id:
            raise WorkIntakeConflict("kết quả kiểm trùng đã đổi — xem lại thẻ trùng")
        cands = {x["ref"]: x for x in check.get("candidates") or []}
        want = {"use_existing": "workflow", "merge_into": "intake"}.get(choice)
        if check["status"] == "unavailable" and choice != "proceed_different":
            raise WorkIntakeValidationError("chưa kiểm được trùng: chỉ chọn được 'vẫn gửi'")
        if choice == "proceed_different":
            if cands and not note:
                raise WorkIntakeValidationError("hãy ghi 'Khác ở điểm nào?'")
            target_ref = None
        elif target_ref not in cands or cands[target_ref]["kind"] != want:
            raise WorkIntakeValidationError(f"{choice}: target_ref phải là ứng viên {want}")
        now = store._now()
        ack = {"check_id": check_id, "choice": choice, "target_ref": target_ref, "note": note,
               "by": viewer.sub, "at": now.isoformat()}
        _event(store, c, row, actor_sub=viewer.sub, actor_kind="submitter", kind="duplicate_ack",
               now=now, body=note, payload={"check_id": check_id, "choice": choice,
                                            "target_ref": target_ref})
        sets: dict[str, Any] = {"duplicate_ack": ack}
        target = {"use_existing": "withdrawn", "merge_into": "duplicate"}.get(choice)
        if target:
            _move(store, c, row, target, actor_sub=viewer.sub, actor_kind="submitter",
                  now=now + _TICK, body=note)
            sets.update(status=target, duplicate_of=target_ref)
        if choice == "merge_into":
            other = _load(store, target_ref.split(":", 1)[1], None, c=c, for_update=True)
            _event(store, c, other, actor_sub="system", actor_kind="system",
                   kind="duplicate_ack", now=now, body=f"+1 từ {row['tenant_id']}",
                   payload={"from_intake": intake_id, "choice": choice})
        row = _update(store, c, row, now, **sets)
    count("agentos_work_intake_duplicate_ack_total", "Duplicate-card answers", choice=choice)
    store.audit(event_type="work_intake.duplicate_acknowledged", actor=viewer.sub,
                tenant_id=row["tenant_id"],
                payload={"intake_id": intake_id, "check_id": check_id, "choice": choice})
    return serialize(row)


def submit_gate(row: Mapping, files: list[dict]) -> dict[str, Any]:
    """Items 1, 1b, 2 of the submit gate: what is missing (empty lists + attested =
    complete). Same required lists the FE disables "Tôi xác nhận" on."""
    story = as_json(row["story"], {})
    items = _story.checklist(row["title"], story, row["workplace_mode"], files)
    return {"checklist": _story.missing_checklist(items),
            "six_ro": six_ro.missing_required(_form(row, files)),
            "pii_attested": story.get("pii_attested") is True}


def submit(store, viewer: Viewer, intake_id: str, *, expected_revision: Any,
           embed: Embed | None = None) -> dict:
    """"Tôi xác nhận phiếu 6 RÕ" → ``WorkIntake`` with its ``OS-xxxx`` code. From
    ``need_info`` (D25) the same gate runs again and the ticket goes back to the team
    (``need_info → triaging``) with its code kept."""
    row = _load(store, intake_id, viewer, owner=True)
    _need_status(row, SENDABLE)
    _need_rev(row, expected_revision)
    with store._conn() as c:
        files = _files(store, c, intake_id)
    gate = submit_gate(row, files)
    if gate["checklist"] or gate["six_ro"] or not gate["pii_attested"]:
        raise WorkIntakeIncomplete("phiếu còn thiếu thông tin", detail=gate)
    text = duplicates.check_text(row["title"], as_json(row["story"], {}))
    check, vector = as_json(row.get("duplicate_check"), None), None
    if not check or check.get("input_hash") != duplicates.input_hash(text):
        result = _run_check(store, row, files, embed)
        check, vector = result.check, result.embedding
        with store._conn() as c:
            _record_check(store, c, row, check, viewer.sub, store._now())
        _audit_check(store, row, check, viewer.sub)
    ack = as_json(row.get("duplicate_ack"), None) or {}
    if duplicates.needs_ack(check) and ack.get("check_id") != check["check_id"]:
        raise WorkIntakeDuplicateAckRequired("hãy trả lời thẻ cảnh báo trùng",
                                             detail={"duplicate_check": check})
    if vector is None and check["status"] == "ok":
        vector = _embed(text, embed)
    with store._conn() as c:
        row = _load(store, intake_id, viewer, c=c, for_update=True, owner=True)
        _need_status(row, SENDABLE)
        _need_rev(row, expected_revision)
        now, again = store._now(), row["status"] == "need_info"
        if again:
            code, target, sets = row["code"], "triaging", {}
        else:
            seq = store._fetchone(c, "SELECT nextval('work_intake_code_seq') AS n")
            code, target = f"OS-{int(dict(seq)['n']):04d}", "submitted"
            sets = {"code": code, "submitted_at": now}
        _move(store, c, row, target, actor_sub=viewer.sub, actor_kind="submitter", now=now)
        if vector:
            from services.runtime.intent.router import _vector_literal

            store._exec(c, "UPDATE work_intake SET embedding = %s::vector, embedding_hash = %s "
                           "WHERE intake_id = %s",
                        (_vector_literal(vector), check["input_hash"], intake_id))
        row = _update(store, c, row, now, status=target, **sets)
    store.audit(event_type="work_intake.submitted", actor=viewer.sub, tenant_id=row["tenant_id"],
                payload={"intake_id": intake_id, "code": code, "duplicate_level": check["level"],
                         "duplicate_status": check["status"], "resubmitted": again})
    return serialize(row)


def _embed(text: str, embed: Embed | None) -> list[float] | None:
    """The ticket's vector for duplicate source B; a failure leaves it NULL (the ticket is
    then only findable lexically by later checks) — logged, never blocks the submit."""
    try:
        if embed is None:
            from services.runtime.intent.router import embed as default_embed

            embed = default_embed
        vector = [float(v) for v in embed(text)] if text else []
        return vector or None
    except Exception as exc:  # noqa: BLE001 — degrade visibly in the log, never block
        duplicates.logger.warning("work-intake submit: no embedding (%s)", type(exc).__name__)
        return None


def withdraw(store, viewer: Viewer, intake_id: str, *, reason: str | None = None) -> dict:
    """The owner withdraws (draft / asking / need_info) → ``WorkIntake``."""
    reason = _text("reason", reason, MAX_NOTE, required=False)
    reason = _redact({"r": reason})["r"] if reason else None
    with store._conn() as c:
        row = _load(store, intake_id, viewer, c=c, for_update=True, owner=True)
        now = store._now()
        _move(store, c, row, "withdrawn", actor_sub=viewer.sub, actor_kind="submitter",
              now=now, body=reason)
        row = _update(store, c, row, now, status="withdrawn")
    return serialize(row)


# ── reply, team patch ───────────────────────────────────────────────────────

def reply(store, viewer: Viewer, intake_id: str, *, body: str) -> dict:
    """A message only — it NEVER moves the ticket (D29): the owner while ``need_info``
    (only ``/submit``, through the same gate, sends it back to the team) or the team →
    ``{event, revision}`` (D5). The PIC / teacher / view-all reader cannot reply (404)."""
    body = _redact({"b": _text("body", body, MAX_REPLY)})["b"]
    with store._conn() as c:
        row = _load(store, intake_id, viewer, c=c, for_update=True)
        is_owner = (row["tenant_id"], row["submitter_sub"]) == (viewer.tenant_id, viewer.sub)
        if not is_owner and not viewer.manage:
            raise WorkIntakeNotFound(f"Không tìm thấy phiếu {intake_id}")
        if is_owner and not viewer.manage:
            _need_status(row, ("need_info",))
        kind = "submitter" if is_owner and row["status"] == "need_info" else "team"
        if kind == "team" and row["status"] in PRE_SUBMIT:
            raise WorkIntakeConflict("phiếu chưa gửi — team chưa thao tác được")
        now = store._now()
        event_id = _event(store, c, row, actor_sub=viewer.sub, actor_kind=kind, kind="reply",
                          now=now, body=body)
        row = _update(store, c, row, now)
        event = store._fetchone(c, "SELECT * FROM work_intake_events WHERE event_id = %s",
                                (event_id,))
    return {"event": serialize_event(event), "revision": row["revision"]}


def _check_live(store, c, row: Mapping, workflow_id: Any) -> str:
    wid = _text("workflow_id", workflow_id, 200)
    found = store._fetchone(c, "SELECT status FROM workflows WHERE id = %s AND tenant_id = %s",
                            (wid, row["tenant_id"]))
    if not found or dict(found)["status"] != "published":
        raise WorkIntakeValidationError("workflow_id phải là quy trình đã publish của tenant phiếu")
    return wid


def patch(store, viewer: Viewer, intake_id: str, changes: Mapping[str, Any]) -> dict:
    """The team (``manage``): move / lane / reply / accounts → ``WorkIntake``. Every
    PATCH is audited ``work_intake.updated`` (keys, changed keys, old→new accounts,
    cross-tenant flag); an account / ``duplicate_of`` change is also an ``updated``
    timeline event (D22)."""
    if not viewer.manage:
        raise WorkIntakeNotFound(f"Không tìm thấy phiếu {intake_id}")
    if not changes or not set(changes) <= PATCH_KEYS:
        raise WorkIntakeValidationError(f"trường cập nhật được: {sorted(PATCH_KEYS)}")
    status, lane = changes.get("status"), changes.get("lane")
    text = _text("reply", changes.get("reply"), MAX_REPLY, required=False)
    text = _redact({"r": text})["r"] if text else None
    with store._conn() as c:
        row = _load(store, intake_id, viewer, c=c, for_update=True)
        if row["status"] in PRE_SUBMIT:
            raise WorkIntakeConflict("phiếu chưa gửi — team chưa thao tác được")
        sets: dict[str, Any] = {k: _ref(k, changes[k]) for k in REF_KEYS if k in changes}
        now = store._now()
        if status is not None:
            _enum("status", status, TEAM_TARGETS)
            if lane is not None:
                _enum("lane", lane, LANES)
                if status not in ("approved", "rejected"):
                    raise WorkIntakeValidationError("lane chỉ đặt cùng approved / rejected")
            if status == "approved" and lane not in ("teach", "factory", "kb"):
                raise WorkIntakeValidationError("duyệt phải chọn lane teach|factory|kb")
            if status == "rejected" and lane not in (None, "not_fit"):
                raise WorkIntakeValidationError("từ chối chỉ đi với lane not_fit")
            if status in NEEDS_REPLY and not text:
                raise WorkIntakeValidationError(f"{status} cần lý do (reply)")
            if status == "duplicate" and not sets.get("duplicate_of", row.get("duplicate_of")):
                raise WorkIntakeValidationError("duplicate cần duplicate_of")
            if status == "in_build" and row.get("lane") == "teach":
                raise WorkIntakeConflict("lane teach vào in_build qua 'Bắt đầu dạy việc'")
            if status == "live":
                sets["workflow_id"] = _check_live(store, c, row, changes.get("workflow_id"))
            _move(store, c, row, status, actor_sub=viewer.sub, actor_kind="team", now=now)
            sets["status"] = status
            if lane is not None or status == "approved":
                sets["lane"] = lane
                _event(store, c, row, actor_sub=viewer.sub, actor_kind="team", kind="lane_set",
                       now=now + _TICK, payload={"lane": lane})
            if status == "live":
                _event(store, c, row, actor_sub=viewer.sub, actor_kind="team",
                       kind="live_linked", now=now + _TICK,
                       payload={"workflow_id": sets["workflow_id"]})
        elif lane is not None or "workflow_id" in changes:
            raise WorkIntakeValidationError("lane / workflow_id chỉ đi cùng status")
        if text:
            _event(store, c, row, actor_sub=viewer.sub, actor_kind="team", kind="reply",
                   now=now + 2 * _TICK, body=text)
        diff = {k: {"from": row.get(k), "to": v} for k, v in sets.items()
                if k in REF_KEYS and row.get(k) != v}
        if diff:  # accounts / duplicate_of have no event of their own (D22); the values
            # (old → new) go to the audit only — the timeline names the keys
            _event(store, c, row, actor_sub=viewer.sub, actor_kind="team", kind="updated",
                   now=now + 3 * _TICK, payload={"changed": sorted(diff)})
        before, row = row, _update(store, c, row, now, **sets)
    store.audit(event_type="work_intake.updated", actor=viewer.sub, tenant_id=row["tenant_id"],
                payload={"intake_id": intake_id, "keys": sorted(changes),
                         "changed": sorted(k for k in sets if before.get(k) != row.get(k)),
                         "accounts": {k: d for k, d in diff.items() if k in ACCOUNT_KEYS},
                         "duplicate_of": diff.get("duplicate_of"),
                         "viewer_tenant": viewer.tenant_id,
                         "cross_tenant": row["tenant_id"] != viewer.tenant_id})
    if status is not None:
        store.audit(event_type="work_intake.status_changed", actor=viewer.sub,
                    tenant_id=row["tenant_id"],
                    payload={"intake_id": intake_id, "to_status": status, "lane": row["lane"]})
    return serialize(row)


__all__ = ["CHOICES", "NEEDS_REPLY", "PATCH_KEYS", "SENDABLE", "TEAM_TARGETS", "ask",
           "duplicate_ack", "duplicate_check", "patch", "reply", "submit", "submit_gate",
           "withdraw"]
