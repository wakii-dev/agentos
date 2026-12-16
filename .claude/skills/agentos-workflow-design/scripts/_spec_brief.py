"""Spec sections for a NEW process (brief + reference workflows + draft pack + readiness +
lint delta). Spec agentos-process-design-skill R-5. Pure functions: data in, HTML out."""

from __future__ import annotations

from typing import Any

import _plan_model
import _spec_questions
from _spec_common import OWNERS, E, open_gaps, sec
from _spec_flow import flows_html
from _spec_view import EXTRA_CSS, gap_tables, summary


def lint_delta(lint: dict | None, base: dict | None) -> list[dict]:
    """Findings of the draft that the shipped pack does not already have (G4.3.7: a
    pre-existing finding is not this process's gap)."""

    def rows(doc: dict | None) -> list[tuple[str, str, str]]:
        return [
            (f["check"], f["where"], f["message"])
            for p in (doc or {}).get("packs", [])
            for f in p.get("findings", [])
        ]

    have = set(rows(base))
    return [
        {"check": c, "where": w, "message": m} for c, w, m in rows(lint) if (c, w, m) not in have
    ]


def _how(step: dict) -> tuple[str, str]:
    if step["kind"] == "kept":
        return "kept", "Giữ nguyên (đang chạy)"
    if step["kind"] == "need":
        need = step["need"]
        return (
            "need",
            f'Chưa có: {E(need["text"])} <span class="muted">(owner '
            f"{E(OWNERS.get(need['owner'], need['owner']))})</span>",
        )
    if step["kind"] == "approval":
        return "approval", f"Duyệt bởi <code>{E(step['approver_role'])}</code>"
    if step.get("copy_from"):
        return "copy", f"Chép bước <code>{E(step['copy_from'])}</code>"
    return "skill", f"Kỹ năng thư viện <code>{E(step['skill_id'])}</code>"


def display_steps(brief: dict, draft_wf: dict | None) -> list[dict]:
    """The steps the design shows: the draft's steps in order (shipped ones the brief keeps
    marked ``kept``, dependencies as built), with the brief's ``need`` steps put back after
    their ``after`` step or their last dependency. Without a draft: the brief's steps."""
    if not draft_wf:
        return list(brief["steps"])
    mine = {s["id"]: s for s in brief["steps"]}
    out = [
        {**mine[s["id"]], "depends_on": s.get("depends_on") or [], "_def": s}
        if s["id"] in mine
        else {
            "id": s["id"],
            "title": s.get("title", s["id"]),
            "kind": "kept",
            "depends_on": s.get("depends_on") or [],
            "_def": s,
        }
        for s in (draft_wf.get("definition") or {}).get("steps") or []
    ]
    for need in (s for s in brief["steps"] if s["kind"] == "need"):
        ids = [s["id"] for s in out]
        anchor = need.get("after") or next(
            (d for d in reversed(need.get("depends_on") or []) if d in ids), None
        )
        out.insert(ids.index(anchor) + 1 if anchor in ids else len(out), need)
    return out


def _owner_split(rep: dict, before: set) -> str:
    """Gaps by owner, the new ones (this design) apart from those the shipped workflow
    already had; without a base every gap counts as new."""
    rows = []
    for owner in OWNERS:
        mine = [g for g in open_gaps(rep) if g["owner"] == owner]
        new = [g for g in mine if (g["layer"], g["subject"], g["status"]) not in before]
        old = [g for g in mine if g not in new]
        count = {st: sum(g["status"] == st for g in new) for st in ("missing", "unknown")}
        if mine:
            rows.append(
                f"<tr><td>{E(OWNERS[owner])}</td><td>{count['missing']}</td>"
                f"<td>{count['unknown']}</td><td>{len(old)}</td></tr>"
            )
    return (
        "<table><tr><th>Owner</th><th>Missing mới</th><th>Unknown mới</th><th>Có sẵn</th></tr>"
        + "".join(rows)
        + "</table>"
    )


def _refs(similar: list[dict]) -> str:
    if not similar:
        return '<p class="muted">Không chạy <code>similar.py workflows</code>.</p>'
    rows = "".join(
        f"<tr><td><code>{E(r['wf_id'])}</code>{' ★' if r.get('named_by_user') else ''}</td>"
        f"<td>{E(r.get('name') or '')}</td><td>{E(r.get('where'))}</td><td>{r['score']}</td>"
        f"<td>{E(', '.join(f'{k}: {v}' for k, v in r['shared'].items() if v))}</td></tr>"
        for r in similar
    )
    return (
        "<table><tr><th>Workflow</th><th>Tên</th><th>Ở đâu</th><th>Điểm</th>"
        f'<th>Dùng chung</th></tr>{rows}</table><p class="muted">★ = người dùng nêu tên.'
        "</p>"
    )


def _order_text(g: dict) -> str:
    """The order of a gap: a ``need`` step says it in its own words; any other gap by its
    fix hint, with the evidence."""
    if str(g["subject"]).startswith("declared_gaps["):
        return f"Đặt hàng: {E(g['evidence'])}"
    return f'Đặt hàng: {E(g["fix_hint"])} <span class="muted">({E(g["evidence"])})</span>'


def _key(g: dict) -> tuple[str, str, str]:
    return (g["layer"], g["subject"], g["status"])


def gate(wf: str, draft: str | None) -> str:
    """The readiness command that judges THIS design: on the draft pack when there is one."""
    where = f"--pack {draft} " if draft else ""
    return f"$PY scripts/wf_readiness.py {where}--workflow {wf} --json"


def build_sections(
    brief: dict,
    similar: list[dict],
    rep: dict,
    delta: list[dict],
    day: str,
    base_rep: dict | None = None,
    draft: str | None = None,
    related: list[str] | None = None,
    draft_wf: dict | None = None,
    repo: Any = None,
    catalog: dict | None = None,
    round_no: int = 1,
) -> dict[str, str]:
    """``base_rep``: readiness of the workflow as shipped (redesign); its gaps are listed as
    already there and are not ordered again. ``draft``: path of the draft pack (gate).
    ``catalog``: the answer of ``GET /skill-catalog`` (live CI facts, ``_spec_catalog``).
    Besides the nine sections, ``__css__`` and ``__after__`` carry the page's extra style and
    the answers block that goes under the last section."""
    slug, wf = brief["slug"], brief["wf_id"]
    shown = display_steps(brief, draft_wf)
    m = _plan_model.build(
        brief, rep, shown=shown, repo=repo, base_rep=base_rep, related=related, catalog=catalog
    )
    rep, resolved, note = m.rep, m.resolved, m.catalog_note
    before = {_plan_model.gap_key(g) for g in m.old_gaps}
    s = rep["summary"]["by_status"]
    missing, new_gaps, old_gaps = m.missing, m.new_gaps, m.old_gaps
    questions, open_n, states = m.questions, m.open_questions, m.states
    cmd = gate(wf, draft)
    out: dict[str, str] = {}
    out["Changelog"] = sec(
        f"<table><tr><th>Date</th><th>Change</th></tr><tr><td>{day}</td><td>Lượt làm rõ "
        f"{round_no}: sinh bởi skill <code>agentos-workflow-design</code> từ brief "
        f"({len(brief.get('answers') or {})} câu đã trả lời; readiness: missing "
        f"{s.get('missing', 0)} · unknown {s.get('unknown', 0)} · ok {s.get('ok', 0)}; "
        f"catalog CI xác nhận {len(resolved)}; lint mới {len(delta)}). "
        + f'<span class="gate">{E(states[0][1].upper())}</span>'
        + (f" — chờ <code>approve spec {E(slug)}</code>" if not open_n else "")
        + "</td></tr></table>"
    )
    out["Context"] = sec(
        summary(
            phase_open=open_n,
            slug=slug,
            states=states,
            steps=len(shown),
            new_steps=sum(1 for st in shown if st.get("kind") in ("skill", "approval")),
            needs=sum(1 for st in shown if st.get("kind") == "need"),
            orders=len(missing),
            lint_new=len(delta),
            version=(draft_wf or {}).get("version"),
            ci_version=None,
            resolved=len(resolved),
        )
        + f"<p><b>Yêu cầu gốc (nguyên văn):</b> {E(brief['request'])}</p>\n"
        f"<p>{E(brief['description'])}</p>\n"
        f"<p>Workflow <code>{E(wf)}</code> · pack <code>{E(brief['pack_id'])}</code> · tenant "
        f"{E(', '.join(brief['tenants']))} · kích hoạt <code>{E(brief['trigger']['kind'])}"
        "</code>.</p>\n<h3>Workflow mẫu gần nhất</h3>"
        + (
            "<p><b>Spec đã nhắc workflow này</b> (nhiều lần nhắc trước): "
            + ", ".join(f"<code>{E(r)}</code>" for r in related[:5])
            + ". Hỏi người dùng: mở rộng spec có sẵn hay dùng spec này.</p>\n"
            if related
            else ""
        )
        + _refs(similar)
        + "\n<h3>Khoảng cách theo owner (<code>wf_readiness --pack</code>)</h3>"
        + _owner_split(rep, before)
    )
    reqs = "".join(
        f"<tr><td>R-{i}</td><td>Kết luận <code>{E(o['code'])}</code>: {E(o['text'])}</td>"
        f"<td>Một lượt chạy trên CI ra đúng kết luận này (run id ghi ở §Verification).</td>"
        '<td><span class="pill p1">Must</span></td></tr>'
        for i, o in enumerate(brief["outcomes"], 1)
    )
    n = len(brief["outcomes"])
    reqs += (
        f"<tr><td>R-{n + 1}</td><td>Không còn gap <code>missing</code> mà thiết kế này thêm "
        "(gap có sẵn ở workflow đang chạy không tính).</td>"
        f"<td><code>{E(cmd)}</code>: mọi gap missing đều nằm trong readiness của bản đang chạy"
        + (" (<code>--readiness-base</code>)" if base_rep else "")
        + ".</td>"
        '<td><span class="pill p1">Must</span></td></tr>'
    )
    out["Requirements"] = sec(
        "<table><tr><th>ID</th><th>Requirement</th><th>Acceptance criteria</th><th>Priority"
        f"</th></tr>{reqs}</table>"
    )
    steps = "".join(
        f"<tr><td><code>{E(st['id'])}</code></td><td>{E(st['title'])}</td><td>{_how(st)[1]}"
        f"</td><td>{E(', '.join(st.get('depends_on') or []) or '—')}</td></tr>"
        for st in shown
    )
    inputs = "".join(
        f"<tr><td><code>{E(i['name'])}</code></td><td>{E(i.get('label', '—'))}</td>"
        f"<td>{E(i.get('copy_from') or '')}</td></tr>"
        for i in brief["inputs"]
    )
    lint_rows = "".join(
        f"<tr><td>{E(f['check'])}</td><td><code>{E(f['where'])}</code></td>"
        f"<td>{E(f['message'])}</td></tr>"
        for f in delta
    )
    out["Design"] = sec(
        "<h3>Luồng các bước</h3>\n"
        + flows_html(shown, repo)
        + "\n<h3>Các bước</h3><table><tr><th>Bước</th><th>Việc</th><th>Làm bằng</th>"
        f"<th>Sau bước</th></tr>{steps}</table>"
        "\n<h3>Đầu vào</h3><table><tr><th>Tên</th><th>Nhãn</th><th>Chép từ</th></tr>"
        f"{inputs}</table>"
        "\n<h3>Kết luận</h3><ul>"
        + "".join(
            f"<li><code>{E(o['code'])}</code>: {E(o['text'])}</li>" for o in brief["outcomes"]
        )
        + "</ul>\n"
        + gap_tables(new_gaps, old_gaps, resolved, note)
        + "\n<h3>Lỗi kiểm pack mới (so với pack đang ship)</h3>"
        + (
            f"<table><tr><th>Check</th><th>Ở đâu</th><th>Lỗi</th></tr>{lint_rows}</table>"
            if delta
            else '<p class="ok">Không có lỗi mới.</p>'
        )
        + "\n<h3>Dựng quy trình</h3><p>Sau khi duyệt: khung workflow trong pack + MR → deploy → "
        "dựng đủ bước trên CI qua <code>agentos-api</code> source-edit (dry-run, rồi ghi khi "
        "người dùng đồng ý) → chạy thử từng kết luận → chép bản đã chạy về pack + MR.</p>"
        + "\n<h3>Autonomous Decisions</h3><ul><li>Mỗi giả định đã dùng thay câu trả lời của "
        "người dùng, và mỗi lựa chọn mẫu / kỹ năng không hiển nhiên: AD-n, một dòng, lý do."
        "</li></ul>"
        '\n<h3>Technology verification</h3><p class="muted">Không thêm thư viện; dùng kỹ '
        "năng, bảng và tool đã có.</p>"
    )
    tasks = [
        (
            _order_text(g),
            E(OWNERS.get(g["owner"], g["owner"])),
            f"<code>{E(cmd)}</code> — không còn gap <code>{E(g['layer'])}/{E(g['subject'])}</code>",
        )
        for g in missing
    ]
    tasks += [
        (
            "Khung workflow trong pack (id, đầu vào, một bước) + MR vào <code>ci</code>, deploy",
            "M",
            "<code>GET /workflows/" + E(wf) + "/source</code> trả về 200 trên CI",
        ),
        (
            "Dựng đủ bước trên CI qua <code>source-edits</code> (dry-run rồi ghi)",
            "M",
            "diff dry-run khớp §Design, publish ra phiên bản mới",
        ),
        ("Chạy thử mỗi kết luận trên CI bằng ticket test", "M + B", "mỗi R kết luận có một run id"),
        (
            "Chép source đã chạy về pack + test + MR (<code>Closes</code>)",
            "M",
            "pack_lint không lỗi mới; diff pack = source trên CI",
        ),
    ]
    trs = "".join(
        f"<tr><td>T-{i}</td><td>{t}</td><td>{o}</td><td>—</td><td>⬜</td><td>{g}</td></tr>"
        for i, (t, o, g) in enumerate(tasks, 1)
    )
    out["Tasks"] = sec(
        "<table><tr><th>ID</th><th>Task</th><th>Owner</th><th>Depends</th><th>Status</th>"
        f"<th>Exit gate</th></tr>{trs}</table>\n"
        '<p class="muted">Status: ⬜ Pending · 🔄 In-progress · ✅ Done · ❌ Blocked</p>'
    )
    out["Verification"] = sec(
        "<ul>"
        + "".join(
            f"<li>R-{i}: run id trên CI cho <code>{E(o['code'])}</code> — "
            '<span class="muted">chưa chạy</span></li>'
            for i, o in enumerate(brief["outcomes"], 1)
        )
        + f"<li>R-{n + 1}: <code>{E(cmd)}</code> missing = 0.</li></ul>"
    )
    out["Open Questions"] = sec(_spec_questions.section(questions))
    refs = "".join(
        f"<li><code>{E(r['wf_id'])}</code> ({E(r.get('pack_id') or r['where'])})</li>"
        for r in similar
    )
    out["References"] = sec(
        f"<ul>{refs}<li>Spec <code>docs/specs/agentos-process-design-skill.html</code></li>"
        "<li><code>.claude/skills/agentos-api/recipes.md</code> mục (d), (f)</li></ul>"
    )
    out["Reviewer Log"] = sec(f"<h3>Pass 1 — {day}</h3><p>Chưa rà (spec chờ approve).</p>")
    out["__css__"] = EXTRA_CSS
    out["__status__"] = states[0][0]
    out["__after__"] = _spec_questions.answers_block(slug, round_no, questions)
    return out


def brief_title(brief: dict) -> str:
    return f"{brief['name']} — thiết kế quy trình"
