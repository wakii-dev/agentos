"""Lane A2 — constrained intake EXTRACTOR (R-01).

Spec: ``docs/specs/teams-new-intake-mapping-layer.html`` (R-01 constrained
extraction at AUTHORING; R-08 open-PII-mask-on-the-intake-path policy).

CORE INVARIANT (R-01): at AUTHORING time the LLM's *only* job is to populate the
fixed :data:`~services.runtime.ai.intake_schema.INTAKE_SCHEMA` from the doc /
description. It must NOT emit a graph, skills, or edges — only the schema. The
deterministic builder + the user-confirmed mappings (the mapper lane, then
compose) turn the intake into a flow. This module enforces that constraint:

* it calls the LLM through ``LLMService.complete_with_tool`` with
  ``tools=[INTAKE_TOOL_SCHEMA]`` and ``tool_choice={"type":"tool",
  "name":"submit_intake"}`` — exactly the ``job_analyzer`` pattern, but
  CONSTRAINED to the intake shape (never an analysis / never a graph);
* it validates the tool_input against :func:`validate_intake` — fail-LOUD on a
  miss, with a single retry-on-mismatch (the existing structured-output pattern);
* a deterministic MOCK path fills a plausible, schema-valid IntakeSchema from the
  text so CI runs without an API key (mock parity, A2).

This module is ADDITIVE + FEATURE-FLAGGED — it does NOT modify the existing
``job_analyzer`` → ``team_composer`` compose path. A per-tenant flag
``intake.structured`` (default ON / opt-out, owned by the route/wizard) selects this
new front door; this module is the extractor it calls.

R-08 (open PII mask on the intake path): the redaction CALL is kept, but the
masking decision is **flag/policy-driven / overridable**, NOT hardcoded. Two
authorities can open the mask on the intake-EXTRACTION path (BRD → LLM) ONLY:

  * the per-tenant admin flag ``intake.mask_open`` (registered in
    :mod:`services.runtime.admin_flags`, DEFAULT OFF = masked/safe). An admin opts a
    tenant in through the audited admin flags surface; when ON, functional
    identifiers (account numbers, sender emails, usernames, join keys) reach the
    extractor INTACT — masking them corrupts the mapping. This is the primary,
    user-decided switch (R-08).
  * the SoT-store redaction policy resolved through :class:`PolicyRegistry` (which
    already reads the per-tenant override), so Lane G1 can also flip the mask OPEN
    per-tenant via a policy without touching this module. The in-code seed defaults
    to ``mask_identity=True`` (fail-safe).

Either authority opening the mask makes the intake-extraction redaction a no-op
even under strict mode (the flag/policy IS the toggle). The DATA files → dry-run
path is local pandas (no LLM) and is unaffected; passwords / OTP are NEVER carried
in prose (secure vault) regardless of the flag.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from .injection_defense import defended_prompt, validate_output
from .intake_extractor_mock import mock_extract_intake as _mock_extract_intake
from .intake_schema import (
    INTAKE_SCHEMA,
    INTAKE_TOOL_SCHEMA,
    validate_intake,
)
from ._intake_semantic_coverage import semantic_coverage_errors
from .job_analyzer import (
    LLM_UNAVAILABLE_MESSAGE_VI,
    RedactionStrictError,
    llm_unavailable_message,
)
from .llm_service import LLMService, LLMUnavailableError
from .redactor import PolicyRegistry, RedactionPolicy, Redactor

logger = logging.getLogger(__name__)

# ── Redaction policy for the intake path (R-08: POLICY-driven, overridable) ─────
#
# The (domain, feature) key the registry/store resolve against. Keeping it a
# distinct feature from ``analyze_requirement`` is what lets Lane G1 open the
# mask on the INTAKE path ONLY (per-tenant), without weakening the analyzer.
_INTAKE_POLICY_DOMAIN = "generic"
_INTAKE_POLICY_FEATURE = "extract_intake"

# In-code SEED policy. mask_identity=True is the fail-SAFE default *until* G1 ships
# the open-by-default policy in the SoT store; we deliberately do NOT hardcode the
# masking decision at the call site — it is read from the resolved policy below, so
# a store/per-tenant override flips it without a code change (R-08).
_INTAKE_SEED_POLICY = RedactionPolicy(
    domain=_INTAKE_POLICY_DOMAIN,
    feature=_INTAKE_POLICY_FEATURE,
    mask_identity=True,
)


def _ensure_policy_registered() -> None:
    """Register the in-code seed intake policy if the registry has none.

    The registry's ``get`` prefers the SoT store (admin-editable, per-tenant), so
    this only seeds the fail-safe fallback — it never overrides an open policy that
    G1 may have written to the store.
    """
    reg = PolicyRegistry.get_instance()
    try:
        reg.get(_INTAKE_POLICY_DOMAIN, _INTAKE_POLICY_FEATURE)
    except Exception:  # noqa: BLE001 - UnknownPolicyError or store error → seed it
        reg.register(_INTAKE_SEED_POLICY)


def _resolve_intake_policy() -> RedactionPolicy:
    """Resolve the effective intake redaction policy (store → in-code seed).

    The masking decision (``mask_identity``) comes from HERE, never from a literal
    at the call site — that is the R-08 'policy-driven, overridable' contract.
    """
    _ensure_policy_registered()
    return PolicyRegistry.get_instance().get(_INTAKE_POLICY_DOMAIN, _INTAKE_POLICY_FEATURE)


def _apply_redaction(text: str, tenant_id: str) -> tuple[str, dict[str, Any], Any]:
    """Decide how the intake text is redacted before the LLM — POLICY + FLAG-driven (R-08).

    Mirrors ``job_analyzer._apply_redaction`` (honours the global G7 controls) but
    the masking decision is gated on, in order:

      * ``redaction_enabled()`` False → skip (``redaction_disabled_globally``).
      * the per-tenant admin flag ``intake.mask_open`` ON → skip, recording the
        rationale ``intake_mask_open_by_flag`` (R-08: the tenant has DELIBERATELY,
        through the audited admin flags surface, opted the intake-extraction path
        into leaving functional identifiers — account numbers, sender emails,
        usernames, join keys — intact so the mapper sees the real parameters).
        DEFAULT OFF, so until an admin opts a tenant in the masked/safe path below
        applies unchanged. This holds EVEN under strict mode — the flag is the
        explicit per-tenant authority on WHETHER intake identity is masked.
      * resolved policy ``mask_identity`` False → skip, recording the rationale
        ``intake_mask_open_by_policy`` (the SoT-store policy path Lane G1 may use to
        open the mask without a flag). Also holds under strict mode.
      * ``redaction_strict()`` True (and not opened above) → fail-closed: redact with
        the intake policy and verify no identity leaked, else refuse.
      * else (default, masked) → skip the user-uploaded doc but RECORD the reason
        (``user_uploaded_doc_with_ui_disclaimer``), same as the analyzer.

    Returns ``(llm_text, redaction_report, token_map)``. ``token_map`` is None when
    nothing was redacted; the caller restores strict-mode sentinels via it.
    """
    from services.api.config import intake_mask_open, redaction_enabled, redaction_strict

    _rt = tenant_id or None
    if not redaction_enabled(tenant_id=_rt):
        return text, {"tokens_created": 0, "skipped": True,
                      "reason": "redaction_disabled_globally"}, None

    # R-08: the per-tenant admin flag is the explicit, audited switch that opens the
    # intake-extraction mask so functional identifiers reach the extractor intact.
    # DEFAULT OFF (masked). When ON it takes precedence over the seed policy and even
    # over strict mode — it is a deliberate per-tenant security decision, NOT a silent
    # raw send. Resolved fail-open to env/default if the config table is unreachable
    # (the override can only WEAKEN masking, so an unreadable store must keep it OFF).
    if intake_mask_open(tenant_id=_rt):
        return text, {"tokens_created": 0, "skipped": True,
                      "reason": "intake_mask_open_by_flag"}, None

    policy = _resolve_intake_policy()
    # R-08: the policy owns the masking decision. An open policy (mask_identity
    # False) means functional identifiers (account numbers, join keys, emails)
    # reach the mapper intact — masking them corrupts the mapping. This is NOT a
    # silent raw send: it is the explicit, per-tenant, audited policy.
    if not policy.mask_identity:
        return text, {"tokens_created": 0, "skipped": True,
                      "reason": "intake_mask_open_by_policy"}, None

    if redaction_strict(tenant_id=_rt):
        redactor = Redactor()
        redacted, token_map = redactor.redact(text, policy, tenant_id=tenant_id)
        # Fail-closed: strict mode MUST NOT silently send raw PII.
        if not isinstance(redacted, str):
            raise RedactionStrictError(
                "strict redaction produced a non-string result; refusing to send raw text"
            )
        try:
            redactor.assert_no_leak(redacted, text, policy, tenant_id=tenant_id)
        except AssertionError as exc:
            raise RedactionStrictError(
                f"strict redaction left identity in output: {exc}"
            ) from exc
        return redacted, {"tokens_created": len(token_map.items()), "skipped": False,
                          "reason": "strict_mode_identity_redaction",
                          "token_map_id": token_map.id}, token_map

    return text, {"tokens_created": 0, "skipped": True,
                  "reason": "user_uploaded_doc_with_ui_disclaimer"}, None


# ── System prompt (CONSTRAINED to extraction; never compose a graph) ─────────────

# System prompt (CONSTRAINED to extraction) lives in the pure ``_intake_extractor_prompt``
# sibling module (500-LOC guardrail). Imported here so ``extract_intake`` uses it unchanged.
from ._intake_extractor_prompt import _SYSTEM_PROMPT  # noqa: E402


# ── Public API ──────────────────────────────────────────────────────────────────

def extract_intake(
    doc_text_or_description: str,
    *,
    tenant_id: str = "",
    llm: LLMService | None = None,
    mock: bool | None = None,
    locale: str = "vi",
) -> dict[str, Any]:
    """Extract a structured IntakeSchema from a doc / description (R-01).

    The LLM ONLY fills :data:`INTAKE_SCHEMA`; it never composes a graph. The
    candidate is validated with :func:`validate_intake` (fail-loud); on a schema
    miss the LLM is retried once at temperature 0 (the structured-output pattern),
    then rejected.

    Args:
        doc_text_or_description: the requirement text or short description.
        tenant_id: tenant for redaction-policy resolution + LLM routing/metrics.
        llm: an :class:`LLMService` (constructed lazily when omitted, live path).
        mock: force mock (True) / live (False); None → ``config.llm_mock_enabled``.
        locale: language for the LLM's text fields ("vi" default, else English).

    Returns a dict with a STABLE shape::

        {
          "ok": bool,
          "data": {"intake": IntakeSchema} | absent,
          "error": str | absent,          # LLM_UNAVAILABLE / INVALID_INTAKE_OUTPUT / REDACTION_FAILED
          "message"/"message_vi": str,     # friendly copy on LLM_UNAVAILABLE
          "validation_errors": list[str],  # on INVALID_INTAKE_OUTPUT
          "security_events": list[str],
          "redaction_report": dict,
        }

    NEVER emits skills / edges / a graph — only the schema (the invariant R-01).
    """
    from services.api.config import llm_mock_enabled

    use_mock = llm_mock_enabled(mock)
    security_events: list[str] = []
    text = doc_text_or_description or ""

    # Step 1: PII redaction — POLICY-driven (R-08). See _apply_redaction. In strict
    # mode a redaction that cannot guarantee a PII-free payload fails CLOSED.
    try:
        llm_text, redaction_report, token_map = _apply_redaction(text, tenant_id)
    except RedactionStrictError as exc:
        logger.warning("Strict redaction refused the intake request: %s", exc)
        return {
            "ok": False,
            "error": "REDACTION_FAILED",
            "security_events": [*security_events, f"redaction_strict_refused: {exc}"],
            "redaction_report": {"tokens_created": 0, "skipped": False,
                                 "reason": "strict_mode_refused"},
        }

    # Step 2: Injection defense (layers 1-3) on the (possibly redacted) text.
    lang_instruction = (
        "\n\nIMPORTANT: Respond ALL text fields (goal, descriptions, rationale) in Vietnamese (tiếng Việt)."
        if locale.startswith("vi") else
        "\n\nIMPORTANT: Respond ALL text fields (goal, descriptions, rationale) in English."
    )
    system_prompt = _SYSTEM_PROMPT + lang_instruction
    if not use_mock and llm_text:
        from .guard import guard_plane_data
        from .guard.guard_plane_client import DataSegment

        isolated = guard_plane_data.isolate(
            [DataSegment("upload", llm_text, "upload:intake")], "retrieval", "intake_upload")
        if isolated.blocked:
            return guard_plane_data.blocked_intake(security_events, redaction_report)
        llm_text = isolated.texts[0]
        if isolated.system_line:
            system_prompt = f"{system_prompt}\n\n{isolated.system_line}"
    final_system, wrapped_user, defense_events = defended_prompt(system_prompt, llm_text)
    security_events.extend(defense_events)

    # Step 3: LLM call (constrained tool_use) or deterministic mock.
    if use_mock:
        # Deterministic mock fills a plausible, schema-valid intake from the
        # ORIGINAL text (keyword heuristic) — mock parity for CI without a key.
        intake = _mock_extract_intake(text, locale=locale)
    else:
        if llm is None:
            llm = LLMService()
        try:
            intake = _call_llm(llm, final_system, wrapped_user, tenant_id)
        except LLMUnavailableError as exc:
            logger.warning("extract_intake: LLM unavailable: %s", exc)
            return {
                "ok": False,
                "error": "LLM_UNAVAILABLE",
                "message": llm_unavailable_message(locale),
                "message_vi": LLM_UNAVAILABLE_MESSAGE_VI,
                "security_events": [*security_events, f"llm_unavailable: {exc}"],
                "redaction_report": redaction_report,
            }
        # Strict mode redacts before the LLM; restore echoed «NAME_n» sentinels so a
        # masked token never reaches the intake (mock path has no token_map → no-op).
        if token_map is not None and isinstance(intake, dict):
            intake = Redactor().unredact_obj(intake, token_map)

    # Step 4: Constrain output to the schema (fail-loud, R-01). validate_intake
    # also runs the Layer-4 injection blocklist via validate_output for parity with
    # the analyzer's defense; both must pass.
    if not isinstance(intake, dict):
        return {
            "ok": False,
            "error": "INVALID_INTAKE_OUTPUT",
            "validation_errors": ["<root>: extractor returned a non-object"],
            "security_events": security_events,
            "redaction_report": redaction_report,
        }

    intake = _normalize_intake(intake)
    intake = _normalize_document_source_choice(text, intake)

    # Layer-4 blocklist (injection) on top of the intake schema check.
    _l4_ok, l4_violations = validate_output(intake, INTAKE_SCHEMA)
    if not _l4_ok:
        # Only the blocklist matches are an injection signal; schema violations are
        # reported below by validate_intake (which is the fail-loud authority and
        # also covers the cross-field cron rule). Keep blocklist hits as events.
        blocklist_hits = [v for v in l4_violations if v.startswith("blocklist_match")]
        security_events.extend(blocklist_hits)
        if blocklist_hits:
            logger.warning("Intake output tripped injection blocklist: %s", blocklist_hits)
            return {
                "ok": False,
                "error": "INVALID_INTAKE_OUTPUT",
                "validation_errors": blocklist_hits,
                "security_events": security_events,
                "redaction_report": redaction_report,
            }

    errors = validate_intake(intake)
    errors.extend(semantic_coverage_errors(text, intake))
    if errors:
        logger.warning("Intake schema validation failed: %s", errors)
        security_events.extend(f"intake_schema_violation: {e}" for e in errors)
        return {
            "ok": False,
            "error": "INVALID_INTAKE_OUTPUT",
            "validation_errors": errors,
            "security_events": security_events,
            "redaction_report": redaction_report,
        }

    return {
        "ok": True,
        "data": {"intake": intake},
        "security_events": security_events,
        "redaction_report": redaction_report,
    }


def _normalize_intake(intake: dict[str, Any]) -> dict[str, Any]:
    """Fill the schema-required arrays Claude tends to omit when empty.

    The model returns no key (rather than ``[]``) for an empty array; the intake
    schema requires the keys present. This mirrors ``job_analyzer``'s normalization
    so a genuinely-empty section validates instead of failing on a missing key.
    Does NOT invent content — only the empty containers + a manual schedule default.
    """
    out = dict(intake)
    for key in ("sources", "sessions", "transforms", "output"):
        if key not in out or out[key] is None:
            out[key] = []
    if "goal" not in out or out["goal"] is None:
        out["goal"] = ""
    sched = out.get("schedule")
    if not isinstance(sched, dict):
        out["schedule"] = {"mode": "manual"}
    # RC-3: canonicalize each group transform's agg ARRAY ([{column|field, func}]) → the
    # canonical {col: func} MAP. The live extractor sometimes emits the array, which both
    # the FE GroupPicker (asAggMap → {}) and the build readiness (_normalize_aggregations →
    # []) used to drop, falsely reporting "needs agg". Coercing HERE (the extraction
    # boundary) makes the PERSISTED intake carry ONE agg shape the FE + readiness + build
    # all read. A non-list agg (already the map) or an unusable array is left untouched.
    transforms = out.get("transforms")
    if isinstance(transforms, list):
        from ._intake_agg_rules import canonicalize_transform_agg
        from services.runtime.specs.expr_rewrite import rewrite_safe_idioms

        normalized_transforms = [canonicalize_transform_agg(t) for t in transforms]
        for transform in normalized_transforms:
            if not isinstance(transform, dict) or transform.get("op") != "derive":
                continue
            params = transform.get("params")
            if not isinstance(params, dict):
                continue
            if isinstance(params.get("expr"), str):
                params["expr"] = rewrite_safe_idioms(params["expr"])
            for key in ("derivations", "rules"):
                items = params.get(key)
                if not isinstance(items, list):
                    continue
                for item in items:
                    if isinstance(item, dict) and isinstance(item.get("expr"), str):
                        item["expr"] = rewrite_safe_idioms(item["expr"])
        out["transforms"] = normalized_transforms
    return out


_DOC_CUE_RE = re.compile(r"(?i)(tài liệu|document|pdf|docx|markdown|html|đọc nguyên văn)")
_UPLOAD_CUE_RE = re.compile(r"(?i)(upload|tải lên|đính kèm|file từ người dùng|tài liệu từ người dùng)")
_URL_CUE_RE = re.compile(r"(?i)(https|\burl\b|đường dẫn|link công khai)")
_ALTERNATIVE_RE = re.compile(r"(?i)(hoặc|or|một trong hai)")


def _normalize_document_source_choice(text: str, intake: dict[str, Any]) -> dict[str, Any]:
    """Make document upload/URL alternatives one selectable fetch source.

    The intake source list models simultaneous producers. Natural-language "upload OR URL"
    is instead one producer with a transport choice; leaving two sources makes the generic
    table readiness gate demand a join. URL-only prose must likewise not gain an invented
    upload source. This boundary repair is deterministic and limited to document sources.
    """
    out = dict(intake)
    sources = [dict(source) for source in out.get("sources") or [] if isinstance(source, dict)]
    document_inputs = [
        source for source in sources
        if source.get("role") != "output" and (
            source.get("content_kind") == "document"
            or _DOC_CUE_RE.search(f"{source.get('name') or ''} {source.get('description') or ''}")
        )
    ]
    if not document_inputs:
        return out
    wants_upload = bool(_UPLOAD_CUE_RE.search(text))
    wants_url = bool(_URL_CUE_RE.search(text))
    alternatives = wants_upload and wants_url and bool(_ALTERNATIVE_RE.search(text))
    doc_ids = {id(source) for source in document_inputs}
    keep: dict[str, Any] | None = None
    if alternatives:
        keep = next((source for source in document_inputs if source.get("kind") in {"file", "folder"}), document_inputs[0])
        keep["kind"] = "file"
        keep["content_kind"] = "document"
        keep["source_options"] = ["upload", "url"]
    elif wants_url and not wants_upload:
        keep = next((source for source in document_inputs if source.get("kind") == "api"), document_inputs[0])
        keep["kind"] = "api"
        keep["content_kind"] = "document"
    elif wants_upload and not wants_url:
        keep = next((source for source in document_inputs if source.get("kind") in {"file", "folder"}), document_inputs[0])
        keep["kind"] = "file"
        keep["content_kind"] = "document"
    if keep is None:
        return out
    out["sources"] = [source for source in sources if id(source) not in doc_ids or source is keep]
    # Once the alternatives have become one logical source (or URL-only has had its
    # invented upload removed), a generic merge/join has no second producer. It is the
    # extractor's table fallback, not user intent; remove it. Explicit document extraction
    # operations are not touched.
    out["transforms"] = [
        transform for transform in out.get("transforms") or []
        if not (isinstance(transform, dict) and transform.get("op") in {"merge", "join"})
    ]
    return out


def _call_llm(
    llm: LLMService, system_prompt: str, user_prompt: str, tenant_id: str
) -> dict[str, Any] | None:
    """Call the LLM with the CONSTRAINED intake tool. Retry once on a schema miss.

    The retry-on-mismatch follows the existing structured-output pattern: the first
    call uses the default tier; if the tool_input is missing OR fails
    :func:`validate_intake`, retry once before giving up. The caller re-validates
    (fail-loud) regardless — this only buys a second chance to get a clean shape.
    """
    metadata = {
        "tenant_id": tenant_id or "__default__",
        "dataset_kind": "synthetic",
    }

    def _one_call(repair: str = "") -> dict[str, Any] | None:
        resp = llm.complete_with_tool(
            feature="analyze_requirement",  # reuse the analyzer feature tier/route
            system_prompt=system_prompt,
            user_prompt=user_prompt + repair,
            tools=[INTAKE_TOOL_SCHEMA],
            tool_choice={"type": "tool", "name": "submit_intake"},
            metadata=metadata,
        )
        return resp.tool_input

    candidate = _one_call()
    # Retry on structural OR semantic incompleteness. The second call sees the exact
    # missing-intent diagnostics, so it can repair the full intake rather than guess.
    normalized = _normalize_intake(candidate) if isinstance(candidate, dict) else candidate
    mismatch = validate_intake(normalized)
    if isinstance(normalized, dict):
        mismatch.extend(semantic_coverage_errors(user_prompt, normalized))
    if candidate is None or mismatch:
        logger.warning("Intake tool_use incomplete (%s); retrying once", mismatch)
        repair = (
            "\n\nYour first extraction was incomplete. Correct every issue below and submit "
            "the FULL intake again:\n- " + "\n- ".join(mismatch)
        ) if mismatch else ""
        retry = _one_call(repair)
        if retry is not None:
            return retry
    return candidate
