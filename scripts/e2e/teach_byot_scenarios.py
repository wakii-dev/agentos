"""The five outcome groups of the v3-teach-byot E2E (O-3 … O-7).

Split out of ``teach_byot_e2e.py`` for the 800-LOC file budget (rules.md §6.2, which
prescribes splitting rather than growing): that module keeps the harness — transport to
the ingress, the DB read-back, reporting, cleanup and the CLI — and this one holds the
scenarios. Every helper used here comes from there, so there is ONE transport, ONE SQL
door and ONE PASS/FAIL reporter; a scenario never opens its own.

Read ``docs/_handoff/v3-e2e-api-done.md`` for what each assertion proved and the findings.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from teach_byot_e2e import (
    ADMIN,
    BASE,
    APPROVER,
    APPROVER2,
    LEAD,
    PEER,
    PORTAL,
    PORTAL_URL,
    HOST,
    PORT,
    READ_TOOL,
    TTOL_FETCH_STEP,
    WF_LEAVE,
    WF_LEAVE_LABEL,
    WF_RECON,
    WF_TTOL,
    WK_LEAVE,
    WK_RECON,
    WK_TTOL,
    WRITE_TOOL,
    _TLS,
    api,
    card,
    chat_cards,
    check,
    next_tuesday,
    note,
    one,
    problem_fields,
    section,
    sql,
    wait_for,
)

# O-3 — nhân viên số có người được giao

def grant_member(ctx: dict, worker_id: str, member_ref: str, role: str) -> str | None:
    """Assign one member and register its revoke in the cleanup stack."""
    admin = ctx["tok"][ADMIN]
    status, data = api("POST", f"/workers/{worker_id}/members", admin,
                       {"member_kind": "user", "member_ref": member_ref, "role": role})
    mid = data.get("id") if isinstance(data, dict) else None
    if mid:
        ctx["cleanups"].append(
            (f"revoke member {mid} ({worker_id}/{member_ref})",
             lambda: api("DELETE", f"/workers/{worker_id}/members/{mid}", admin)))
    return f"{status}:{mid}" if mid else f"{status}:{data}"


def scenario_o3(ctx: dict) -> None:
    section("O-3 · giao việc cho nhân viên số (roster) → ai được chạy")
    lead, peer = ctx["tok"][LEAD], ctx["tok"][PEER]

    res = grant_member(ctx, WK_RECON, LEAD, "user")
    live = one("SELECT count(*) FROM worker_members "
               "WHERE worker_id=%s AND revoked_at IS NULL", (WK_RECON,))
    check("o3a", res.startswith(("200:wm_", "201:wm_")) and int(live or 0) >= 1,
          f"giao {LEAD} làm thành viên 'user' của {WK_RECON} ({res}); "
          f"roster sống trong DB = {live} dòng")

    # The claim is that the roster door OPENS (a created run row owned by them), not the
    # process's business outcome — this one wants an upload it is not given here.
    status, data = api("POST", "/runs", lead, {"workflow_id": WF_RECON, "inputs": {}})
    run_id = data.get("run_id") if isinstance(data, dict) else None
    row = sql("SELECT initiator, status FROM runs WHERE run_id=%s", (run_id,)) if run_id else []
    check("o3b", status in (200, 201) and bool(run_id) and bool(row)
          and row[0]["initiator"] == LEAD,
          f"{LEAD} (được giao) chạy {WF_RECON}: HTTP {status}, run={run_id}, "
          f"initiator={row[0]['initiator'] if row else '-'}")
    if run_id:
        ctx["o3_run"] = run_id

    # The peer HOLDS runs.trigger (role finance.tax_lead) and must still be refused:
    # the permission is necessary, the assignment is what makes it sufficient.
    status, data = api("POST", "/runs", peer, {"workflow_id": WF_RECON, "inputs": {}})
    code, detail, ext = problem_fields(data)
    allowed = status in (200, 201)
    # ``POST /runs`` carries ``may_run``'s deny code verbatim (``not_assigned`` — pinned by
    # ``test_tb_perm_runs_door.py``) plus the owning worker, so the portal can name who to ask.
    check("o3c", status == 403 and code == "PERMISSION_DENIED"
          and ext.get("reason") == "not_assigned" and ext.get("worker_id") == WK_RECON,
          f"{PEER} (có runs.trigger, KHÔNG được giao) ⇒ POST /runs {status} "
          f"{code} reason={ext.get('reason')!r} worker={ext.get('worker_id')!r}")
    if detail:
        note(f"câu tiếng Việt trả về: {detail[:96]}")
    if allowed:
        diagnose_roster_bypass(ctx)

    # "Cowork không gợi ý nhãn đó": the gateway's candidate labels use the SAME
    # assignment predicate, so a label pinned by a non-assigned principal is blocked.
    probe = {"text": "chạy giúp quy trình đối soát", "surface": "cowork",
             "chosen_label": f"workflow:{WF_RECON}"}
    st_peer, peer_out = api("POST", "/intent/route", peer, probe, timeout=120)
    st_lead, lead_out = api("POST", "/intent/route", lead, probe, timeout=120)
    peer_blocked = (isinstance(peer_out, dict) and peer_out.get("outcome") == "blocked"
                    and peer_out.get("reason") == "target_not_allowed")
    lead_offered = (isinstance(lead_out, dict)
                    and not (lead_out.get("outcome") == "blocked"
                             and lead_out.get("reason") == "target_not_allowed"))
    check("o3d", peer_blocked and lead_offered,
          f"nhãn ý định workflow:{WF_RECON}: {PEER} ⇒ "
          f"{(peer_out or {}).get('outcome')}/{(peer_out or {}).get('reason')} "
          f"(HTTP {st_peer}) · {LEAD} ⇒ "
          f"{(lead_out or {}).get('outcome')}/{(lead_out or {}).get('reason')} "
          f"(HTTP {st_lead})")
    if not peer_blocked:
        note("cùng GỐC với o3c: predicate SQL của nhãn ý định "
             "(membership.assignment_predicate → intent/context._workflow_sql) mang "
             "CÙNG nhánh tenant_visibility, nên nhãn vẫn được chào cho người chưa được giao")

    # /workflows is tenant-SHARED by design, so it is not the filtered surface — report
    # that from observed data rather than imply a filter that does not exist.
    st_list, listing = api("GET", "/workflows?page_size=200", peer)
    ids = [i.get("id") for i in (listing or {}).get("items", [])] if isinstance(listing, dict) else []
    note(f"GET /workflows ({PEER}, HTTP {st_list}): {WF_RECON} "
         f"{'CÓ' if WF_RECON in ids else 'KHÔNG'} trong danh sách chung "
         f"({len(ids)} quy trình) — danh sách chung là tenant-shared, "
         f"cửa lọc theo roster là nhãn ý định (o3d) + POST /runs (o3c)")

    scenario_o3_chat_door(ctx)


def diagnose_roster_bypass(ctx: dict) -> None:
    """Why an unassigned peer was still allowed — read from the DATA, not re-derived.

    ``workers/membership._assignment_decision``'s last allow is ``tenant_visibility``
    (workflow tenant-visible AND owning worker shared). Unlike ``legacy_no_worker`` /
    ``legacy_no_roster`` it is NOT conditioned on the roster being absent, so it fires in
    exactly the state O-3 says must be 403: a roster exists and this person is not on it.
    """
    wf = sql("SELECT w.visibility AS wf_vis, wk.visibility AS worker_vis "
             "FROM workflows w LEFT JOIN workers wk ON wk.worker_id = w.worker_id "
             "WHERE w.id=%s", (WF_RECON,))
    roster = sql("SELECT member_ref, role FROM worker_members WHERE worker_id=%s "
                 "AND revoked_at IS NULL", (WK_RECON,))
    affected = one(
        "SELECT count(*) FROM workflows w JOIN workers wk ON wk.worker_id=w.worker_id "
        "WHERE w.status='published' AND w.visibility='tenant' "
        "AND wk.visibility IN ('tenant','ho')")
    published = one("SELECT count(*) FROM workflows WHERE status='published'")
    note("GỐC (đọc từ dữ liệu): "
         f"{WF_RECON}.visibility={wf[0]['wf_vis']!r}, {WK_RECON}.visibility="
         f"{wf[0]['worker_vis']!r}, roster đang sống={[(r['member_ref'], r['role']) for r in roster]}, "
         f"{PEER} không có trong roster")
    note("⇒ nhánh thứ ba của luật (membership._assignment_decision, nhánh "
         "`tenant_visibility`) cho chạy; nó KHÔNG bị tắt bởi việc roster đã tồn tại, "
         "khác với legacy_no_worker / legacy_no_roster")
    note(f"QUY MÔ: {affected}/{published} quy trình published trên cụm nằm đúng hình "
         f"dáng này (workflow tenant + worker shared) ⇒ với chúng, giao việc cho nhân "
         f"viên số KHÔNG giới hạn được ai chạy")


def scenario_o3_chat_door(ctx: dict) -> None:
    """A confirmed plan whose owning worker is not assigned to the confirmer must not
    start a run (``_chat_dispatch`` maps the gate's ``PermissionError`` to 403).

    Driven on Golden 2's leave process (the one with a typed form + plan_hash flow);
    the roster goes on ``wk_hr_leave_v1`` for ``finance.lead`` only.
    """
    peer = ctx["tok"][PEER]
    # Order matters (AD-1): once the roster exists the INTENT gate already refuses the peer
    # a plan (o3d), so the confirm door would never be reached. Take the plan while the
    # worker has no roster, THEN assign someone else — the confirm must re-check and 403.
    plan = leave_chat_plan(peer, PEER)
    res = grant_member(ctx, WK_LEAVE, LEAD, "user")
    note(f"giao {LEAD} làm 'user' của {WK_LEAVE} SAU khi {PEER} đã có kế hoạch ({res})")
    if plan is None:
        check("o3e", False, f"cửa chat confirm: không lấy được kế hoạch cho {PEER} — "
                            "chưa chứng minh được 403 ở cửa này")
        return
    runs_before = int(one("SELECT count(*) FROM runs WHERE workflow_id=%s", (WF_LEAVE,)) or 0)
    status, body, run_id = confirm_plan(peer, *plan)
    runs_after = int(one("SELECT count(*) FROM runs WHERE workflow_id=%s", (WF_LEAVE,)) or 0)
    code, detail, ext = problem_fields(body)
    started = runs_after > runs_before or bool(run_id)
    check("o3e", status == 403 and not started,
          f"chat confirm bởi {PEER} (không được giao) ⇒ HTTP {status} {code} "
          f"reason={ext.get('reason')!r}; runs {runs_before} → {runs_after}, "
          f"run_id={run_id!r} ⇒ {'ĐÃ tạo ca làm' if started else 'không tạo ca làm'}")
    if started:
        note(f"cùng GỐC với o3c: {WK_LEAVE} cũng là worker shared và {WF_LEAVE} "
             "visibility='tenant', nên nhánh `tenant_visibility` mở cửa trước khi "
             "roster được xét — cửa chat confirm không có lỗi riêng")
    if detail:
        note(f"câu tiếng Việt trả về: {detail[:110]}")


# O-4 — duyệt theo người được giao

def leave_chat_plan(token: str, who: str) -> tuple[str, dict] | None:
    """Drive Golden 2's chat turns up to the CONFIRM card: ``(conversation_id, card)``.

    The chat door, not ``POST /runs``: the leave process calls tools with
    ``token_strategy='user'`` (BYOT), so the run needs the requester's own access token
    and only the chat executor threads it (``intent/dispatch.start_run(…,
    principal_token=…)``). A bare ``POST /runs`` dies at ``inside.leave_balance`` with
    "Thiếu thông tin đăng nhập của người dùng" — correct BYOT, wrong lane for this test.
    """
    conv = f"e2e-api-{uuid.uuid4().hex[:8]}"
    _st, cards, _raw = chat_cards(token, conv,
                                  {"kind": "text", "text": "log giúp nghỉ phép thứ 3 tuần sau"})
    form = card(cards, "form")
    if form is None and card(cards, "clarify"):
        _st, cards, _raw = chat_cards(token, conv, {
            "kind": "chip", "of_turn": (card(cards, "clarify") or {}).get("turn_id"),
            "chip_id": WF_LEAVE_LABEL})
        form = card(cards, "form")
    if form is None:
        note(f"{who}: không lấy được thẻ form (thẻ: {[c.get('card') for c in cards]})")
        return None
    _st, cards, _raw = chat_cards(token, conv, {
        "kind": "form", "of_turn": form.get("turn_id"), "form_id": WF_LEAVE_LABEL,
        "values": {"start_date": next_tuesday(), "days": 1,
                   "reason": "e2e-api leave shift", "leave_type": "annual"}})
    confirm = card(cards, "confirm")
    if confirm is None:
        note(f"{who}: không lấy được thẻ confirm (thẻ: {[c.get('card') for c in cards]})")
        return None
    return conv, confirm


def confirm_plan(token: str, conv: str, confirm: dict) -> tuple[int, Any, str | None]:
    """Send the confirm turn. Returns ``(status, parsed-body, run_id)``.

    A 5xx/transport failure is retried once with a fresh idempotency key (a pod
    mid-rollout answers 503 — a cluster blip, not a verdict); a second 503 is reported.
    """
    for attempt in (1, 2):
        status, text = api("POST", "/chat", token, {
            "surface": "cowork", "conversation_id": conv,
            "message": {"kind": "confirm", "of_turn": confirm.get("turn_id"),
                        "plan_hash": confirm.get("plan_hash"), "decision": "approve"}},
            timeout=240, raw=True,
            headers={"Idempotency-Key": f"e2e-api-{uuid.uuid4().hex[:12]}"})
        if status < 500 and status != 0:
            break
        note(f"confirm trả HTTP {status} (lần {attempt}) — chờ rồi thử lại")
        time.sleep(10)
    run_id = None
    body: Any = text
    for line in (text or "").splitlines():
        if line.startswith("data: ") and "[DONE]" not in line:
            try:
                frame = json.loads(line[6:])
            except ValueError:
                continue
            data = frame.get("data") or {}
            if frame.get("type") == "data-chat_card" and data.get("card") == "run_status":
                run_id = data.get("run_id") or run_id
    try:
        body = json.loads(text)
    except ValueError:
        pass
    return status, body, run_id


def start_leave_run(ctx: dict) -> str | None:
    """One shift of Golden 2's leave process by ``finance.lead`` through the chat door.
    Shared by O-4 (approval barrier) and O-6 (a real tool call to audit)."""
    plan = leave_chat_plan(ctx["tok"][LEAD], LEAD)
    if plan is None:
        return None
    status, _body, run_id = confirm_plan(ctx["tok"][LEAD], *plan)
    if not run_id:
        note(f"confirm bởi {LEAD} không trả run_id (HTTP {status})")
    return run_id


def scenario_o4(ctx: dict) -> None:
    section("O-4 · phiếu duyệt đi tới người duyệt ĐƯỢC GIAO")
    approver, approver2 = ctx["tok"][APPROVER], ctx["tok"][APPROVER2]

    res = grant_member(ctx, WK_LEAVE, APPROVER, "approver")
    live = sql("SELECT member_ref, role FROM worker_members WHERE worker_id=%s "
               "AND role='approver' AND revoked_at IS NULL", (WK_LEAVE,))
    check("o4a", res.startswith(("200:wm_", "201:wm_")) and [r["member_ref"] for r in live] == [APPROVER],
          f"gán {APPROVER} làm người duyệt được giao của {WK_LEAVE} ({res}); "
          f"roster duyệt = {[r['member_ref'] for r in live]}")

    run_id = start_leave_run(ctx)
    if not run_id:
        check("o4b", False, f"không khởi chạy được {WF_LEAVE} qua cửa chat")
        return
    ctx["o4_run"] = run_id
    appr = wait_for(lambda: sql(
        "SELECT approval_id, status, approver_role FROM approvals "
        "WHERE run_id=%s AND status='pending'", (run_id,)), timeout=180)
    check("o4b", bool(appr),
          f"ca làm {run_id} của {WK_LEAVE} dừng ở bước duyệt: "
          f"{appr[0] if appr else 'không có phiếu pending sau 180s'}")
    if not appr:
        return
    approval_id = appr[0]["approval_id"]

    _st, mine = api("GET", "/approvals?status=pending", approver)
    _st2, theirs = api("GET", "/approvals?status=pending", approver2)
    mine_ids = [a.get("approval_id") for a in mine] if isinstance(mine, list) else []
    their_ids = [a.get("approval_id") for a in theirs] if isinstance(theirs, list) else []
    check("o4c", approval_id in mine_ids and approval_id not in their_ids,
          f"phiếu {approval_id} CÓ trong hộp của {APPROVER} ({len(mine_ids)} phiếu) và "
          f"KHÔNG có trong hộp của {APPROVER2} ({len(their_ids)} phiếu)")

    status, data = api("POST", f"/approvals/{approval_id}/decide", approver2,
                       {"status": "approved", "comment": "e2e-api must be refused"})
    code, detail, ext = problem_fields(data)
    still = one("SELECT status FROM approvals WHERE approval_id=%s", (approval_id,))
    check("o4d", status == 403 and still == "pending",
          f"{APPROVER2} (CÓ role finance.approver, không được giao) quyết định ⇒ "
          f"HTTP {status} {code} reason={ext.get('reason')!r}; phiếu vẫn {still!r}")
    note(f"câu tiếng Việt: {detail[:100]}")

    status, data = api("POST", f"/approvals/{approval_id}/decide", approver,
                       {"status": "approved", "comment": "e2e-api assigned approver"})
    decided = sql("SELECT status, decided_by FROM approvals WHERE approval_id=%s",
                  (approval_id,))
    check("o4e", status in (200, 201) and decided and decided[0]["status"] == "approved"
          and decided[0]["decided_by"] == APPROVER,
          f"{APPROVER} (được giao) quyết định ⇒ HTTP {status}; phiếu "
          f"{decided[0] if decided else '-'}")


# O-5 — BYOT: ca làm dùng phiên của CHÍNH người nó chạy cho

def make_session(ctx: dict, user: str, *, bind_worker: str | None = None) -> str | None:
    """A real login session for ``user`` on the O-5 portal, via the session API.

    Cookies are synthetic but SHAPED like a Playwright ``storage_state`` capture,
    including a unix-epoch ``expires``: ``session_gate.check_liveness`` is metadata-only,
    and an expiry-less capture reads as ``unknown`` liveness, which the run-start gate
    refuses with 409 ``SESSION_NOT_READY`` before any step runs (observed). O-5 is about
    WHOSE session a shift may read, so the capture must get past liveness first.
    """
    token = ctx["tok"][user]
    status, data = api("POST", "/sessions/start", token, {
        "name": f"e2e-api-{user}", "source_system": PORTAL, "target_url": PORTAL_URL})
    sid = data.get("session_id") if isinstance(data, dict) else None
    if not sid:
        note(f"không tạo được phiên cho {user}: HTTP {status} {data}")
        return None
    ctx["cleanups"].append((f"revoke session {sid} ({user})",
                            lambda: api("POST", f"/sessions/{sid}/revoke", token)))
    st_cap, cap = api("POST", f"/sessions/{sid}/capture", token, {"cookies": [
        {"name": "e2e_api_probe", "value": uuid.uuid4().hex, "domain": "report.frt.vn",
         "path": "/", "expires": int(time.time()) + 6 * 3600}]}, timeout=120)
    ctx[f"capture_{user}"] = (st_cap, cap)
    if bind_worker:
        api("POST", f"/sessions/{sid}/bind-worker", token, {"worker_id": bind_worker})
    return sid


def _settle_run(run_id: str, token: str) -> tuple[int, Any]:
    """Cancel ``run_id`` unless already settled; ``(200, …)`` when it is not parked."""
    status, data = api("POST", f"/runs/{run_id}/cancel", token)
    if 200 <= status < 300:
        return status, data
    now = one("SELECT status FROM runs WHERE run_id=%s", (run_id,))
    if str(now) not in ("awaiting_login", "running", "pending"):
        return 200, f"already settled: {now}"
    return status, data


def upload_bravo_sheet(ctx: dict, user: str) -> str | None:
    """Upload the BC_113_BRAVO workbook the O-5 process asks for, as ``user``.

    Needed for the RESUME half: the parking fetch (``report_frt_portal``) and this upload
    (``bc_113_bravo``) share the FIRST frontier batch, so with no file the batch raises
    the upload error instead of ``awaiting_login``, the shift goes terminal and a later
    login has no live workflow to signal (observed: task completed, ``resumed_runs=[]``).
    """
    import io
    from openpyxl import Workbook

    wb = Workbook()
    sheet = wb.active
    sheet.append(["PaymentRequestCode", "OrderCode", "DueDebitAmount"])
    for i in range(1, 4):
        sheet.append([f"E2E-API-PR-{i:03d}", f"E2E-API-ORD-{i:03d}", 1000 * i])
    buf = io.BytesIO()
    wb.save(buf)
    content = buf.getvalue()

    boundary = f"----e2eapi{uuid.uuid4().hex}"
    parts = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="BC_113_BRAVO.xlsx"\r\n'
        "Content-Type: application/vnd.openxmlformats-officedocument."
        "spreadsheetml.sheet\r\n\r\n").encode() + content + (
        f"\r\n--{boundary}--\r\n").encode()

    import http.client

    conn = http.client.HTTPSConnection(HOST, PORT, context=_TLS, timeout=120)
    try:
        conn.request("POST", BASE + "/uploads", parts, {
            "Authorization": f"Bearer {ctx['tok'][user]}",
            "Content-Type": f"multipart/form-data; boundary={boundary}"})
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001 - reported, the group continues without it
        note(f"upload BC_113_BRAVO lỗi: {type(exc).__name__}: {exc}")
        return None
    finally:
        conn.close()
    key = data.get("key") or data.get("path")
    note(f"đã tải BC_113_BRAVO.xlsx ({len(content)} B) bởi {user} → key={key}")
    return key


def scenario_o5(ctx: dict) -> None:
    section("O-5 · BYOT — phiên của A không bị ca làm của B dùng")
    peer = ctx["tok"][PEER]

    sess_a = make_session(ctx, LEAD, bind_worker=TTOL_FETCH_STEP)
    owner = sql("SELECT actor, source_system, revoked FROM sessions WHERE key=%s", (sess_a,)) if sess_a else []
    bound = sql("SELECT worker_id FROM session_worker_binding WHERE session_key=%s", (sess_a,)) if sess_a else []
    check("o5a", bool(sess_a) and owner and owner[0]["actor"] == LEAD
          and [b["worker_id"] for b in bound] == [TTOL_FETCH_STEP],
          f"A={LEAD} có phiên {sess_a} trên cổng {PORTAL}, gắn vào "
          f"{[b['worker_id'] for b in bound]} (service_eligible mặc định FALSE)")
    if not sess_a:
        return

    # O-5 is about WHOSE SESSION, not the roster: B must be assigned to the owning worker
    # (O-3 put a roster on it, AD-1 made that roster binding), or the run stops at the
    # permission gate before any session is read.
    note(f"giao {PEER} làm 'user' của {WK_TTOL} ({grant_member(ctx, WK_TTOL, PEER, 'user')})")
    upload_key = upload_bravo_sheet(ctx, PEER)
    run_inputs = {"bc_113_bravo_upload": upload_key} if upload_key else {}
    status, data = api("POST", "/runs", peer, {"workflow_id": WF_TTOL, "inputs": run_inputs})
    run_id = data.get("run_id") if isinstance(data, dict) else None
    check("o5b", status in (200, 201) and bool(run_id),
          f"B={PEER} chạy {WF_TTOL} (bước replay recording vào {PORTAL}): "
          f"HTTP {status}, run={run_id}")
    if not run_id:
        return
    ctx["o5_run"] = run_id
    # A parked shift outlives this script and would be resumed by the NEXT pass's capture
    # (it did once). Cancel on the way out; an already-settled run answers 409, which is
    # the wanted post-condition anyway (see ``_settle_run``).
    ctx["cleanups"].append((f"cancel parked run {run_id}",
                            lambda: _settle_run(run_id, peer)))

    task = wait_for(lambda: sql(
        "SELECT id, assignee, status, task_type, source_system, title, step_id "
        "FROM human_tasks WHERE run_id=%s AND task_type='login_required'", (run_id,)),
        timeout=240)
    row = task[0] if task else None
    check("o5c", bool(row) and row["assignee"] == PEER and row["status"] == "pending"
          and "Cần đăng nhập" in str(row["title"]),
          f"hộp việc của B có việc chờ đăng nhập: "
          f"{({k: row[k] for k in ('assignee', 'status', 'source_system', 'title', 'step_id')} if row else 'không có sau 240s')}")

    parked = one("SELECT count(*) FROM audit_events WHERE run_id=%s "
                 "AND event_type='run.awaiting_login'", (run_id,))
    status_now = one("SELECT status FROM runs WHERE run_id=%s", (run_id,))
    check("o5d", int(parked or 0) >= 1,
          f"audit có run.awaiting_login ({parked} dòng); runs.status hiện tại = "
          f"{status_now!r}")
    if status_now != "awaiting_login":
        note("status KHÔNG còn awaiting_login — bước upload song song (bc_113_bravo) "
             "thất bại trong cùng lô nên ca làm đi tiếp sang trạng thái khác; "
             "việc chờ + audit (bằng chứng park) vẫn do activity ghi trước khi raise")

    # A logging in must NOT unblock B's shift (pending_login_waits filters by assignee).
    sess_a2 = make_session(ctx, LEAD)
    st_a, cap_a = ctx.get(f"capture_{LEAD}", (0, {}))
    resumed_by_a = (cap_a or {}).get("resumed_runs") if isinstance(cap_a, dict) else None
    still_pending = one("SELECT status FROM human_tasks WHERE run_id=%s "
                        "AND task_type='login_required'", (run_id,))
    check("o5e", resumed_by_a == [] and still_pending == "pending",
          f"A đăng nhập lại (phiên {sess_a2}) ⇒ resumed_runs={resumed_by_a}; "
          f"việc chờ của B vẫn {still_pending!r} (không ai khác mở hộ được)")

    steps_before = sql(
        "SELECT step_id, count(*) n FROM run_steps WHERE run_id=%s GROUP BY step_id",
        (run_id,))
    sess_b = make_session(ctx, PEER)
    st_b, cap_b = ctx.get(f"capture_{PEER}", (0, {}))
    resumed_by_b = (cap_b or {}).get("resumed_runs") if isinstance(cap_b, dict) else None
    task_after = sql("SELECT status, completed_by FROM human_tasks WHERE run_id=%s "
                     "AND task_type='login_required'", (run_id,)) if run_id else []
    resolved = one("SELECT count(*) FROM audit_events WHERE run_id=%s "
                   "AND event_type='run.login_resolved'", (run_id,))
    # ``in``, not ``==``: the hook clears EVERY wait naming this person on this portal
    # (documented scope), so an earlier pass's parked run is legitimately resumed too.
    check("o5f", bool(sess_b) and run_id in (resumed_by_b or [])
          and task_after and task_after[0]["status"] == "completed"
          and int(resolved or 0) >= 1,
          f"B tự đăng nhập (phiên {sess_b}) ⇒ resumed_runs={resumed_by_b}; việc chờ "
          f"{task_after[0] if task_after else '-'}; audit run.login_resolved={resolved}")

    steps_after = wait_for(lambda: sql(
        "SELECT step_id, count(*) n FROM run_steps WHERE run_id=%s GROUP BY step_id",
        (run_id,)), timeout=60) or []
    before = {r["step_id"]: r["n"] for r in steps_before}
    after = {r["step_id"]: r["n"] for r in steps_after}
    redone = {k: (before[k], after[k]) for k in before if after.get(k, 0) > before[k]
              and k != TTOL_FETCH_STEP}
    check("o5g", not redone,
          f"bước đã xong KHÔNG chạy lại sau khi chạy tiếp (run_steps trước={before}, "
          f"sau={after}; chạy lại ngoài bước đỗ: {redone or 'không có'})")


# O-6 — danh tính dịch vụ có cấp phép

def scenario_o6(ctx: dict) -> None:
    section("O-6 · cấp phép danh tính dịch vụ theo từng tool ĐỌC")
    admin = ctx["tok"][ADMIN]
    read_server, read_tool = READ_TOOL
    write_server, write_tool = WRITE_TOOL

    status, data = api("POST", f"/workers/{WK_LEAVE}/service-grants", admin, {
        "server_key": read_server, "tool_name": read_tool,
        "accountable_sub": LEAD, "expires_in_days": 1,
        "reason": "e2e-api O-6 read tool"})
    grant_id = data.get("grant_id") if isinstance(data, dict) else None
    if grant_id:
        ctx["cleanups"].append((f"revoke service grant {grant_id}",
                                lambda: api("DELETE", f"/service-grants/{grant_id}", admin)))
    row = sql("SELECT effects, accountable_sub, granted_by, "
              "(revoked_at IS NULL AND expires_at > NOW()) AS is_live "
              "FROM worker_service_grants WHERE id=%s", (grant_id,)) if grant_id else []
    check("o6a", status in (200, 201) and bool(grant_id) and row
          and row[0]["effects"] == "read" and row[0]["is_live"]
          and row[0]["accountable_sub"] == LEAD,
          f"cấp phép tool ĐỌC {read_server}.{read_tool} cho {WK_LEAVE}: HTTP {status}, "
          f"{row[0] if row else '-'}")

    before = int(one("SELECT count(*) FROM worker_service_grants WHERE worker_id=%s "
                     "AND tool_name=%s", (WK_LEAVE, write_tool)) or 0)
    status, data = api("POST", f"/workers/{WK_LEAVE}/service-grants", admin, {
        "server_key": write_server, "tool_name": write_tool,
        "accountable_sub": LEAD, "expires_in_days": 1,
        "reason": "e2e-api O-6 write tool must be refused"})
    code, detail, _ext = problem_fields(data)
    after = int(one("SELECT count(*) FROM worker_service_grants WHERE worker_id=%s "
                    "AND tool_name=%s", (WK_LEAVE, write_tool)) or 0)
    check("o6b", status == 422 and code == "GRANT_NOT_ALLOWED" and after == before,
          f"cấp phép tool GHI {write_server}.{write_tool} ⇒ HTTP {status} {code}; "
          f"số dòng cấp phép {before} → {after} (không ghi gì)")
    note(f"lý do: {detail[:120]}")

    run_id = ctx.get("o4_run") or start_leave_run(ctx)
    inv = wait_for(lambda: sql(
        "SELECT server_key, tool_name, status, identity_kind, identity_sub "
        "FROM tool_invocations WHERE run_id=%s ORDER BY started_at", (run_id,)),
        timeout=180) if run_id else []
    named = [i for i in (inv or []) if i["identity_kind"] in ("user", "service")]
    check("o6c", bool(inv) and len(named) == len(inv)
          and all(i["identity_sub"] for i in named),
          f"audit lời gọi tool của ca làm {run_id} ghi rõ danh tính: "
          f"{[(i['tool_name'], i['identity_kind'], i['identity_sub']) for i in (inv or [])] or 'không có lời gọi'}")


# O-7 — tên đúng mô hình + quy trình phải có chủ

def scenario_o7(ctx: dict) -> None:
    section("O-7 · publish quy trình KHÔNG CHỦ bị từ chối (tiếng Việt)")
    for user in (LEAD, ADMIN):
        token = ctx["tok"][user]
        status, data = api("POST", "/workflows", token, {
            "name": "e2e-api owner gate probe", "description": "e2e-api O-7",
            "domain": "custom", "definition": {"steps": []}})
        wf_id = data.get("id") if isinstance(data, dict) else None
        if wf_id:
            ctx["cleanups"].append(
                (f"delete draft workflow {wf_id}",
                 lambda i=wf_id, t=token: api("DELETE", f"/workflows/{i}", t)))
            break
        note(f"{user} không tạo được bản nháp: HTTP {status} {str(data)[:120]}")
    else:
        check("o7a", False, "không tạo được quy trình nháp để thử cổng chủ sở hữu")
        return

    owner = one("SELECT worker_id FROM workflows WHERE id=%s", (wf_id,))
    check("o7a", owner is None,
          f"bản nháp {wf_id} chưa có nhân viên số phụ trách (worker_id={owner!r})")

    status, data = api("POST", f"/workflows/{wf_id}/publish", token)
    code, detail, _ext = problem_fields(data)
    state = one("SELECT status FROM workflows WHERE id=%s", (wf_id,))
    vietnamese = "nhân viên số" in detail
    check("o7b", 400 <= status < 500 and vietnamese and state == "draft",
          f"publish quy trình không chủ ⇒ HTTP {status} {code}; quy trình vẫn "
          f"{state!r}; câu tiếng Việt nêu rõ nguyên nhân: {vietnamese}")
    note(f"câu trả về: {detail[:150]}")

    orphans = sql("SELECT id FROM workflows WHERE status='published' AND worker_id IS NULL")
    check("o7c", not orphans,
          f"DB: published ∧ worker_id IS NULL = {len(orphans)} "
          f"{[o['id'] for o in orphans[:5]] if orphans else ''}")

    # O-7's other half is the NAME. After T-12 the claim is the strong one: the teaching
    # surface is ``/teach/*`` + ``/v2/setup/teach/*`` and the old ``/teams/*`` API doors
    # are GONE (not aliased — nothing has gone live, rules §13.1). The portal keeps
    # ``/teams/*`` only as react-router REDIRECTS so a bookmarked page URL does not die;
    # those are PAGE paths, not API paths, so they are the one allowed leftover.
    st_teach, _ = api("POST", "/teach/e2e-api-no-such-session/activate", ctx["tok"][LEAD])
    st_legacy, legacy_body = api("POST", "/teams/e2e-api-no-such-session/chat",
                                 ctx["tok"][LEAD], {"message": "ping"})
    app_tsx = Path("services/ui-v2/src/App.tsx")
    teams_routes = [ln.strip() for ln in app_tsx.read_text(encoding="utf-8").splitlines()
                    if 'path="/teams' in ln] if app_tsx.exists() else []
    redirects_only = bool(teams_routes) and all(
        ("Navigate" in ln or "LegacyRedirect" in ln) for ln in teams_routes)
    check("o7d", st_teach in (401, 403, 404, 409, 422) and st_legacy == 404 and redirects_only,
          f"tên theo mô hình: POST /teach/<id>/activate ⇒ HTTP {st_teach} (route có thật); "
          f"cửa cũ POST /teams/<id>/chat ⇒ HTTP {st_legacy} (phải 404 — router đã bỏ): "
          f"{json.dumps(legacy_body, ensure_ascii=False)[:120]}; "
          f"{len(teams_routes)} đường /teams còn lại trong portal đều là redirect: "
          f"{redirects_only}")
    note("O-7/T-12 đổi THẲNG /teams/* → /teach/* trên API (không alias); /teams/* còn lại "
         "trong portal chỉ là redirect trang cũ về /workflows/new, không phải đường API")
