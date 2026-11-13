"""INV-1 server side — values typed BEFORE activation (spec teach-recorded-workflow-e2e
D-2 / R-7 / R-15, Stage 2 B-4).

Harness mapping (rules §0): **Context** (the teach session's ``form_draft`` is the ONE
durable home of what the person typed before a workflow exists) + **Validation**
(fail-loud at both doors: the shape at ``PATCH /teach/{sid}``, the typed values at
activation, where the recording schema is known) + **Governance** (adding somebody
else's address needs ``workflow.edit``, checked before anything is created).

* :func:`merge_form_draft` — ``PATCH /teach/{sid}`` ``form_draft`` is a SHALLOW MERGE
  over the stored draft (sent key replaces, ``null`` removes, absent kept), and the
  typed keys ``timezone`` / ``paramSets`` / ``notifyExtras`` are validated here.
* :func:`precheck_extras_permission` / :func:`activation_timezone` — before the shared
  activate runs.
* :func:`persist_activation_extras` — after the workflow exists and its owner is bound:
  every map step gets its list (``workflow_param_sets_store``, the ONE validator), every
  notify step the extra recipients (``routes_notify_recipients.replace_extra_recipients``,
  the ONE writer), all in ONE transaction closed by the version-pin gate
  (``_assert_mcp_gate``, review NE-7). Everything is validated before anything is
  written; a failure is :class:`ActivationExtrasInvalid` naming the part, nothing of it
  is kept, and the door reverts the workflow.
"""
from __future__ import annotations

from typing import Annotated, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, TypeAdapter, ValidationError

from services.runtime import map_step
from services.runtime import workflow_param_sets_store as param_sets

from .auth import Principal
from .config_tunables import get_map_max_rows
from .error_models import ValidationIssue
from .errors import workflow_problem

TIMEZONE_KEY, PARAM_SETS_KEY, NOTIFY_EXTRAS_KEY = "timezone", "paramSets", "notifyExtras"
TYPED_KEYS = (TIMEZONE_KEY, PARAM_SETS_KEY, NOTIFY_EXTRAS_KEY)
MAX_PARAM_SET_STEPS = 20


class FormDraftInvalid(ValueError):
    """A typed ``form_draft`` key with a malformed value (PATCH ⇒ 422 naming ``key``)."""

    def __init__(self, key: str) -> None:
        self.key = key
        super().__init__(f"form_draft.{key} invalid")


class ActivationExtrasInvalid(ValueError):
    """The pre-activation values cannot be applied to the workflow just created.
    ``part`` is ``paramSets.<step_id>`` or ``notifyExtras``; ``errors`` are
    CodedFieldError items (``{loc, msg, type, key, reason}``)."""

    def __init__(self, part: str, errors: list[dict]) -> None:
        self.part, self.errors = part, errors
        super().__init__(f"{part}: " + "; ".join(str(e.get("msg")) for e in errors))


def _emails_adapter() -> TypeAdapter:
    from .routes_notify_recipients import Email

    return TypeAdapter(Annotated[list[Email], Field(max_length=50)])


def _clean_timezone(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise FormDraftInvalid(TIMEZONE_KEY)
    try:
        ZoneInfo(value.strip())
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise FormDraftInvalid(TIMEZONE_KEY) from None
    return value.strip()


def _clean_param_sets(value: Any) -> dict:
    """``{step_id: {login_policy, rows: [{label, values}]}}`` — the PUT body shape of
    ``routes_workflow_param_sets`` (one schema); ``row_key`` is dropped (minted at
    activation, never chosen by a draft)."""
    from .routes_workflow_param_sets import ParamSetPutBody

    if not isinstance(value, dict) or len(value) > MAX_PARAM_SET_STEPS:
        raise FormDraftInvalid(PARAM_SETS_KEY)
    out: dict[str, dict] = {}
    for step_id, raw in value.items():
        if not isinstance(step_id, str) or not step_id.strip():
            raise FormDraftInvalid(PARAM_SETS_KEY)
        try:
            body = ParamSetPutBody.model_validate(raw)
        except ValidationError:
            raise FormDraftInvalid(PARAM_SETS_KEY) from None
        out[step_id] = {"login_policy": body.login_policy,
                        "rows": [{"label": r.label, "values": dict(r.values)}
                                 for r in body.rows]}
    return out


def _clean_notify_extras(value: Any) -> list[str]:
    try:
        emails = _emails_adapter().validate_python(value)
    except ValidationError:
        raise FormDraftInvalid(NOTIFY_EXTRAS_KEY) from None
    return list(dict.fromkeys(e.lower() for e in emails))


_CLEANERS = {TIMEZONE_KEY: _clean_timezone, PARAM_SETS_KEY: _clean_param_sets,
             NOTIFY_EXTRAS_KEY: _clean_notify_extras}


def merge_form_draft(stored: Any, patch: dict, allowed: set[str]) -> dict:
    """Shallow merge of ``patch`` over ``stored``: a key sent replaces that key, ``None``
    removes it, a key not sent is kept; keys outside ``allowed`` are dropped. A typed
    key with a bad value raises :class:`FormDraftInvalid` (nothing is merged)."""
    merged = dict(stored) if isinstance(stored, dict) else {}
    for key, value in patch.items():
        if key not in allowed:
            continue
        if value is None:
            merged.pop(key, None)
            continue
        cleaner = _CLEANERS.get(key)
        merged[key] = cleaner(value) if cleaner else value
    return merged


def precheck_extras_permission(form_draft: dict, p: Principal, *, tenant_id: str) -> None:
    """Anybody other than the caller's own address needs ``workflow.edit`` (the rule of
    ``PUT /workflows/{id}/notify-recipients``) and a domain inside the tenant's recipient
    policy (the SAME check as that writer, ``_refuse_outside_policy``) — both checked
    BEFORE the workflow exists, so a refusal never leaves a half-created process."""
    from . import routes_notify_recipients as recipients

    mine = (p.email or "").strip().lower()
    others = [e for e in form_draft.get(NOTIFY_EXTRAS_KEY) or [] if e != mine]
    if others and not recipients.has_lifecycle_permission(p, "workflow.edit"):
        raise recipients.RecipientsPermissionDenied(others)
    if others:
        recipients._refuse_outside_policy(tenant=tenant_id, owner_emails=[mine] * bool(mine),
                                          added=others)


def domain_refused(exc: Any) -> ActivationExtrasInvalid:
    """A :class:`RecipientDomainNotAllowed` as the coded activation refusal
    (``type = recipient_domain_not_allowed``, mapped by :func:`extras_problem` to a 422)."""
    return ActivationExtrasInvalid(NOTIFY_EXTRAS_KEY, [{
        "loc": ["form_draft", NOTIFY_EXTRAS_KEY], "type": "recipient_domain_not_allowed",
        "msg": str(exc), "key": NOTIFY_EXTRAS_KEY, "reason": "forbidden"}])


def activation_timezone(body_timezone: str, form_draft: dict) -> str:
    """The activate body's zone, else the one chosen before activation."""
    return body_timezone or str(form_draft.get(TIMEZONE_KEY) or "")


def _validated_param_sets(store: Any, *, tenant_id: str, definition: Any,
                          drafts: dict) -> dict[str, dict]:
    """Every map step's list, validated against its body recording (D-2: a map step
    without rows can never run, so it is refused here, not at the first run). A map fed
    by a run input column (``over.input``, H6) takes its rows from the run's file at run
    start — it has no list to keep, so it needs none here."""
    steps = (definition or {}).get("steps") if isinstance(definition, dict) else None
    map_steps = {s["id"]: s for s in steps or []
                 if map_step.is_map_step(s) and not _rows_from_input(s)}
    for step_id in drafts:
        if step_id not in map_steps:
            raise ActivationExtrasInvalid(f"{PARAM_SETS_KEY}.{step_id}", [{
                "loc": ["form_draft", PARAM_SETS_KEY, step_id], "type": "not_a_map_step",
                "msg": f"bước {step_id!r} không phải bước lặp (map) của quy trình",
                "key": step_id, "reason": "unknown"}])
    ready: dict[str, dict] = {}
    for step_id, step in map_steps.items():
        part = f"{PARAM_SETS_KEY}.{step_id}"
        draft = drafts.get(step_id) or {}
        if not isinstance(draft, dict) or draft.get("rows"):  # MAP-10: PUT body shape again
            try:
                draft = _clean_param_sets({step_id: draft})[step_id]
            except FormDraftInvalid:
                raise ActivationExtrasInvalid(part, [{
                    "loc": ["form_draft", PARAM_SETS_KEY, step_id], "type": "param_invalid",
                    "msg": f"danh sách của bước lặp {step_id!r} sai dạng (nhãn 1–120 ký tự, "
                           f"tối đa {get_map_max_rows()} dòng)", "key": step_id,
                    "reason": "format"}]) from None
        rows = list(draft.get("rows") or [])
        if not rows:
            raise ActivationExtrasInvalid(part, [{
                "loc": ["form_draft", PARAM_SETS_KEY, step_id, "rows"], "type": "rows_required",
                "msg": f"bước lặp {step_id!r} chưa có danh sách để chạy lần lượt",
                "key": step_id, "reason": "missing"}])
        try:
            schema = param_sets.iterate_schema(store, tenant_id=tenant_id, step=step)
            param_sets.validate_rows(schema, rows)
        except param_sets.ParamSetInvalid as exc:
            raise ActivationExtrasInvalid(part, exc.errors) from None
        ready[step_id] = {"rows": rows, "login_policy": draft.get("login_policy") or "fresh"}
    return ready


def _rows_from_input(step: Any) -> bool:
    """A map whose rows come from a run input column (``map.over.input``, H6)."""
    over = (step.get("map") or {}).get("over") if isinstance(step, dict) else None
    return isinstance(over, dict) and "input" in over


def _refused(exc: Any) -> ActivationExtrasInvalid:
    """The version-pin gate (``_assert_mcp_gate``) refusing the extras just written:
    nobody outside the owner may be told without a guarded approval upstream (R-15,
    review NE-7 — refused HERE, not by every later run's snapshot pin)."""
    return ActivationExtrasInvalid(NOTIFY_EXTRAS_KEY, [{
        "loc": ["form_draft", NOTIFY_EXTRAS_KEY], "type": str(exc.reason),
        "msg": "báo cho người ngoài chủ quy trình cần một bước duyệt (có điều kiện) đứng "
               f"trước bước báo — bỏ người nhận thêm hoặc thêm bước duyệt ({exc})",
        "key": NOTIFY_EXTRAS_KEY, "reason": "forbidden"}])


def persist_activation_extras(store: Any, *, workflow_id: str, tenant_id: str,
                              form_draft: dict, p: Principal) -> dict:
    """Apply ``paramSets`` + ``notifyExtras`` to the workflow just activated, in ONE
    transaction that also runs the version-pin gate on what it wrote (review NE-7):
    any refusal rolls back every list and recipient. A re-activation of the same teach
    session inherits each row's ``row_key`` (AD-PI-1). Returns
    ``{param_sets: {step_id: param_set_id}, notify_extras: <count>}``."""
    from services.runtime.workflow_versions.publish import PublishRefused, _assert_mcp_gate

    from ._workflows_lifecycle_state import _load
    from . import routes_notify_recipients as recipients

    row = _load(store, tenant_id, workflow_id)
    definition = row.get("definition")
    ready = _validated_param_sets(store, tenant_id=tenant_id, definition=definition,
                                  drafts=form_draft.get(PARAM_SETS_KEY) or {})
    extras = list(form_draft.get(NOTIFY_EXTRAS_KEY) or [])
    steps = recipients.notify_step_ids(definition)
    # R-15: the owner is the default recipient of every notify step — record their claim
    # address now, extras or not (the worker has no other reliable way to address them).
    owner, mine = recipients.owner_of(row), (p.email or "").strip().lower()
    written: dict[str, dict] = {}
    changes: list[tuple[str, list[str], list[str]]] = []
    try:
        with store._conn() as c:
            cur = c.cursor()
            for step_id, draft in ready.items():
                prior = param_sets.lineage_rows(store, c, tenant_id=tenant_id,
                                                workflow_id=workflow_id, step_id=step_id)
                try:
                    written[step_id] = param_sets.replace_rows(
                        store, tenant_id=tenant_id, workflow_id=workflow_id,
                        step_id=step_id, rows=param_sets.adopt_row_keys(draft["rows"], prior),
                        login_policy=draft["login_policy"], actor=p.username, conn=c,
                        adopt_keys={r["row_key"] for r in prior if r.get("row_key")})
                except param_sets.ParamSetInvalid as exc:
                    raise ActivationExtrasInvalid(f"{PARAM_SETS_KEY}.{step_id}",
                                                  exc.errors) from None
            if steps and mine and owner and p.username == owner:
                recipients.store_owner_rows(cur, tenant_id, workflow_id, steps, owner, mine)
            for step_id in steps if extras else []:
                added, removed = recipients.replace_extra_recipients(
                    cur, row=row, step_id=step_id, emails=extras, p=p)
                changes.append((step_id, added, removed))
            _assert_mcp_gate(cur, definition, tenant_id, workflow_id)
    except PublishRefused as exc:
        raise _refused(exc) from None
    except recipients.RecipientDomainNotAllowed as exc:
        raise domain_refused(exc) from None
    except recipients.RecipientsPermissionDenied as exc:
        raise ActivationExtrasInvalid(NOTIFY_EXTRAS_KEY, [{
            "loc": ["form_draft", NOTIFY_EXTRAS_KEY], "type": "permission_denied",
            "msg": str(exc), "key": NOTIFY_EXTRAS_KEY, "reason": "forbidden"}]) from None
    for step_id, result in written.items():  # audits after commit (same as the PUT doors)
        param_set = result["param_set"]
        store.audit(event_type="param_set.updated", actor=p.username, tenant_id=tenant_id,
                    payload={"workflow_id": workflow_id, "step_id": step_id,
                             "param_set_id": param_set["param_set_id"],
                             "previous_param_set_id": result["previous_id"],
                             "rows": len(param_set["rows"]),
                             "login_policy": param_set["login_policy"],
                             "added_row_keys": result["added"],
                             "removed_row_keys": result["removed"], "door": "activate"})
    for step_id, added, removed in changes:
        recipients.audit_recipient_changes(store, p=p, tenant=tenant_id, wf_id=workflow_id,
                                           step_id=step_id, added=added, removed=removed)
    return {"param_sets": {k: v["param_set"]["param_set_id"] for k, v in written.items()},
            "notify_extras": len({e for _s, added, _r in changes for e in added})}


_STEP5 = dict(scope="team_creation", phase="activate", phase_label="Kích hoạt",
              phase_label_en="Activate", step_name="Bước 5", step_name_en="Step 5",
              step_task="Thiết lập và kích hoạt quy trình.",
              step_task_en="Configure and activate the workflow.")


def extras_problem(exc: ActivationExtrasInvalid, session_id: str):
    """422 ``VALIDATION_ERROR`` naming the part; the coded items ride as
    ``param_errors`` (same items as ``PUT /workflows/{id}/param-sets/{step}``)."""
    return workflow_problem(
        "VALIDATION_ERROR",
        detail=f"Chưa kích hoạt: phần “{exc.part}” chưa hợp lệ.",
        detail_en=f"Not activated: “{exc.part}” is invalid.",
        resolution="Sửa phần được nêu trong biểu mẫu kích hoạt rồi kích hoạt lại.",
        resolution_en="Correct the named part of the activation form, then activate again.",
        resource_id=session_id, field=exc.part,
        errors=[ValidationIssue(code=str(e.get("type") or "invalid").upper(),
                                detail=str(e.get("msg") or exc.part),
                                pointer="/" + "/".join(str(x) for x in e.get("loc") or []))
                for e in exc.errors],
        extensions={"part": exc.part, "param_errors": exc.errors}, **_STEP5)


def denied_problem(session_id: str):
    return workflow_problem(
        "PERMISSION_DENIED",
        detail="Thêm người nhận khác ngoài chính anh chị cần quyền sửa quy trình (workflow.edit).",
        detail_en="Adding recipients other than yourself needs the workflow.edit permission.",
        resolution="Bỏ người nhận khác hoặc nhờ người có quyền kích hoạt.",
        resolution_en="Remove the other recipients or ask someone with the permission.",
        resource_id=session_id, field=NOTIFY_EXTRAS_KEY,
        extensions={"part": NOTIFY_EXTRAS_KEY}, **_STEP5)


__all__ = [
    "ActivationExtrasInvalid", "FormDraftInvalid", "TYPED_KEYS", "activation_timezone",
    "denied_problem", "domain_refused", "extras_problem", "merge_form_draft",
    "persist_activation_extras",
    "precheck_extras_permission",
]
