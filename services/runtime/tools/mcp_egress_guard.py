"""Outbound data guard for the external zone (spec mcp-external-gateway R-6/R-7, T-6).

Harness mapping (rules §0): **Security** (data class + redactor + content guard) ·
**Governance** (a person approved THIS content) · **Observability** (every block is
metered and audited with its reason).

The worker calls :func:`enforce_egress` for every WRITE to a ``zone=external`` server,
before the hub dials (T-10). Nothing leaves unless every check passes, in this order:

1. **data class** — the classes the outbound content carries (the write step's own
   ``data_classes`` if it declares them, else the workflow's) against the policy table
   in the spec: none declared ⇒ block; sensitive / unknown / business-internal ⇒ block;
   personal ⇒ only to ``audience=direct``; ``marketing_public`` ⇒ only when the tool
   lists it in its ``egress_classes``. A ``requires_consent`` tool needs a
   ``consent_ref`` argument.
2. **redactor** (``ai/redactor.py``, NER required) — any identifier in a public text ⇒
   block; in a direct message only the recipient's own identifiers may appear.
3. **content guard** — ``guard.check_output`` on surface ``external_publish``, policy
   fail-closed: an endpoint error is a block; a block names its policy group.
4. **approval** — L3+, ``audience ≠ none`` or untrusted lineage (T-7) ⇒ an APPROVED
   approval of this run, decided by a person, whose ``egress_bindings`` entry for this
   step carries the SAME content hash. Content changed after approval ⇒ block.

Any fault inside a check is a block (fail-closed), never a pass. A block raises
:class:`EgressBlocked` (``stage``, ``reason``), increments
``agentos_mcp_external_guard_blocks_total{stage,reason}`` and writes an audit event that
carries no content (hash, classes, reason only).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from prometheus_client import Counter

from services.runtime import data_classes as dc
from services.runtime.ai import guard
from services.runtime.ai.guard import SURFACE_EXTERNAL_PUBLISH

from services.runtime.object_refs import SCHEMES

from .approval_preview import REF_MASK
from .mcp_policy import requires_approval

logger = logging.getLogger("agentos.runtime.tools.mcp_egress_guard")

SURFACE = SURFACE_EXTERNAL_PUBLISH

AUDIENCE_PUBLIC, AUDIENCE_DIRECT, AUDIENCE_NONE = "public", "direct", "none"
AUDIENCES = (AUDIENCE_PUBLIC, AUDIENCE_DIRECT, AUDIENCE_NONE)

STAGE_DATA_CLASS, STAGE_CONSENT, STAGE_REDACTOR = "data_class", "consent", "redactor"
STAGE_GUARD, STAGE_APPROVAL = "guard", "approval"
#: A fault outside the four checks (a bug) — still a block, never a pass.
STAGE_INTERNAL = "internal"
STAGES = (STAGE_DATA_CLASS, STAGE_CONSENT, STAGE_REDACTOR, STAGE_GUARD, STAGE_APPROVAL,
          STAGE_INTERNAL)

#: Key of the approval payload list that binds an approval to outbound content (defined
#: in the sandbox-safe ``mcp_egress_bindings``, which the workflow body imports).
from .mcp_egress_bindings import BINDINGS_KEY  # noqa: E402
#: Argument a ``requires_consent`` tool must carry (vendor-rest ``vr_profile``).
CONSENT_ARG = "consent_ref"
#: ``decided_by`` of an approval no person decided (guard-false skip, policy auto-approve).
_SYSTEM_DECIDER = re.compile(r"^(system)(:.*)?$")
#: Audit event of a block (payload: stage, reason, hash, classes — never content).
AUDIT_EVENT_BLOCKED = "tool.egress.blocked"

GUARD_BLOCKS = Counter(
    "agentos_mcp_external_guard_blocks_total",
    "Outbound calls to the external zone blocked before any byte left, by check",
    ["stage", "reason"],
)

_PATH_PARAM = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_DIGITS = re.compile(r"\D+")
_MAX_DEPTH = 16


class EgressBlocked(Exception):
    """The call must not leave. ``stage`` ∈ :data:`STAGES`; ``reason`` is a bounded
    code (or, at the guard stage, the policy group that blocked)."""

    def __init__(self, stage: str, reason: str, message: str, *,
                 detail: Mapping[str, Any] | None = None) -> None:
        self.stage, self.reason, self.detail = stage, reason, dict(detail or {})
        super().__init__(f"{stage}/{reason}: {message}")


@dataclass(frozen=True)
class ToolEgressPolicy:
    """What a vendor tool may carry out. Built from the profile tool entry (T-4/T-5)."""

    audience: str
    egress_classes: tuple[str, ...] = ()
    requires_consent: bool = False
    #: Arguments that address a vendor object (path params): opaque ids, not content.
    id_args: tuple[str, ...] = ()

    @classmethod
    def from_profile_tool(cls, tool: Mapping[str, Any]) -> "ToolEgressPolicy":
        """An unknown or missing audience is ``public`` (the strictest — fail-closed)."""
        audience = str(tool.get("audience") or "")
        return cls(
            audience=audience if audience in AUDIENCES else AUDIENCE_PUBLIC,
            egress_classes=tuple(str(c) for c in (tool.get("egress_classes") or ())),
            requires_consent=bool(tool.get("requires_consent")),
            id_args=tuple(_PATH_PARAM.findall(str(tool.get("path") or ""))),
        )


@dataclass(frozen=True)
class EgressRequest:
    """One outbound write, as the hub sees it just before the dial."""

    tenant_id: str
    server_key: str
    tool_name: str
    arguments: Mapping[str, Any]
    policy: ToolEgressPolicy
    #: Classes of THIS content: the write step's ``data_classes``, else the workflow's.
    data_classes: tuple[str, ...]
    #: Effective level (``mcp_gate.mcp_step_levels``); empty ⇒ treated as L3.
    delegation_level: str = ""
    run_id: str | None = None
    step_id: str | None = None
    #: Arguments that hold the recipient of a direct message (their values are the
    #: recipient's own identifiers, the only ones a direct message may contain).
    recipient_args: tuple[str, ...] = ()
    #: External-zone steps in this write's lineage (``mcp_provenance.untrusted_lineage``).
    untrusted_sources: tuple[str, ...] = ()
    requester: str | None = None
    #: The vendor connection the write is sent as (``mcp_egress_bindings.bound_account``:
    #: ``{credential_id, account_ref}``) — part of the hashed content (T-13 A7).
    account: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class EgressDecision:
    """The call may leave. ``audit_fields`` go on the hub's call audit row (R-10)."""

    content_hash: str
    approval_id: str | None
    approved_by: str | None
    guard_checked: bool
    audit_fields: dict[str, Any] = field(default_factory=dict)


Audit = Callable[[str, dict], None]


# ── content hash + approval binding ──────────────────────────────────────────
#: Card display bounds of a binding's ``arguments`` (the hash always covers the full ones).
ARG_STRING_CAP = 2000
_ARG_ITEMS_CAP = 50
_ARG_TOTAL_CAP = 32_000


def egress_content_hash(server_key: str, tool_name: str, arguments: Mapping[str, Any],
                        account: Mapping[str, Any] | None = None) -> str:
    """``sha256:`` of the canonical JSON of the target + every argument + the vendor
    connection it is sent as. Any change to any argument (text, recipient, consent) or a
    rebind of the connection after approval changes the hash. ``account`` absent ⇒ the
    material is exactly the pre-T-13 one (server, tool, arguments)."""
    material: dict[str, Any] = {"server": server_key, "tool": tool_name, "arguments": arguments}
    if account:
        material["account"] = {"credential_id": account.get("credential_id"),
                               "account_ref": account.get("account_ref")}
    canonical = json.dumps(material, sort_keys=True, ensure_ascii=False,
                           separators=(",", ":"), default=str)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _capped(value: Any, flag: list[bool], depth: int = 0) -> Any:
    """A display copy of ``value``: strings ≤ :data:`ARG_STRING_CAP`, containers ≤ 50 items,
    depth ≤ 16; ``flag[0]`` turns True when anything was cut."""
    if depth > _MAX_DEPTH:
        flag[0] = True
        return "…"
    if isinstance(value, str):
        if value.startswith(SCHEMES):  # a platform file (AD-34): its key stays off the card
            return REF_MASK
        if len(value) > ARG_STRING_CAP:
            flag[0] = True
            return value[:ARG_STRING_CAP] + "…"
        return value
    if isinstance(value, Mapping):
        items = list(value.items())
        if len(items) > _ARG_ITEMS_CAP:
            flag[0] = True
        return {str(k): _capped(v, flag, depth + 1) for k, v in items[:_ARG_ITEMS_CAP]}
    if isinstance(value, (list, tuple)):
        if len(value) > _ARG_ITEMS_CAP:
            flag[0] = True
        return [_capped(v, flag, depth + 1) for v in list(value)[:_ARG_ITEMS_CAP]]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return _capped(str(value), flag, depth)


def approval_binding(*, step_id: str, server_key: str, tool_name: str,
                     arguments: Mapping[str, Any],
                     untrusted_sources: tuple[str, ...] = (),
                     audience: str | None = None,
                     account: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """One entry of ``approvals.payload_json[BINDINGS_KEY]``: the content the approver
    is shown (``arguments``, display-capped) and its hash over the FULL arguments + the
    vendor connection, plus the "nội dung từ bên ngoài" flag the card must display.

    Shape (the Portal card's contract): ``{step_id, server, tool, content_hash,
    external_content, audience?, arguments?, arguments_truncated?}``. No credential
    value is ever part of it (tokens travel in headers, never in arguments)."""
    binding: dict[str, Any] = {
        "step_id": str(step_id), "server": server_key, "tool": tool_name,
        "content_hash": egress_content_hash(server_key, tool_name, arguments, account),
        "external_content": bool(untrusted_sources)}
    if audience in AUDIENCES:
        binding["audience"] = audience
    flag = [False]
    shown = _capped(dict(arguments), flag)
    if len(json.dumps(shown, ensure_ascii=False, default=str)) > _ARG_TOTAL_CAP:
        binding["arguments_truncated"] = True  # too big to show: the card says so
        return binding
    binding["arguments"] = shown
    binding["arguments_truncated"] = flag[0]
    return binding


def load_approval_evidence(conn, *, run_id: str, step_id: str) -> list[dict[str, Any]]:
    """Approved approvals of ``run_id`` that bind ``step_id`` (newest first). ``conn`` is
    a psycopg connection with ``dict_row``; parameterised SQL, JSONB containment."""
    probe = json.dumps([{"step_id": str(step_id)}])
    with conn.cursor() as cur:
        cur.execute(
            "SELECT approval_id, step_id, decided_by, decided_at, "
            "payload_json ->> 'on_behalf_of' AS on_behalf_of, payload_json -> %s AS bindings "
            "FROM approvals WHERE run_id = %s AND status = 'approved' "
            "AND payload_json -> %s @> %s::jsonb ORDER BY decided_at DESC NULLS LAST",
            (BINDINGS_KEY, run_id, BINDINGS_KEY, probe))
        rows = cur.fetchall()
    out = []
    for row in rows:
        for binding in row["bindings"] or []:
            if isinstance(binding, dict) and str(binding.get("step_id")) == str(step_id):
                out.append({**binding, "approval_id": row["approval_id"],
                            "decided_by": row["decided_by"],
                            "approval_step_id": row.get("step_id"),
                            "on_behalf_of": row.get("on_behalf_of")})
    return out


# ── checks ───────────────────────────────────────────────────────────────────
def _block(stage: str, reason: str, message: str, **detail: Any) -> EgressBlocked:
    return EgressBlocked(stage, reason, message, detail=detail)


def _check_data_classes(req: EgressRequest) -> list[str]:
    classes = dc.merge_classes(req.data_classes)
    if not classes:
        raise _block(STAGE_DATA_CLASS, "unclassified",
                     "bước ghi ra ngoài không khai lớp dữ liệu (data_classes)")
    audience = req.policy.audience
    allowed_out = {c.strip().lower() for c in req.policy.egress_classes}
    for name in classes:
        if dc.egress_tier_of_class(name) == dc.EXTERNAL_PUBLIC:
            if name not in allowed_out:
                raise _block(STAGE_DATA_CLASS, "class_not_allowed",
                             f"công cụ không cho lớp {name!r} ra ngoài", data_class=name)
            continue
        if name not in dc.CLASS_CATEGORY:
            raise _block(STAGE_DATA_CLASS, "unknown_class",
                         f"lớp {name!r} chưa được phân loại", data_class=name)
        category = dc.category_of_class(name)
        if category == dc.SENSITIVE:
            raise _block(STAGE_DATA_CLASS, "sensitive_class",
                         f"lớp nhạy cảm {name!r} không được ra Internet", data_class=name)
        if category == dc.PERSONAL:
            if audience == AUDIENCE_DIRECT:
                continue  # only the recipient's own — the redactor proves it (stage 2)
            raise _block(STAGE_DATA_CLASS, "personal_class",
                         f"dữ liệu cá nhân ({name!r}) không được đăng công khai",
                         data_class=name)
        raise _block(STAGE_DATA_CLASS, "internal_only",
                     f"lớp chỉ-nội-bộ {name!r} không được ra Internet", data_class=name)
    return classes


def _check_consent(req: EgressRequest) -> None:
    if req.policy.requires_consent and not str(req.arguments.get(CONSENT_ARG) or "").strip():
        raise _block(STAGE_CONSENT, "consent_missing",
                     "tin chủ động tới khách cần tham chiếu đồng ý (consent_ref)")


def _strings(value: Any, out: list[str], depth: int = 0) -> None:
    if depth > _MAX_DEPTH:
        raise _block(STAGE_REDACTOR, "too_deep", "tham số lồng quá sâu để kiểm")
    if isinstance(value, str):
        if value.strip():
            out.append(value)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        out.append(str(value))  # a phone/ID passed as a JSON number is scanned too (A5)
    elif isinstance(value, Mapping):
        for v in value.values():
            _strings(v, out, depth + 1)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _strings(v, out, depth + 1)


def _norm_id(value: str) -> str:
    digits = _DIGITS.sub("", value)
    return digits[-9:] if len(digits) >= 9 else value.strip().casefold()


def _check_identifiers(req: EgressRequest) -> list[str]:
    """Stage 2: the content texts, REDACTED (what the content guard is shown)."""
    from services.runtime.ai.redactor import RedactionPolicy, Redactor

    skip = set(req.policy.id_args) | {CONSENT_ARG}
    texts: list[str] = []
    for key, value in req.arguments.items():
        if key not in skip:
            _strings(value, texts)
    recipient: set[str] = set()
    for key in req.recipient_args:
        values: list[str] = []
        _strings(req.arguments.get(key), values)
        recipient.update(_norm_id(v) for v in values)
    policy = RedactionPolicy(domain="platform", feature="tools.mcp_egress",
                             mask_identity=True, use_presidio_ner=True, ner_required=True)
    redactor, redacted, found = Redactor(), [], []
    try:
        for text in texts:
            out, token_map = redactor.redact(text, policy, tenant_id=req.tenant_id)
            redacted.append(out)
            found.extend(token_map.items())
    except EgressBlocked:
        raise
    except Exception as exc:  # noqa: BLE001 - fail-CLOSED: unproven text never leaves
        raise _block(STAGE_REDACTOR, "redactor_error",
                     f"không kiểm được định danh trong nội dung ({type(exc).__name__})") from exc
    kinds = sorted({tok.strip("«»").rsplit("_", 1)[0] for tok, _ in found})
    if req.policy.audience == AUDIENCE_DIRECT:
        foreign = [tok for tok, original in found if _norm_id(original) not in recipient]
        if foreign:
            raise _block(STAGE_REDACTOR, "foreign_identifier",
                         "tin nhắn chứa định danh không phải của người nhận", kinds=kinds)
    elif found:
        raise _block(STAGE_REDACTOR, "personal_identifier",
                     "nội dung công khai chứa định danh cá nhân", kinds=kinds)
    return redacted


def _check_guard(conn, req: EgressRequest, redacted: list[str], content_hash: str) -> bool:
    text = "\n".join(redacted).strip()
    if not text:
        return False  # nothing human-readable leaves (ids/enums only)
    context = (f"Nội dung sắp gửi ra ngoài qua {req.server_key}.{req.tool_name} "
               f"(đối tượng: {req.policy.audience})")
    try:
        verdict = guard.check_output(context, text, conn=conn, surface=SURFACE,
                                     tenant_id=req.tenant_id, turn_id=content_hash)
    except Exception as exc:  # noqa: BLE001 - fail-CLOSED: an unjudged text never leaves
        raise _block(STAGE_GUARD, "guard_error",
                     f"không kiểm được nội dung ({type(exc).__name__})") from exc
    if verdict.action == "allow":
        return True
    if verdict.source == "error":
        raise _block(STAGE_GUARD, "guard_error", "bộ lọc nội dung không trả lời được",
                     source=verdict.source)
    raise _block(STAGE_GUARD, verdict.category or "unknown",
                 f"nội dung vi phạm chính sách nhóm {verdict.category!r}",
                 category=verdict.category, action=verdict.action)


def needs_approval(req: EgressRequest) -> bool:
    """L3+, anything addressed to people, or anything fed by external data (R-7)."""
    return (req.policy.audience != AUDIENCE_NONE or bool(req.untrusted_sources)
            or requires_approval(req.delegation_level or "L3"))


def _auto_on_behalf(conn, req: EgressRequest, evidence: dict[str, Any]) -> bool:
    """A ``system:auto`` decision stands for a person (spec auto-approve-and-access-
    confirmation, owner 2026-11-03) ONLY when it names that person (``on_behalf_of``) AND
    the gating approval step of the RUN's own definition is flagged
    ``auto_approve_allowed`` with no ``editable_inputs``. Every other system decision
    (policy, skip, …) stays not-human. Any read fault ⇒ ``False`` (fail closed)."""
    from ..approval_auto_rules import AUTO_DECIDER, step_refusal
    from .mcp_external_call import run_definition

    if str(evidence.get("decided_by")) != AUTO_DECIDER:
        return False
    if not str(evidence.get("on_behalf_of") or "").strip():
        return False
    step_id = str(evidence.get("approval_step_id") or "")
    if not step_id:
        return False
    try:
        definition, _ = run_definition(conn, req.run_id)
    except Exception:  # noqa: BLE001 - fail-CLOSED: unread definition = not allowed
        logger.warning("egress guard: run definition unreadable for %s", req.run_id,
                       exc_info=True)
        return False
    return step_refusal(definition or {}, step_id) is None


def _check_approval(conn, req: EgressRequest, content_hash: str) -> dict[str, Any] | None:
    if not needs_approval(req):
        return None
    if not (req.run_id and req.step_id):
        raise _block(STAGE_APPROVAL, "approval_missing", "thiếu run/step để đối chiếu duyệt")
    try:
        evidence = load_approval_evidence(conn, run_id=req.run_id, step_id=req.step_id)
    except Exception as exc:  # noqa: BLE001 - fail-CLOSED: unread approval = no approval
        raise _block(STAGE_APPROVAL, "approval_unreadable",
                     f"không đọc được duyệt ({type(exc).__name__})") from exc
    human = [e for e in evidence if e.get("decided_by") and (
        not _SYSTEM_DECIDER.match(str(e["decided_by"])) or _auto_on_behalf(conn, req, e))]
    if not evidence:
        raise _block(STAGE_APPROVAL, "approval_missing",
                     "chưa có người duyệt đúng nội dung của bước này")
    if not human:
        raise _block(STAGE_APPROVAL, "approval_not_human",
                     "duyệt tự động không đủ cho nội dung gửi ra ngoài")
    match = next((e for e in human if e.get("content_hash") == content_hash), None)
    if match is None:
        raise _block(STAGE_APPROVAL, "content_changed",
                     "nội dung đã đổi sau khi duyệt (hash lệch)",
                     approval_id=human[0]["approval_id"])
    if req.untrusted_sources and not match.get("external_content"):
        raise _block(STAGE_APPROVAL, "approval_unflagged",
                     "thẻ duyệt không báo 'nội dung từ bên ngoài'",
                     approval_id=match["approval_id"])
    return match


# ── entry point ──────────────────────────────────────────────────────────────
def enforce_egress(conn, request: EgressRequest, *, audit: Audit) -> EgressDecision:
    """Run the four checks in order; return the decision or raise :class:`EgressBlocked`
    (already metered and audited). ``audit(event_type, payload)`` is REQUIRED — the hub
    passes its ``activity_audit`` so the block lands in the run's audit trail."""
    content_hash = egress_content_hash(request.server_key, request.tool_name,
                                       request.arguments, request.account)
    classes: list[str] = []
    try:
        classes = _check_data_classes(request)
        _check_consent(request)
        redacted = _check_identifiers(request)
        guarded = _check_guard(conn, request, redacted, content_hash)
        approval = _check_approval(conn, request, content_hash)
    except EgressBlocked as blocked:
        _record_block(blocked, request, content_hash, classes, audit)
        raise
    except Exception as exc:  # noqa: BLE001 - fail-CLOSED: an unexpected fault blocks
        blocked = _block(STAGE_INTERNAL, "guard_fault", f"lỗi bộ lọc ({type(exc).__name__})")
        _record_block(blocked, request, content_hash, classes, audit)
        raise blocked from exc
    fields = {"content_hash": content_hash, "data_classes": classes,
              "audience": request.policy.audience,
              "approval_id": approval["approval_id"] if approval else None,
              "approved_by": approval["decided_by"] if approval else None,
              "external_content": bool(request.untrusted_sources)}
    return EgressDecision(content_hash=content_hash, approval_id=fields["approval_id"],
                          approved_by=fields["approved_by"], guard_checked=guarded,
                          audit_fields=fields)


def _record_block(blocked: EgressBlocked, req: EgressRequest, content_hash: str,
                  classes: list[str], audit: Audit) -> None:
    try:
        GUARD_BLOCKS.labels(stage=blocked.stage, reason=blocked.reason).inc()
    except Exception:  # noqa: BLE001 - a metric fault must not turn a block into a pass
        logger.debug("egress guard: metric emit failed", exc_info=True)
    payload = {"server": req.server_key, "tool": req.tool_name, "stage": blocked.stage,
               "reason": blocked.reason, "detail": blocked.detail,
               "content_hash": content_hash, "audience": req.policy.audience,
               "data_classes": classes or dc.merge_classes(req.data_classes),
               "step_id": req.step_id, "requester": req.requester,
               "external_content": bool(req.untrusted_sources)}
    try:
        audit(AUDIT_EVENT_BLOCKED, payload)
    except Exception:  # noqa: BLE001 - the block stands even when the audit write fails
        logger.error("egress guard: audit write failed for %s.%s (%s/%s)", req.server_key,
                     req.tool_name, blocked.stage, blocked.reason, exc_info=True)
    logger.warning("egress blocked server=%s tool=%s stage=%s reason=%s", req.server_key,
                   req.tool_name, blocked.stage, blocked.reason)


__all__ = [
    "ARG_STRING_CAP", "AUDIENCES", "AUDIT_EVENT_BLOCKED", "BINDINGS_KEY", "CONSENT_ARG", "EgressBlocked",
    "EgressDecision", "EgressRequest", "GUARD_BLOCKS", "STAGES", "SURFACE",
    "ToolEgressPolicy", "approval_binding", "egress_content_hash", "enforce_egress",
    "load_approval_evidence", "needs_approval",
]
