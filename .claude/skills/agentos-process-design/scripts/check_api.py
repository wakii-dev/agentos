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
* the dry run: refused (422/409/403, or the agentos-api allowlist refuses the route) ⇒ one
  gap saying the reason; accepted ⇒ the answer (the diff against the running version, or
  the id and steps the new workflow will get) is kept in ``<work>/dryrun.json`` with
  ``mode`` ``edit`` | ``create``, for the plan and the prompt.

Exit 0 · 4 the brief, the draft or an API call that is not the dry run failed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _api import ApiError, call  # noqa: E402
from _api_repo import load  # noqa: E402
from _repo import BriefError, complete_brief, validate_brief  # noqa: E402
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


def _refused(exc: ApiError, mode: str) -> tuple[list[dict], dict]:
    return [
        _gap(
            "structure",
            "missing",
            "agentos",
            "dry_run",
            f"Server từ chối bản nháp (HTTP {exc.status}): {exc}",
            "Sửa brief theo lý do; thiếu kỹ năng / bảng / tool / pack thì đặt hàng AgentOS",
        )
    ], {"status": "refused", "mode": mode, "http_status": exc.status, "error": str(exc)}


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
        "changelog": f"thiết kế {brief['slug']} (dry run)",
    }
    if source.get("stale"):
        body["allow_stale_source"] = True
    try:
        result = call(
            "POST",
            f"/workflows/{wf_id}.{tenant}/source-edits",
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
