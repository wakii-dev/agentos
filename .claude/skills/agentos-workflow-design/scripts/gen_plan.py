#!/usr/bin/env python3
"""The process plan page, from the template inside this skill (spec agentos-process-design-skill
R-14, R-16). Works from any folder: it reads only the work folder (``collect.py``,
``draft_pack.py --api``, ``check_api.py``) and ``templates/plan.html``.

    gen_plan.py --work <dir> --brief brief.json --draft pack.json [--note "<what was just done>"]

The page: status + phases, figures, the request, the flows, the orders, the open questions
(answered on the page), the rule cases, the test runs of the draft (``check_runs.py``'s
``runs-check.json``, when there is one) and its comparison with the running version, and at the bottom the NEXT STEP to copy:
answers to paste back in chat (questions open, a conclusion without its test case among
them) · a message to the AgentOS / aegis team (something only they can add) · a prompt for
an AI agent to build the draft, test-run every conclusion and publish (nothing missing) ·
the publish step alone (every test run of the draft passed) · nothing, once
``published.json`` (the publish call's answer) says the draft is live. Prints ``{plan, round,
status, next, open_questions}``.

One page per design, ``<work>/plan.html``, updated in place after every step; it carries the
log of its updates (``_plan_file``). Exit 0 · 4 bad input, unfilled template slot, or the
file there is not this design's plan (left as it is).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _stdio  # noqa: E402,F401  (UTF-8 output on Windows)
import _plan_file  # noqa: E402
import _plan_model  # noqa: E402
import _plan_next  # noqa: E402
import _plan_view as V  # noqa: E402
import _rule_cases  # noqa: E402
import _spec_questions  # noqa: E402
from _api_repo import load  # noqa: E402
from _plan_graph import flows  # noqa: E402
from _repo import BriefError, complete_brief, validate_brief  # noqa: E402
from _spec_brief import display_steps  # noqa: E402
from _spec_common import E, redact  # noqa: E402
from _spec_flow import flows_html  # noqa: E402
from _spec_view import gap_tables  # noqa: E402
from check_runs import RUNS_CHECK  # noqa: E402
from compare_runs import RUNS_COMPARE  # noqa: E402

TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "plan.html"


#: the answer of ``POST /workflows/<id>/publish``, saved by the agent that published
PUBLISHED = "published.json"

SLOT = re.compile(r"\{\{([A-Z_]+)\}\}")


def fill(template: str, slots: dict[str, str]) -> str:
    """Every slot of the template filled in one pass: filled text is never read again, so
    data that looks like a slot stays data; a slot without a value fails."""
    if missing := sorted(set(SLOT.findall(template)) - set(slots)):
        raise ValueError(f"template slots left unfilled: {missing}")
    return SLOT.sub(lambda m: slots[m.group(1)], template)


def _optional(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _published(work: Path, draft: Path, runs: dict | None) -> tuple[dict | None, dict | None]:
    """``(the publish answer when this draft is the live one, the runs that still count)``.
    A draft rewritten after the publish is a new change: nothing about it is live, and the
    test runs of the published draft prove nothing for it."""
    doc = _optional(work / PUBLISHED)
    if not doc or doc.get("status") != "published":
        return None, runs
    if (work / PUBLISHED).stat().st_mtime_ns >= draft.stat().st_mtime_ns:
        return doc, runs
    old = {doc.get("draft_version_id"), doc.get("version_id")}
    return None, None if (runs or {}).get("version_id") in old else runs


def build(
    work: Path,
    brief: dict,
    draft_pack: dict,
    plan_path: Path,
    draft_path: Path,
    note: str | None = None,
) -> tuple[str, dict]:
    log = _plan_file.read_log(plan_path, brief["slug"])
    round_no = len(log) + 1
    repo = load(work)
    meta = json.loads((work / "collect.json").read_text(encoding="utf-8"))
    catalog = json.loads((work / "catalog.json").read_text(encoding="utf-8"))
    rep = json.loads((work / "check.json").read_text(encoding="utf-8"))
    dry = _optional(work / "dryrun.json")
    runs = _optional(work / RUNS_CHECK)
    live, runs = _published(work, draft_path, runs)
    wf = next(w for w in draft_pack["workflows"] if w["id"] == brief["wf_id"])
    shown = display_steps(brief, wf)
    m = _plan_model.build(
        brief,
        rep,
        shown=shown,
        repo=repo,
        catalog=catalog,
        ask_tests=True,
        rule_steps=_rule_cases.steps_to_ask(brief, wf["definition"]["steps"], repo),
        draft_steps=wf["definition"]["steps"],
        known_roles={
            str(s["approver_role"])
            for w in repo.workflows
            for s in repo.steps(w)
            if s.get("approver_role")
        },
    )
    if live:  # it runs already: a question left open no longer waits for an answer here
        m = replace(m, questions=[q for q in m.questions if q.get("answer")], open_questions=0)
    compared = _optional(work / RUNS_COMPARE)
    if not runs or (compared or {}).get("new", {}).get("version_id") != runs.get("version_id"):
        compared = None  # a comparison of another draft says nothing about this one
    orders = _plan_next.platform_orders(m.missing)
    n_platform = sum(len(v) for v in orders.values())
    tenant = meta.get("tenant") or ""
    if live:
        mode, title = "done", "Đã xong"
        body = (
            f'<p class="ok">Đang chạy thật: bản {E(live.get("version") or live.get("version_id"))}'
            f" của <code>{E(live.get('id') or brief['wf_id'])}</code>.</p>"
        )
    elif m.open_questions:
        mode, title = "answers", "Gửi câu trả lời"
        body = _spec_questions.answers_block(brief["slug"], round_no, m.questions)
    elif orders:
        mode, title = "team", "Tin nhắn gửi team AgentOS / aegis"
        body = V.copy_block(
            _plan_next.team_message(
                brief=brief, tenant=tenant, missing=m.missing, plan_file=plan_path.name
            ),
            "Còn thiếu năng lực chỉ team nền tảng thêm được. Copy tin nhắn dưới, "
            "gửi team (Fchat / mail) KÈM file kế hoạch này; khi team báo xong, chạy lại "
            "skill để sinh lượt mới.",
        )
    elif runs and runs.get("all_pass"):
        mode, title = "publish", "Prompt cho agent: đưa bản nháp lên chạy thật"
        body = V.copy_block(
            _plan_next.publish_prompt(
                tenant=tenant,
                environment=meta.get("environment"),
                target=str(runs.get("workflow_id") or f"{brief['wf_id']}.{tenant}"),
                runs=runs,
                work=str(work),
                draft_path=str(draft_path),
                scripts=str(Path(__file__).resolve().parent),
            ),
            "Mọi ca chạy thử đã đạt. Copy prompt dưới, dán cho agent; agent hỏi bạn trước "
            "khi publish.",
        )
    else:
        mode, title = "prompt", "Prompt cho agent dựng & test"
        body = V.copy_block(
            _plan_next.agent_prompt(
                brief=brief,
                tenant=tenant,
                environment=meta.get("environment"),
                exists=bool(meta.get("target_exists")),
                draft_path=str(draft_path),
                work=str(work),
                plan_path=str(plan_path),
                diff=(dry or {}).get("diff"),
                outcomes=brief.get("outcomes") or [],
                answers=brief.get("answers") or {},
                chain=_plan_next.chain_tasks(m.missing),
                tables=(dry or {}).get("tables"),
                scripts=str(Path(__file__).resolve().parent),
                created_id=(dry or {}).get("workflow_id"),
            ),
            "Kế hoạch đủ để dựng. Copy prompt dưới, dán cho một agent có skill agentos-api "
            "(Claude Code…); agent hỏi bạn trước mỗi lệnh ghi.",
        )
    if dry and dry.get("status") == "dry_run" and dry.get("mode") == "create":
        line = (
            f"tạo quy trình mới {dry.get('workflow_id')} trong pack {dry.get('pack_id')}: "
            f"{len(dry.get('steps') or [])} bước"
            + (
                f", cần người duyệt ở {', '.join(dry['approval_required_steps'])}"
                if dry.get("approval_required_steps")
                else ""
            )
        )
        server = (
            '<p class="ok">Máy chủ AgentOS đã kiểm việc tạo quy trình (dry run, không ghi '
            f"gì): hợp lệ.</p><p>{E(line)}.</p>"
        )
    elif dry and dry.get("status") == "dry_run":
        line = _plan_next.describe_diff(
            dry.get("diff"), {s["id"] for s in brief["steps"]}, dry.get("tables")
        )
        server = (
            '<p class="ok">Máy chủ AgentOS đã kiểm bản nháp (dry run, không ghi gì): hợp lệ.</p>'
            f"<p>{E(line)}.</p>"
        )
    elif dry and dry.get("status") == "refused" and dry.get("reason", "refused") != "refused":
        # a right, the profile or the network: the draft itself was not judged
        server = (
            f'<p class="notice">Máy chủ chưa kiểm được bản nháp: {E(dry.get("error"))} '
            "Đây là việc phía chuỗi (mục «Ai cần làm gì»), không phải đặt hàng team AgentOS.</p>"
        )
    elif dry and dry.get("status") == "refused":
        server = f'<p class="notice">Máy chủ từ chối bản nháp: {E(dry.get("error"))}</p>'
    else:
        server = '<p class="muted">Chưa kiểm được bằng máy chủ.</p>'
    models = "".join(
        f"<li><code>{E(x)}</code> {E(repo.workflows.get(x, {}).get('name') or '')}</li>"
        for x in meta.get("models") or []
    )
    source = (repo.workflows.get(brief["wf_id"]) or {}).get("_source") or {}
    ci = (
        f"đang chạy trên CI bản <code>{E(source.get('version'))}</code>"
        if source
        else "<b>chưa có trên CI</b>"
    )
    tech = (
        f"<p>Quy trình <code>{E(brief['wf_id'])}</code> · tenant <code>{E(tenant)}</code> · {ci}"
        f" · lượt {round_no} · đọc AgentOS lúc {E(meta.get('at') or '')}</p>"
        f"<h3>Máy chủ kiểm bản nháp</h3>{server}"
        + (f"<h3>Quy trình mẫu đã đọc</h3><ul>{models}</ul>" if models else "")
        + f'<details><summary>Từng bước ({len(shown)})</summary><div class="table-wrap">'
        f"{V.steps_table(shown)}</div></details>"
        + '<h3>Khoảng thiếu (chi tiết)</h3><div class="table-wrap">'
        + gap_tables(m.new_gaps, m.old_gaps, m.resolved, m.catalog_note)
        + "</div>"
    )
    states = [("ready", "Đã chạy thật", 1)] if mode == "done" else m.states
    code = states[0][0]
    log.append(
        {
            "n": round_no,
            "at": f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC",
            "note": note or ("Cập nhật kế hoạch" if log else "Tạo kế hoạch"),
            "status": states[0][1],
        }
    )
    slots = {
        "TITLE": E(brief["name"]),
        "DESCRIPTION": E(brief["description"]),
        "REQUEST": E(redact(brief["request"])),
        "PHASES": V.phases(V.NEXT_INDEX[mode]),
        "TONE": V.tone(code),
        "STATUS": V.status(states),
        "LEAD": V.lead(mode, m, n_platform) + _plan_file.latest(log),
        "CARDS": V.cards(m, n_platform),
        "CHANGES": V.changes(
            brief,
            shown,
            repo.steps(brief["wf_id"]) if meta.get("target_exists") else [],
            dry,
            ((repo.workflows.get(brief["wf_id"]) or {}).get("_source") or {}).get("version"),
        ),
        "FLOW_DATA": V.flow_json(flows(shown, repo)),
        "FLOWS_STATIC": flows_html(shown, repo),
        "RUNS": _rule_cases.section(brief, runs)
        + V.runs(runs, brief.get("outcomes") or [], compared),
        "WHO": V.who(m.new_gaps, {s["id"]: str(s.get("title") or s["id"]) for s in shown}),
        "QUESTIONS": _spec_questions.section(m.questions),
        "NEXT_TITLE": E(title),
        "NEXT": body,
        "TECH": tech + _plan_file.log_table(log),
        "FOOTER": (
            f"Sinh bởi skill agentos-workflow-design · {E(brief['slug'])} · lượt "
            f"{round_no} · {datetime.now(UTC):%Y-%m-%d %H:%M} UTC · trang không "
            "gửi dữ liệu đi đâu, không phải nút duyệt."
        )
        + _plan_file.embed(brief["slug"], log),
    }
    info = {
        "round": round_no,
        "status": "published" if mode == "done" else m.status,
        "next": mode,
        "open_questions": m.open_questions,
        "platform_orders": n_platform,
        "chain_tasks": len(m.missing) - n_platform,
    }
    return fill(TEMPLATE.read_text(encoding="utf-8"), slots), info


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--brief", type=Path, required=True)
    ap.add_argument("--draft", type=Path, required=True)
    ap.add_argument("--note", help="what was just done, for the page's log")
    a = ap.parse_args(argv)
    out = (a.work / _plan_file.PLAN).resolve()
    try:
        repo = load(a.work)
        brief = validate_brief(complete_brief(repo, json.loads(a.brief.read_text("utf-8"))))
        page, info = build(
            a.work.resolve(),
            brief,
            json.loads(a.draft.read_text(encoding="utf-8")),
            out,
            a.draft.resolve(),
            a.note,
        )
        _plan_file.write(out, page)
    except (BriefError, OSError, ValueError, KeyError, StopIteration) as exc:
        print(f"gen_plan: {exc}", file=sys.stderr)
        return 4
    print(json.dumps({"plan": str(out), **info}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
