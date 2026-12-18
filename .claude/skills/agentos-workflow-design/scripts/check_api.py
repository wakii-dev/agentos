#!/usr/bin/env python3
"""Check a draft with the AgentOS server itself, from any folder (spec
agentos-process-design-skill R-15, R-18): the dry run of ``POST /workflows/<wf>/source-edits``
(a workflow that runs on CI) or of ``POST /workflows/source-creates`` (a new one, compiled
against the brief's ``pack_id``) checks the definition exactly like a pack install, and
WRITES NOTHING.

    check_api.py --work <dir> --brief brief.json --draft pack.json [--profile ci]

Writes ``<work>/check.json`` in the shape the plan reads (``gaps`` with layer, status,
owner, step, subject, evidence, fix hint), from these sources:

* every ``need`` step of the brief (``declared_gaps`` of the draft) — an order;
* every field a rule relies on (``fields`` of the brief) that AgentOS does not declare for
  its tool (``tools.json``, R-21) — an order: the field would be dropped when a run reads it;
* the dry run: not accepted ⇒ ONE gap, whose owner depends on why (``refusal``): the server
  refused the draft itself (422/409) ⇒ the reason, for the AgentOS team or a fix of the
  brief; the account lacks the right (401/403) ⇒ work of the chain's tenant admin; the
  profile cannot sign in, the agentos-api gate refused, or the server was not reached ⇒ work
  of the person running the skill. Only the first is an order to the platform team, and the
  raw error (it can name an account) never reaches the plan for the others. Accepted ⇒ the
  answer (the diff against the running version, or the id and steps the new workflow will
  get) is kept in ``<work>/dryrun.json`` with ``mode`` ``edit`` | ``create``, for the plan
  and the prompt.

The dry run of an EDIT needs the rights of the real edit (the server checks them first):
the ``workflow.publish`` permission, and being the workflow's owner or the tenant admin.

Exit 0 · 4 the brief, the draft or an API call that is not the dry run failed, or the
profile is not the account that ran ``collect.py``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _stdio  # noqa: E402,F401  (UTF-8 output on Windows)
from _api import ApiError, call, same_account  # noqa: E402
from _api_repo import load  # noqa: E402
from _repo import BriefError, complete_brief, validate_brief  # noqa: E402
from _spec_common import redact  # noqa: E402
from _tool_fields import TOOLS, gaps as field_gaps  # noqa: E402

#: ``declared_gaps[].kind`` → layer (the same map wf_readiness uses)
KIND_LAYER = {
    "capability": "skill",
    "data": "table",
    "file": "file",
    "structure": "structure",
    "other": "structure",
}


def _gap(layer, status, owner, subject, evidence, hint, step=None) -> dict:
    return {
        "layer": layer,
        "status": status,
        "owner": owner,
        "step": step,
        "subject": subject,
        "evidence": evidence,
        "fix_hint": hint,
    }


def declared(workflow: dict) -> list[dict]:
    return [
        _gap(
            KIND_LAYER.get(g["kind"], "structure"),
            "missing",
            g["owner"],
            f"declared_gaps[{i}]",
            g["text"],
            g.get("ref") or "Đặt hàng",
        )
        for i, g in enumerate(workflow.get("declared_gaps") or [])
    ]


def summary(gaps: list[dict]) -> dict:
    by = {"missing": 0, "unknown": 0, "ok": 0}
    owners: dict[str, dict[str, int]] = {}
    for g in gaps:
        by[g["status"]] = by.get(g["status"], 0) + 1
        owners.setdefault(g["owner"], {"missing": 0, "unknown": 0, "ok": 0})[g["status"]] += 1
    return {
        "by_status": by,
        "by_owner": owners,
        "exit": 1 if by["missing"] else 2 if by["unknown"] else 0,
    }


#: keys of a draft definition the server owns or refuses in ``source-creates`` (#3182)
SERVER_KEYS = (
    "workflow_id",
    "_source_pack",
    "triggers",
    "mcp_server_strategies",
    "_authorization_grants",
)


#: why a dry run was not accepted → (layer, owner, what the plan says, what to do). Fixed
#: sentences: the raw error of these can name an account, so it stays off the plan.
NOT_CHECKED = {
    "permission": (
        "governance",
        "admin",
        "Tài khoản của chuỗi chưa đủ quyền để máy chủ kiểm bản nháp này. Kiểm một bản sửa "
        "cần đúng quyền của lần ghi thật: quyền xuất bản quy trình (workflow.publish), và là "
        "chủ sở hữu quy trình hoặc admin tenant.",
        "Nhờ admin tenant của chuỗi cấp quyền, hoặc dùng profile của chủ sở hữu quy trình; "
        "rồi chạy lại check_api.py",
    ),
    "sign_in": (
        "env",
        "user",
        "Profile agentos-api không đăng nhập được vào AgentOS, nên máy chủ chưa kiểm bản nháp.",
        "Người chạy kiểm lại file profile (địa chỉ, tài khoản, mật khẩu) theo SKILL.md của "
        "agentos-api, rồi chạy lại check_api.py",
    ),
    "gate": (
        "env",
        "user",
        "Skill agentos-api không gửi lệnh kiểm (allowlist hoặc cấu hình profile chặn), nên "
        "máy chủ chưa kiểm bản nháp.",
        "Người chạy cập nhật hai thư mục skill lên bản mới nhất và kiểm profile, rồi chạy "
        "lại check_api.py",
    ),
    "unreachable": (
        "env",
        "user",
        "Không gọi được máy chủ AgentOS, nên bản nháp chưa được kiểm.",
        "Người chạy kiểm mạng nội bộ / VPN và địa chỉ trong profile, rồi chạy lại check_api.py",
    ),
}


def refusal(exc: ApiError) -> str:
    """``refused`` (the server judged the draft) or a key of ``NOT_CHECKED``."""
    if exc.status in (401, 403):
        return "permission"
    if exc.exit == 3:
        return "sign_in"
    if exc.exit == 2:
        return "gate"
    return "refused" if exc.status else "unreachable"


def _refused(exc: ApiError, mode: str) -> tuple[list[dict], dict]:
    why = refusal(exc)
    head = {"status": "refused", "mode": mode, "reason": why, "http_status": exc.status}
    if why != "refused":  # not a missing capability: work of the chain, never an order
        layer, owner, text, hint = NOT_CHECKED[why]
        return [_gap(layer, "missing", owner, "dry_run", text, hint)], {**head, "error": text}
    error = redact(exc)
    return [
        _gap(
            "structure",
            "missing",
            "agentos",
            "dry_run",
            f"Server từ chối bản nháp (HTTP {exc.status}): {error}",
            "Sửa brief theo lý do; thiếu kỹ năng / bảng / tool / pack thì đặt hàng AgentOS",
        )
    ], {**head, "error": error}


def create_body(brief: dict, workflow: dict, *, dry_run: bool) -> dict:
    """Body of ``POST /workflows/source-creates`` for a draft of a NEW workflow."""
    definition = {k: v for k, v in workflow["definition"].items() if k not in SERVER_KEYS}
    return {
        "pack_id": brief["pack_id"],
        "workflow_id": brief["wf_id"],
        "name": brief["name"],
        "description": brief["description"],
        "definition": definition,
        "changelog": f"thiết kế {brief['slug']}",
        "dry_run": dry_run,
        "publish": False,
    }


def dry_run(repo, brief: dict, workflow: dict, tenant: str, profile: str | None):
    """``(gaps, result)`` of the server's dry run of this draft."""
    wf_id = brief["wf_id"]
    shipped = repo.workflows.get(wf_id)
    if shipped is None:  # not on CI yet: the server checks the CREATE (dry run)
        try:
            result = call(
                "POST",
                "/workflows/source-creates",
                body=create_body(brief, workflow, dry_run=True),
                write=True,
                profile=profile,
            )  # dry run: compiles, writes nothing
        except ApiError as exc:
            return _refused(exc, "create")
        return [], {**result, "mode": "create"}
    source = shipped.get("_source") or {}
    body = {
        "base_version": source.get("version"),
        "definition": workflow["definition"],
        "dry_run": True,
        # never the server's default (publish: true): should dry_run ever be dropped on the
        # way, the call writes a draft, not a live version (review #3320 P2-7)
        "publish": False,
        "changelog": f"thiết kế {brief['slug']} (dry run)",
    }
    if source.get("stale"):
        body["allow_stale_source"] = True
    try:
        result = call(
            "POST",
            f"/workflows/{source.get('workflow_id') or f'{wf_id}.{tenant}'}/source-edits",
            body=body,
            write=True,
            profile=profile,
        )  # dry run: compiles, writes nothing
    except ApiError as exc:
        return _refused(exc, "edit")
    result = {**result, "mode": "edit"}
    gaps = []
    if source.get("stale"):
        gaps.append(
            _gap(
                "structure",
                "unknown",
                "builder",
                "source_stale",
                "Bản đang chạy mới hơn source (đã sửa chữ hoặc bảng sau lần sửa bước "
                "cuối): ghi thật sẽ thay các sửa đó.",
                "Xem diff của dry run; đồng ý thì ghi kèm allow_stale_source",
            )
        )
    return gaps, result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--brief", type=Path, required=True)
    ap.add_argument("--draft", type=Path, required=True, help="pack.json of draft_pack --api")
    ap.add_argument("--profile")
    a = ap.parse_args(argv)
    try:
        repo = load(a.work)
        brief = validate_brief(complete_brief(repo, json.loads(a.brief.read_text("utf-8"))))
        pack = json.loads(a.draft.read_text(encoding="utf-8"))
        workflow = next(w for w in pack["workflows"] if w["id"] == brief["wf_id"])
        meta = json.loads((a.work / "collect.json").read_text(encoding="utf-8"))
        steps = {s["id"] for s in workflow["definition"]["steps"]}
        if lost := [c["id"] for c in brief.get("rule_cases") or [] if c["step"] not in steps]:
            raise ValueError(f"rule_cases {lost}: the draft has no such step")
        known = a.work / TOOLS  # absent: a work folder collected before R-21
        tools = json.loads(known.read_text(encoding="utf-8")) if known.is_file() else None
        same_account(meta.get("account"), a.profile)
        gaps, result = dry_run(repo, brief, workflow, meta["tenant"], a.profile)
    except (BriefError, OSError, ValueError, KeyError, StopIteration, ApiError) as exc:
        print(f"check_api: {exc}", file=sys.stderr)
        return 4
    gaps = declared(workflow) + field_gaps(brief.get("fields") or [], tools) + gaps
    rep = {
        "workflow": brief["wf_id"],
        "pack": workflow.get("id"),
        "mode": "api",
        "generated_at": meta.get("at"),
        "sources": {"environment": meta.get("environment"), "tenant": meta.get("tenant")},
        "gaps": gaps,
        "summary": summary(gaps),
    }
    (a.work / "check.json").write_text(
        json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    (a.work / "dryrun.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "check": str(a.work / "check.json"),
                "dry_run": (result or {}).get("status", "skipped"),
                "gaps": rep["summary"]["by_status"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
