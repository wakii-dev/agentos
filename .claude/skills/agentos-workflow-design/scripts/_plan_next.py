"""The "next step" block at the bottom of a process plan (spec agentos-process-design-skill
R-16): what the reader copies once the questions are answered.

* something is missing that only the AgentOS or aegis team can add (a skill, a tool, a new
  workflow, a platform decision) ⇒ a MESSAGE to that team, ready to send;
* nothing is missing ⇒ a PROMPT for an AI agent with the ``agentos-api`` skill, to build the
  process on CI and test it, every write asked first.

Work the chain team does itself (table data, tenant admin settings, a person's PAT, business
answers) is listed in both, never sent to the platform team. Pure: data in, text out.
"""

from __future__ import annotations

import json

from _spec_common import OWNERS, redact
from _spec_questions import REJECTED, tested

#: who receives an order, by gap owner: the platform teams; everything else is the chain's
PLATFORM = {"agentos": "Team AgentOS", "builder": "Team AgentOS", "mcp_team": "Team aegis (MCP)"}
CHAIN = ("data_owner", "admin", "devops", "business", "user")


def _what(g: dict) -> str:
    if str(g.get("subject", "")).startswith("declared_gaps["):
        return str(g.get("evidence") or "")
    return f"{g.get('subject')}: {g.get('evidence') or g.get('fix_hint') or ''}"


def platform_orders(missing: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for g in missing:
        if g.get("owner") in PLATFORM:
            out.setdefault(PLATFORM[g["owner"]], []).append(g)
    return out


def chain_tasks(missing: list[dict]) -> list[dict]:
    return [g for g in missing if g.get("owner") in CHAIN]


def team_message(*, brief: dict, tenant: str, missing: list[dict], plan_file: str) -> str:
    """One message per platform team, in one text (the reader splits it if needed). It
    leaves the sender's machine: the plan is named by its FILE NAME, to attach (a local path
    opens nowhere else and shows the sender's home folder), and the request is quoted with
    personal data masked (review #3320 P2-11, P2-12)."""
    lines = []
    for team, gaps in platform_orders(missing).items():
        lines += [
            f"Gửi {team}:",
            f'Chuỗi {tenant} đang dựng quy trình "{brief["name"]}" ({brief["wf_id"]}) '
            "trên AgentOS và cần thêm năng lực sau:",
        ]
        lines += [f"{i}. {_what(g)}" for i, g in enumerate(gaps, 1)]
        lines += [
            "",
            f"Yêu cầu gốc của requester: {redact(brief['request'])}",
            f"Kế hoạch chi tiết (luồng, bằng chứng): file {plan_file} gửi kèm tin nhắn này.",
            "Nhờ team xác nhận làm được không và khi nào; xong báo lại để chuỗi dựng tiếp.",
            "",
        ]
    own = chain_tasks(missing)
    if own:
        lines += ["(Không gửi — việc phía chuỗi tự làm song song:)"]
        lines += [f"- {OWNERS.get(g['owner'], g['owner'])}: {_what(g)}" for g in own]
    return "\n".join(lines).strip()


def describe_diff(diff: dict | None, designed: set[str], tables: list[dict] | None) -> str:
    """The dry run's diff in one line, telling the steps this design changes from those that
    change only because publishing binds every ``${table.*}`` to the newest table version."""
    if not diff:
        return ""
    added, removed = diff.get("steps_added") or [], diff.get("steps_removed") or []
    changed = [c.get("step_id") for c in diff.get("steps_changed") or []]
    mine = [c for c in changed if c in designed]
    by_tables = [c for c in changed if c not in designed]
    parts = [
        f"thêm {', '.join(added)}" if added else "",
        f"bỏ {', '.join(removed)}" if removed else "",
        f"sửa theo thiết kế {', '.join(mine)}" if mine else "",
        (
            f"đổi theo bảng mới nhất {', '.join(by_tables)}"
            + (
                f" (bảng: {', '.join(t['name'] + ' ' + str(t['version']) for t in tables)})"
                if tables
                else ""
            )
        )
        if by_tables
        else "",
    ]
    return "; ".join(p for p in parts if p) or "không đổi bước"


def _case(o: dict) -> str:
    head = f"  - {o['code']}: {o['text']} — "
    if tested(o):
        given = json.dumps(o["test_inputs"], ensure_ascii=False)
        if o.get("ends") == REJECTED:
            return (
                f"{head}đầu vào {given}; lượt chạy dừng ở bước duyệt, người dùng TỪ CHỐI "
                "phiếu đó, ca đạt khi lượt chạy kết thúc là bị từ chối (kiểm lại bằng --run)"
            )
        return f"{head}đầu vào {given}, đọc kết luận ở {o['expect']}"
    return f"{head}CHƯA CÓ ca thử: hỏi người dùng đầu vào và chỗ đọc kết luận"


def _rule(c: dict) -> str:
    when, then = (json.dumps(c[k], ensure_ascii=False) for k in ("when", "then"))
    note = f" ({c['note']})" if c.get("note") else ""
    return f"  - {c['id']} ở {c['step']}: {when} ⇒ {then}{note}"


def agent_prompt(
    *,
    brief: dict,
    tenant: str,
    environment: str | None,
    exists: bool,
    draft_path: str,
    work: str,
    plan_path: str,
    diff: dict | None,
    outcomes: list[dict],
    answers: dict,
    chain: list[dict],
    tables: list[dict] | None = None,
    scripts: str = "<skills dir>/agentos-workflow-design/scripts",
    created_id: str | None = None,
) -> str:
    """The 5 steps (R-18): dry run → draft → test runs → check → publish. Every write is
    the agent's, one at a time, after the user's yes; nothing goes live untested."""
    wf = brief["wf_id"]
    target = created_id or f"{wf}.{tenant}"
    changed = describe_diff(diff, {s["id"] for s in brief.get("steps") or []}, tables)
    lines = [
        "Bạn là agent dựng và test một quy trình trên AgentOS "
        f"({environment or 'ci'}), tenant {tenant}.",
        "Dùng skill agentos-api (đọc SKILL.md và recipes.md mục (d), (f) trước). Luật: mọi lệnh "
        "--write phải nói rõ sẽ đổi gì rồi chờ người dùng gõ đồng ý, mỗi lần một lần; POST /runs "
        "chỉ với profile CI; không đọc file tài khoản của agentos-api (.env.* của skill, ~/.config/agentos-api/*); không gọi API ngoài allowlist.",
        "Trang kế hoạch chỉ có một file. Sau mỗi việc 2, 3–4 và 5, cập nhật chính file đó: "
        f"python3 {scripts}/gen_plan.py --work {work} --brief {work}/brief.json --draft "
        f'{draft_path} --note "<vừa làm gì>", rồi nhắc người dùng tải lại trang.',
        "Không có gì lên chạy thật trước khi chạy thử đạt: luôn ghi BẢN NHÁP (publish: false), "
        "chạy thử đúng bản nháp đó, rồi mới publish.",
        "",
        f"Kế hoạch đã duyệt: {plan_path}",
        f"Workflow: {wf} · bản nháp đã được server kiểm (dry run): {draft_path} "
        f"(workflows[id={wf}].definition) · thư mục làm việc: {work}",
        "",
    ]
    if exists:
        lines += [
            "Việc 1 — Kiểm lại (dry run):",
            f"  GET /workflows/{target}/source → lấy version hiện tại làm base_version; "
            f"POST /workflows/{target}/source-edits với definition của bản nháp, "
            "dry_run=true, publish=false (luôn gửi publish=false: mặc định của máy chủ là "
            "publish thẳng); cho người dùng xem diff"
            + (f" (lần kiểm trước: {changed})" if changed else "")
            + "; khác lần kiểm thì dừng và hỏi.",
            "Việc 2 — Ghi bản nháp (sau khi người dùng đồng ý):",
            f"  POST /workflows/{target}/source-edits như trên với dry_run=false, publish=false "
            "và changelog một dòng → ghi lại version_id của bản nháp (chưa có gì chạy thật đổi).",
        ]
    else:
        lines += [
            "Việc 1 — Kiểm lại (dry run):",
            f"  POST /workflows/source-creates {{pack_id: {brief['pack_id']}, workflow_id: {wf}, "
            "name, description, definition của bản nháp (bỏ workflow_id, triggers), "
            "dry_run: true, publish: false}; cho người dùng xem các bước sẽ tạo và mã workflow máy chủ trả "
            "về; bị từ chối thì dừng và báo lý do.",
            "Việc 2 — Tạo bản nháp (sau khi người dùng đồng ý):",
            "  POST /workflows/source-creates như trên với dry_run: false, publish: false → "
            "ghi lại workflow_id và version_id (quy trình mới ở dạng nháp, chỉ chủ chạy thử được).",
        ]
    lines += [
        "Việc 3 — Chạy thử từng kết luận trên bản nháp (một lượt mỗi kết luận; lượt chạy "
        "tác động thật lên hệ thống CI, nói rõ khi xin đồng ý):",
        *[_case(o) for o in outcomes],
        f"  python3 {scripts}/check_runs.py --work {work} --brief {work}/brief.json "
        "--version-id <version_id> → cho người dùng xem kế hoạch chạy; đồng ý thì chạy lại "
        "kèm --yes (POST /runs với workflow_version_id = version_id, chờ GET /runs/<id> xong).",
        "  Bị 409 «chỉ nhận yêu cầu từ tài khoản công ty»: không tự dùng tài khoản của ai. Hỏi "
        "người dùng ai sẽ chạy; chạy xong, kiểm lượt đó bằng --run <mã kết luận>=<run_id>.",
        "  Lượt chạy dừng chờ người duyệt: người dùng quyết định trên Portal. Ca «người duyệt "
        "từ chối» thì từ chối. Ca khác: chỉ duyệt khi các bước sau không ghi lên hệ thống thật; "
        "nếu có ghi thật thì hỏi người dùng (duyệt trên hệ thống thử của CI, hoặc không chạy "
        "ca này). Với máy chủ, lượt chạy bị người duyệt từ chối cũng là lượt chạy thử đạt của "
        "bản nháp.",
        *(
            [
                "  Các ca luật check_runs.py so với từng dòng thật của các lượt chạy:",
                *[_rule(c) for c in brief["rule_cases"]],
            ]
            if brief.get("rule_cases")
            else []
        ),
        *(
            [
                "  So với bản đang chạy: cần một lượt chạy bản hiện tại cùng đầu vào, rồi "
                f"python3 {scripts}/compare_runs.py --old <run cũ> --new <run nháp> --step <bước "
                f"đã sửa> --key <cột mã dòng> --work {work}. Khác ở chỗ không định sửa: dừng và "
                "hỏi. --show chỉ dùng cho cột không có dữ liệu cá nhân.",
            ]
            if exists
            else []
        ),
        "Việc 4 — Kiểm: đọc "
        f"{work}/runs-check.json; mỗi ca phải outcome_ok=true (lượt chạy succeeded, outcome "
        "completed, kết luận đúng mã) và không ca luật nào fail. Ca luật not_seen là CHƯA được "
        "chứng minh: nói rõ với người dùng. Ca nào không đạt: DỪNG, báo bước lỗi + lỗi, không "
        "publish.",
        "Việc 5 — Publish (chỉ khi mọi ca đạt, sau khi người dùng đồng ý):",
        f"  POST /workflows/{target}/publish --query version_id=<version_id>. Chỉ khi người "
        "dùng quyết định rõ rằng không ca nào chạy thử được trên CI mới thêm --query "
        'force=true --query reason="<lý do>" (máy chủ ghi audit). Bị 409 '
        "no_passing_test_run: làm theo trường next của câu trả lời (start_test_run: chạy thử; "
        "decide_approval: nhờ người dùng duyệt hoặc từ chối phiếu trên Portal; wait: chờ lượt "
        "chạy xong; fix_and_rerun: sửa bản nháp rồi chạy thử lại), test_runs liệt kê các lượt "
        "chạy của bản nháp; xong thì publish lại. Câu trả lời publish có test_runs_rejected: "
        "nếu không rỗng, nói rõ các bước sau bước duyệt chưa từng chạy trên CI. Lưu câu trả lời "
        "của máy "
        f"chủ vào {work}/published.json rồi cập nhật trang.",
        "Việc 6 — Dọn và tổng kết: liệt kê phiếu duyệt còn treo của các lượt chạy thử "
        "(pending_approvals) và hỏi người dùng trước khi từ chối; đọc lại GET "
        f"/workflows/{target} để xác nhận version đang chạy.",
        "Báo cáo: bảng kết luận → run id → đạt/không đạt; diff hoặc mã workflow đã tạo; "
        "version đã publish và version trước đó (để quay lại); ca luật chưa gặp dữ liệu thật; "
        "quy trình thuộc pack trong repo thì nhắc: luật sửa trên CI chưa có trong mã nguồn, cần MR "
        "của team AgentOS trước khi lên UAT/prod; việc còn chờ. Không sửa gì ngoài kế hoạch; chỗ nào lệch thì hỏi.",
    ]
    if answers:
        lines += ["", "Quyết định đã chốt trong kế hoạch:"]
        lines += [f"  - {k}: {v}" for k, v in answers.items()]
    if chain:
        lines += ["", "Việc phía chuỗi còn mở (không tự làm, chỉ nhắc người dùng):"]
        lines += [f"  - {OWNERS.get(g['owner'], g['owner'])}: {_what(g)}" for g in chain]
    return "\n".join(lines)


def publish_prompt(
    *,
    tenant: str,
    environment: str | None,
    target: str,
    runs: dict,
    work: str,
    draft_path: str,
    scripts: str,
) -> str:
    """Every test run of the draft passed: the last write, publish that exact draft."""
    ids = ", ".join(str(c.get("run_id")) for c in runs.get("cases") or [])
    unseen = [r["id"] for r in runs.get("rules") or [] if r["status"] == "not_seen"]
    warn = (
        [
            f"Ca luật chưa gặp dòng thật nào: {', '.join(unseen)}. Nói rõ điều này và chỉ publish "
            "khi người dùng chấp nhận."
        ]
        if unseen
        else []
    )
    return "\n".join(
        [
            "Bạn là agent dựng quy trình trên AgentOS "
            f"({environment or 'ci'}), tenant {tenant}. Dùng skill agentos-api; lệnh --write "
            "chỉ sau khi người dùng gõ đồng ý.",
            f"Bản nháp {runs.get('version_id')} của {target} đã chạy thử đạt mọi kết luận "
            f"(run: {ids}).",
            *warn,
            f"Việc 5 — Publish: POST /workflows/{target}/publish --query "
            f"version_id={runs.get('version_id')} --write. Máy chủ chỉ nhận khi có lượt chạy "
            "thử đạt của đúng bản nháp này (409 no_passing_test_run nếu không); không dùng "
            "force. Báo lại version đã publish và version trước đó, phiếu duyệt chạy thử còn treo "
            "(hỏi trước khi từ chối), và việc đưa thay đổi vào pack trong repo trước UAT/prod.",
            f"Lưu câu trả lời publish của máy chủ vào {work}/published.json, rồi cập nhật trang "
            f"kế hoạch: python3 {scripts}/gen_plan.py --work {work} --brief {work}/brief.json "
            f'--draft {draft_path} --note "Đã publish".',
        ]
    )


__all__ = [
    "CHAIN",
    "PLATFORM",
    "agent_prompt",
    "chain_tasks",
    "platform_orders",
    "publish_prompt",
    "team_message",
]
