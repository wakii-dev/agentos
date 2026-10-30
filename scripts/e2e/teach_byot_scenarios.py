"""The outcome groups of the teach_byot E2E on dev EKS (O-3, O-4, O-6, O-7).

Split from ``teach_byot_e2e.py`` (500-LOC budget): that module owns the transport, the PG
read-back, the fixtures, reporting and cleanup; this one holds the scenarios and imports
every helper from there (ONE transport, ONE SQL door, ONE reporter). Restored from the kind
lane deleted in #1588 (``git show f1b96217^:scripts/e2e/teach_byot_scenarios.py``); what
changed for dev EKS is said where it changed.
"""
from __future__ import annotations

import uuid

from teach_byot_e2e import (
    ADMIN,
    APPROVER,
    APPROVER2,
    LEAD,
    PEER,
    api,
    card,
    chat_cards,
    check,
    grant_member,
    lit,
    note,
    one,
    problem_fields,
    publish_fixture_workflow,
    rows,
    wait_for,
)
import device_e2e_lib as L
import e2e_teardown as TD


def _user(ctx: dict, persona: str) -> str:
    return ctx["s"][persona].username


def _start_run(ctx: dict, persona: str, wf_id: str) -> tuple[int, dict | str, str | None]:
    """``POST /runs`` as ``persona``; a created run is cancelled at cleanup."""
    status, data = api(ctx, "POST", "/runs", persona, {"workflow_id": wf_id, "inputs": {}})
    run_id = data.get("run_id") if isinstance(data, dict) else None
    if run_id:
        ctx["cleanups"].append((f"cancel run {run_id}", lambda: (
            200 if not TD.cancel_live_run(ctx["http"], ctx["s"][persona], run_id) else 500,
            None)))
    return status, data, run_id


# ── O-3 — nhân viên số có người được giao ────────────────────────────────────

def scenario_o3(ctx: dict) -> None:
    L.step("O-3 · giao việc cho nhân viên số (roster) → ai được chạy")
    wk = ctx["worker_id"]
    wf = publish_fixture_workflow(ctx, wk, "O-3")
    label = f"workflow:{wf}"
    note(f"quy trình fixture {wf} (tenant-visible, published, nhân viên số {wk})")

    # Chat confirm door (AD-1 order): PEER takes a plan while the worker has NO roster,
    # THEN the roster is set — the confirm must re-check and refuse. The chip pins the
    # label (no model turn); the kind lane reached the same card through Golden 2's leave
    # chat, which on dev EKS needs a company-SSO long_chau account (#1596).
    conv = f"e2e-api-{uuid.uuid4().hex[:8]}"
    _st, cards, _raw = chat_cards(ctx, PEER, conv, {
        "kind": "chip", "of_turn": f"e2e-api-{uuid.uuid4().hex[:8]}", "chip_id": label})
    confirm = card(cards, "confirm")

    res = grant_member(ctx, wk, LEAD, "user")
    live = one(f"SELECT count(*) FROM worker_members WHERE worker_id={lit(wk)} "
               "AND revoked_at IS NULL")
    check("o3a", res.startswith(("200:wm_", "201:wm_")) and int(live or 0) >= 1,
          f"giao {_user(ctx, LEAD)} làm 'user' của {wk} ({res}); roster sống trong DB = {live}")

    if confirm is None:
        check("o3e", False, f"{PEER} không nhận được thẻ confirm cho {label} khi chưa có roster "
                            f"(HTTP {_st}, thẻ: {[c.get('card') for c in cards]}) — chưa chứng "
                            "minh được cửa chat confirm")
    else:
        before = int(one(f"SELECT count(*) FROM runs WHERE workflow_id={lit(wf)}") or 0)
        status, frames, raw = chat_cards(ctx, PEER, conv, {
            "kind": "confirm", "of_turn": confirm.get("turn_id"),
            "plan_hash": confirm.get("plan_hash"), "decision": "approve"}, timeout=240)
        after = int(one(f"SELECT count(*) FROM runs WHERE workflow_id={lit(wf)}") or 0)
        started = card(frames, "run_status")
        check("o3e", status == 403 and after == before and started is None,
              f"{PEER} xác nhận kế hoạch lấy TRƯỚC khi có roster ⇒ HTTP {status}; runs "
              f"{before} → {after}; {'ĐÃ tạo ca làm' if started else 'không tạo ca làm'}")
        code, detail, ext = problem_fields(_json_or(raw))
        if detail:
            note(f"câu trả về: {code} reason={ext.get('reason')!r} — {detail[:110]}")

    status, data, run_id = _start_run(ctx, LEAD, wf)
    initiator = one(f"SELECT initiator FROM runs WHERE run_id={lit(run_id)}") if run_id else None
    check("o3b", status in (200, 201) and initiator == _user(ctx, LEAD),
          f"{_user(ctx, LEAD)} (được giao) chạy {wf}: HTTP {status}, run={run_id}, "
          f"initiator={initiator}")

    # PEER HOLDS runs.trigger and must still be refused: the permission is necessary,
    # the assignment is what makes it sufficient (may_run → ``not_assigned``).
    before = int(one(f"SELECT count(*) FROM runs WHERE workflow_id={lit(wf)}") or 0)
    status, data, peer_run = _start_run(ctx, PEER, wf)
    after = int(one(f"SELECT count(*) FROM runs WHERE workflow_id={lit(wf)}") or 0)
    code, detail, ext = problem_fields(data)
    check("o3c", status == 403 and code == "PERMISSION_DENIED" and not peer_run
          and ext.get("reason") == "not_assigned" and ext.get("worker_id") == wk
          and after == before,
          f"{_user(ctx, PEER)} (có runs.trigger, KHÔNG được giao) ⇒ POST /runs {status} {code} "
          f"reason={ext.get('reason')!r} worker={ext.get('worker_id')!r}; runs {before} → {after}")
    if detail:
        note(f"câu tiếng Việt trả về: {detail[:96]}")

    # The intent label set uses the SAME assignment predicate: a label pinned by a
    # non-member is blocked, a member is offered it.
    probe = {"text": "chạy giúp quy trình phiếu duyệt e2e", "surface": "cowork",
             "chosen_label": label}
    st_p, out_p = api(ctx, "POST", "/intent/route", PEER, probe, timeout=120)
    st_l, out_l = api(ctx, "POST", "/intent/route", LEAD, probe, timeout=120)
    out_p = out_p if isinstance(out_p, dict) else {}
    out_l = out_l if isinstance(out_l, dict) else {}
    peer_blocked = (out_p.get("outcome"), out_p.get("reason")) == ("blocked", "target_not_allowed")
    lead_offered = st_l == 200 and not (out_l.get("outcome") == "blocked"
                                        and out_l.get("reason") == "target_not_allowed")
    check("o3d", st_p == 200 and peer_blocked and lead_offered,
          f"nhãn ý định {label}: {PEER} ⇒ {out_p.get('outcome')}/{out_p.get('reason')} "
          f"(HTTP {st_p}) · {LEAD} ⇒ {out_l.get('outcome')}/{out_l.get('reason')} (HTTP {st_l})")


def _json_or(raw: str) -> object:
    import json

    try:
        return json.loads(raw)
    except ValueError:
        return raw


# ── O-4 — duyệt theo người được giao ─────────────────────────────────────────

def scenario_o4(ctx: dict) -> None:
    L.step("O-4 · phiếu duyệt đi tới người duyệt ĐƯỢC GIAO")
    wk = ctx["worker_id"]
    wf = publish_fixture_workflow(ctx, wk, "O-4")
    # The requester must be allowed to run it (O-3 may have left no roster in --only o4).
    grant_member(ctx, wk, LEAD, "user")
    res = grant_member(ctx, wk, APPROVER, "approver")
    live = [r["member_ref"] for r in rows(
        f"SELECT member_ref FROM worker_members WHERE worker_id={lit(wk)} "
        "AND role='approver' AND revoked_at IS NULL")]
    check("o4a", res.startswith(("200:wm_", "201:wm_")) and live == [_user(ctx, APPROVER)],
          f"gán {_user(ctx, APPROVER)} làm người duyệt được giao của {wk} ({res}); "
          f"roster duyệt = {live}")

    status, _data, run_id = _start_run(ctx, LEAD, wf)
    appr = wait_for(lambda: rows(
        f"SELECT approval_id, status, approver_role FROM approvals WHERE run_id={lit(run_id)} "
        "AND status='pending'"), timeout=180) if run_id else None
    check("o4b", bool(appr),
          f"ca làm {run_id} (HTTP {status}) của {wf} dừng ở bước duyệt: "
          f"{appr[0] if appr else 'không có phiếu pending sau 180s'}")
    if not appr:
        return
    approval_id = appr[0]["approval_id"]

    _s1, mine = api(ctx, "GET", "/approvals?status=pending", APPROVER)
    _s2, theirs = api(ctx, "GET", "/approvals?status=pending", APPROVER2)
    mine_ids = [a.get("approval_id") for a in mine] if isinstance(mine, list) else []
    their_ids = [a.get("approval_id") for a in theirs] if isinstance(theirs, list) else []
    check("o4c", approval_id in mine_ids and approval_id not in their_ids,
          f"phiếu {approval_id} CÓ trong hộp của {_user(ctx, APPROVER)} (HTTP {_s1}, "
          f"{len(mine_ids)} phiếu) và KHÔNG có trong hộp của {_user(ctx, APPROVER2)} "
          f"(HTTP {_s2}, {len(their_ids)} phiếu)")

    status, data = api(ctx, "POST", f"/approvals/{approval_id}/decide", APPROVER2,
                       {"status": "approved", "comment": "e2e-api must be refused"})
    code, detail, ext = problem_fields(data)
    still = one(f"SELECT status FROM approvals WHERE approval_id={lit(approval_id)}")
    check("o4d", status == 403 and still == "pending",
          f"{_user(ctx, APPROVER2)} (CÓ role {appr[0]['approver_role']}, không được giao) "
          f"quyết định ⇒ HTTP {status} {code} reason={ext.get('reason')!r}; phiếu vẫn {still!r}")
    if detail:
        note(f"câu tiếng Việt: {detail[:100]}")

    status, _data = api(ctx, "POST", f"/approvals/{approval_id}/decide", APPROVER,
                        {"status": "approved", "comment": "e2e-api assigned approver"})
    decided = rows(f"SELECT status, decided_by FROM approvals "
                   f"WHERE approval_id={lit(approval_id)}")
    check("o4e", status in (200, 201) and bool(decided) and decided[0]["status"] == "approved"
          and decided[0]["decided_by"] == _user(ctx, APPROVER),
          f"{_user(ctx, APPROVER)} (được giao) quyết định ⇒ HTTP {status}; phiếu "
          f"{decided[0] if decided else '-'}")
    final = wait_for(lambda: (lambda s: s if s in TD.TERMINAL_RUN else None)(
        one(f"SELECT status FROM runs WHERE run_id={lit(run_id)}")), timeout=120)
    check("o4f", final == "succeeded",
          f"ca làm {run_id} chạy tiếp sau khi người được giao duyệt ⇒ {final or 'chưa xong sau 120s'}")


# ── O-6 — danh tính dịch vụ có cấp phép ──────────────────────────────────────

def pick_tools(tenant: str) -> tuple[tuple[str, str] | None, tuple[str, str] | None]:
    """One READ and one WRITE tool of the tenant's live catalog, by declared ``effects``
    (the kind lane named ``inside.leave_balance`` / ``ssc.ticket_create`` from its seed)."""
    def first(effects: str) -> tuple[str, str] | None:
        got = rows("SELECT t.server_key, t.tool_name FROM mcp_server_tools t "
                   "JOIN mcp_servers s USING (tenant_id, server_key) "
                   f"WHERE t.tenant_id={lit(tenant)} AND t.effects={lit(effects)} "
                   "AND t.enabled AND s.enabled ORDER BY 1, 2 LIMIT 1")
        return (got[0]["server_key"], got[0]["tool_name"]) if got else None
    return first("read"), first("write")


def scenario_o6(ctx: dict) -> None:
    L.step("O-6 · cấp phép danh tính dịch vụ theo từng tool ĐỌC")
    wk = ctx["worker_id"]
    read, write = pick_tools(ctx["tenant"])
    if read is None or write is None:
        check("o6a", False, f"catalog tenant {ctx['tenant']} thiếu tool đọc/ghi: {read} / {write}")
        return
    status, data = api(ctx, "POST", f"/workers/{wk}/service-grants", ADMIN, {
        "server_key": read[0], "tool_name": read[1], "accountable_sub": _user(ctx, LEAD),
        "expires_in_days": 1, "reason": "e2e-api O-6 read tool"})
    grant_id = data.get("grant_id") if isinstance(data, dict) else None
    if grant_id:
        ctx["cleanups"].append((f"revoke service grant {grant_id}", lambda: api(
            ctx, "DELETE", f"/service-grants/{grant_id}", ADMIN)))
    row = rows("SELECT effects, accountable_sub, (revoked_at IS NULL AND expires_at > NOW()) "
               f"AS is_live FROM worker_service_grants WHERE id={lit(grant_id)}") \
        if grant_id else []
    check("o6a", status in (200, 201) and bool(row) and row[0]["effects"] == "read"
          and row[0]["is_live"] and row[0]["accountable_sub"] == _user(ctx, LEAD),
          f"cấp phép tool ĐỌC {read[0]}.{read[1]} cho {wk}: HTTP {status}, "
          f"{row[0] if row else str(data)[:160]}")

    count = (f"SELECT count(*) FROM worker_service_grants WHERE worker_id={lit(wk)} "
             f"AND tool_name={lit(write[1])}")
    before = int(one(count) or 0)
    status, data = api(ctx, "POST", f"/workers/{wk}/service-grants", ADMIN, {
        "server_key": write[0], "tool_name": write[1], "accountable_sub": _user(ctx, LEAD),
        "expires_in_days": 1, "reason": "e2e-api O-6 write tool must be refused"})
    code, detail, _ext = problem_fields(data)
    after = int(one(count) or 0)
    check("o6b", status == 422 and code == "GRANT_NOT_ALLOWED" and after == before,
          f"cấp phép tool GHI {write[0]}.{write[1]} ⇒ HTTP {status} {code}; số dòng cấp phép "
          f"{before} → {after} (không ghi gì)")
    if detail:
        note(f"lý do: {detail[:120]}")

    # Every tool call that RAN names its identity. The kind lane read one shift's calls;
    # the fixture here calls no tool (an MCP call needs a credential this lane does not
    # own), so the invariant is read over the tenant's real traffic of the last 7 days.
    # A call that failed before a credential resolved carries no identity, legitimately.
    bad = rows("SELECT server_key, tool_name, coalesce(identity_kind,'') AS kind, "
               "count(*) AS n FROM tool_invocations "
               f"WHERE tenant_id={lit(ctx['tenant'])} AND status='succeeded' "
               "AND started_at > now() - interval '7 days' AND (coalesce(identity_kind,'') "
               "NOT IN ('user','owner','service') OR coalesce(identity_sub,'')='') "
               "GROUP BY 1, 2, 3")
    total = one("SELECT count(*) FROM tool_invocations "
                f"WHERE tenant_id={lit(ctx['tenant'])} AND status='succeeded' "
                "AND started_at > now() - interval '7 days'")
    check("o6c", int(total or 0) > 0 and not bad,
          f"audit lời gọi tool ({total} lời gọi thành công / 7 ngày, tenant {ctx['tenant']}) "
          f"đều ghi danh tính user|owner|service + sub; thiếu = {bad or 'không có'}")


# ── O-7 — quy trình phải có chủ + tên đúng mô hình ───────────────────────────

def scenario_o7(ctx: dict) -> None:
    L.step("O-7 · publish quy trình KHÔNG CHỦ bị từ chối (tiếng Việt)")
    status, data = api(ctx, "POST", "/workflows", ADMIN, {
        "name": f"e2e-api-byot O-7 {uuid.uuid4().hex[:6]}", "description": "e2e-api O-7",
        "domain": "custom", "definition": {"steps": [{"id": "gate", "type": "approval"}]}})
    wf_id = data.get("id") if isinstance(data, dict) else None
    if not wf_id:
        check("o7a", False, f"không tạo được quy trình nháp: HTTP {status} {str(data)[:160]}")
        return
    ctx["cleanups"].append((f"delete draft {wf_id}",
                            lambda: api(ctx, "DELETE", f"/workflows/{wf_id}", ADMIN)))
    owner = one(f"SELECT worker_id FROM workflows WHERE id={lit(wf_id)}")
    check("o7a", owner is None, f"bản nháp {wf_id} chưa có nhân viên số phụ trách "
                                f"(worker_id={owner!r})")

    status, data = api(ctx, "POST", f"/workflows/{wf_id}/publish", ADMIN)
    code, detail, _ext = problem_fields(data)
    state = one(f"SELECT status FROM workflows WHERE id={lit(wf_id)}")
    vietnamese = "nhân viên số" in detail
    check("o7b", 400 <= status < 500 and vietnamese and state == "draft",
          f"publish quy trình không chủ (kể cả platform.admin) ⇒ HTTP {status} {code}; vẫn "
          f"{state!r}; câu tiếng Việt nêu nguyên nhân: {vietnamese}")
    if detail:
        note(f"câu trả về: {detail[:150]}")

    orphans = rows("SELECT id FROM workflows WHERE status='published' AND worker_id IS NULL")
    check("o7c", not orphans, f"DB: published ∧ worker_id IS NULL = {len(orphans)} "
                              f"{[o['id'] for o in orphans[:5]] if orphans else ''}")

    # The other half of O-7 is the NAME: the teaching API is /teach/*, the old /teams/*
    # API doors are gone (no alias). (The kind lane also read App.tsx for the portal's
    # /teams redirects — a static fact, owned by the FE unit tests, not by an E2E lane.)
    st_teach, _ = api(ctx, "POST", "/teach/e2e-api-no-such-session/activate", LEAD)
    st_legacy, _ = api(ctx, "POST", "/teams/e2e-api-no-such-session/chat", LEAD,
                       {"message": "ping"})
    check("o7d", st_teach in (401, 403, 404, 409, 422) and st_legacy == 404,
          f"POST /teach/<id>/activate ⇒ HTTP {st_teach} (route có thật); cửa cũ "
          f"POST /teams/<id>/chat ⇒ HTTP {st_legacy} (phải 404)")
