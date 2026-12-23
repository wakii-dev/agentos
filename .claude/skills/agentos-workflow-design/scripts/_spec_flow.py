"""Flow drawings of a process design (spec agentos-process-design-skill R-5): the main flow
of the workflow, and one flow per sub-process it hands over to, drawn under it.

Every step gets a ROLE from data the repo already has, never from its wording:

* ``need`` — the brief says nothing can do it yet (to order);
* ``approval`` — a person approves (``type: approval``);
* ``handoff`` — the step hands over to another workflow (library skill ``workflow_handoff``,
  ``params.target_workflow``): a sub-process, drawn again under the main flow;
* ``system`` — a library skill that calls a system (``mcp_server``, or a required
  credential: it reaches systems through bound targets);
* ``ops`` — every other step: an engine skill working on the run's own data
  (``column_derive``, ``table_lookup`` …). Two or more ``ops`` steps in a row are drawn as
  ONE node ("Xử lý nội bộ · n bước"), the step table keeps them one by one.

Colour = what the design does to the step: new or changed by the brief (green), kept as
shipped (plain), approval (blue), missing (red). Pure: data in, HTML out.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from _spec_common import E

HANDOFF_SKILL = "workflow_handoff"
#: depth of sub-process drawing: the main flow's hand-overs only (a sub-process's own
#: hand-overs are named on its node, not drawn again)
SUBFLOW_DEPTH = 1
_ARROW = '\n<span class="farrow">→</span>\n'


def definition_of(step: dict, repo: Any) -> dict:
    """The executable shape of a shown step: the draft's (``_def``), else the copy source's,
    else what the brief says (``skill_id``)."""
    if step.get("_def"):
        return step["_def"]
    if step.get("copy_from") and repo is not None and (src := repo.step(step["copy_from"])):
        return src
    if step.get("skill_id"):
        return {"skill_ref": {"skill_id": step["skill_id"]}, "params": step.get("params") or {}}
    return step


def role(step: dict, repo: Any) -> tuple[str, str]:
    """``(role, detail)`` of a shown step (module doc)."""
    if step.get("kind") == "need":
        return "need", str((step.get("need") or {}).get("text") or "")
    body = definition_of(step, repo)
    if step.get("kind") == "approval" or body.get("type") == "approval":
        return "approval", str(body.get("approver_role") or step.get("approver_role") or "")
    sid = str((body.get("skill_ref") or {}).get("skill_id") or "")
    if sid == HANDOFF_SKILL:
        return "handoff", str((body.get("params") or {}).get("target_workflow") or "")
    lib = (repo.skills.get(sid) if repo is not None else None) or {}
    if lib.get("mcp_server"):
        key = lib["mcp_server"]
        server = (repo.servers.get(key) or {}) if repo is not None else {}
        return "system", str(server.get("display_name") or key)
    if lib.get("credential") == "required":
        return "system", "nhiều hệ thống"
    return "ops", sid


def _status(step: dict) -> str:
    """CSS class: need red, approval blue, new/changed green, kept plain."""
    kind = step.get("kind")
    if kind == "need":
        return "bad"
    if kind == "approval" or definition_of(step, None).get("type") == "approval":
        return "act"
    return "" if kind == "kept" else "good"


def _node(step: dict, repo: Any) -> str:
    what, detail = role(step, repo)
    title = E(step.get("title") or step["id"])
    if what == "handoff":
        return (
            f'<div class="fnode {_status(step)}" style="border-style:dashed">'
            f'<span class="t">{E(step["id"])}</span><span class="d">{title} ↳ '
            f"<code>{E(detail or '?')}</code></span></div>"
        )
    suffix = {
        "system": f" · {E(detail)}",
        "approval": f" · {E(detail)}",
        "need": " · cần đặt hàng",
    }.get(what, "")
    return (
        f'<div class="fnode {_status(step)}"><span class="t">{E(step["id"])}</span>'
        f'<span class="d">{title}{suffix}</span></div>'
    )


def _group(run: list[dict], repo: Any, label: str) -> str:
    """Several steps drawn as one node, the steps listed in its tooltip."""
    cls = "good" if any(_status(s) == "good" for s in run) else ""
    tip = E(" · ".join(f"{s['id']}: {s.get('title') or ''}" for s in run))
    return (
        f'<div class="fnode {cls}" title="{tip}"><span class="t">{E(label)} · {len(run)} bước'
        f'</span><span class="d">{E(run[0]["id"])} … {E(run[-1]["id"])}</span></div>'
    )


#: roles that always stay their own node: what a reader must see in any flow
MILESTONES = ("need", "approval", "handoff")


def _run_key(step: dict, repo: Any, compact: bool) -> str | None:
    """Steps with the same key in a row are drawn as one node; ``None`` = never grouped.
    Detailed: ops with ops, calls to one system with each other. Compact (sub-process):
    everything between two milestones, and approvals in a row."""
    what, detail = role(step, repo)
    if compact and what == "approval":
        return "approval"  # a sub-process's approvers side by side: one node
    if what in MILESTONES:
        return None
    if compact:
        return "segment"
    return "ops" if what == "ops" else f"system:{detail}"


def _label(run: list[dict], repo: Any, key: str) -> str:
    if key == "ops":
        return "Xử lý nội bộ"
    if key == "approval":
        return "Người duyệt"
    if key.startswith("system:"):
        return key.split(":", 1)[1]
    systems = sorted({role(s, repo)[1] for s in run if role(s, repo)[0] == "system"})
    return (
        ", ".join([*systems, "nội bộ"] if any(role(s, repo)[0] == "ops" for s in run) else systems)
        or "Xử lý nội bộ"
    )


def _follows(step: dict, run: list[dict], compact: bool, wired: bool, dependents: Counter) -> bool:
    """May ``step`` join ``run`` as one node? Only when it runs AFTER the run: it waits on the
    run's last step, is the only step that does, and waits on nothing the run did not already
    wait on (detailed), or on any step of the run
    (compact). Steps that run side by side are never merged, so the drawing keeps what runs
    in parallel. Without any
    dependency data (a brief alone), the order on the page is the only order there is."""
    if not wired:
        return True
    deps = set(step.get("depends_on") or [])
    if compact:
        return bool(deps & {s["id"] for s in run})
    inside = {s["id"] for s in run} | set(run[0].get("depends_on") or [])
    return run[-1]["id"] in deps and dependents[run[-1]["id"]] == 1 and deps <= inside


def segments(
    steps: list[dict], repo: Any, *, compact: bool = False
) -> list[tuple[str | None, list[dict]]]:
    """The nodes of one flow, steps in order: ``(key, steps)``; a run of steps with the same
    key (``_run_key``), each following the one before (``_follows``), is one node; a
    ``None`` key is a step of its own."""
    wired = any(s.get("depends_on") for s in steps)
    dependents = Counter(d for s in steps for d in set(s.get("depends_on") or []))
    out: list[tuple[str | None, list[dict]]] = []
    for step in steps:
        k = _run_key(step, repo, compact)
        if (
            k is not None
            and out
            and out[-1][0] == k
            and _follows(step, out[-1][1], compact, wired, dependents)
        ):
            out[-1][1].append(step)
        else:
            out.append((k, [step]))
    return out


def flow(steps: list[dict], repo: Any, *, compact: bool = False) -> str:
    """One flow as static HTML boxes (the spec page, and the plan page without script)."""
    nodes = [
        _group(run, repo, _label(run, repo, key)) if len(run) > 1 else _node(run[0], repo)
        for key, run in segments(steps, repo, compact=compact)
    ]
    return '<div class="flow">\n' + _ARROW.join(nodes) + "\n</div>"


LEGEND = (
    '<div class="legend"><span class="l-ok">Mới / sửa trong thiết kế này</span>'
    '<span class="l-accent">Người duyệt</span><span class="l-err">Chưa có, phải đặt hàng'
    "</span><span>Viền thường: giữ nguyên · viền đứt: chuyển sang quy trình con · "
    "nút « · n bước»: các bước liền nhau cùng loại (xử lý nội bộ, cùng một hệ thống) gom "
    "lại — di chuột để xem từng bước · quy trình con chỉ giữ bước duyệt, bước chuyển tiếp, "
    "bước còn thiếu; phần giữa gom lại · thứ tự là thứ tự khai báo: các nhánh theo "
    "điều kiện (guard) nằm nối tiếp nhau</span></div>"
)


def subprocesses(steps: list[dict], repo: Any) -> list[tuple[str, str, list[str]]]:
    """``(target, how, [calling step ids])`` of each hand-over, in first-call order; ``how``
    is ``shipped`` (drawable), ``dynamic`` (chosen at run time) or ``unknown``."""
    out: dict[str, tuple[str, list[str]]] = {}
    for step in steps:
        what, target = role(step, repo)
        if what != "handoff":
            continue
        how = (
            "dynamic"
            if not target or "${" in target
            else "shipped"
            if repo is not None and target in repo.workflows
            else "unknown"
        )
        out.setdefault(target, (how, []))[1].append(step["id"])
    return [(t, how, ids) for t, (how, ids) in out.items()]


def subflow_steps(target: str, repo: Any) -> list[dict]:
    """The shipped steps of a sub-process, shown as kept."""
    return [{**s, "kind": "kept", "_def": s} for s in repo.steps(target)]


def flows_html(steps: list[dict], repo: Any) -> str:
    """Main flow, then one flow per sub-process (module doc)."""
    parts = ['<div class="diagram"><div class="flabel">Luồng chính</div>', flow(steps, repo)]
    for target, how, callers in subprocesses(steps, repo):
        called = ", ".join(f"<code>{E(c)}</code>" for c in callers)
        if how == "shipped":
            name = E(repo.workflows[target].get("name") or target)
            parts += [
                f'<div class="flabel">Quy trình con: {name} (<code>{E(target)}</code>)'
                f" — gọi từ {called}</div>",
                flow(subflow_steps(target, repo), repo, compact=True),
            ]
        else:
            unread = getattr(repo, "unread", None) or {}
            if how == "dynamic":
                why = "đích chọn lúc chạy"
            elif target in unread:
                why = f"không đọc được ({unread[target]})"
            elif getattr(repo, "tables_known", True):
                why = "không có trong pack của repo"
            else:  # the API view: not among the workflows this account sees
                why = "tài khoản đang dùng không thấy quy trình này trên AgentOS"
            parts.append(
                f'<div class="flabel">Quy trình con <code>{E(target or "?")}</code> — '
                f"gọi từ {called}: {why}, không vẽ được.</div>"
            )
    return "\n".join(parts) + "\n" + LEGEND + "</div>"


__all__ = ["HANDOFF_SKILL", "SUBFLOW_DEPTH", "flow", "flows_html", "role", "subprocesses"]
