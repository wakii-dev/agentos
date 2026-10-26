"""Server-authored summary of the team a chat ``build_team`` round just persisted (spec
teach-unpivot-honest-build R-3).

Harness mapping (rules §0): **Validation**. The ``reply`` the model writes INTO the
``build_team`` call is composed BEFORE the tool runs, and its prose after the round is
whatever it believes it built — neither reads the persisted ``team_proposal``. A turn that
said "đội gồm 3 bước" over a 2-step team is a silent-wrong at the chat boundary. So the
reply of a build turn is PLATFORM copy derived from the team that was actually stored —
step count, names, missions, and the steps still held back as questions — the same
server-authored authority as the ``contract_verdict`` caveat (``chat_worker`` R-6).

Pure (one lazy import of the activation gate's question rule), deterministic, no I/O.
"""
from __future__ import annotations

from typing import Any

#: skill_type → the Vietnamese step-kind label a person reads (no technical words). The
#: Cowork draft card (``apps/cowork/src/teachDraftModel.ts::KIND_LABELS``) shows the same
#: words, so the chat summary and the "Các bước sẽ làm" list name a step alike.
KIND_LABELS_VI: dict[str, str] = {
    "form_upload": "Nhận file",
    "upload": "Nhận file",
    "fetch": "Lấy dữ liệu",
    "api": "Gọi hệ thống",
    "transform": "Xử lý dữ liệu",
    "reconcile": "Đối soát",
    "report": "Lập báo cáo",
    "approval": "Chờ duyệt",
    "notify": "Thông báo",
    "db_insert": "Ghi vào hệ thống",
    "action": "Ghi vào hệ thống",
}
DEFAULT_KIND_LABEL = "Việc khác"


def _text(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def kind_label(skill_type: Any) -> str:
    return KIND_LABELS_VI.get(skill_type, DEFAULT_KIND_LABEL) if isinstance(skill_type, str) \
        else DEFAULT_KIND_LABEL


def team_steps(team_proposal: Any) -> list[dict[str, str]]:
    """The proposal's skill cards as ``[{name, mission, kind_label}]``, in proposal order."""
    skills = team_proposal.get("skills") if isinstance(team_proposal, dict) else None
    return [{"name": _text(card.get("name")), "mission": _text(card.get("mission")),
             "kind_label": kind_label(card.get("skill_type"))}
            for card in (skills if isinstance(skills, list) else []) if isinstance(card, dict)]


def open_questions(team_proposal: Any, graph: Any = None) -> list[str]:
    """The questions of the steps still NOT built — the activation gate's own rule
    (``services.api._teams_contract.open_rule_questions``: blocking cards + pending nodes),
    so the summary and the 422 gate never disagree. Lazy import: only the API process runs a
    chat turn, and the gate module imports runtime (never the reverse at import time)."""
    from services.api._teams_contract import open_rule_questions

    seen: list[str] = []
    for card in open_rule_questions(team_proposal, graph):
        question = _text(card.get("question")) or _text(card.get("rule"))
        if question and question not in seen:
            seen.append(question)
    return seen


def build_summary_vi(steps: list[dict[str, str]], questions: list[str]) -> str:
    """The reply of a build turn, from the persisted team only."""
    lines = [f"Mình đã dựng đội gồm {len(steps)} bước:"]
    for i, step in enumerate(steps, 1):
        name = step.get("name") or "Bước chưa đặt tên"
        mission = step.get("mission")
        lines.append(f"{i}. {name} ({step.get('kind_label') or DEFAULT_KIND_LABEL})"
                     + (f" — {mission}" if mission else ""))
    if questions:
        lines.append(f"Còn {len(questions)} bước chưa dựng được, anh chị trả lời giúp mình nhé:")
        lines.extend(f"- {q}" for q in questions)
    else:
        lines.append("Anh chị xem các bước trên màn hình; cần chỉnh gì cứ nói với mình.")
    return "\n".join(lines)


def record_build(state: Any, team_proposal: Any, graph: Any = None) -> dict[str, Any]:
    """Set ``state.build_summary`` from the persisted team and return the ``tool_result``
    extras (``steps`` + ``open_questions``) so the model reads the team that was stored.
    No stored team (a v2 clarify answer that only patched the process) ⇒ no summary: there
    is no team to describe, and "đội gồm 0 bước" would itself be a wrong claim."""
    steps = team_steps(team_proposal)
    questions = open_questions(team_proposal, graph)
    if isinstance(team_proposal, dict):
        state.build_summary = build_summary_vi(steps, questions)
    return {"steps": steps, "open_questions": questions}


__all__ = ["DEFAULT_KIND_LABEL", "KIND_LABELS_VI", "build_summary_vi", "kind_label",
           "open_questions", "record_build", "team_steps"]
