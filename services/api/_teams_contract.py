"""Front-door contract-gate helpers for teams/new (R-04 / RC-4) — Phase 2.

A single CONTRACT VALIDATOR (services.runtime.ai.contract_validator) makes an
invalid team impossible to publish/activate. It catches AT THE GATE the four
defect classes that otherwise fail SILENTLY at run: orphan node, unresolvable
``${ref}``, missing required op param, undeclared session.
``build_workflow_definition`` already RAISES on the BUILD-HARD structural subset —
MISSING_OP_PARAM always, and ORPHAN_NODE for a truly 0-in/0-out node detached from
a real DAG (→ activate maps to GRAPH_INVALID); UNRESOLVED_REF stays a ⚠️
(documented runtime-deferral). This layer adds the SESSION-DECLARATION gate (which
needs the store + tenant to know what is actually bound) and feeds both the
read-only POST /{session_id}/validate endpoint (FE readiness checklist ✅/⚠️/❌)
and the activate pre-check in ``routes_teams`` — one issue source, no drift.

Extracted from ``routes_teams.py`` (endpoint-file size guardrail): pure helpers,
no route definitions here.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("agentos.api.teams_contract")

# Codes that BLOCK publish/activate at the front-door gate. ORPHAN_NODE is filtered
# to TRULY-disconnected nodes (0-in/0-out) by ``_hard_contract_issues`` below, mirroring
# the build-time gate (a producer feeding a consumer via a graph edge is wired into the
# DAG even when the consumer's spec doesn't ``${ref}`` it). MISSING_OP_PARAM is always
# hard. UNDECLARED_SESSION is included HERE (unlike the build-time gate) because at the
# activate door we CAN resolve the real bound-session state (browser_recording_bindings)
# — a recording-fetch with no live bound login session must not publish (it would fail
# closed at run with "no bound login session"). GRAPH_INVALID is the synthetic code we
# attach when ``build_workflow_definition`` itself raised (a build-hard structural
# defect).
#
# UNRESOLVED_REF is deliberately NON-blocking: it is the documented ``_wire_inputs``
# ambiguous-fan-in case that fail-closes at REF-RESOLUTION at run (the SAME contract the
# build gate honors). It is surfaced as a ⚠️ checklist warning, never an activate block —
# blocking it would break every mock/LLM-composed team that emits an ambiguous fan-in.
_HARD_CONTRACT_CODES = frozenset({
    "ORPHAN_NODE", "MISSING_OP_PARAM", "UNDECLARED_SESSION", "GRAPH_INVALID",
    # P0-A: a chain referencing a column absent from the KNOWN sampled header BLOCKS —
    # it would crash at run time (the very hole this closes). Only emitted by
    # ``contract_validate`` when ``known_columns`` is supplied (header is known).
    "COLUMN_NOT_IN_SAMPLE",
    # #8: a column-reading chain that was NEVER validated against real data (no sample
    # uploaded) BLOCKS activate — always-on, independent of the per-tenant publish gate.
    "NEEDS_SAMPLE_PREFLIGHT",
    # A bound browser-recording FETCH source whose columns could not be loaded (no green
    # test-run / unreadable download) BLOCKS — with a clear, fetch-specific CTA instead of
    # the misleading COLUMN_NOT_IN_SAMPLE (spec intake-fetch-column-sampling, message audit).
    "FETCH_SOURCE_COLUMNS_UNAVAILABLE",
    # teams-unified-flow R-05 (OQ-5, HARD no-silent gate): a synthesized no-op placeholder
    # op the user has not refined BLOCKS activate — promoting the old FE-only warning
    # (WorkerIOFlow) to a backend gate so readiness can never say "sẵn sàng" then run a
    # no-op. ``contract_validate`` emits it by default; an explicit logged override
    # (``allow_unrefined``) suppresses it at the source.
    "NEEDS_REFINEMENT",
    "BUSINESS_RULE_UNCOVERED", "BUSINESS_RULE_AMBIGUOUS",
    "UNSUPPORTED_REPORT_FORMAT",
    "SOURCE_BINDING_UNRESOLVED", "SOURCE_COVERAGE_UNDEFINED", "SOURCE_DATE_MODE_MISMATCH",
    # TD-0205/TD-0207: the persisted samples prove the chain wrong (``_intake_activate_sample_gate``).
    "JOIN_KEY_NOT_UNIQUE", "DERIVE_TEXT_ARITHMETIC", "SOURCE_SAMPLE_UNVERIFIED",
    # TD-1925: a machine step a real run could not replay (``_activate_device_readiness``).
    "DEVICE_STEP_NOT_RECORDED", "DEVICE_STEP_NOT_TESTED",
})


def _hard_contract_issues(issues: list[dict], definition: dict | None) -> list[dict]:
    """The subset of contract issues that BLOCK publish/activate.

    Mirrors the build-time gate's policy EXACTLY (no drift): ORPHAN_NODE blocks only for
    a node DETACHED from a real DAG (the graph has ≥1 edge AND the node has no outgoing
    edge); MISSING_OP_PARAM / UNDECLARED_SESSION / GRAPH_INVALID always block;
    UNRESOLVED_REF is non-blocking (the documented ambiguous-fan-in runtime-deferral).
    Reuses ``spec_workflow._is_build_hard`` for ORPHAN/param so the two gates can never
    diverge — the routes gate only ADDS the session/build codes on top."""
    has_outgoing: set[str] = set()
    graph_has_edges = False
    _is_build_hard = None
    if definition:
        from services.runtime.ai.spec_workflow import (
            _is_build_hard, _nodes_with_outgoing_edge,
        )
        has_outgoing = _nodes_with_outgoing_edge(definition)
        graph_has_edges = bool(definition.get("edges"))
    hard: list[dict] = []
    for i in issues:
        code = i.get("code")
        if code in ("ORPHAN_NODE", "MISSING_OP_PARAM", "UNRESOLVED_REF") and _is_build_hard is not None:
            if _is_build_hard(i, has_outgoing=has_outgoing, graph_has_edges=graph_has_edges):
                hard.append(i)
        elif code in _HARD_CONTRACT_CODES:
            # UNDECLARED_SESSION / GRAPH_INVALID (and the param/orphan codes when no
            # definition is available — fail-closed) block here.
            hard.append(i)
    return hard


def _build_definition_for_validation(
    sess: dict, tenant_id: str, *, source_store=None,
) -> tuple[dict | None, list[dict]]:
    """Build the candidate ``WorkflowDefinition`` for the session, mirroring the
    activate path (graph + skill_specs + resolved recording bindings).

    Returns ``(definition, build_issues)``. ``build_issues`` is non-empty when the
    build itself fails the structural contract gate (``build_workflow_definition``
    raises ``ValueError`` on a hard issue) — surfaced as a synthetic GRAPH_INVALID
    issue so the checklist + the activate gate see it without a 500. ``definition`` is
    None only when there is no graph or no specs (nothing to validate yet).

    Read-only + fail-closed: a build ValueError becomes a checklist issue, never an
    exception that escapes to a 500."""
    current_graph = sess.get("current_graph")
    # Canonical source identity belongs to the taught recording's browser session,
    # never to a skill/display label.  This definition boundary is shared by the
    # readiness checklist, real trial gate and activation gate, so they all compile
    # the same source-bound candidate.
    try:
        from ._teams_trial_binding import bind_recording_context

        if source_store is not None:
            bind_recording_context(
                sess.get("team_proposal"), current_graph,
                store=source_store, tenant_id=tenant_id,
                team_session_id=sess.get("session_id"), require_source_binding=True,
            )
    except ValueError as exc:
        return None, [{
            "code": "SOURCE_BINDING_UNRESOLVED", "severity": "error",
            "where": "current_graph.dataset_sink.config.portal",
            "message": str(exc),
        }]
    skill_specs = sess.get("skill_specs") or []
    nodes = current_graph.get("nodes") if isinstance(current_graph, dict) else []
    has_activity = any(
        isinstance(node, dict) and isinstance(node.get("data"), dict)
        and (node["data"].get("_activity") or node["data"].get("activity_backed"))
        for node in (nodes or [])
    )
    if not current_graph or (not skill_specs and not has_activity):
        # No executable graph yet. Activity-backed graphs are executable without specs.
        return None, []

    name = sess.get("name") or "team"
    analysis = sess.get("analysis") or {}
    domain = sess.get("domain_override") or analysis.get("domain_detected") or ""
    from services.runtime.ai.spec_inputs import recording_bindings_from_proposal
    recording_bindings = recording_bindings_from_proposal(
        (sess.get("team_proposal") or {}).get("skills")
    )
    from services.runtime.ai.spec_workflow import build_workflow_definition
    from services.runtime.ai.trial_graph import server_subgraph  # pending nodes: D-6
    try:
        definition = build_workflow_definition(
            server_subgraph(current_graph), skill_specs,
            workflow_id=f"validate_{sess.get('session_id') or 'preview'}",
            name=name, domain=domain, recording_bindings=recording_bindings,
        )
    except ValueError as exc:
        # The structural gate already rejected the build (detached orphan / missing
        # op param / cycle). Surface it as a single contract issue rather than a 500.
        return None, [{
            "code": "GRAPH_INVALID", "severity": "error", "where": "definition",
            "message": str(exc),
        }]
    return definition, []


def _declared_sessions_for_definition(definition: dict, tenant_id: str) -> list[dict]:
    """The team's DECLARED / BOUND sessions for the contract validator's
    UNDECLARED_SESSION check (Phase 1 ``derive_required_sessions`` wired through).

    A recording-fetch session counts as DECLARED only when the skill has a LIVE bound
    login session (``session_preflight.browser_recording_bindings``, tenant-scoped,
    skips revoked) — the SAME binding source the trial Mode B + the run-start preflight
    use, so the gate's view of "is this session bound" matches the run path's. Returns
    the ``derive_required_sessions`` shape (matched by recording_id / skill_id). A
    PENDING recording is excluded (still un-taught → the teach gate owns it, and the
    validator already skips pending). Fail-closed: a binding-lookup failure yields NO
    declared sessions, so every real recording-fetch is reported undeclared."""
    from services.runtime.ai.spec_workflow import derive_required_sessions
    needed = [s for s in derive_required_sessions(definition) if not s.get("pending")]
    if not needed:
        return []
    try:
        # NOTE: services.api.app.get_store is the MAIN Store (sessions +
        # session_worker_binding tables) — distinct from the teams SESSION store
        # (services.api._teams_session.get_store) used by the route handlers.
        from services.api.app import get_store as _get_app_store
        from services.runtime.session_preflight import browser_recording_bindings
        bound_skill_ids = set(
            browser_recording_bindings(_get_app_store(), definition, tenant_id).values()
        )
    except Exception:  # noqa: BLE001 - fail-closed: unknown binding state ⇒ undeclared
        logger.info("session-binding lookup failed during contract validation for tenant %s", tenant_id)
        return []
    # A needed session is declared iff its skill has a live bound login session.
    return [s for s in needed if s.get("skill_id") in bound_skill_ids]


def _session_known_columns(sess: dict) -> list[str] | None:
    """P0-A: the REAL sampled header (union across uploads) the user supplied on the
    intake door, read off the team session's persisted intake spec (``intake_spec.
    sample_columns``). The intake confirm route stores the intake spec onto the SAME team
    session it stores the activate blobs onto, so the always-on activate gate can judge a
    phantom-column chain HERE — not only in the FE-facing /confirm checklist (a direct
    activate POST must not bypass COLUMN_NOT_IN_SAMPLE). Returns ``None`` when no sample
    has been uploaded (header unknown — the validator then cannot judge). Pure; never
    raises (a non-intake team simply has no intake spec → None)."""
    from ._intake_column_gate import known_sample_columns
    from ._intake_routes_helpers import _INTAKE_SPEC_KEY

    spec = sess.get(_INTAKE_SPEC_KEY)
    known = known_sample_columns(spec if isinstance(spec, dict) else None)
    return known or None


def _resolve_fetch_recording_ids(definition: dict, tenant_id: str, session_id: str | None = None) -> list[str]:
    """Real (non-pending) recording ids for the definition's browser-recording FETCH ops,
    resolved like the Mode-B TRIAL: the definition's own non-pending id, else the team
    session's DRAFT-scope ``workflow_session_bindings`` (the SAME source ``teams_trial_binding``
    replays — the ``team_proposal`` snapshot often lacks ``config_draft.recording_id`` so the
    built definition keeps the ``rec_pending`` sentinel). ID resolution ONLY (no column IO).
    Fail-open: any failure yields ``[]``."""
    try:
        from services.runtime.ai.spec_inputs import _is_real_recording_id
        from services.runtime.ai.spec_workflow import derive_required_sessions
        # The binding lives in the MAIN Store (workflow_session_bindings) — the SAME store
        # door ``_declared_sessions_for_definition`` uses for binding lookups.
        from services.api.app import get_store as _get_app_store

        store = _get_app_store()
        rec_ids: list[str] = []
        seen: set[str] = set()

        def _add(rid: object) -> None:
            if _is_real_recording_id(rid) and rid not in seen:
                seen.add(rid)  # type: ignore[arg-type]
                rec_ids.append(rid)  # type: ignore[arg-type]

        for s in derive_required_sessions(definition):
            rid = s.get("recording_id")
            if not s.get("pending"):
                _add(rid)  # proposal binding already resolved pending→real
                continue
            # Pending sentinel in the definition — recover the REAL recording from the
            # team session's draft-scope binding (what the trial actually replays).
            skill_id = s.get("skill_id")
            if not (session_id and skill_id):
                continue
            try:
                with store._conn() as c:  # noqa: SLF001 - same door the gate uses
                    row = store._fetchone(
                        c,
                        "SELECT recording_id FROM workflow_session_bindings "
                        "WHERE team_session_id = %s AND worker_id = %s AND scope = 'draft' "
                        "ORDER BY bound_at DESC LIMIT 1",
                        (session_id, skill_id),
                    )
                if row:
                    _add(dict(row).get("recording_id"))
            except Exception:  # noqa: BLE001 - a binding-lookup miss ⇒ no fetch cols for it
                logger.debug("draft recording-binding lookup failed for skill %s", skill_id, exc_info=True)
        return rec_ids
    except Exception:  # noqa: BLE001 - fail-open: unknown fetch recordings ⇒ gate as before
        logger.info("fetch-source recording-id resolution failed for tenant %s", tenant_id)
        return []


def _fetch_source_columns(definition: dict, tenant_id: str, session_id: str | None = None) -> list[str]:
    """The REAL columns of every browser-recording FETCH source in ``definition`` (spec
    intake-fetch-column-sampling R-1), resolved from each bound recording's latest green
    test-run download header — so the column-fidelity gate is grounded in the ACTUAL fetched
    columns instead of false-flagging them COLUMN_NOT_IN_SAMPLE. Recording ids resolved via
    :func:`_resolve_fetch_recording_ids` (definition non-pending OR the trial's draft-scope
    binding). Fail-OPEN: any failure yields ``[]`` (gate behaves as before)."""
    try:
        rec_ids = _resolve_fetch_recording_ids(definition, tenant_id, session_id)
        if not rec_ids:
            return []
        from services.api.app import get_store as _get_app_store
        from ._intake_fetch_columns import recording_fetch_columns
        return recording_fetch_columns(_get_app_store(), rec_ids, tenant_id)
    except Exception:  # noqa: BLE001 - fail-open: unknown fetch columns ⇒ gate as before
        logger.info("fetch-source column resolution failed during contract validation for tenant %s", tenant_id)
        return []


def _contract_issues_for_session(
    sess: dict, tenant_id: str, *, source_store=None,
) -> tuple[list[dict], dict | None]:
    """The full contract-issue list for a team session — the single source the
    POST /validate endpoint and the activate gate both read (no drift).

    Builds the candidate definition (mirroring activate), resolves the team's bound
    sessions, then runs ``contract_validate``. Returns ``(issues, definition)`` where
    ``issues`` merges build-stage issues (a structural build ValueError) with validator
    issues, and ``definition`` is the built definition (or None when there is nothing to
    validate / the build itself failed) — the caller needs it to apply the edge-aware
    ORPHAN_NODE filter. Empty ``issues`` ⇒ the contract holds.

    P0-A: when the team carries an intake spec with a sampled header, that header is
    threaded into ``contract_validate`` so a phantom-column chain surfaces a BLOCKING
    COLUMN_NOT_IN_SAMPLE issue at the always-on activate gate (a direct activate POST
    must not bypass it — the FE /confirm checklist is not the enforcement boundary).

    #8: when the chain READS columns but NO sample was ever validated, surface a BLOCKING
    NEEDS_SAMPLE_PREFLIGHT issue — ALWAYS-ON, independent of the per-tenant publish gate
    (which defaults OFF). A column-processing team must not activate with zero real-data
    validation; the fidelity gate above can only judge once a sample exists."""
    from services.runtime.ai.rule_coverage import evaluate_rule_coverage
    from services.runtime.ai.report_output_validation import unsupported_report_format_issues
    definition, build_issues = _build_definition_for_validation(
        sess, tenant_id, source_store=source_store,
    )
    coverage = evaluate_rule_coverage(
        sess.get("analysis"), sess.get("skill_specs"), definition,
    )
    coverage_issues = [
        {
            "code": "BUSINESS_RULE_UNCOVERED", "severity": "error",
            "where": "analysis.business_rules",
            "message": f"Yêu cầu nghiệp vụ chưa được skill thực thi: {rule_id}",
        }
        for rule_id in coverage["uncovered"]
    ] + [
        {
            "code": "BUSINESS_RULE_AMBIGUOUS", "severity": "error",
            "where": "analysis.business_rules",
            "message": f"Yêu cầu nghiệp vụ chưa có ID ổn định để truy vết: {rule_id}",
        }
        for rule_id in coverage["ambiguous"]
    ]
    output_issues = unsupported_report_format_issues(sess)
    if definition is None:
        return coverage_issues + output_issues + build_issues, None
    from services.runtime.ai.contract_validator import contract_validate
    declared = _declared_sessions_for_definition(definition, tenant_id)
    # Ground the column-fidelity gate in the REAL fetched columns too (spec
    # intake-fetch-column-sampling R-1): a browser-recording FETCH source is never
    # uploaded/sampled, so WITHOUT this every fetched column looks COLUMN_NOT_IN_SAMPLE
    # (the report_frt trial false-block). Union the uploaded sample header with each bound
    # recording's real download header. Fail-open (no fetch cols → known_columns unchanged).
    upload_known = _session_known_columns(sess) or []
    fetch_known = _fetch_source_columns(definition, tenant_id, sess.get("session_id"))
    known_columns = list(dict.fromkeys([*upload_known, *fetch_known])) or None
    from ._teams_coverage_policy import coverage_policy_issues
    source_coverage_issues = coverage_policy_issues(
        definition, source_store, tenant_id,
    ) if source_store is not None else []
    from services.runtime.ai.sample_source_binding import source_columns_by_input
    issues = coverage_issues + output_issues + source_coverage_issues + build_issues + contract_validate(
        definition, required_sessions=declared, known_columns=known_columns,
        source_columns=source_columns_by_input(sess.get("skill_specs"), sess) or None,
    )
    # Fail-LOUD with the RIGHT cause when a BOUND browser-recording fetch source exists but
    # its columns could NOT be loaded (no green test-run download / unreadable file). Without
    # this the fetch-branch columns fall through to the generic COLUMN_NOT_IN_SAMPLE ("hãy
    # chọn lại đúng tên cột") — a MISLEADING message with the wrong CTA for a fetch source
    # that has no uploaded sample to pick from. Prepend the clear, actionable issue so the
    # user sees the real fix (run the recording's test-run / re-teach / re-bind) FIRST.
    if not fetch_known and _resolve_fetch_recording_ids(definition, tenant_id, sess.get("session_id")):
        issues = [{
            "code": "FETCH_SOURCE_COLUMNS_UNAVAILABLE",
            "severity": "error",
            "where": "intake.fetch_source",
            "message": (
                "Chưa lấy được danh sách cột của nguồn lấy-từ-cổng (bản ghi trình duyệt). "
                "Hãy mở bản ghi của nguồn này và bấm “Chạy thử” để tải mẫu cột, "
                "hoặc dạy lại bản ghi / gắn lại phiên đăng nhập rồi thử lại."
            ),
            "detail": "browser-recording fetch source is bound but has no loadable download "
                      "header (no green test-run, or the downloaded file is unreadable)",
        }, *issues]
    # #8 preflight: a column-reading chain with NO validated sample blocks activate.
    from ._intake_column_gate import sample_preflight_issue
    from ._intake_routes_helpers import _INTAKE_SPEC_KEY
    spec = sess.get(_INTAKE_SPEC_KEY)
    preflight = sample_preflight_issue(spec if isinstance(spec, dict) else None)
    # A green browser-recording fetch IS real-data validation — its downloaded header
    # grounds the fidelity check above. So a team whose only "sample" is a fetch source
    # must NOT be blocked by NEEDS_SAMPLE_PREFLIGHT (spec intake-fetch-column-sampling R-4).
    from services.runtime.specs.fetch_input_contract import has_tabular_upload_source
    if preflight and has_tabular_upload_source(definition) and not fetch_known:
        issues = [{
            "code": "NEEDS_SAMPLE_PREFLIGHT",
            "severity": "error",
            "where": "intake.sample_columns",
            "message": preflight.lstrip("❌").strip(),
            "detail": "chain reads columns but no sample was validated before activate",
        }, *issues]
    return issues, definition


def open_rule_questions(team_proposal: object, graph: object = None) -> list[dict]:
    """The composer's ``rule_questions`` cards still waiting on the person (R-9 / R-10,
    review REV3-7): a rule held back as a question is a step that was NOT built — a missing
    node — so activation waits until the person answers it (chat → re-propose drops it).

    Not waiting: a note (``blocking: false`` — the step was built, the card only says how
    it was read) and a map's list question (the card names ``map_step_id``: the activation
    form carries that list, and ``_teach_activation_extras`` refuses a map without rows —
    ``rows_required``). The Portal readiness (``teachDraftModel.openRuleQuestions``) reads
    the same rule, so the button and this gate never disagree.

    teach-compose-v2 D-6: a ``pending`` card is ALWAYS open (a step not built; no
    ``blocking: false`` can waive it), and every pending node of ``graph`` without its own
    card counts too — the gate never depends on the card list alone."""
    from services.runtime.ai.trial_graph import pending_nodes

    cards = team_proposal.get("rule_questions") if isinstance(team_proposal, dict) else None
    held = [card for card in cards if isinstance(card, dict) and (
        card.get("kind") == "pending"
        or (card.get("blocking") is not False and not card.get("map_step_id")))] \
        if isinstance(cards, list) else []
    asked = {card.get("element_id") for card in held if card.get("kind") == "pending"}
    for pid, node in pending_nodes(graph).items():
        if pid not in asked:
            held.append({"op_index": None, "kind": "pending", "element_id": pid,
                         "reason": node.get("reason"), "question": node.get("question")})
    return held


def lesson_exam_required(sess: object) -> dict | None:
    """teach-compose-v2 R-23 / D-29: a v3 lesson activates only when its final exam passed on
    the CURRENT ``ir_digest`` (``process_ir.loop.exam``). ``None`` = not a lesson, or passed;
    else the ``EXAM_REQUIRED`` issue (any edit after the exam moves the digest ⇒ required
    again). Never raises: a lesson whose state cannot be read is held, not activated."""
    from services.runtime.ai.process_ir import version
    from services.runtime.ai.process_ir.exam import ir_digest

    if not isinstance(sess, dict) or not version.is_lesson(sess):
        return None
    state = sess.get("process_ir")
    exam = ((state or {}).get("loop") or {}).get("exam") if isinstance(state, dict) else None
    try:
        current = ir_digest(state["ir"]) if isinstance(state, dict) else None
    except Exception:  # noqa: BLE001 — unreadable IR ⇒ held with the named code, never activated
        logger.warning("lesson %s: IR unreadable at the exam gate", sess.get("session_id"))
        current = None
    passed = isinstance(exam, dict) and exam.get("result") == "pass"
    if passed and current is not None and exam.get("ir_digest") == current:
        return None
    return {"code": "EXAM_REQUIRED", "ir_digest": current,
            "exam_ir_digest": exam.get("ir_digest") if isinstance(exam, dict) else None,
            "message": "Quy trình chưa qua bài thi cuối trên bản hiện tại — chạy bài thi rồi "
                       "kích hoạt lại."}


def _summarize_contract_issues(issues: list[dict], definition: dict | None = None) -> dict:
    """Shape the issue list for the FE readiness checklist (✅/⚠️/❌).

    ``ok`` ⇒ publish/activate is unblocked by the contract gate. ``blocking`` is the
    subset whose code is a HARD gate failure (edge-aware ORPHAN_NODE); ``issues`` is the
    full deterministic list each carrying {code, severity, where, message} for inline
    rendering (a non-blocking UNRESOLVED_REF renders as ⚠️)."""
    blocking = _hard_contract_issues(issues, definition)
    return {
        "ok": not blocking,
        "issues": issues,
        "blocking": blocking,
        "counts": {
            "total": len(issues),
            "blocking": len(blocking),
            "by_code": _count_by_code(issues),
        },
    }


def _count_by_code(issues: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for i in issues:
        code = i.get("code") or "UNKNOWN"
        counts[code] = counts.get(code, 0) + 1
    return counts
