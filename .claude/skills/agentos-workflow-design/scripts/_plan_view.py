"""HTML pieces of the process plan page (``templates/plan.html``; spec
agentos-process-design-skill R-14, R-17). Written for every team that works on a process
(business, data owners, the chain's admins, AgentOS and aegis), not only developers: plain
words up front, ids and versions in the folded technical part. Pure: data in, HTML out.
"""

from __future__ import annotations

import html as _html
import json
import re

from _plan_model import PlanModel
from _plan_next import PLATFORM
from _spec_brief import _how
from _spec_common import E

PHASES = (
    ("Tìm hiểu", "đọc AgentOS, dựng bản nháp, máy chủ kiểm"),
    ("Làm rõ", "trả lời câu hỏi trên trang"),
    ("Đặt hàng", "gửi team AgentOS / aegis khi thiếu năng lực"),
    ("Dựng & chạy thử", "agent dựng bản nháp trên CI và chạy thử từng kết luận"),
    ("Đưa lên chạy thật", "publish bản nháp khi mọi ca thử đạt"),
)
NEXT_INDEX = {"answers": 1, "team": 2, "prompt": 3, "publish": 4, "done": len(PHASES)}
#: who does a piece of work, for a reader of any team; order = order on the page
AUDIENCE = (
    ("Team AgentOS", ("agentos", "builder"), "platform"),
    ("Team aegis", ("mcp_team",), "platform"),
    ("Chủ dữ liệu", ("data_owner",), "chain"),
    ("Admin AgentOS của chuỗi", ("admin",), "chain"),
    ("DevOps", ("devops",), "chain"),
    ("Nghiệp vụ", ("business",), "chain"),
    ("Người chạy quy trình", ("user",), "chain"),
)
_TAG = {"platform": "Gửi đặt hàng", "chain": "Phía chuỗi tự làm"}
DECLARED = re.compile(r"^Bước (\S+) \((.*?)\): (.*)$", re.S)
_GAP = {"missing": "Thiếu", "unknown": "Cần kiểm tra"}


def tone(code: str) -> str:
    return "ready" if code == "ready" else "clarify" if code == "clarify" else "wait"


def status(states: list[tuple[str, str, int]]) -> str:
    code, label, _ = states[0]
    chips = "".join(f'<span class="chip">{E(lab)} · {n}</span>' for _, lab, n in states[1:])
    return (
        f'<div><span class="status {tone(code)}" data-status="{E(code)}">{E(label)}</span>'
        f"</div><div>{chips}</div>"
    )


def lead(mode: str, m: PlanModel, platform: int) -> str:
    """What the plan says now and what to do, in two sentences."""
    own = len(m.missing) - platform
    if mode == "answers":
        now = f"Còn {m.open_questions} câu hỏi cần trả lời trước khi đi tiếp."
        then = (
            "Chọn câu trả lời ở mục Câu hỏi, rồi copy khối trả lời ở cuối trang gửi lại "
            "cho người đang lập kế hoạch."
        )
    elif mode == "team":
        now = f"Cần {platform} việc từ team nền tảng (AgentOS / aegis)." + (
            f" Thêm {own} việc phía chuỗi làm song song." if own else ""
        )
        then = "Copy tin nhắn ở cuối trang gửi team; việc phía chuỗi làm song song."
    elif mode == "publish":
        now = "Mọi ca chạy thử trên bản nháp đã đạt."
        then = "Copy prompt ở cuối trang, dán cho agent để đưa đúng bản nháp đó lên chạy thật."
    elif mode == "done":
        now = "Quy trình đã được đưa lên chạy thật."
        then = "Không còn bước nào phải làm trên trang này."
    else:
        now = "Kế hoạch đã đủ để dựng." + (
            f" Còn {own} việc phía chuỗi làm song song." if own else ""
        )
        then = "Copy prompt ở cuối trang, dán cho agent để dựng và chạy thử trên CI."
    return f"<p><b>{E(now)}</b></p><p>{E(then)}</p>"


def phases(now: int) -> str:
    items = []
    for i, (name, hint) in enumerate(PHASES):
        cls = "done" if i < now else "now" if i == now else ""
        cur = ' aria-current="step"' if i == now else ""
        items.append(f'<li class="{cls}"{cur}>{E(name)}<small>{E(hint)}</small></li>')
    return f'<ol class="phases" aria-label="Tiến độ">{"".join(items)}</ol>'


def cards(m: PlanModel, platform: int) -> str:
    shown, own = m.shown, len(m.missing) - platform
    need = sum(1 for s in shown if s.get("kind") == "need")
    items = [
        ("", len(shown), "bước trong quy trình"),
        ("good", sum(1 for s in shown if s.get("kind") in ("skill", "approval")), "bước mới / sửa"),
        ("bad" if need else "good", need, "bước chưa có"),
        ("info" if m.open_questions else "good", m.open_questions, "câu hỏi còn mở"),
        ("warn" if platform else "good", platform, "việc gửi team nền tảng"),
        ("warn" if own else "good", own, "việc phía chuỗi"),
    ]
    return (
        '<div class="cards">'
        + "".join(
            f'<div class="card-n {c}"><b>{n}</b><span>{E(label)}</span></div>'
            for c, n, label in items
        )
        + "</div>"
    )


def _text(g: dict) -> str:
    if str(g.get("subject", "")).startswith("declared_gaps["):
        text = str(g.get("evidence") or "")
        # "Bước <id> (<title>): <need>" — the shared form of a declared gap; readers get the title
        if m := DECLARED.match(text):
            return f"<b>{E(m.group(2))}</b>: {E(m.group(3))}"
        return E(text)
    return f"{E(g.get('evidence') or g.get('fix_hint') or '')} <code>{E(g.get('subject'))}</code>"


def who(gaps: list[dict], titles: dict[str, str] | None = None) -> str:
    """The new gaps of the plan, one card per team that does them."""
    if not gaps:
        return (
            '<div class="allgood"><svg class="i" viewBox="0 0 24 24" aria-hidden="true">'
            '<path d="M20 6 9 17l-5-5"/></svg>Không ai cần làm thêm gì cho kế hoạch này.</div>'
        )
    names = titles or {}
    known = {o for _, owners, _ in AUDIENCE for o in owners}
    groups = [*AUDIENCE, ("Khác", tuple({g["owner"] for g in gaps} - known), "chain")]
    out = []
    for name, owners, side in groups:
        mine = [g for g in gaps if g.get("owner") in owners]
        if not mine:
            continue
        items = "".join(
            f'<li><span class="badge {E(g["status"])}">{E(_GAP.get(g["status"], g["status"]))}'
            f"</span> {_text(g)}"
            + (
                f' <span class="muted">· ở bước «{E(names.get(g["step"], g["step"]))}»</span>'
                if g.get("step")
                else ""
            )
            + "</li>"
            for g in mine
        )
        out.append(
            f'<div class="team {side}"><h3>{E(name)} <span class="muted">({len(mine)})'
            f'</span><span class="tag">{_TAG[side]}</span></h3><ul>{items}</ul></div>'
        )
    return f'<div class="who">{"".join(out)}</div>'


def changes(
    brief: dict,
    shown: list[dict],
    running: list[dict],
    dry: dict | None,
    running_version: str | None,
) -> str:
    """What the plan changes, in plain words: against the version running on CI (an edit),
    or "a new workflow" (spec agentos-process-design-skill R-19)."""
    title = {s["id"]: str(s.get("title") or s["id"]) for s in [*running, *shown]}
    if not running:
        n = sum(1 for s in shown if s.get("kind") != "need")
        need = [s for s in shown if s.get("kind") == "need"]
        head = f"<p><b>Quy trình mới</b> — {n} bước dựng từ năng lực đã có"
        head += f", {len(need)} bước còn phải đặt hàng.</p>" if need else ".</p>"
        return head
    ran = {s["id"] for s in running}
    groups: list[tuple[str, str, list[str]]] = [
        (
            "good",
            "Thêm",
            [
                s["id"]
                for s in shown
                if s.get("kind") in ("skill", "approval") and s["id"] not in ran
            ],
        ),
        (
            "good",
            "Sửa",
            [s["id"] for s in shown if s.get("kind") in ("skill", "approval") and s["id"] in ran],
        ),
        ("bad", "Bỏ", [i for i in brief.get("remove") or [] if i in ran]),
        (
            "bad",
            "Chèn nhưng còn phải đặt hàng",
            [s["id"] for s in shown if s.get("kind") == "need"],
        ),
    ]
    designed = {s["id"] for s in brief.get("steps") or []}
    by_tables = [
        c.get("step_id")
        for c in ((dry or {}).get("diff") or {}).get("steps_changed") or []
        if c.get("step_id") not in designed
    ]
    if by_tables:
        groups.append(("", "Đổi theo bảng mới nhất (không do thiết kế)", by_tables))
    rows = "".join(
        f'<li><span class="badge {"missing" if cls == "bad" else ""}">{E(label)}</span> '
        + ", ".join(f"«{E(title.get(i, i))}»" for i in ids)
        + "</li>"
        for cls, label, ids in groups
        if ids
    )
    kept = sum(1 for s in shown if s.get("kind") == "kept")
    ver = f"Bản đang chạy trên CI: <code>{E(running_version)}</code>. " if running_version else ""
    return (
        f"<p><b>Sửa quy trình đang chạy</b> — {ver}Giữ nguyên {kept} bước; bản sửa là "
        "một bản nháp, chỉ lên chạy sau khi chạy thử đạt.</p>"
        + (
            f'<ul class="changes">{rows}</ul>'
            if rows
            else '<p class="muted">Không đổi bước nào.</p>'
        )
    )


def steps_table(shown: list[dict]) -> str:
    rows = "".join(
        f"<tr><td><code>{E(s['id'])}</code></td><td>{E(s.get('title') or '')}</td>"
        f"<td>{_how(s)[1]}</td><td>{E(', '.join(s.get('depends_on') or []) or '—')}</td></tr>"
        for s in shown
    )
    return (
        "<table><tr><th>Bước</th><th>Việc</th><th>Làm bằng</th><th>Sau bước</th></tr>"
        f"{rows}</table>"
    )


def copy_block(text: str, hint: str) -> str:
    return (
        f'<p class="muted">{E(hint)}</p>'
        f'<label class="muted" for="next-text">Nội dung để copy</label>'
        f'<textarea id="next-text" readonly rows="16">{_html.escape(text)}</textarea>'
        '<button type="button" class="copy" data-copy="#next-text" data-done="#next-done">'
        'Copy</button> <span id="next-done" class="muted" role="status" aria-live="polite"></span>'
    )


def _compared(doc: dict | None) -> str:
    """The draft against the running version on the same inputs (``compare_runs.py``)."""
    if not doc:
        return ""
    rows = []
    for step, s in doc["steps"].items():
        diff = [f"{E(c)}: {n} dòng" for c, n in s["columns_changed"].items()]
        for label, k in (("thêm cột", "columns_added"), ("bỏ cột", "columns_removed")):
            diff += [f"{label} {E(', '.join(s[k]))}"] if s[k] else []
        for label, k in (("dòng chỉ có ở bản cũ", "only_old"), ("dòng mới", "only_new")):
            diff += [f"{label}: {s[k]}"] if s[k] else []
        rows.append(
            f"<tr><td><code>{E(step)}</code></td><td>{s['rows_old']} → {s['rows_new']}</td>"
            f"<td>{'<br>'.join(diff) or 'giống nhau'}</td></tr>"
        )
    warn = (
        f'<p class="notice">Hai lượt chạy khác đầu vào ({E(", ".join(doc["inputs_differ"]))}): '
        "khác biệt dưới đây có thể do đầu vào, không phải do luật.</p>"
        if doc["inputs_differ"]
        else ""
    )
    return (
        f"<h3>So với bản đang chạy</h3>{warn}"
        '<div class="table-wrap"><table><tr><th>Bước</th><th>Số dòng</th><th>Khác nhau</th></tr>'
        f"{''.join(rows)}</table></div>"
    )


def runs(report: dict | None, outcomes: list[dict], compared: dict | None = None) -> str:
    """The «Chạy thử» section (R-18): each conclusion, what the test run of the draft
    really gave, passed or not, the step that failed. Empty when nothing ran yet."""
    if not report:
        return ""
    texts = {o["code"]: o.get("text") or "" for o in outcomes}
    rows = []
    for c in report.get("cases") or []:
        ok = bool(c.get("outcome_ok"))
        if c.get("conclusion") is not None:
            got = f"kết luận <code>{E(c['conclusion'])}</code>"
        elif c.get("status"):
            got = f"lượt chạy {E(c['status'])}"
        else:
            got = "chưa chạy được"
        why = c.get("error") or ""
        step = c.get("failed_step")
        rows.append(
            f"<tr><td><b>{E(texts.get(c['outcome'], ''))}</b> <code>{E(c['outcome'])}</code>"
            f'</td><td>{got}</td><td><span class="badge {"pass" if ok else "missing"}">'
            f"{'Đạt' if ok else 'Không đạt'}</span></td><td>"
            + (f"«{E(step)}»: " if step else "")
            + f"{E(why) if not ok else ''}</td></tr>"
        )
    n_ok = sum(1 for c in report.get("cases") or [] if c.get("outcome_ok"))
    total = len(report.get("cases") or [])
    bad = sum(1 for r in report.get("rules") or [] if r["status"] == "fail")
    unseen = sum(1 for r in report.get("rules") or [] if r["status"] == "not_seen")
    head = (
        '<p class="ok">Mọi ca chạy thử đều ra đúng kết luận: có thể đưa bản nháp lên chạy thật.</p>'
        if report.get("all_pass")
        else f'<p class="notice">Đạt {n_ok}/{total} ca. Ca không đạt phải sửa và chạy thử lại; '
        "chưa được đưa lên chạy thật.</p>"
    )
    if bad:
        head += f'<p class="notice">{bad} ca luật ra sai: xem mục «Luật cần đúng».</p>'
    if unseen:
        head += (
            f'<p class="notice">{unseen} ca luật chưa gặp dòng thật nào: chưa được chứng minh. '
            "Chạy thử thêm kỳ dữ liệu khác, hoặc quyết định chấp nhận trước khi publish.</p>"
        )
    return (
        '<section class="block" id="runs" aria-labelledby="h-runs">'
        '<h2 id="h-runs">Chạy thử</h2>'
        '<p class="sub">Mỗi kết luận của quy trình được chạy thử một lần trên bản nháp '
        f"(CI, lúc {E(report.get('at') or '')}).</p>{head}"
        '<div class="table-wrap"><table><tr><th>Kết luận mong đợi</th><th>Kết quả thật</th>'
        f"<th>Đạt?</th><th>Bước lỗi / lý do</th></tr>{''.join(rows)}</table></div>{_compared(compared)}</section>"
    )


def flow_json(flows: list[dict]) -> str:
    """Graph data for the page's script element: never closes it, never reads as a slot."""
    return json.dumps(flows, ensure_ascii=False).replace("<", "\\u003c").replace("{{", "{\\u007b")


__all__ = [
    "NEXT_INDEX",
    "PLATFORM",
    "cards",
    "copy_block",
    "flow_json",
    "lead",
    "phases",
    "runs",
    "status",
    "steps_table",
    "tone",
    "who",
]
