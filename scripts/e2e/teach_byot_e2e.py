#!/usr/bin/env python3
"""teach_byot — v3-teach-byot authorization outcomes on dev EKS, THROUGH THE INGRESS.

Ported from the kind-only lane deleted in #1588 (restore point ``f1b96217^``), GitLab #1594.
The kind lane ran against a local realm with its own probe accounts, read the DB through a
local DSN file and borrowed fixtures that only existed in the kind seed. Here every one of
those three is replaced by what dev EKS has:

* accounts — the E2E personas of the CI realm ``ain-dev`` (``E2E_PASSWORD_FILE`` through
  ``e2e_target``; password grant, tokens re-minted before expiry by ``device_e2e_lib.Session``);
* read-back — ``kubectl exec`` into the target's PG pod (``e2e_target.pg_exec``);
* fixtures — the lane PROVISIONS its own digital worker + workflow in the personas' tenant
  through the public API, so no roster is ever put on a real (CI-mirrored) worker: a roster
  on a shared worker would lock everybody else out of it for the length of the lane.

WHAT THIS PROVES (spec ``docs/specs/v3-teach-byot.html`` §Requirements):

  O-3  a digital worker with a roster is runnable ONLY by its members — a tenant peer who
       holds ``runs.trigger`` is refused at ``POST /runs`` (``not_assigned`` + the owning
       worker), is not offered the process as an intent label, and is refused at the chat
       confirm door even with a plan taken before the roster existed.
  O-4  an approval goes to the worker's ASSIGNED approver: in that person's inbox only;
       another holder of the approver ROLE is 403 and the ticket stays pending.
  O-6  a service identity is LICENSED per read tool; a write tool can never be licensed;
       every tool call that ran names the identity it used.
  O-7  publishing a process with no owning digital worker is refused in Vietnamese, no
       published row is ownerless, and the teaching API is ``/teach/*`` (``/teams/*`` gone).

NOT HERE — O-5 (BYOT session parking + resume) needs a server-side browser recording on a
portal the lane controls; the only recordings on dev EKS are CI-mirrored ones that replay
real company portals. The lane prints it as ``[o5] SKIP`` with the issue that tracks the
fixture, never as a pass.

Every assertion prints one ``[PASS|FAIL] [id] …`` line and the run ends with
``N/M checks passed`` (the format scripts/e2e-local.sh counts); exit 1 on any FAIL.

USAGE   bash scripts/e2e-local.sh --only teach_byot [--in-cluster]
        (direct: python3 scripts/e2e/teach_byot_e2e.py [--only o3|o4|o6|o7] [--keep])
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
# Run as a script this module is ``__main__``; the scenarios import it by NAME, which would
# load a SECOND copy with its own state. Register this object under that name (one copy).
sys.modules.setdefault("teach_byot_e2e", sys.modules[__name__])

import device_e2e_lib as L  # noqa: E402

# ── principals: E2E personas of the CI realm (roles verified by the lane via /auth/me) ──
LEAD = "finance.lead"            # finance.tax_lead + finance.operator → runs.trigger
PEER = "e2e-api-peer"            # finance.tax_lead → runs.trigger, NOT on the roster
APPROVER = "finance.approver"    # finance.approver → the ASSIGNED approver (O-4)
APPROVER2 = "e2e-api-approver"   # finance.approver → must be refused (O-4)
ADMIN = "e2e-api-admin"          # platform.admin   → provisions fixtures, roster, licences
PERSONAS = (LEAD, PEER, APPROVER, APPROVER2, ADMIN)

#: The lane's own artefacts. Workflows are ``e2e-`` prefixed (e2e_teardown.LANE_PREFIX) so
#: every sweep in the repo recognises them. The worker name obeys the persona naming rule
#: (``workers/persona_name.PERSONA_PATTERN``: "An " + 1..3 capitalised words) and is reused
#: run to run (find-or-create), so the lane never accumulates digital workers.
FIXTURE_WORKER = "An Kiểm Thử BYOT"
WF_PREFIX = "e2e-api-byot"
APPROVER_ROLE = "finance.approver"
#: O-6 tools, chosen by their DECLARED effects in the tenant's catalog at run time
#: (``mcp_server_tools.effects``), not by name — see ``pick_tools``.
O5_ISSUE = "#1601"

_FAILED: list[str] = []
_ROWS: list[str] = []
_SKIPPED: list[str] = []


# ── reporting (one line per assertion) ───────────────────────────────────────

def check(gid: str, ok: bool, msg: str) -> bool:
    mark = f"{L.GREEN}PASS{L.RESET}" if ok else f"{L.RED}FAIL{L.RESET}"
    print(f"  [{mark}] [{gid}] {msg}", flush=True)
    _ROWS.append(gid)
    if not ok:
        _FAILED.append(gid)
    return ok


def skip(gid: str, msg: str) -> None:
    """A group the lane cannot run here — printed and counted, NEVER a pass."""
    print(f"  [{L.YELLOW}SKIP{L.RESET}] [{gid}] {msg}", flush=True)
    _SKIPPED.append(gid)


def note(msg: str) -> None:
    print(f"      · {msg}", flush=True)


# ── transport + read-back ────────────────────────────────────────────────────

def api(ctx: dict, method: str, path: str, who: str, body: Any = None,
        *, timeout: float = 60.0, headers: dict | None = None) -> tuple[int, Any]:
    """One request through the ingress as persona ``who`` → ``(status, json-or-text)``."""
    hdrs = {**ctx["s"][who].headers, **(headers or {})}
    answer = ctx["http"].request(method, path, headers=hdrs, timeout=timeout,
                                 **({} if body is None else {"json": body}))
    try:
        return answer.status_code, answer.json()
    except ValueError:
        return answer.status_code, answer.text


_SAFE = re.compile(r"^[A-Za-z0-9_.@:-]{1,128}$")


def lit(value: str) -> str:
    """A SQL literal for a lane-generated id/name — refused unless it is a plain token."""
    if not _SAFE.match(str(value)):
        raise ValueError(f"refusing to inline {value!r} into SQL")
    return f"'{value}'"


def rows(query: str) -> list[dict]:
    """``query`` (a SELECT) → list of dicts, through the PG pod (read-back is the evidence)."""
    out = L.sql(f"SELECT coalesce(json_agg(t), '[]') FROM ({query}) t")
    return json.loads(out or "[]")


def one(query: str) -> Any:
    got = rows(query)
    return next(iter(got[0].values())) if got else None


def problem_fields(data: Any) -> tuple[str, str, dict]:
    """``(code, detail, extensions)`` of an RFC 9457 problem (also the legacy
    ``{"detail": {...}}`` wrapper). Extension members are TOP-LEVEL keys (§3.1)."""
    if not isinstance(data, dict):
        return "", str(data), {}
    body = data
    inner = data.get("detail")
    if isinstance(inner, dict):
        body = {**inner, **{k: v for k, v in data.items() if k != "detail"}}
    code = str(body.get("code") or body.get("error") or "")
    detail = body.get("detail") if isinstance(body.get("detail"), str) else ""
    detail = detail or str(body.get("message") or body.get("title") or "")
    ext = dict(body.get("extensions")) if isinstance(body.get("extensions"), dict) else {}
    for key in ("reason", "worker_id"):
        if key in body and key not in ext:
            ext[key] = body[key]
    return code, detail, ext


def wait_for(fn: Callable[[], Any], *, timeout: float, every: float = 2.0) -> Any:
    """Poll ``fn`` until truthy; the value, or None (the caller turns it into PASS/FAIL)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(every)
    return None


def chat_cards(ctx: dict, who: str, conversation_id: str, message: dict,
               *, timeout: float = 180.0) -> tuple[int, list[dict], str]:
    """One Cowork chat turn → ``(status, data-chat_card frames in order, raw text)``."""
    hdrs = {**ctx["s"][who].headers, "Idempotency-Key": f"e2e-api-{uuid.uuid4().hex[:12]}"}
    answer = ctx["http"].post("/chat", headers=hdrs, timeout=timeout, json={
        "surface": "cowork", "conversation_id": conversation_id, "message": message})
    cards: list[dict] = []
    for line in answer.text.splitlines():
        if not line.startswith("data: ") or "[DONE]" in line:
            continue
        try:
            frame = json.loads(line[6:])
        except ValueError:
            continue
        if frame.get("type") == "data-chat_card":
            cards.append(frame.get("data") or {})
    return answer.status_code, cards, answer.text


def card(cards: list[dict], kind: str) -> dict | None:
    return next((c for c in cards if c.get("card") == kind), None)


# ── fixtures (public API as the admin persona; one scoped SQL write, see below) ──

def ensure_worker(ctx: dict) -> str:
    """The lane's digital worker in the personas' tenant (find-or-create, reused)."""
    status, page = api(ctx, "GET", f"/workers?q={quote(FIXTURE_WORKER)}&limit=50", ADMIN)
    for item in (page or {}).get("items", []) if isinstance(page, dict) else []:
        if item.get("display_name") == FIXTURE_WORKER and item.get("status") != "archived":
            return str(item["worker_id"])
    status, made = api(ctx, "POST", "/workers", ADMIN,
                       {"display_name": FIXTURE_WORKER, "visibility": "tenant"})
    if status not in (200, 201) or not isinstance(made, dict) or not made.get("worker_id"):
        raise RuntimeError(f"cannot create the fixture worker: HTTP {status} {str(made)[:200]}")
    return str(made["worker_id"])


def publish_fixture_workflow(ctx: dict, worker_id: str, purpose: str) -> str:
    """A published, tenant-visible workflow owned by ``worker_id`` whose one step is an
    approval for ``APPROVER_ROLE`` — the smallest definition that runs on Temporal, parks
    on a human decision and calls no external system.

    Visibility: ``POST /workflows`` always creates a ``personal`` row and no API widens a
    non-teach workflow (teach activation is that producer). O-3 is about a SHARED workflow
    whose worker has a roster, so the lane widens ITS OWN row with one UPDATE scoped by id +
    name prefix + tenant, BEFORE publish — the publish gate then judges the wide scope
    (``workflow.publish_wide``) exactly as for any tenant workflow."""
    name = f"{WF_PREFIX} {purpose} {uuid.uuid4().hex[:6]}"
    definition = {"steps": [{"id": "gate", "type": "approval", "approver_role": APPROVER_ROLE,
                             "summary": f"{name} — phiếu duyệt của lane E2E"}]}
    status, made = api(ctx, "POST", "/workflows", ADMIN, {
        "name": name, "description": "E2E teach_byot fixture (#1594)", "domain": "custom",
        "definition": definition})
    wf_id = made.get("id") if isinstance(made, dict) else None
    if not wf_id:
        raise RuntimeError(f"cannot create the fixture workflow: HTTP {status} {str(made)[:200]}")
    ctx["cleanups"].append((f"retire workflow {wf_id}", lambda: retire_workflow(ctx, wf_id)))
    status, out = api(ctx, "PUT", f"/workflows/{wf_id}", ADMIN, {"worker_id": worker_id})
    if status != 200:
        raise RuntimeError(f"cannot bind {wf_id} to {worker_id}: HTTP {status} {str(out)[:200]}")
    L.sql(f"UPDATE workflows SET visibility='tenant' WHERE id={lit(wf_id)} "
          f"AND name LIKE '{WF_PREFIX} %' AND tenant_id={lit(ctx['tenant'])}")
    status, out = api(ctx, "POST", f"/workflows/{wf_id}/publish", ADMIN)
    if status != 200:
        raise RuntimeError(f"cannot publish {wf_id}: HTTP {status} {str(out)[:300]}")
    return str(wf_id)


def retire_workflow(ctx: dict, wf_id: str) -> tuple[int, Any]:
    """published → deprecated → archived (admin force: the 30-day grace is for people)."""
    state = one(f"SELECT status FROM workflows WHERE id={lit(wf_id)}")
    if state == "published":
        status, out = api(ctx, "POST", f"/workflows/{wf_id}/deprecate", ADMIN,
                          {"reason": "E2E teach_byot fixture"})
        if status != 200:
            return status, out
    if state in ("published", "deprecated"):
        return api(ctx, "POST", f"/workflows/{wf_id}/archive", ADMIN,
                   {"reason": "E2E teach_byot fixture", "force": True})
    if state == "draft":
        return api(ctx, "DELETE", f"/workflows/{wf_id}", ADMIN)
    return 200, f"already {state}"


def grant_member(ctx: dict, worker_id: str, persona: str, role: str) -> str:
    """Assign one member (by realm login name) and stack its revoke for cleanup."""
    status, data = api(ctx, "POST", f"/workers/{worker_id}/members", ADMIN, {
        "member_kind": "user", "member_ref": ctx["s"][persona].username, "role": role})
    mid = data.get("id") if isinstance(data, dict) else None
    if mid:
        ctx["cleanups"].append((f"revoke member {mid} ({persona})", lambda: api(
            ctx, "DELETE", f"/workers/{worker_id}/members/{mid}", ADMIN)))
    return f"{status}:{mid}" if mid else f"{status}:{str(data)[:160]}"


def sweep(ctx: dict, worker_id: str) -> None:
    """Undo what a CRASHED earlier run left: live roster/licences on the fixture worker and
    published lane workflows (a published shared workflow is an intent candidate for every
    person in the tenant — e2e_teardown's reason to exist)."""
    for m in rows(f"SELECT id FROM worker_members WHERE worker_id={lit(worker_id)} "
                  "AND revoked_at IS NULL"):
        api(ctx, "DELETE", f"/workers/{worker_id}/members/{m['id']}", ADMIN)
    for g in rows(f"SELECT id FROM worker_service_grants WHERE worker_id={lit(worker_id)} "
                  "AND revoked_at IS NULL"):
        api(ctx, "DELETE", f"/service-grants/{g['id']}", ADMIN)
    for w in rows(f"SELECT id FROM workflows WHERE tenant_id={lit(ctx['tenant'])} "
                  f"AND name LIKE '{WF_PREFIX} %' AND status IN ('published','deprecated','draft')"):
        retire_workflow(ctx, w["id"])


def cleanup(ctx: dict) -> None:
    """Undo every artefact of this run, newest first, each verified by its HTTP status."""
    L.step("dọn dẹp (huỷ ca làm · thu hồi roster · cấp phép · quy trình)")
    errors = 0
    for label, undo in reversed(ctx["cleanups"]):
        status = 0
        for attempt in (1, 2, 3):
            try:
                status, _ = undo()
            except Exception as exc:  # noqa: BLE001 - report, keep undoing the rest
                note(f"dọn '{label}' lỗi: {type(exc).__name__}: {exc}")
            if 200 <= int(status or 0) < 300:
                break
            time.sleep(3 * attempt)
        else:
            errors += 1
            note(f"dọn '{label}' KHÔNG thành công (HTTP {status}) — cần dọn tay")
    wk = ctx.get("worker_id", "")
    if not wk:
        return
    left_m = one(f"SELECT count(*) FROM worker_members WHERE worker_id={lit(wk)} "
                 "AND revoked_at IS NULL")
    left_g = one(f"SELECT count(*) FROM worker_service_grants WHERE worker_id={lit(wk)} "
                 "AND revoked_at IS NULL")
    left_w = one(f"SELECT count(*) FROM workflows WHERE tenant_id={lit(ctx['tenant'])} "
                 f"AND name LIKE '{WF_PREFIX} %' AND status='published'")
    check("clean", not (left_m or left_g or left_w) and errors == 0,
          f"không còn roster sống ({left_m}), cấp phép sống ({left_g}) hay quy trình lane còn "
          f"published ({left_w}); lỗi khi dọn = {errors}")


# ── runner ───────────────────────────────────────────────────────────────────

def _scenarios() -> dict[str, Callable[[dict], None]]:
    import teach_byot_scenarios as sc

    return {"o3": sc.scenario_o3, "o4": sc.scenario_o4, "o6": sc.scenario_o6,
            "o7": sc.scenario_o7}


def main() -> int:
    scenarios = _scenarios()
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--only", choices=sorted(scenarios), help="run one group")
    parser.add_argument("--keep", action="store_true", help="skip cleanup")
    args = parser.parse_args()
    L._assert_sandbox()
    print(f"=== teach_byot · O-3/O-4/O-6/O-7 · {time.strftime('%F %T')} · {L.BASE}/api ===")
    ctx: dict = {"http": L._client(), "s": {p: L.Session(p) for p in PERSONAS},
                 "cleanups": []}
    L.step("ai đang đăng nhập (GET /auth/me của từng persona — token không bao giờ in ra)")
    tenants = set()
    for persona in PERSONAS:
        status, me = api(ctx, "GET", "/auth/me", persona)
        roles = sorted(r for r in (me or {}).get("roles", []) if "." in r) \
            if isinstance(me, dict) else []
        tenants.add((me or {}).get("tenant_id") if isinstance(me, dict) else None)
        note(f"{persona} = {ctx['s'][persona].username} · HTTP {status} · tenant "
             f"{(me or {}).get('tenant_id') if isinstance(me, dict) else '-'} · {roles}")
    if not check("who", len(tenants) == 1 and None not in tenants,
                 f"năm persona cùng một tenant (O-3/O-4 so người trong CÙNG đơn vị): {tenants}"):
        return 1
    ctx["tenant"] = tenants.pop()
    try:
        try:
            ctx["worker_id"] = ensure_worker(ctx)
            sweep(ctx, ctx["worker_id"])
        except Exception as exc:  # noqa: BLE001 - a fixture that cannot be set up is a FAIL line
            check("fixture", False, f"không dựng được nhân viên số của lane: "
                                    f"{type(exc).__name__}: {exc}")
            return 1
        note(f"nhân viên số của lane: {ctx['worker_id']} ({FIXTURE_WORKER}, tenant {ctx['tenant']})")
        for name, fn in scenarios.items():
            if args.only and name != args.only:
                continue
            try:
                fn(ctx)
            except Exception as exc:  # noqa: BLE001 - one group must not hide the rest
                check(name, False, f"nhóm {name} vỡ: {type(exc).__name__}: {exc}")
        if not args.only:
            skip("o5", "BYOT đỗ ca làm chờ đăng nhập + chạy tiếp — cần một bản ghi trình duyệt "
                       "trên cổng giả lập do lane sở hữu; bản ghi trên dev EKS đều phát lại cổng "
                       f"thật của công ty ⇒ chưa chạy ở đây ({O5_ISSUE})")
    finally:
        if not args.keep:
            cleanup(ctx)
    total, failed = len(_ROWS), len(_FAILED)
    extra = f" ({len(_SKIPPED)} skipped: {', '.join(_SKIPPED)})" if _SKIPPED else ""
    colour = L.RED if failed else L.GREEN
    print(f"\n{colour}{total - failed}/{total} checks passed{L.RESET}{extra}")
    if failed:
        print(f"FAIL — {', '.join(_FAILED)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
