#!/usr/bin/env python3
"""A stand-in for the agentos-api script, for the skill's API-mode tests (no network).

Same command line and exit codes as the real one (0 answer · 1 the API answered an error,
whose view is printed on stdout · 2 refused). Behaviour copied from the real API where it
matters: GET answers for the profile's tenant (``tnt``); a source of an unknown workflow is a
404; ``source-edits`` needs ``--write``, answers a dry run with a diff, and refuses (422) a
definition with a step it cannot compile (a step whose skill is not in the catalog).

Workflow-create API (#3182, read from ``services/api/_workflows_source_create.py``,
``_workflows_source_publish.py``, ``routes_runs.py``):

* ``POST /workflows/source-creates`` — unknown body key / bad id / server-owned definition
  key / unknown pack ⇒ 422; id taken ⇒ 409; a step it cannot compile ⇒ 422; ``dry_run`` ⇒
  ``status: dry_run`` (nothing kept); else a DRAFT (``version_id``, ``1.0.0+snapshot.…``);
* ``source-edits`` with ``publish: false`` ⇒ a draft of the running workflow;
* ``POST /runs`` — an unknown ``workflow_version_id`` ⇒ 404; the run's fate is read from
  ``inputs.issue_key``: ``OK:<x>`` succeeds with step ``s02_facts`` output
  ``{"conclusion": "<x>"}`` · ``FAIL`` fails at ``s02_facts`` · ``HANG`` never finishes ·
  ``ROWS:<json rows>`` succeeds with conclusion ``ok`` and the rows as a saved table
  (``{"__kind__", "columns", "records"}``, the shape of a real run) · ``APPROVAL:<json rows>``
  the same but waits for an approver · ``COMPANY…`` is refused (409: company accounts only);
  ``GET /runs/<id>`` answers ``running`` once, then the end state (like a real run);
* ``POST /workflows/<id>/publish?version_id=…`` — unknown draft ⇒ 404; ``force`` without
  ``reason`` ⇒ 422; no run of that draft ``succeeded`` + ``outcome: completed`` and no
  ``force`` ⇒ 409 ``no_passing_test_run``.

Knobs of the review-#3320 tests (environment): ``FAKE_ACCOUNT`` the account ``/auth/me``
names · ``FAKE_UNREAD=<wf>:<status>[,…]`` the source of that workflow answers that error ·
``FAKE_DOTTED=1`` lists ``shop.invoice.v1``, an id WITHOUT the tenant suffix, readable only
under that exact id · ``FAKE_EDIT_ERROR=<status>`` ``source-edits`` answers that error (403:
with the owner's account in the detail, like the real API) · ``FAKE_EDIT_EXIT=<2|3>`` the
script itself refuses (gate) or cannot sign in. Every ``source-edits`` body is appended to
``.fake-agentos-edits.json``.

Drafts and runs live in ``.fake-agentos-state.json`` in the working folder (each call is
its own process, like the real script).
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

TENANT = "tnt"
SKILLS = [
    {
        "skill_id": "jira_read.tnt",
        "library_id": "jira_read",
        "version": "1.0.0",
        "name": "Đọc ticket",
        "mission": "Đọc ticket Jira.",
        "skill_type": "fetch",
        "category": "ingest",
        "source": "aegis",
        "effects": "read",
        "visibility": "ho",
        "inputs": [{"name": "issue_key", "type": "string", "required": True, "description": ""}],
        "outputs": [],
        "tools": [
            {"server_key": "jira", "tool": "get_issue", "effects": "read", "delegation_level": "L0"}
        ],
        "usable": True,
        "blockers": [],
    },
    {
        "skill_id": "column_derive.tnt",
        "library_id": "column_derive",
        "version": "1.0.0",
        "name": "Tính cột",
        "mission": "Tính cột.",
        "skill_type": "transform",
        "category": "transform",
        "source": "general",
        "effects": "none",
        "visibility": "ho",
        "inputs": [],
        "outputs": [],
        "tools": [],
        "usable": True,
        "blockers": [],
    },
]
CATALOG = {
    "tenant_id": TENANT,
    "environment": "ci",
    "categories": [
        {"category": "ingest", "label": "Thu thập", "skills": [SKILLS[0]]},
        {"category": "transform", "label": "Chuẩn hoá", "skills": [SKILLS[1]]},
    ],
    "systems": [
        {
            "server_key": "jira",
            "display_name": "Jira",
            "source": "aegis",
            "tenant_status": "connected",
            "reachable": True,
            "endpoint_status": "none",
            "your_credential": "ok",
            "skills": 1,
        }
    ],
}


def _wf(wf_id, name, steps):
    return {
        "workflow_id": f"{wf_id}.{TENANT}",
        "version": "1.2.0",
        "source_version": "1.2.0",
        "source_origin": "pack",
        "pack_id": "pack-x",
        "stale": False,
        "definition": {
            "workflow_id": f"{wf_id}.{TENANT}",
            "name": name,
            "domain": "ams",
            "inputs": [
                {"name": "issue_key", "label": "Ticket", "type": "string", "required": True}
            ],
            "steps": steps,
            "_pack_ref": {"pack_id": "pack-x", "workflow_id": wf_id},
        },
    }


SOURCES = {
    "wf_target": _wf(
        "wf_target",
        "Kiểm tra hoá đơn điện tử",
        [
            {
                "id": "s01_read",
                "title": "Đọc ticket",
                "type": "ai_generated",
                "depends_on": [],
                "skill_ref": {"skill_id": "jira_read", "version": "1.0.0"},
                "params": {"issue_key": "${issue_key}"},
            },
            {
                "id": "s02_facts",
                "title": "Dữ kiện",
                "type": "ai_generated",
                "depends_on": ["s01_read"],
                "skill_ref": {"skill_id": "column_derive", "version": "1.0.0"},
                "params": {},
            },
        ],
    ),
    "wf_model": _wf(
        "wf_model",
        "Kiểm tra hoá đơn điện tử khác",
        [
            {
                "id": "s01_read",
                "title": "Đọc ticket",
                "type": "ai_generated",
                "depends_on": [],
                "skill_ref": {"skill_id": "jira_read", "version": "1.0.0"},
                "params": {},
            }
        ],
    ),
}
#: GET /tools: ``{"tools": […], "count": n}``; MCP tools are named ``mcp:<server>.<tool>``
TOOLS = [
    {"name": "http_get", "output_schema": None},
    {
        "name": "mcp:hr.list_leavers",
        "output_schema": {
            "type": "object",
            "properties": {
                "total": {"type": "integer"},
                "data": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"code": {"type": "string"}, "rate": {"type": "string"}},
                    },
                },
            },
        },
    },
    {"name": "mcp:hr.no_schema", "output_schema": None},
]
LISTING = {
    "items": [
        {
            "id": f"{k}.{TENANT}",
            "name": v["definition"]["name"],
            "description": "Kiểm tra hoá đơn điện tử của đơn hàng",
            "version": "1.2.0",
        }
        for k, v in SOURCES.items()
    ]
    + [
        {
            "id": f"wf_other.{TENANT}",
            "name": "Cấp quyền",
            "description": "Cấp quyền hệ thống",
            "version": "1.0.0",
        }
    ],
    "page": 1,
    "page_size": 100,
    "total": 3,
}


STATE = Path(".fake-agentos-state.json")
CREATE_KEYS = {
    "pack_id",
    "workflow_id",
    "name",
    "description",
    "worker_id",
    "visibility",
    "definition",
    "changelog",
    "dry_run",
    "publish",
}
SERVER_OWNED = ("_source_pack", "triggers", "mcp_server_strategies", "_authorization_grants")


#: a workflow whose listed id carries no tenant suffix (as ``longchau.tax.v1`` on CI)
DOTTED = "shop.invoice.v1"


def error(status, detail, reason=None):
    view = {"http_status": status, "code": "X", "detail": detail}
    if reason:
        view["extensions"] = {"reason": reason}
        view["reason"] = reason  # the real API merges extensions into the problem itself
    print(json.dumps(view, ensure_ascii=False))
    return 1


def load():
    return json.loads(STATE.read_text()) if STATE.is_file() else {"drafts": {}, "runs": {}}


def save(state):
    STATE.write_text(json.dumps(state, ensure_ascii=False))


def out(doc):
    print(json.dumps(doc, ensure_ascii=False))
    return 0


def uncompilable(steps):
    known = {s["library_id"] for s in SKILLS}
    return [
        s["id"] for s in steps if (s.get("skill_ref") or {}).get("skill_id") not in known | {None}
    ]


def draft(state, wf, definition, version):
    h = hashlib.sha1(json.dumps(definition, sort_keys=True).encode()).hexdigest()
    vid = f"wfv_{h[:16]}"
    state["drafts"][vid] = {"workflow_id": wf, "definition_hash": h}
    save(state)
    return {
        "status": "draft",
        "version": f"{version}+snapshot.{h[:12]}",
        "version_id": vid,
        "definition_hash": h,
        "credentials_missing": [],
    }


def source_create(body):
    if bad := sorted(set(body) - CREATE_KEYS):
        return error(422, f"unknown body keys {bad}")
    slug, d = body.get("workflow_id") or "", body.get("definition") or {}
    if not slug[:1].isalpha() or not slug.replace("_", "").isalnum() or slug.lower() != slug:
        return error(422, "workflow_id: bad pattern")
    if key := next((k for k in SERVER_OWNED if k in d), None):
        return error(422, f"definition.{key} do máy chủ ghi.")
    if body.get("pack_id") != "pack-x":
        return error(422, f"Không có worker pack {body.get('pack_id')} cho tenant {TENANT}.")
    wf = f"{slug}.{TENANT}"
    state = load()
    if slug in SOURCES or any(x["workflow_id"] == wf for x in state["drafts"].values()):
        return error(409, f"Mã quy trình {wf} đã có.")
    if "workflow_id" in d and d["workflow_id"] != wf:
        return error(422, f"definition.workflow_id phải là {wf} hoặc bỏ trống.")
    if bad := uncompilable(d.get("steps") or []):
        return error(422, f"step {bad[0]}: skill not in the tenant library")
    head = {
        "workflow_id": wf,
        "pack_id": "pack-x",
        "worker_id": "wk_pack_x",
        "visibility": body.get("visibility") or "personal",
        "tables": [],
        "steps": [s["id"] for s in d.get("steps") or []],
        "approval_required_steps": [],
        "credentials_missing": [],
    }
    if body.get("dry_run"):
        return out({**head, "status": "dry_run", "version": "1.0.0", "definition_hash": "h" * 64})
    return out({**head, **draft(state, wf, d, "1.0.0")})


def start_run(body):
    state = load()
    vid = body.get("workflow_version_id")
    if str((body.get("inputs") or {}).get("issue_key") or "").startswith("COMPANY"):
        return error(409, "Hệ thống HR chỉ nhận yêu cầu từ tài khoản công ty.")
    known = {f"{k}.{TENANT}" for k in SOURCES}
    known |= {d["workflow_id"] for d in state["drafts"].values()}
    if body.get("workflow_id") not in known:
        return error(404, "Không tìm thấy quy trình.")
    if vid and vid not in state["drafts"]:
        return error(404, "Không tìm thấy phiên bản quy trình.")
    if vid and state["drafts"][vid]["workflow_id"] != body.get("workflow_id"):
        return error(404, "Phiên bản không thuộc quy trình này.")
    rid = f"run_{len(state['runs']) + 1:04d}"
    key = str((body.get("inputs") or {}).get("issue_key") or "")
    final = "ok" if key.startswith(("OK:", "ROWS:")) else None if key == "HANG" else "failed"
    state["runs"][rid] = {"body": body, "polls": 0, "final": final}
    save(state)
    return out({"run_id": rid, "workflow_version_id": vid})


def read_run(rid):
    state = load()
    if rid not in state["runs"]:
        return error(404, "Không tìm thấy lượt chạy.")
    run = state["runs"][rid]
    run["polls"] += 1
    save(state)
    body, key = run["body"], str((run["body"].get("inputs") or {}).get("issue_key") or "")
    doc = {
        "run_id": rid,
        "workflow_id": body["workflow_id"],
        "workflow_version_id": body.get("workflow_version_id"),
        "inputs": body.get("inputs") or {},
        "status": "running",
        "outcome": None,
        "error": None,
        "outputs": None,
        "steps": [{"step_id": "s01_read", "status": "succeeded", "outputs": {}}],
        "artifacts": [],
        "audit": [],
        "approvals": [],
    }
    if run["polls"] < 2 or key == "HANG":
        return out(doc)
    if key.startswith(("ROWS:", "APPROVAL:")):
        rows = json.loads(key.partition(":")[2])
        table = {"__kind__": "dataframe", "columns": list(rows[0]) if rows else [], "records": rows}
        facts = {"conclusion": "ok", "rows_derived": table}
        doc["steps"].append({"step_id": "s02_facts", "status": "succeeded", "outputs": facts})
        if key.startswith("APPROVAL:") and not run.get("approved"):
            return out({**doc, "status": "awaiting_approval"})
        return out({**doc, "status": "succeeded", "outcome": run.get("outcome", "completed")})
    if key.startswith("OK:"):
        facts = {"conclusion": key[3:], "rows": [{"rule_id": key[3:]}]}
        doc["steps"].append({"step_id": "s02_facts", "status": "succeeded", "outputs": facts})
        return out(
            {**doc, "status": "succeeded", "outcome": "completed", "outputs": {"s02_facts": facts}}
        )
    doc["steps"].append(
        {
            "step_id": "s02_facts",
            "status": "failed",
            "outputs": None,
            "error": "tool get_issue: timeout",
        }
    )
    return out({**doc, "status": "failed", "error": "step s02_facts failed"})


def publish(wf, query):
    state = load()
    vid = query.get("version_id")
    if not vid or vid not in state["drafts"] or state["drafts"][vid]["workflow_id"] != wf:
        return error(404, "Không có bản nháp này.")
    force = query.get("force") == "true"
    if force and not (query.get("reason") or "").strip():
        return error(422, "force=true cần reason (ghi audit).")
    passed = [
        rid
        for rid, r in state["runs"].items()
        if r["body"].get("workflow_version_id") == vid and r.get("final") == "ok"
    ]
    if not passed and not force:
        return error(409, "Bản nháp chưa có lượt chạy thử đạt.", reason="no_passing_test_run")
    return out(
        {
            "id": wf,
            "status": "published",
            "version_id": "wfv_pub",
            "version": "1.0.0",
            "draft_version_id": vid,
            "test_run_ids": passed,
            "forced": not passed,
        }
    )


def main(argv):
    args, query, i = [], {}, 0
    while i < len(argv):
        a = argv[i]
        if a in ("--profile", "--max-bytes", "--data"):
            i += 2
            continue
        if a == "--query":
            k, _, v = argv[i + 1].partition("=")
            query[k] = v
            i += 2
            continue
        if a != "--write":
            args.append(a)
        i += 1
    method, path = args[0], args[1]
    if method != "GET" and "--write" not in argv:
        print("refused: a write needs --write", file=sys.stderr)
        return 2
    if method == "GET" and path == "/auth/me":
        return out(
            {"username": os.environ.get("FAKE_ACCOUNT", "tnt.operator"), "tenant_id": TENANT}
        )
    if method == "GET" and path == "/skill-catalog":
        return out(CATALOG)
    if method == "GET" and path == "/tools":
        return out({"tools": TOOLS, "count": len(TOOLS)})
    if method == "GET" and path == "/workflows":
        if os.environ.get("FAKE_DOTTED"):
            extra = {
                "id": DOTTED,
                "name": "Kiểm tra hoá đơn điện tử mẫu",
                "description": "Kiểm tra hoá đơn điện tử của đơn hàng",
                "version": "1.2.0",
            }
            return out({**LISTING, "items": [*LISTING["items"], extra]})
        return out(LISTING)
    if method == "POST" and path == "/workflows/source-creates":
        return source_create(json.loads(sys.stdin.read()))
    if method == "POST" and path == "/runs":
        return start_run(json.loads(sys.stdin.read()))
    if method == "GET" and path.startswith("/runs/"):
        return read_run(path.split("/")[2])
    wf = path.split("/")[2].split(".")[0] if path.startswith("/workflows/") else ""
    if method == "POST" and path.endswith("/publish"):
        return publish(path.split("/")[2], query)
    full = path.split("/")[2] if path.startswith("/workflows/") else ""
    if os.environ.get("FAKE_DOTTED") and full.startswith(DOTTED):
        if full != DOTTED:  # the id has no tenant suffix: any other spelling is not found
            return error(404, "workflow not found")
        if method == "GET" and path.endswith("/source"):
            return out(
                {
                    **_wf(
                        DOTTED,
                        "Kiểm tra hoá đơn điện tử mẫu",
                        SOURCES["wf_model"]["definition"]["steps"],
                    ),
                    "workflow_id": DOTTED,
                }
            )
    if method == "GET" and path.endswith("/source"):
        unread = dict(x.split(":") for x in os.environ.get("FAKE_UNREAD", "").split(",") if x)
        if wf in unread:
            return error(int(unread[wf]), f"quy trình {wf} thuộc boss.user: không đọc được")
        if wf not in SOURCES:
            return error(404, "workflow not found")
        return out(SOURCES[wf])
    if method == "GET" and path.startswith("/workflows/"):
        if wf not in SOURCES:
            return error(404, "workflow not found")
        return out(
            {
                "id": f"{wf}.{TENANT}",
                "triggers": [{"kind": "chat"}],
                "data_classes": ["order"],
                "description": "Mô tả",
            }
        )
    if method == "POST" and path.endswith("/source-edits"):
        body = json.loads(sys.stdin.read())
        log = Path(".fake-agentos-edits.json")
        sent = json.loads(log.read_text()) if log.is_file() else []
        log.write_text(json.dumps([*sent, {k: v for k, v in body.items() if k != "definition"}]))
        if code := os.environ.get("FAKE_EDIT_EXIT"):
            print("refused before sending: sign-in failed for boss.user", file=sys.stderr)
            return int(code)
        if status := os.environ.get("FAKE_EDIT_ERROR"):
            return error(
                int(status),
                f"quy trình {wf} thuộc boss.user — chỉ chủ sở hữu hoặc quản trị viên sửa được",
            )
        steps = body["definition"]["steps"]
        if bad := uncompilable(steps):
            return error(422, f"step {bad[0]}: skill not in the tenant library")
        before = {s["id"]: s for s in SOURCES[wf]["definition"]["steps"]}
        now = {s["id"]: s for s in steps}
        diff = {
            "steps_added": sorted(set(now) - set(before)),
            "steps_removed": sorted(set(before) - set(now)),
            "steps_changed": [
                {"step_id": k, "changed_keys": ["title"]}
                for k in sorted(set(now) & set(before))
                if now[k].get("title") != before[k].get("title")
            ],
            "inputs_added": [],
            "inputs_removed": [],
            "identical": False,
        }
        head = {"version": "1.3.0", "stale": False, "tables": [], "diff": diff}
        if body.get("dry_run"):
            return out({**head, "status": "dry_run"})
        if body.get("publish", True) is False:
            return out({**head, **draft(load(), f"{wf}.{TENANT}", body["definition"], "1.3.0")})
        return out({**head, "status": "published"})
    return error(404, f"no fake route {method} {path}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
