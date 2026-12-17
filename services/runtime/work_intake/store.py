"""Reads and writes for ``work_intake*`` (spec work-intake R-3..R-15, T-9).

Read rule — the ONE place (:func:`_load`): the submitter (same tenant AND
``submitter_sub``); the teacher / PIC the team set (``teacher_sub`` / ``pic_sub``) of the
SAME tenant (read only, OQ-30); a ``view_all`` holder (any tenant, audited
``work_intake.viewed_cross_tenant`` when the ticket is another tenant's); a ``manage``-only
lead (D44): the tickets of the SAME tenant whose ``submitter_domains`` meets the domains
the lead leads (:func:`.listing.team_scope`, shared with the manage queue and export). Anyone else
gets :class:`WorkIntakeNotFound` — indistinguishable from a missing id. ``sub`` is the
identity the teach bridge also writes as owner (``p.username``). The write doors are
narrower (the lifecycle doors — ask, duplicate check / answer, submit, withdraw, reply,
team patch — live in :mod:`.lifecycle`, the file doors in :mod:`.attachments`, both
split for the size budget, on these same helpers): owner doors load with ``owner=True`` (the PIC / teacher / a manager reading
it get 404 there too); :func:`reply` = owner while ``need_info`` or ``manage``;
:func:`patch` = ``manage`` only.

Revision (optimistic concurrency): every write that changes the ticket row bumps
``revision`` (:func:`_update`) and returns it; doors carrying ``expected_revision``
answer :class:`WorkIntakeStaleRevision` on a mismatch. Adding / removing a file bumps it
too (D34); the on-demand duplicate check does not. Moves go through ``check_transition`` (the one table).

Write order (R-8, as feedback): validate → redact (fail-closed 503) → object store →
ONE transaction → audit. Objects stored before a failed transaction are counted
orphans (``AREA.record_orphans``). Submit gate (deterministic, blocks only on
certainty): checklist + required 6 RÕ + ``pii_attested`` (422 naming what is missing),
a duplicate check for the CURRENT input (re-run here when stale), and its answer when
it needs one (409 with the check) — never because of the similarity itself.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Callable, Iterable, Mapping
from uuid import uuid4

from services.runtime.ai.redactor import RedactionPolicy, Redactor

from . import (
    PRE_SUBMIT, WORKPLACE_MODES, WorkIntakeConflict, WorkIntakeNotFound,
    WorkIntakeRedactionFailed, WorkIntakeStaleRevision, WorkIntakeValidationError,
    check_transition, six_ro, workplace_options_for,
)
from . import links as _links
from . import story as _story
from .listing import as_json, serialize, serialize_attachment, serialize_event, team_scope

#: Contact / identifier data masked before anything is stored (R-12). Names and system
#: names are kept (``mask_names=False``): the ticket is useless without "Report FRT",
#: "Bravo" or the PIC's name. NER optional (regex layer always runs), as feedback.
WORK_INTAKE_REDACTION = RedactionPolicy(domain="platform", feature="work_intake.intake",
                                        mask_identity=True, mask_names=False,
                                        use_presidio_ner=True, ner_required=False)
#: Statuses in which the owner edits the story / answers / 6 RÕ / files.
EDITABLE = (*PRE_SUBMIT, "need_info")
MAX_TITLE, MAX_REPLY, MAX_NOTE = 200, 4000, 1000
_TICK = timedelta(microseconds=1)
Embed = Callable[[str], Any]


@dataclass(frozen=True)
class Viewer:
    """Who is asking. ``manage`` / ``view_all`` = the permission of a HUMAN principal: a
    service principal (``service=True``) never holds them — they are dropped here, so the
    one read rule cannot widen for a service even if a route passed the permission."""

    sub: str
    tenant_id: str | None
    manage: bool = False
    view_all: bool = False
    service: bool = False
    #: Domains the viewer LEADS (D44, from ``principal_pairs``, rank ``lead``): what a
    #: ``manage``-only viewer's team scope meets ``work_intake.submitter_domains`` with.
    lead_domains: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if self.service:
            object.__setattr__(self, "manage", False)
            object.__setattr__(self, "view_all", False)
            object.__setattr__(self, "lead_domains", frozenset())


# ── helpers ─────────────────────────────────────────────────────────────────

def _redact(texts: Mapping[str, str], *, links: frozenset[str] | set[str] = frozenset()
            ) -> dict[str, str]:
    """Redact several texts in ONE redactor call; any failure stores nothing (503,
    fail-closed). Keys in ``links`` are links, handled ONLY structurally (D27,
    :mod:`.links`): validated, authority shielded, each decoded path segment / query /
    fragment piece redacted in this same call, secret-named values masked, rebuilt."""
    todo = {k: v for k, v in texts.items() if isinstance(v, str) and v.strip()}
    if not todo:
        return dict(texts)
    parsed = {k: _links.parse(todo.pop(k)) for k in links if k in todo}
    split = {k: _links.pieces(link) for k, link in parsed.items()}
    todo.update({f"{k}#link#{p}": v for k, ps in split.items() for p, v in ps.items()})
    try:
        out, _token_map = Redactor().redact(todo, WORK_INTAKE_REDACTION) if todo else ({}, {})
    except Exception as exc:  # noqa: BLE001 — every redactor failure is the same 503
        raise WorkIntakeRedactionFailed("không che được dữ liệu cá nhân — chưa lưu gì") from exc
    for k, link in parsed.items():
        out[k] = _links.join(link, {p: out[f"{k}#link#{p}"] for p in split[k]})
    return {**texts, **{k: v for k, v in out.items() if "#link#" not in k}}


def redact_story(story: dict) -> dict:
    """The validated story with every free-text value AND every step link redacted
    (ids, enums, numbers and dates kept)."""
    slots: dict[str, tuple[dict | list, Any]] = {}
    for key in ("pain", "recipient", "pic_name", "teacher_name", "extra"):
        slots[key] = (story, key)
    for parent, key in (("run_mode", "detail"), ("go_live", "why")):
        if isinstance(story.get(parent), dict):
            slots[f"{parent}.{key}"] = (story[parent], key)
    links = set()
    for i, step in enumerate(story.get("steps") or []):
        for key in ("system_name", "have_after", "access_link"):
            slots[f"s{i}.{key}"] = (step, key)
        links.add(f"s{i}.access_link")
        for j in range(len(step.get("actions") or [])):
            slots[f"s{i}.a{j}"] = (step["actions"], j)
    texts = {n: (c.get(k) if isinstance(c, dict) else c[k]) for n, (c, k) in slots.items()}
    done = _redact(texts, links=links)
    for name, (container, key) in slots.items():
        if isinstance(container, dict) and key not in container:
            continue
        container[key] = done[name]
    return story


def _text(field: str, value: Any, limit: int, *, required: bool = True) -> str | None:
    cleaned = value.strip() if isinstance(value, str) else ""
    if not cleaned:
        if required:
            raise WorkIntakeValidationError(f"{field} không được để trống")
        return None
    if len(cleaned) > limit or "\x00" in cleaned:
        raise WorkIntakeValidationError(f"{field} dài quá {limit} ký tự hoặc có ký tự lạ")
    return cleaned


def _title(value: Any) -> str:
    title = _text("title", value, MAX_TITLE)
    if "\n" in title or "\r" in title:
        raise WorkIntakeValidationError("title chỉ một dòng")
    return title


def _event(store, c, row: Mapping, *, actor_sub: str, actor_kind: str, kind: str, now,
           from_status: str | None = None, to_status: str | None = None,
           body: str | None = None, payload: dict | None = None) -> str:
    event_id = f"wie_{uuid4().hex[:16]}"
    store._exec(c, "INSERT INTO work_intake_events (event_id, intake_id, tenant_id, actor_sub, "
                   "actor_kind, kind, from_status, to_status, body, payload, created_at) "
                   "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (event_id, row["intake_id"], row["tenant_id"], actor_sub, actor_kind, kind,
                 from_status, to_status, body, store._json(payload or {}), now))
    return event_id


def _update(store, c, row: Mapping, now, **sets: Any) -> dict:
    """UPDATE the ticket (JSON values wrapped), bump ``revision``; the new row."""
    cols = [f"{k} = %s" for k in sets] + ["revision = revision + 1", "updated_at = %s"]
    vals = [store._json(v) if isinstance(v, (dict, list)) else v for v in sets.values()]
    out = store._fetchone(c, f"UPDATE work_intake SET {', '.join(cols)} "  # noqa: S608
                             "WHERE intake_id = %s RETURNING *",
                          tuple([*vals, now, row["intake_id"]]))
    out = dict(out)
    out["workplace_chain_name"] = (_chain_name(store, c, out) if "workplace_chain" in sets
                                   else row.get("workplace_chain_name"))
    return out


def _chain_name(store, c, row: Mapping) -> str | None:
    """``tenants.display_name`` of the chain a ticket is for."""
    got = store._fetchone(c, "SELECT display_name FROM tenants WHERE slug = %s",
                          (_story.chain_of(row),))
    return dict(got)["display_name"] if got else None


def _move(store, c, row: dict, target: str, *, actor_sub: str, actor_kind: str, now,
          body: str | None = None) -> None:
    check_transition(row["status"], target, submitted=row.get("submitted_at") is not None)
    _event(store, c, row, actor_sub=actor_sub, actor_kind=actor_kind, kind="status_changed",
           now=now, from_status=row["status"], to_status=target, body=body)


def _files(store, c, intake_id: str) -> list[dict]:
    rows = store._fetchall(c, "SELECT * FROM work_intake_attachments WHERE intake_id = %s "
                              "AND status = 'active' ORDER BY created_at, attachment_id",
                           (intake_id,))
    return [dict(r) for r in rows]


def _askback(row: Mapping) -> dict:
    """The stored askback in contract shape (``WorkIntakeAskBack``)."""
    ab = as_json(row.get("askback"), {}) or {}
    return {"questions": ab.get("questions") or [], "answers": ab.get("answers") or [],
            "missing_file_notes": ab.get("missing_file_notes") or {},
            "questions_stale": bool(ab.get("questions_stale")),
            "llm_outcome": ab.get("llm_outcome"), "llm_reason": ab.get("llm_reason")}


def _form(row: Mapping, files: list[dict]) -> dict:
    return six_ro.project(title=row["title"], mode=row["workplace_mode"],
                          story=as_json(row["story"], {}), askback=_askback(row),
                          overrides=as_json(row.get("six_ro_overrides"), {}), files=files)


def _need_rev(row: Mapping, expected: Any) -> None:
    if not isinstance(expected, int) or expected != row["revision"]:
        raise WorkIntakeStaleRevision(
            f"phiếu đã đổi (revision {row['revision']}, gửi lên {expected!r}) — tải lại")


def _need_status(row: Mapping, allowed: tuple[str, ...]) -> None:
    if row["status"] not in allowed:
        raise WorkIntakeConflict(f"phiếu đang {row['status']} — không làm được việc này")


# ── read ────────────────────────────────────────────────────────────────────

def _load(store, intake_id: str, viewer: Viewer | None, *, c=None, for_update: bool = False,
          owner: bool = False) -> dict:
    """THE read rule (``viewer=None`` = internal read; ``owner`` = the owner doors)."""
    sql, params = ("SELECT wi.*, (SELECT t.display_name FROM tenants t WHERE t.slug = "
                   "COALESCE(wi.workplace_chain, wi.tenant_id)) AS workplace_chain_name "
                   "FROM work_intake wi WHERE wi.intake_id = %s"), [intake_id]
    if viewer is not None and (owner or not viewer.view_all):
        if not viewer.tenant_id or not viewer.sub:
            raise WorkIntakeNotFound(f"Không tìm thấy phiếu {intake_id}")
        if owner or not viewer.manage:
            sql += " AND wi.tenant_id = %s AND " + (
                "wi.submitter_sub = %s" if owner
                else "%s IN (wi.submitter_sub, wi.teacher_sub, wi.pic_sub)")
            params += [viewer.tenant_id, viewer.sub]
        else:  # the team (D44): the same scope the manage queue / export apply
            scope, scope_params = team_scope(viewer)
            sql += f" AND {scope}"
            params += scope_params
    if for_update:
        sql += " FOR UPDATE OF wi"
    if c is None:
        with store._conn() as conn:
            row = store._fetchone(conn, sql, tuple(params))
    else:
        row = store._fetchone(c, sql, tuple(params))
    if not row:
        raise WorkIntakeNotFound(f"Không tìm thấy phiếu {intake_id}")
    return dict(row)


def _audit_cross_tenant(store, row: Mapping, viewer: Viewer, action: str, **extra) -> None:
    if row["tenant_id"] == viewer.tenant_id:
        return
    store.audit(event_type="work_intake.viewed_cross_tenant", actor=viewer.sub,
                tenant_id=row["tenant_id"],
                payload={"intake_id": row["intake_id"], "action": action,
                         "viewer_tenant": viewer.tenant_id, "view_all": viewer.view_all,
                         **extra})


def detail(store, intake_id: str, viewer: Viewer) -> dict:
    """Contract ``WorkIntakeDetail``."""
    row = _load(store, intake_id, viewer)
    _audit_cross_tenant(store, row, viewer, "detail")
    with store._conn() as c:
        events = store._fetchall(c, "SELECT * FROM work_intake_events WHERE intake_id = %s "
                                    "ORDER BY created_at, event_id", (intake_id,))
        files = _files(store, c, intake_id)
        expired = store._fetchone(c, "SELECT count(*) AS n FROM work_intake_attachments "
                                     "WHERE intake_id = %s AND status = 'expired'", (intake_id,))
    return assemble(row, files, events=[dict(e) for e in events],
                    expired=int(dict(expired)["n"]) if expired else 0)


def assemble(row: Mapping, files: list[dict], *, events: list[dict] | None,
             expired: int) -> dict:
    """A row (+ its active files) → ``WorkIntakeDetail``; ``events=None`` leaves the
    timeline out (the json export)."""
    story = as_json(row["story"], {})
    out = {"intake": serialize(row), "story": story, "askback": _askback(row),
           "six_ro": _form(row, files),
           "checklist": _story.checklist(row["title"], story, row["workplace_mode"], files),
           "hours_per_month": _story.hours_per_month(story),
           "duplicate_check": as_json(row.get("duplicate_check"), None),
           "duplicate_ack": _public_ack(as_json(row.get("duplicate_ack"), None)),
           "events": [serialize_event(e) for e in events or []],
           "attachments": [serialize_attachment(f) for f in files],
           "expired_attachments": expired}
    if events is None:
        del out["events"]
    return out


def _public_ack(ack: dict | None) -> dict | None:
    return None if not ack else {k: ack.get(k) for k in ("check_id", "choice", "target_ref",
                                                        "note", "at")}


def attachment_row(store, intake_id: str, attachment_id: str, viewer: Viewer) -> dict:
    """The active attachment row (with ``object_key``) the viewer may download."""
    ticket = _load(store, intake_id, viewer)
    with store._conn() as c:
        row = store._fetchone(c, "SELECT * FROM work_intake_attachments WHERE attachment_id = %s"
                                 " AND intake_id = %s AND status = 'active'",
                              (attachment_id, intake_id))
    if not row:
        raise WorkIntakeNotFound(f"Không tìm thấy tệp {attachment_id}")
    _audit_cross_tenant(store, ticket, viewer, "attachment", attachment_id=attachment_id)
    return dict(row)


# ── owner: create, story, answers, 6 RÕ ─────────────────────────────────────

def _pair(mode: str, chain: str | None, tenant_id: str | None) -> tuple[str, str]:
    """THE workplace rule: ``(mode, chain)`` must be one of the tenant's options
    (:func:`workplace_options_for`). No chain ⇒ the mode's only option, else a 422."""
    options = workplace_options_for(tenant_id)
    _enum("workplace_mode", mode, WORKPLACE_MODES)
    _enum("workplace_mode", mode, tuple(dict.fromkeys(m for m, _ in options)))
    chains = [ch for m, ch in options if m == mode]
    if chain is None and len(chains) == 1:
        chain = chains[0]
    if chain not in chains:
        raise WorkIntakeValidationError(
            f"workplace_chain không hợp lệ: {chain!r} (cho phép với {mode}: {tuple(chains)})")
    return mode, chain


def create(store, viewer: Viewer, *, title: str, workplace_mode: str,
           workplace_chain: str | None = None, submitter_domains: Iterable[str] = ()) -> dict:
    """A new draft (no code yet) → contract ``WorkIntake``. ``submitter_domains`` (D44):
    every domain of the submitter NOW (any rank, the caller derives them from
    ``principal_pairs``) — frozen on the ticket, what a lead's scope meets."""
    if not viewer.tenant_id or not viewer.sub:
        raise WorkIntakeNotFound("chưa có tenant")
    mode, chain = _pair(workplace_mode, workplace_chain, viewer.tenant_id)
    title = _redact({"t": _title(title)})["t"]
    now, intake_id = store._now(), f"wi_{uuid4().hex[:16]}"
    row = {"intake_id": intake_id, "tenant_id": viewer.tenant_id}
    with store._conn() as c:
        store._exec(c, "INSERT INTO work_intake (intake_id, tenant_id, submitter_sub, "
                       "workplace_mode, workplace_chain, title, created_at, updated_at, "
                       "submitter_domains) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (intake_id, viewer.tenant_id, viewer.sub, mode, chain, title, now, now,
                     sorted({d for d in submitter_domains if d})))
        _event(store, c, row, actor_sub=viewer.sub, actor_kind="submitter", kind="created",
               now=now, to_status="draft")
    store.audit(event_type="work_intake.created", actor=viewer.sub, tenant_id=viewer.tenant_id,
                payload={"intake_id": intake_id, "workplace_mode": mode,
                         "workplace_chain": chain})
    return serialize(_load(store, intake_id, None))


def _enum(field: str, value: Any, allowed: tuple[str, ...]) -> str:
    if value not in allowed:
        raise WorkIntakeValidationError(f"{field} không hợp lệ: {value!r} (cho phép: {allowed})")
    return value


def save_story(store, viewer: Viewer, intake_id: str, *, story: Any, expected_revision: Any,
               title: Any = None, workplace_mode: Any = None,
               workplace_chain: Any = None) -> dict:
    """``PUT /story`` (D4): story (+ title / mode) → ``WorkIntake``. Editing the story
    after the questions were built flags them stale; a workplace change (mode or chain,
    pre-submit only) also drops the hand edits of Phiếu 6 RÕ (a new form)."""
    clean = redact_story(_story.validate_story(story))
    sets: dict[str, Any] = {"story": clean}
    if title is not None:
        sets["title"] = _redact({"t": _title(title)})["t"]
    if workplace_mode is not None:
        _enum("workplace_mode", workplace_mode, WORKPLACE_MODES)
    if workplace_chain is not None and workplace_mode is None:
        raise WorkIntakeValidationError("workplace_chain cần đi kèm workplace_mode")
    with store._conn() as c:
        row = _load(store, intake_id, viewer, c=c, for_update=True, owner=True)
        _need_status(row, EDITABLE)
        _need_rev(row, expected_revision)
        if workplace_mode is not None:
            # Identity is the PAIR; a missing chain keeps the ticket's own when it is still
            # an option of this mode (old rows: NULL = own tenant).
            had = _story.chain_of(row)
            want = workplace_chain
            if want is None and workplace_mode == row["workplace_mode"]:
                want = had
            if (workplace_mode, want) != (row["workplace_mode"], had):
                _need_status(row, PRE_SUBMIT)
                # Only a CHANGE is checked against the ticket's tenant: a draft already in
                # a workplace its tenant no longer offers still saves its story unchanged.
                mode, chain = _pair(workplace_mode, want, row["tenant_id"])
                sets.update(workplace_mode=mode, workplace_chain=chain, six_ro_overrides={})
        ab = _askback(row)
        if ab["questions"] and clean != as_json(row["story"], {}):
            sets["askback"] = {**ab, "questions_stale": True}
        row = _update(store, c, row, store._now(), **sets)
    return serialize(row)


def _check_answers(questions: list[dict], answers: Any) -> list[dict]:
    by_id = {q["question_id"]: q for q in questions}
    if not isinstance(answers, list):
        raise WorkIntakeValidationError("answers phải là một danh sách")
    out, seen = [], set()
    for a in answers:
        qid = a.get("question_id") if isinstance(a, Mapping) else None
        if qid not in by_id or qid in seen:
            raise WorkIntakeValidationError(f"câu hỏi không có hoặc bị lặp: {qid!r}")
        seen.add(qid)
        q, choice = by_id[qid], a.get("choice")
        if choice is not None and choice not in q["options"]:
            raise WorkIntakeValidationError(f"{qid}: lựa chọn không có trong câu hỏi")
        other = _text(f"{qid}.other_text", a.get("other_text"), MAX_NOTE, required=False)
        if other and not q.get("allow_other"):
            raise WorkIntakeValidationError(f"{qid}: câu này không có ô 'Khác'")
        out.append({"question_id": qid, "choice": choice, "other_text": other})
    return out


def save_answers(store, viewer: Viewer, intake_id: str, *, answers: Any,
                 expected_revision: Any, missing_file_notes: Any = None) -> dict:
    """``PUT /answers`` → ``WorkIntake``. ``missing_file_notes`` = ``{step_key: note}``
    (D6), every key a step of the story; omitted = unchanged."""
    with store._conn() as c:
        row = _load(store, intake_id, viewer, c=c, for_update=True, owner=True)
        _need_status(row, ("asking", "need_info"))
        _need_rev(row, expected_revision)
        ab = _askback(row)
        clean = _check_answers(ab["questions"], answers)
        texts = {f"a{i}": a["other_text"] for i, a in enumerate(clean) if a["other_text"]}
        notes = ab["missing_file_notes"]
        if missing_file_notes is not None:
            steps = {s["key"] for s in as_json(row["story"], {}).get("steps") or []}
            if not isinstance(missing_file_notes, Mapping) or not set(missing_file_notes) <= steps:
                raise WorkIntakeValidationError("missing_file_notes: chỉ ghi cho bước có thật")
            notes = {k: _text(f"missing_file_notes.{k}", v, MAX_NOTE, required=False) or ""
                     for k, v in missing_file_notes.items()}
        done = _redact({**texts, **{f"n:{k}": v for k, v in notes.items()}})
        for i, a in enumerate(clean):
            a["other_text"] = done.get(f"a{i}", a["other_text"])
        notes = {k: done[f"n:{k}"] for k in notes}
        row = _update(store, c, row, store._now(),
                      askback={**ab, "answers": clean, "missing_file_notes": notes})
    return serialize(row)


def save_six_clear(store, viewer: Viewer, intake_id: str, *, overrides: Any,
                   expected_revision: Any) -> dict:
    """``PUT /six-clear`` (D5) → ``{six_ro, revision}``; ``six_ro.apply_edits`` is the one
    writer of the hand edits."""
    if not isinstance(overrides, Mapping):
        raise WorkIntakeValidationError("overrides phải là một object")
    edits = dict(overrides)
    done = _redact({k: v for k, v in edits.items() if isinstance(v, str)})
    edits.update({k: done[k] for k in done if k in edits and isinstance(edits[k], str)})
    with store._conn() as c:
        row = _load(store, intake_id, viewer, c=c, for_update=True, owner=True)
        _need_status(row, EDITABLE)
        _need_rev(row, expected_revision)
        files = _files(store, c, intake_id)
        prefilled = six_ro.prefill(title=row["title"], mode=row["workplace_mode"],
                                   story=as_json(row["story"], {}), askback=_askback(row),
                                   files=files)
        now = store._now()
        new = six_ro.apply_edits(as_json(row.get("six_ro_overrides"), {}), edits,
                                 prefilled=prefilled, at=now.isoformat())
        row = _update(store, c, row, now, six_ro_overrides=new)
    return {"six_ro": _form(row, files), "revision": row["revision"]}


__all__ = [
    "EDITABLE", "MAX_NOTE", "MAX_REPLY", "MAX_TITLE", "WORK_INTAKE_REDACTION", "Viewer",
    "assemble", "attachment_row", "create", "detail", "redact_story", "save_answers",
    "save_six_clear", "save_story",
]
