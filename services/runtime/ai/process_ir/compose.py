"""Compose v2 orchestration — teach request → Process IR → DAG → dry run → draft (spec
teach-compose-v2 R-5, R-6, D-6, D-7, D-20).

Harness mapping (rules §0): **Orchestration** (wire the v2 stages in order, persist through
the ONE draft writer) + **Validation** (dry run on the sample rows; a step that fails it
stays in the flow as a pending node — degrade-to-resolvable, never dropped) + **Governance**
(pending nodes hold activation through ``_teams_contract.open_rule_questions``).

Pipeline (D-1), each stage owned by its module:

1. extract (T-4, the only LLM stage) — :func:`.extract.extract_process_ir` over the teach
   request (turn 0 = typed description and/or uploaded requirement document,
   :func:`request_turns`) and the uploaded samples (header + rows);
2. assemble / validate / governance / business checks (T-5) — :func:`.assemble.prepare_ir`
   with the channel registry (``services.notifications.channels``) and the tenant's
   recipient policy;
3. compile (T-6) — :func:`.compile_dag.compile_ir`, pure;
4. dry run (D-7) — :func:`.dryrun.dry_run`; a node's OWN failure and the sample-based
   business checks on the dry-run frames (D-8) become questions on their element, and the
   IR compiles again so that element is a pending node in place (bounded loop). These
   derived questions are recomputed from IR + samples on every compose — never stored in
   the IR itself, so an IR patch (T-9) is never answered by a stale verdict;
5. persist — ``teams_draft_mutations.mutate_draft`` (the draft writer v1 uses: draft_version,
   ``draft_patch`` teach event, trial invalidation) with an optimistic version check (the LLM
   ran outside the lock), then the ``draft_updated`` SSE.

Idempotent: the same request text + samples (``process_ir.input_hash``) returns the stored
proposal without calling the model — so a re-propose after clarify answers (T-9 patches the
stored IR) never throws the answers away.

The D-20 contract: ``propose_v2(session, *, tenant_id, locale) -> dict`` (the team-proposal
shape ``POST /teach/{id}/propose`` returns); ``team_sessions.data.process_ir = {ir, patches,
…}``. :func:`compose_from_ir` + :func:`persist` are the reusable halves T-9 recompiles with.
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping, Sequence

from services.notifications.channels import CHANNEL_PHRASES

from .._intake_build_parts import slugify
from .._skill_factory import apply_names_to_nodes
from .._team_cards import card_from_spec
from ..sample_source_binding import read_uploaded_samples
from ..skill_labels import assign_team_display_names
from ..trial_graph import server_subgraph
from ..trial_runner import trial_clock
from .assemble import attach_questions, prepare_ir, upgrade_ir
from .business_checks import business_issues
from .compile_dag import CompiledDag, compile_ir, output_projection
from .derive import derive_ir
from .dryrun import DryRun, dry_run
from .enums import IrElement, PendingReason
from .extract import SampleFile, extract_process_ir
from .ground_columns import source_frames
from .sample_rows import slot_rows

logger = logging.getLogger("agentos.runtime.ai.process_ir.compose")

#: Session-blob key of the v2 state (D-20).
STATE_KEY = "process_ir"
#: Key of the lesson state inside it (D-32; owned by :mod:`.lesson_state`, which re-exports it).
LOOP_KEY = "loop"
#: Copy (vi) of a question born from the dry run — platform-authored (D-15), never model text.
_DRYRUN_QUESTION: dict[PendingReason, str] = {
    PendingReason.RULE_NO_EFFECT: "Bước “{name}” chạy trên file mẫu không làm thay đổi dòng "
                                  "nào. Anh/chị kiểm tra giúp em cột và giá trị của quy tắc này?",
    PendingReason.RULE_NEEDS_VALUES: "Bước “{name}” chạy trên file mẫu thì không còn dòng nào. "
                                     "Anh/chị cho em biết giá trị cần giữ hoặc bỏ?",
    PendingReason.COLUMN_MISSING: "Bước “{name}” đọc một cột không có ở bước này ({detail}). "
                                  "Anh/chị cho em biết cột đúng là cột nào?",
    PendingReason.EXECUTOR_ERROR: "Bước “{name}” chạy trên file mẫu báo lỗi: {detail}. "
                                  "Anh/chị mô tả lại bước này giúp em?",
}
_DRYRUN_FALLBACK = "Bước “{name}” chạy trên file mẫu chưa ra kết quả. Anh/chị mô tả lại giúp em?"
#: The data-bearing IR sections: with all three empty the draft would be an empty graph.
_DATA_KINDS: tuple[tuple[str, IrElement], ...] = (
    ("sources", IrElement.SOURCE), ("steps", IrElement.STEP), ("outputs", IrElement.OUTPUT))
#: Copy (vi) of the ``nothing_extracted`` question — platform-authored (D-15).
_NOTHING_EXTRACTED_QUESTION = ("Em chưa nhận ra bước xử lý nào trong mô tả của anh/chị. "
                               "Anh/chị kể lần lượt từng bước giúp em: lấy dữ liệu từ đâu, "
                               "xử lý thế nào và xuất ra kết quả gì?")


@dataclass
class Composed:
    """One compiled + dry-run draft, ready to persist."""

    team_proposal: dict[str, Any]
    skill_specs: list[dict[str, Any]]
    current_graph: dict[str, Any]
    derived_questions: list[dict[str, Any]] = field(default_factory=list)
    dry_run: DryRun = field(default_factory=DryRun)


# ── inputs ───────────────────────────────────────────────────────────────────────────

def session_samples(session: Mapping[str, Any]) -> list[dict[str, Any]]:
    """``[{file, columns, rows, total_rows, truncated}]`` — the uploaded samples in the
    canonical inventory order (``sample_source_binding.read_uploaded_samples``), each with the
    rows of the uploaded FILE in header order (:func:`.sample_rows.slot_rows`, AD-ORCH-4: the
    lesson tests and examines the whole sample, never the 5-row picker preview; a cut is
    ``truncated`` with ``total_rows``)."""
    spec = session.get("intake_spec")
    raw = spec.get("sample_columns") if isinstance(spec, dict) else None
    if not isinstance(raw, dict) or not raw:
        raw = session.get("sample_columns")
    raw = raw if isinstance(raw, dict) else {}
    out: list[dict[str, Any]] = []
    for up in read_uploaded_samples(dict(session)):
        slot = raw.get(up.slot_id)
        entries = slot.get("files") if isinstance(slot, dict) else None
        entries = entries if isinstance(entries, list) else [slot]
        preview = [[r.get(c) for c in up.columns] for e in entries if isinstance(e, dict)
                   for r in e.get("row_sample") or [] if isinstance(r, dict)]
        got = slot_rows(session, up.slot_id, up.columns, preview)
        out.append({"file": up.filename or up.slot_id, "columns": list(up.columns),
                    "rows": [list(r) for r in got.rows], "total_rows": got.total,
                    "truncated": got.truncated})
    return out


def request_turns(session: Mapping[str, Any]) -> list[str]:
    """Turn 0 = the person's own request: the typed description and/or the uploaded
    requirement document — the same source text v1 intake reads
    (``_intake_helpers.resolve_session_source``: typed first, then the parsed document).
    Evidence spans still come only from its instruction lines (``instruction_text``,
    R-1 / R-13): a document's pasted data blocks never ground an element.

    Refused by name (no model call): no words of the person at all — an analysis summary
    is model text, never evidence — or an uploaded document that cannot be read
    (composing from half the request would be silent-wrong)."""
    from services.api._intake_helpers import resolve_session_source

    source = resolve_session_source(dict(session))
    if source.fallback_reason:
        _refuse("COMPOSE_V2_REQUEST_DOC_UNAVAILABLE",
                "Chưa đọc được tài liệu yêu cầu đã tải lên.",
                "The uploaded requirement document could not be read.",
                "Tải lại tài liệu (docx, pdf, txt hoặc md) rồi đề xuất lại.",
                source.fallback_reason)
    text = source.text.strip()
    if source.mode == "analysis_summary_fallback" or not text:
        _refuse("COMPOSE_V2_REQUEST_MISSING",
                "Chưa có mô tả công việc để soạn quy trình.",
                "There is no task description to compose the process from.",
                "Nhập mô tả công việc hoặc tải lên tài liệu yêu cầu rồi đề xuất lại.")
    return [text]


def input_hash(turns: Sequence[str], samples: Sequence[Mapping[str, Any]]) -> str:
    blob = json.dumps({"turns": list(turns), "samples": list(samples)}, sort_keys=True,
                      ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# ── compile + dry run ────────────────────────────────────────────────────────────────

def _name(ir: Mapping[str, Any], eid: str) -> str:
    for section in ("steps", "sources", "outputs"):
        for el in ir.get(section) or []:
            if isinstance(el, Mapping) and el.get("id") == eid:
                return str(el.get("name") or eid)
    return eid


def _dryrun_questions(ir: Mapping[str, Any], run: DryRun, asked: set[str],
                      element_of: Mapping[str, str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for check in run.own_failures():
        eid = element_of.get(check.node_id, check.node_id)
        if eid in asked or check.reason is None:
            continue
        asked.add(eid)
        text = _DRYRUN_QUESTION.get(check.reason, _DRYRUN_FALLBACK).format(
            name=_name(ir, eid), detail=check.detail)[:300]
        out.append({"id": f"q_{eid}_dryrun", "element_id": eid, "reason": check.reason.value,
                    "text": text})
    return out


def _nothing_extracted_question(ir: Mapping[str, Any], asked: set[str]
                                ) -> list[dict[str, Any]]:
    """An IR with no source, no step and no output — and no question already asking for one
    of those kinds — would compile to an empty graph that looks "done". Ask for the steps
    instead: ONE blocking question on the ``step`` kind (a kind-level question compiles to a
    pending card and holds activation, D-6; answering it re-extracts the steps, ``clarify``).
    Recomputed on every compose like the dry-run questions, so it disappears once a step
    exists."""
    if any(ir.get(section) for section, _ in _DATA_KINDS) \
            or any(kind.value in asked for _, kind in _DATA_KINDS):
        return []
    asked.add(IrElement.STEP.value)
    return [{"id": f"q_{IrElement.STEP.value}_{PendingReason.NOTHING_EXTRACTED.value}",
             "element_id": IrElement.STEP.value,
             "reason": PendingReason.NOTHING_EXTRACTED.value,
             "text": _NOTHING_EXTRACTED_QUESTION}]


def _derive_questions(ir: Mapping[str, Any], issues: Sequence[Any], asked: set[str]
                      ) -> list[dict[str, Any]]:
    """Questions of the data completions (``derive``) on elements not already asked — the
    clarify path re-derives on every compose, so a re-extracted source is bound or asked."""
    known = {q.get("id") for q in ir.get("questions") or []}
    out = []
    for q in attach_questions(ir, issues).get("questions") or []:
        if q.get("id") not in known and q.get("element_id") not in asked:
            asked.add(str(q["element_id"]))
            out.append(q)
    return out


def _business_questions(ir: Mapping[str, Any], run: DryRun, *, turns: Sequence[str],
                        samples: Sequence[Mapping[str, Any]], asked: set[str]
                        ) -> list[dict[str, Any]]:
    """D-8 checks again, now on the dry-run frames (cleaned inputs, not only the samples)."""
    issues = business_issues(ir, turns=turns, samples=samples, frames=run.frames)
    known = {q.get("id") for q in ir.get("questions") or []}
    out = []
    for q in attach_questions(ir, issues).get("questions") or []:
        if q.get("id") not in known and q.get("element_id") not in asked:
            asked.add(str(q["element_id"]))
            out.append(q)
    return out


def _project_reports(dag: CompiledDag, ir: Mapping[str, Any], run: DryRun) -> None:
    """G-O: a report projects the output's columns its input REALLY carries on the dry run
    (``compile_dag.output_projection`` over the dry-run frame header) — the compiler only
    knew the typed header, which a reshape it cannot state (join, reconcile) leaves open."""
    feeds = {str(o.get("id")): str(o.get("input")) for o in ir.get("outputs") or []
             if isinstance(o, Mapping)}
    element_of = {str(n["id"]): str((n.get("data") or {}).get("ir_element") or "")
                  for n in dag.nodes}
    for spec in dag.skill_specs:
        frame = run.frames.get(feeds.get(element_of.get(str(spec.get("skill_id")), ""), ""))
        for op in spec.get("operations") or []:
            params = op.get("params") or {}
            if op.get("kind") != "report" or not params.get("columns") or frame is None:
                continue
            built = [str(e["as"]) for e in params.get("column_map") or []
                     if isinstance(e, Mapping) and e.get("as")]  # made AT the report
            kept = output_projection(params["columns"], [*(frame.get("columns") or []), *built])
            if kept:
                params["columns"] = kept
            else:
                params.pop("columns")


def _cards(dag: CompiledDag) -> list[dict[str, Any]]:
    specs = {s["skill_id"]: s for s in dag.skill_specs}
    cards = [card_from_spec(specs[n["id"]], extra=dag.card_extra.get(n["id"]))
             for n in dag.nodes if n.get("id") in specs]
    cards += [c for c in dag.governance_cards if c.get("skill_type") != "notify"]
    return cards + [c for c in dag.governance_cards if c.get("skill_type") == "notify"]


def compose_from_ir(ir: Mapping[str, Any], *, turns: Sequence[str],
                    samples: Sequence[Mapping[str, Any]], run_clock: dict, name: str = "",
                    ) -> Composed:
    """Complete ``ir`` from the session's data (``derive.derive_ir``: sample binding, a
    source for an unsourced input, a map's iterate parameter — recomputed here so a clarify
    patch is completed too), compile it, dry-run it on ``samples`` under ``run_clock`` and
    build the proposal.

    A node's own dry-run failure / a frame-based business finding becomes a question on its
    element and the IR compiles again (that element is then pending in place); the loop ends
    when a pass adds nothing — at most one pass per element. Raises the canonical
    ``WORKFLOW_CONTRACT_INVALID`` problem when the server part of the result does not build
    (a compiler defect — fail loud, never a broken draft)."""
    completed = derive_ir(ir, samples)
    ir = completed.ir
    by_source = source_frames(ir, samples)
    asked = {str(q.get("element_id")) for q in ir.get("questions") or []}
    derived: list[dict[str, Any]] = _nothing_extracted_question(ir, asked)
    derived += _derive_questions(ir, completed.issues, asked)
    passes = sum(len(ir.get(s) or []) for s in ("sources", "steps", "outputs")) + 1
    for _ in range(passes):
        # the compiler keeps the FIRST question per element (IR order), so a derived
        # question never overrides one the IR already holds (``asked`` also skips them)
        working = {**ir, "questions": list(ir.get("questions") or []) + derived}
        dag = compile_ir(working, by_source)
        run = dry_run(dag, working, by_source, run_clock=run_clock)
        element_of = {str(n["id"]): str((n.get("data") or {}).get("ir_element") or n["id"])
                      for n in dag.nodes}
        new = _dryrun_questions(working, run, asked, element_of)
        new += _business_questions(working, run, turns=turns, samples=samples, asked=asked)
        if not new:
            break
        derived += new
    else:  # each pass asks ≥1 new element, so it ends within ``passes``: a defect if not
        raise RuntimeError("compose v2: dry-run question loop did not converge")
    for node in dag.nodes:
        check = run.checks.get(str(node.get("id")))
        if check is not None:
            node.update(check.node_fields())
    _project_reports(dag, ir, run)
    assign_team_display_names(dag.skill_specs)
    apply_names_to_nodes(dag.nodes, dag.skill_specs)
    graph = {"nodes": dag.nodes, "edges": dag.edges, "parallel_groups": []}
    _gate_runnable(graph, dag.skill_specs, name)
    proposal = {"skills": _cards(dag), "new_types_needed": [],
                "orchestration": {"edges": dag.edges, "parallel_groups": []},
                "rule_questions": dag.rule_questions, "source": "process_ir"}
    return Composed(proposal, dag.skill_specs, graph, derived, run)


def _gate_runnable(graph: dict[str, Any], specs: list[dict[str, Any]], name: str) -> None:
    from ..spec_workflow import build_workflow_definition

    try:
        build_workflow_definition(server_subgraph(graph), specs,
                                  workflow_id=slugify(name or "teach_v2", fallback="teach_v2"),
                                  name=name or "Đội xử lý")
    except ValueError as exc:
        logger.warning("compose v2: compiled draft does not build: %s", exc)
        _refuse("COMPOSE_V2_NOT_RUNNABLE", "Quy trình soạn ra chưa dựng được thành luồng chạy.",
                "The composed process does not build into a runnable flow.",
                "Báo quản trị kèm mã tra cứu; đề xuất lại sẽ cho cùng kết quả.", str(exc))


# ── persistence ──────────────────────────────────────────────────────────────────────

def proposal_response(team_proposal: Mapping[str, Any]) -> dict[str, Any]:
    return {"skills": team_proposal.get("skills") or [],
            "new_types_needed": team_proposal.get("new_types_needed") or [],
            "orchestration": team_proposal.get("orchestration") or {"edges": []},
            "fold_proposals": team_proposal.get("fold_proposals") or [],
            "rule_questions": team_proposal.get("rule_questions") or []}


def persist(session: Mapping[str, Any], composed: Composed, state: dict[str, Any], *,
            tenant_id: str, action: str = "propose_team") -> None:
    """Write the draft through ``mutate_draft`` (one coherent mutation, draft_version + 1,
    ``draft_patch`` teach event, trial invalidated) — refused when the draft moved since
    ``session`` was read (the LLM ran outside the lock)."""
    from services.api._teams_session import emit_sse
    from services.api._teams_trial_binding import bind_recordings_into_proposal
    from services.api.teams_draft_mutations import (
        DraftInvariantError, DraftStaleError, assert_membership_coherent, mutate_draft)
    from services.api.teams_session_store import get_teams_session_store

    sid = str(session["session_id"])
    proposal = composed.team_proposal
    bind_recordings_into_proposal(proposal, team_session_id=sid, tenant_id=tenant_id)

    def build_patch(fresh: dict) -> tuple[dict, list[str]]:
        assert_membership_coherent(server_subgraph(composed.current_graph),
                                   composed.skill_specs, proposal)
        prior = fresh.get(STATE_KEY) if isinstance(fresh.get(STATE_KEY), dict) else {}
        # a started lesson's state survives a rewrite of process_ir (T-33 R2): the writer
        # that does not carry ``loop`` itself keeps the in-lock one, never drops it
        out = state if LOOP_KEY in state or LOOP_KEY not in prior \
            else {**state, LOOP_KEY: prior[LOOP_KEY]}
        return {"team_proposal": proposal, "skill_specs": composed.skill_specs,
                "current_graph": composed.current_graph, STATE_KEY: out}, \
            ["team_proposal", "skill_specs", "current_graph"]

    try:
        receipt = mutate_draft(get_teams_session_store(), sid, tenant_id, action=action,
                               target="team", build_patch=build_patch, invalidate_trial=True,
                               expect_version=int(session.get("draft_version") or 0))
    except DraftStaleError as exc:
        _refuse("DRAFT_VERSION_STALE", "Bản nháp đã đổi trong lúc soạn quy trình.",
                "The draft changed while the process was being composed.",
                "Đề xuất lại từ bản nháp mới nhất.", str(exc))
    except DraftInvariantError as exc:
        logger.warning("compose v2: draft invariant refused for %s: %s", sid, exc)
        _refuse("DRAFT_INVARIANT_INVALID", "Đội đề xuất chưa nhất quán nên chưa lưu được.",
                "The proposed team is not internally consistent and was not saved.",
                "Báo quản trị kèm mã tra cứu; đề xuất lại sẽ cho cùng kết quả.", str(exc))
    emit_sse(sid, "draft_updated", {"fields": list(receipt.changed_fields),
                                    "version": receipt.after_version,
                                    "action_id": receipt.action_id})


def _refuse(issue: str, vi: str, en: str, resolution: str, detail: str = "", *,
            problem: str = "WORKFLOW_CONTRACT_INVALID") -> None:
    """Raise the canonical problem the propose door returns (lazy: API layer)."""
    from services.api.error_models import ValidationIssue
    from services.api.errors import workflow_problem

    raise workflow_problem(
        problem, detail=vi, detail_en=en, resolution=resolution,
        scope="team_creation", phase="propose", phase_label="Đề xuất đội",
        phase_label_en="Propose team",
        errors=[ValidationIssue(code=issue, detail=(detail or en)[:500])])


# ── D-20 entry ───────────────────────────────────────────────────────────────────────

def _extract(turns: list[str], samples: list[dict[str, Any]], tenant_id: str) -> Any:
    from ..job_analyzer import RedactionStrictError
    from ..llm_service import LLMUnavailableError

    files = [SampleFile(file=str(s["file"]), columns=tuple(s["columns"]),
                        rows=tuple(tuple(r) for r in s["rows"])) for s in samples]
    try:
        return extract_process_ir(turns, files, tenant_id=tenant_id)
    except RedactionStrictError as exc:
        _refuse("REDACTION_STRICT", "Không che được dữ liệu cá nhân trong mô tả nên chưa gửi "
                "cho trợ lý.", "Personal data could not be masked, so nothing was sent to "
                "the model.", "Bỏ thông tin cá nhân khỏi mô tả rồi đề xuất lại.", str(exc))
    except LLMUnavailableError as exc:
        from services.api.errors import workflow_problem

        raise workflow_problem(
            "LLM_UNAVAILABLE", detail="Trợ lý AI tạm thời không phản hồi.",
            detail_en="The AI service is temporarily unavailable.",
            resolution="Thử đề xuất lại sau ít phút.", scope="team_creation",
            phase="propose") from exc


def propose_v2(session: dict[str, Any], *, tenant_id: str, locale: str) -> dict[str, Any]:
    """D-20 v2 propose: compose the draft of a v2 session, persist it, return the proposal."""
    del locale  # questions/labels are vi (platform copy); kept for the D-20 signature
    turns, samples = request_turns(session), session_samples(session)
    key = input_hash(turns, samples)
    state = session.get(STATE_KEY) if isinstance(session.get(STATE_KEY), dict) else {}
    cached = session.get("team_proposal")
    if state.get("input_hash") == key and state.get("ir") and isinstance(cached, dict):
        return proposal_response(cached)  # same request + samples: no model call (idempotent)
    _refuse_rebuild_of_a_locked_lesson(session, state)
    from ...notify_recipient_policy import for_tenant_or_closed

    extraction = _extract(turns, samples, tenant_id)
    prepared = prepare_ir(extraction.partial_ir(), turns=extraction.turns,
                          channels=CHANNEL_PHRASES, samples=samples,
                          recipient_policy=for_tenant_or_closed(tenant_id))
    clock = trial_clock(run_now())
    composed = compose_from_ir(prepared.ir, turns=extraction.turns, samples=samples,
                               run_clock=clock, name=str(session.get("name") or ""))
    new_state = {"ir": prepared.ir, "patches": [], "input_hash": key,
                 "turns": extraction.turns, "dry_run_clock": clock,
                 "derived_questions": composed.derived_questions,
                 "issues": [i.as_dict() for i in prepared.issues],
                 "split": dict(extraction.split),
                 "security_events": list(extraction.security_events)}
    persist(session, composed, new_state, tenant_id=tenant_id)
    return proposal_response(composed.team_proposal)


def _refuse_rebuild_of_a_locked_lesson(session: Mapping[str, Any],
                                       state: Mapping[str, Any]) -> None:
    """OQ-A8-1 (AD-S8I-4): a v3 lesson holding a locked skill is never re-composed — a fresh
    extraction would drop the teacher's locks and letters. 409 by name; edits go per skill."""
    from . import ir_edit
    from .skill_test import skills_of
    from .version import is_lesson

    if not is_lesson(session) or not isinstance(state.get("ir"), Mapping):
        return
    if any(ir_edit.is_locked(el) for _, el in skills_of(upgrade_ir(state["ir"])).values()):
        _refuse("LESSON_REPROPOSE_LOCKED",
                "Bài dạy đã có bước được khoá — không đề xuất lại cả quy trình được.",
                "The lesson has locked skills — the whole process cannot be re-proposed.",
                "Sửa từng bước: nói với Tím về bước cần sửa, hoặc mở khoá bước đó trước.",
                problem="RESOURCE_CONFLICT")


def run_now() -> datetime | None:
    """The dry-run instant (``None`` = now in the default zone); a test seam."""
    return None


__all__ = ["Composed", "LOOP_KEY", "STATE_KEY", "compose_from_ir", "input_hash", "persist",
           "proposal_response", "propose_v2", "request_turns", "run_now", "session_samples"]
