"""The flows of a process plan as graph DATA (nodes + edges) for the node canvas of the plan
page (``templates/plan.html``; spec agentos-process-design-skill R-17).

Same model as the static drawing (``_spec_flow``): the same roles, the same grouping of
steps into one node (``segments``), the same sub-processes. Edges come from the steps'
``depends_on`` (the DAG the engine runs), mapped onto the grouped nodes; a flow without any
dependency data is drawn as a chain in step order. Words are for every team, not only
developers: technical ids stay in each node's detail. Pure: data in, JSON-ready dicts out.
"""

from __future__ import annotations

from typing import Any

from _spec_flow import _label, _status, definition_of, role, segments, subflow_steps, subprocesses

#: what a node does, said for every team
ROLE_TEXT = {
    "need": "Cần đặt hàng",
    "approval": "Người duyệt",
    "handoff": "Quy trình con",
    "system": "Gọi hệ thống",
    "ops": "Xử lý tự động",
    "mixed": "Nhiều bước",
}
_STATUS = {"bad": "need", "act": "approval", "good": "new", "": "kept"}


def _guard(step: dict) -> str:
    return str(step.get("guard") or definition_of(step, None).get("guard") or "")


def _node(nid: str, key: str | None, run: list[dict], repo: Any) -> dict:
    steps = [
        {"id": s["id"], "title": str(s.get("title") or s["id"]), "guard": _guard(s)} for s in run
    ]
    status = (
        "new"
        if any(_status(s) == "good" for s in run)
        else _STATUS[_status(run[0])]
        if len(run) == 1
        else "kept"
    )
    node: dict[str, Any] = {"id": nid, "status": status, "steps": steps}
    if len(run) > 1:
        node["role"] = (
            key
            if key in ("ops", "approval")
            else "system"
            if key.startswith("system:")
            else "mixed"
        )
        if key == "approval" and node["status"] == "kept":
            node["status"] = "approval"
        node["title"] = _label(run, repo, key)
        node["kicker"] = ROLE_TEXT[node["role"]]
        node["where"] = f"{len(run)} bước gộp lại"
        return node
    what, detail = role(run[0], repo)
    node["role"], node["title"], node["kicker"] = what, steps[0]["title"], ROLE_TEXT[what]
    if what == "system":
        node["where"] = f"Hệ thống: {detail}"
    elif what == "need":
        node["detail"] = detail
        node["owner"] = str((run[0].get("need") or {}).get("owner") or "")
        node["where"] = "Bước sẽ thêm — chưa có trong quy trình"
    elif what == "approval":
        node["detail"] = detail
    elif what == "handoff":
        wf = (repo.workflows.get(detail) if repo is not None else None) or {}
        node["target"] = {"id": detail, "name": str(wf.get("name") or detail)}
        node["where"] = (
            f"Chuyển sang: {node['target']['name']}" if wf else "Chuyển sang một quy trình khác"
        )
    return node


def _reduce(edges: dict[tuple[str, str], dict]) -> dict[tuple[str, str], dict]:
    """Only the arrows that say something about ORDER: a → c is dropped when c already runs
    after a through other steps (a → b → c). The dropped ones are uses of an earlier result;
    each node's detail still lists every step it is made of."""
    succ: dict[str, set[str]] = {}
    for a, b in edges:
        succ.setdefault(a, set()).add(b)

    def reaches(src: str, dst: str, skip: tuple[str, str]) -> bool:
        seen, todo = set(), [src]
        while todo:
            x = todo.pop()
            for y in succ.get(x, ()):
                if (x, y) == skip or y in seen:
                    continue
                if y == dst:
                    return True
                seen.add(y)
                todo.append(y)
        return False

    return {k: e for k, e in edges.items() if not reaches(k[0], k[1], k)}


#: roles never folded together in a sub-process: each one is a thing to see on its own
_OWN = ("need", "handoff")


def _merge_once(nodes: list[dict], edges: dict) -> tuple[list[dict], dict]:
    """In a sub-process drawing, nodes that start side by side (same steps before them) and do
    the same kind of work are one node: the reader needs to see that N branches run at once
    here, not each branch (approvers fold with approvers, other work with other work). Steps
    to order and hand-overs always stay their own node."""
    preds: dict[str, set[str]] = {n["id"]: set() for n in nodes}
    for a, b in edges:
        preds[b].add(a)
    keep: dict[tuple, dict] = {}
    alias: dict[str, str] = {}
    out = []
    for n in nodes:
        key = (n["role"] == "approval", tuple(sorted(preds[n["id"]])))
        if n["role"] in _OWN or not preds[n["id"]] or key not in keep:
            if n["role"] not in _OWN and preds[n["id"]]:
                keep[key] = n
            out.append(n)
            continue
        first = keep[key]
        first.setdefault("branches", 1)
        first["branches"] += 1
        first["steps"] += n["steps"]
        first.pop("detail", None)
        if n["role"] == "approval":
            first["title"] = "Người duyệt"
            first["where"] = f"{first['branches']} người duyệt cùng lúc"
        else:
            first["title"] = f"{first['branches']} nhánh chạy cùng lúc"
            first["kicker"], first["role"] = ROLE_TEXT["mixed"], "mixed"
            first["where"] = f"{len(first['steps'])} bước, xem chi tiết khi bấm vào"
        if n["status"] == "new":
            first["status"] = "new"
        alias[n["id"]] = first["id"]
    merged: dict[tuple[str, str], dict] = {}
    for (a, b), e in edges.items():
        a, b = alias.get(a, a), alias.get(b, b)
        if a != b:
            merged.setdefault((a, b), {**e, "from": a, "to": b})
    return out, _reduce(merged)


def _merge_parallel(nodes: list[dict], edges: dict) -> tuple[list[dict], dict]:
    """``_merge_once`` until nothing merges: folding one row can make the next row's branches
    start at the same place."""
    while True:
        before = len(nodes)
        nodes, edges = _merge_once(nodes, edges)
        if len(nodes) == before:
            return nodes, edges


def graph(steps: list[dict], repo: Any, *, compact: bool = False) -> dict:
    """``{nodes, edges}`` of one flow (module doc)."""
    nodes, where = [], {}
    for i, (key, run) in enumerate(segments(steps, repo, compact=compact)):
        nid = f"n{i}"
        nodes.append(_node(nid, key, run, repo))
        for s in run:
            where[s["id"]] = nid
    edges: dict[tuple[str, str], dict] = {}
    for s in steps:
        for dep in s.get("depends_on") or []:
            a, b = where.get(dep), where[s["id"]]
            if a and a != b:
                e = edges.setdefault((a, b), {"from": a, "to": b, "guard": ""})
                e["guard"] = e["guard"] or _guard(s)
    edges = _reduce(edges)
    # a step still to order is not wired into the draft: show where it goes in, before the
    # step that follows it on the page (dashed, like every arrow into a missing step)
    has_out = {a for a, _ in edges}
    for i, n in enumerate(nodes[:-1]):
        if n["status"] == "need" and n["id"] not in has_out:
            nxt = next((m for m in nodes[i + 1 :] if m["status"] != "need"), None)
            if nxt is not None:
                edges[(n["id"], nxt["id"])] = {
                    "from": n["id"],
                    "to": nxt["id"],
                    "guard": "",
                    "planned": True,
                }
    if compact:
        nodes, edges = _merge_parallel(nodes, edges)
    if not edges and len(nodes) > 1:  # no dependency data: the declared order
        edges = {
            (a["id"], b["id"]): {"from": a["id"], "to": b["id"], "guard": ""}
            for a, b in zip(nodes, nodes[1:], strict=False)
        }
    return {"nodes": nodes, "edges": list(edges.values())}


def flows(steps: list[dict], repo: Any) -> list[dict]:
    """The main flow, then one flow per sub-process it hands over to."""
    out = [{"id": "main", "title": "Luồng chính", "note": "", **graph(steps, repo)}]
    for i, (target, how, callers) in enumerate(subprocesses(steps, repo), 1):
        names = {s["id"]: str(s.get("title") or s["id"]) for s in steps}
        item = {
            "id": f"sub{i}",
            "callers": [names.get(c, c) for c in callers],
            "nodes": [],
            "edges": [],
        }
        if how == "shipped":
            name = str(repo.workflows[target].get("name") or target)
            item.update(
                title=f"Quy trình con: {name}",
                code=target,
                note=(
                    "Bản tóm tắt: các bước liền nhau và các nhánh chạy cùng lúc được gom lại, "
                    "nên thứ tự giữa hai ô gom chỉ là gần đúng; bấm vào ô để xem từng bước."
                ),
                **graph(subflow_steps(target, repo), repo, compact=True),
            )
        else:
            why = "đích chọn lúc chạy" if how == "dynamic" else "chưa đọc được quy trình này"
            item.update(
                title=f"Quy trình con: {target or '?'}", code=target, note=f"Không vẽ được: {why}."
            )
        out.append(item)
    return out


__all__ = ["ROLE_TEXT", "flows", "graph"]
