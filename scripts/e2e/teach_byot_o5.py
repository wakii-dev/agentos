"""O-5 of the teach_byot E2E on dev EKS — a shift uses the login of THE PERSON IT RUNS FOR.

Restored from the kind lane (``git show f1b96217^:scripts/e2e/teach_byot_scenarios.py``,
``scenario_o5``) on a fixture the lane OWNS (GitLab #1601). The kind lane borrowed a taught
CI process replaying a real company portal; here every piece is built through the product's
canonical doors, against the lane's own in-cluster portal (``teach_byot_portal`` /
``mock_sites/byot_portal.py``):

1. A (``LEAD``) opens a login session on that portal — ``POST /sessions/start`` + ``/capture``.
2. A teaches the fetch by RECORDING it on the server browser — ``POST /skills/{skill}/
   recordings/start`` with ``session_ref`` = A's session (bind-on-capture: the session is
   bound to the fetch skill), then ``…/stop`` (the recording row, ``session_ref`` = A's).
3. The lane's process has ONE step: that skill, a ``fetch`` op ``source=recording``,
   ``access_method=browser_recording`` on the recording id — the exact shape a taught
   process carries (``session_requirements.browser_recording_worker_ids``).
4. B (``PEER``, on the worker's roster) runs it. The replay's session read names B
   (``on_behalf_of``); the session is A's ⇒ the vault refuses ⇒ the shift PARKS
   (``awaiting_login`` + "Cần đăng nhập …" task for B), never borrowing A's login.
5. A logging in again resumes nothing; B logging in resumes B's shift.

Split from ``teach_byot_scenarios.py`` (500-LOC budget); helpers come from
``teach_byot_e2e`` (ONE transport, ONE SQL door, ONE reporter).
"""
from __future__ import annotations

import time
from datetime import date, timedelta
from urllib.parse import urlsplit

import device_e2e_lib as L
import e2e_teardown as TD
import teach_byot_portal as PORTAL
from teach_byot_e2e import (
    LEAD,
    PEER,
    api,
    check,
    grant_member,
    lit,
    note,
    one,
    publish_fixture_workflow,
    rows,
    wait_for,
)

#: The lane's browser-recording fetch skill. Its id is also the identity the login session
#: is bound to (``session_worker_binding.worker_id`` — one value, two roles, see
#: ``routes_recording.recording_start``); reused run to run, never accumulated.
FETCH_SKILL = "e2e_byot_portal_fetch"
FETCH_OP = "op_fetch_e2e_byot_portal"


def _user(ctx: dict, persona: str) -> str:
    return ctx["s"][persona].username


def make_session(ctx: dict, persona: str) -> tuple[str | None, int, dict]:
    """``persona`` logs in to the lane portal and the login is captured through the session
    API (``POST /sessions/start`` + ``/capture``) → ``(session_id, capture HTTP, body)``.

    The cookies are a REAL sign-in on the portal (``teach_byot_portal.login``), sent as a
    Playwright ``storage_state`` (cookies with a unix-epoch ``expires`` ⇒ ``expires_at``). Real because the
    run-start gate probes the recording's session in a browser before any step runs (the
    probe follows the portal's bounce to ``/login`` for a stale cookie ⇒ 409
    ``SESSION_NOT_READY``); O-5 is about WHOSE live session a shift may read."""
    target = PORTAL.work_url(*_period())
    status, data = api(ctx, "POST", "/sessions/start", persona, {
        "name": f"e2e-api-byot {_user(ctx, persona)}", "source_system": PORTAL.SOURCE_SYSTEM,
        "target_url": target, "success_pattern": PORTAL.CONFIG["work_path"]})
    sid = data.get("session_id") if isinstance(data, dict) else None
    if not sid:
        note(f"không tạo được phiên cho {persona}: HTTP {status} {str(data)[:200]}")
        return None, status, {}
    ctx["cleanups"].append((f"revoke session {sid} ({persona})",
                            lambda: api(ctx, "POST", f"/sessions/{sid}/revoke", persona)))
    host, expires = urlsplit(PORTAL.BASE_URL).hostname, int(time.time()) + 6 * 3600
    signed_in = PORTAL.login()
    # The portal's cookie jar of THIS login: whose browser state a later replay carried
    # is read back from the portal's own download log (``portal_downloads``).
    ctx.setdefault("o5_jar", {})[sid] = signed_in.get("mock_jar")
    cookies = [{"name": k, "value": v, "domain": host, "path": "/", "expires": expires,
                "httpOnly": True, "secure": False, "sameSite": "Lax"}
               for k, v in signed_in.items()]
    # The body's ``cookies`` IS the stored blob: a storage_state OBJECT (a bare cookie list
    # is stored too, but decodes to nothing — ``session_vault.decode_session_blob``).
    st_cap, cap = api(ctx, "POST", f"/sessions/{sid}/capture", persona,
                      {"cookies": {"cookies": cookies, "origins": []}}, timeout=120)
    return sid, st_cap, cap if isinstance(cap, dict) else {}


def _period() -> tuple[str, str]:
    end = date.today().replace(day=1) - timedelta(days=1)
    return end.replace(day=1).isoformat(), end.isoformat()


def record_fetch(ctx: dict, session_id: str) -> str | None:
    """A teaches the fetch: a SERVER browser recording opened with A's session
    (``session_ref``) on the portal's work page, stopped → the saved recording id."""
    status, out = api(ctx, "POST", f"/skills/{FETCH_SKILL}/recordings/start", LEAD, {
        "target_url": PORTAL.work_url(*_period()), "session_ref": session_id}, timeout=180)
    rec_id = out.get("recording_id") if isinstance(out, dict) else None
    if not rec_id:
        note(f"không bắt đầu ghi được: HTTP {status} {str(out)[:240]}")
        return None
    ctx["cleanups"].append((f"discard recording {rec_id}", lambda: api(
        ctx, "POST", f"/skills/{FETCH_SKILL}/recordings/{rec_id}/discard", LEAD)))
    time.sleep(2)  # let the recorder capture the landed page before it is stopped
    status, out = api(ctx, "POST", f"/skills/{FETCH_SKILL}/recordings/{rec_id}/stop", LEAD,
                      timeout=180)
    if status != 200:
        note(f"dừng ghi lỗi: HTTP {status} {str(out)[:240]}")
        return None
    note(f"bản ghi {rec_id}: v{out.get('version')} · {out.get('step_count')} bước · "
         f"trạng thái {out.get('status')}")
    # The recording browser is driven over a live WebSocket screencast in the Portal; the
    # lane has no person at that screen, so the download CLICK is added through the Step
    # Editor's save door (``PUT …/recordings/{id}``, ``recording_update``) in the exact
    # shape ``recording_engine._on_download`` records (trigger selectors merged in).
    status, got = api(ctx, "GET", f"/skills/{FETCH_SKILL}/recordings/{rec_id}", LEAD)
    steps = list(got.get("recorded_steps") or []) if isinstance(got, dict) else []
    steps.append({
        "seq": len(steps), "action": "download", "value": None, "tags": [],
        "selectors": [{"strategy": "css", "value": "#download-file"}],
        "filename_pattern": "byot-*.csv", "sensitive": False, "dynamic": False,
        "page_index": 0, "timeout_seconds": 30,
        "description_auto": "Tải xuống tệp báo cáo"})
    status, out = api(ctx, "PUT", f"/skills/{FETCH_SKILL}/recordings/{rec_id}", LEAD,
                      {"recorded_steps": steps, "effect": "read"})
    if status != 200 or (isinstance(out, dict) and out.get("copy_on_write")):
        note(f"không lưu được bước tải: HTTP {status} {str(out)[:240]}")
        return None
    return rec_id


def test_replay(ctx: dict, rec_id: str) -> dict:
    """A's own test replay of the taught recording (``POST …/test-run`` + poll) → result."""
    status, out = api(ctx, "POST", f"/skills/{FETCH_SKILL}/recordings/{rec_id}/test-run",
                      LEAD, {"dynamic_params": {}})
    inv = out.get("invocation_id") if isinstance(out, dict) else None
    if not inv:
        return {"status": f"HTTP {status}", "error": str(out)[:200]}

    def done() -> dict | None:
        _s, res = api(ctx, "GET", f"/skills/{FETCH_SKILL}/recordings/{rec_id}/test-run/"
                                  f"status?invocation_id={inv}", LEAD)
        return res if isinstance(res, dict) and res.get("status") in ("success", "failed") \
            else None
    return wait_for(done, timeout=240, every=3) or {"status": "timeout"}


def portal_downloads() -> list[dict]:
    """Every download the portal served since the lane's reset, with the jar it went to."""
    return [{"jar": j["jar"], **d} for j in PORTAL.debug()["jars"] for d in j["downloads"]]


def fetch_definition(name: str, recording_id: str) -> dict:
    """One step: the taught browser-recording fetch (the shape a teach activation writes)."""
    return {"steps": [{
        "id": FETCH_SKILL, "type": "ai_generated", "title": f"{name} — tải báo cáo cổng BYOT",
        "inputs": {},
        "config": {"skill_spec": {
            "skill_id": FETCH_SKILL, "skill_type": "fetch", "version": 1,
            "name": "Tải báo cáo từ cổng BYOT (giả lập)",
            "mission": "Tải báo cáo từ cổng BYOT giả lập của lane E2E.",
            "inputs": [], "outputs": [{"name": f"{FETCH_SKILL}_data", "type": "table"}],
            "acceptance_criteria": [],
            "code_gen": {"escape_hatch": False, "custom_python": None},
            "operations": [{"id": FETCH_OP, "kind": "fetch", "params": {
                "source": "recording", "access_method": "browser_recording",
                "recording_id": recording_id}}]}}}]}


def _settle_run(ctx: dict, run_id: str) -> tuple[int, object]:
    """Cancel ``run_id`` unless already settled (a parked shift outlives the lane and
    would be resumed by the NEXT pass's capture otherwise)."""
    if not TD.cancel_live_run(ctx["http"], ctx["s"][PEER], run_id):
        return 200, "cancelled"
    now = one(f"SELECT status FROM runs WHERE run_id={lit(run_id)}")
    return (200, f"already {now}") if now in TD.TERMINAL_RUN else (500, now)


def sweep(ctx: dict) -> None:
    """Undo what a CRASHED earlier pass left: its recordings of the lane skill (each holds
    a session binding), its live sessions on the lane portal (a live session of A would
    still be bound to the skill) and its runs still parked on that portal (B's next login
    would otherwise resume them)."""
    for r in rows(f"SELECT id FROM skill_recordings WHERE skill_id={lit(FETCH_SKILL)} "
                  f"AND tenant_id={lit(ctx['tenant'])}"):
        api(ctx, "POST", f"/skills/{FETCH_SKILL}/recordings/{r['id']}/discard", LEAD)
    by_user = {_user(ctx, p): p for p in (LEAD, PEER)}
    for s in rows("SELECT key, actor FROM sessions WHERE source_system="
                  f"{lit(PORTAL.SOURCE_SYSTEM)} AND coalesce(revoked, false) = false"):
        if s["actor"] in by_user:
            api(ctx, "POST", f"/sessions/{s['key']}/revoke", by_user[s["actor"]])
    for r in rows("SELECT DISTINCT run_id FROM human_tasks WHERE task_type='login_required' "
                  f"AND status='pending' AND source_system={lit(PORTAL.SOURCE_SYSTEM)}"):
        _settle_run(ctx, r["run_id"])


def scenario_o5(ctx: dict) -> None:
    L.step("O-5 · BYOT — ca làm của B không dùng phiên của A; đỗ chờ B đăng nhập, rồi chạy tiếp")
    why = PORTAL.ensure()
    if not check("o5p", not why, f"cổng giả lập của lane {PORTAL.BASE_URL} sẵn sàng "
                                 f"({why or 'nguồn ' + PORTAL.source_sha()[:12]})"):
        return
    PORTAL.control("reset")
    sweep(ctx)

    sess_a, st_a0, _ = make_session(ctx, LEAD)
    rec_id = record_fetch(ctx, sess_a) if sess_a else None
    owner = rows(f"SELECT actor, source_system, coalesce(revoked, false) AS revoked "
                 f"FROM sessions WHERE key={lit(sess_a)}") if sess_a else []
    bound = [r["worker_id"] for r in rows(
        f"SELECT worker_id FROM session_worker_binding WHERE session_key={lit(sess_a)}")] \
        if sess_a else []
    rec = rows(f"SELECT session_ref, target_url, recorded_by FROM skill_recordings "
               f"WHERE id={lit(rec_id)}") if rec_id else []
    check("o5a", bool(owner) and owner[0]["actor"] == _user(ctx, LEAD)
          and owner[0]["source_system"] == PORTAL.SOURCE_SYSTEM and FETCH_SKILL in bound
          and bool(rec) and rec[0]["session_ref"] == sess_a
          and str(rec[0]["target_url"]).startswith(PORTAL.BASE_URL),
          f"A={_user(ctx, LEAD)} có phiên {sess_a} (capture HTTP {st_a0}) trên "
          f"{PORTAL.SOURCE_SYSTEM}, gắn vào {bound}; bản ghi server {rec_id} "
          f"{rec[0] if rec else '-'}")
    if not (sess_a and rec_id):
        return
    result = test_replay(ctx, rec_id)
    jar_a = ctx["o5_jar"].get(sess_a)
    check("o5t", result.get("status") == "success" and bool(result.get("downloads"))
          and any(d["jar"] == jar_a for d in portal_downloads()),
          f"A chạy thử bản ghi ⇒ {result.get('status')}, tải {len(result.get('downloads') or [])}"
          f" tệp, cổng ghi nhận tải bằng phiên của A: {portal_downloads()} "
          f"{result.get('error') or ''}")

    wf = publish_fixture_workflow(ctx, ctx["worker_id"], "O-5",
                                  definition=fetch_definition("O-5", rec_id))
    # O-5 is about WHOSE SESSION, not the roster: B must be allowed to run the process
    # (O-3's rule), or the run stops at the permission gate before any session is read.
    note(f"quy trình {wf}; giao {_user(ctx, PEER)} làm 'user' của {ctx['worker_id']} "
         f"({grant_member(ctx, ctx['worker_id'], PEER, 'user')})")
    status, data = api(ctx, "POST", "/runs", PEER, {"workflow_id": wf, "inputs": {}})
    run_id = data.get("run_id") if isinstance(data, dict) else None
    check("o5b", status in (200, 201) and bool(run_id),
          f"B={_user(ctx, PEER)} chạy {wf} (bước phát lại bản ghi vào cổng của A): "
          f"HTTP {status}, run={run_id} {'' if run_id else str(data)[:200]}")
    if not run_id:
        return
    ctx["cleanups"].append((f"cancel parked run {run_id}", lambda: _settle_run(ctx, run_id)))

    task = wait_for(lambda: rows(
        "SELECT id, assignee, status, source_system, title, step_id FROM human_tasks "
        f"WHERE run_id={lit(run_id)} AND task_type='login_required'"), timeout=240)
    row = task[0] if task else None
    check("o5c", bool(row) and row["assignee"] == _user(ctx, PEER)
          and row["status"] == "pending" and row["source_system"] == PORTAL.SOURCE_SYSTEM
          and "Cần đăng nhập" in str(row["title"]) and row["step_id"] == FETCH_SKILL,
          f"hộp việc của B có việc chờ đăng nhập: {row or 'không có sau 240s'}")
    parked = one(f"SELECT count(*) FROM audit_events WHERE run_id={lit(run_id)} "
                 "AND event_type='run.awaiting_login'")
    status_now = one(f"SELECT status FROM runs WHERE run_id={lit(run_id)}")
    check("o5d", int(parked or 0) >= 1 and status_now == "awaiting_login",
          f"audit run.awaiting_login = {parked} dòng; runs.status = {status_now!r}")
    if not row:
        return

    # A logging in must NOT unblock B's shift (pending_login_waits filters by assignee).
    sess_a2, _st, cap_a = make_session(ctx, LEAD)
    still = one(f"SELECT status FROM human_tasks WHERE id={lit(row['id'])}")
    check("o5e", cap_a.get("resumed_runs") == [] and still == "pending",
          f"A đăng nhập lại (phiên {sess_a2}) ⇒ resumed_runs={cap_a.get('resumed_runs')}; "
          f"việc chờ của B vẫn {still!r}")

    sess_b, _st, cap_b = make_session(ctx, PEER)
    resumed = cap_b.get("resumed_runs") or []
    after = rows(f"SELECT status, completed_by FROM human_tasks WHERE id={lit(row['id'])}")
    resolved = one(f"SELECT count(*) FROM audit_events WHERE run_id={lit(run_id)} "
                   "AND event_type='run.login_resolved'")
    # ``in``, not ``==``: the hook clears EVERY wait naming this person on this portal.
    check("o5f", bool(sess_b) and run_id in resumed and bool(after)
          and after[0]["status"] == "completed" and int(resolved or 0) >= 1,
          f"B tự đăng nhập (phiên {sess_b}) ⇒ resumed_runs={resumed}; việc chờ "
          f"{after[0] if after else '-'}; audit run.login_resolved={resolved}")
    if run_id not in resumed:
        return

    # …and the shift CONTINUES from the parked step with B's OWN login (spec O-5 "đăng nhập
    # xong chạy tiếp"): no second wait for B, the replay downloads through B's session
    # (B's cookie jar on the portal, never A's), the run finishes.
    def settled() -> str | None:
        again = one("SELECT count(*) FROM human_tasks WHERE task_type='login_required' "
                    f"AND status='pending' AND run_id={lit(run_id)}")
        state = one(f"SELECT status FROM runs WHERE run_id={lit(run_id)}")
        return state if (int(again or 0) or state in TD.TERMINAL_RUN) else None
    final = wait_for(settled, timeout=240, every=3)
    waits = int(one("SELECT count(*) FROM human_tasks WHERE task_type='login_required' "
                    f"AND run_id={lit(run_id)}") or 0)
    jar_b = ctx["o5_jar"].get(sess_b)
    by_b = [d for d in portal_downloads() if d["jar"] == jar_b]
    check("o5g", final == "succeeded" and waits == 1 and bool(by_b),
          f"sau khi B đăng nhập, ca làm {run_id} ⇒ {final or 'chưa xong sau 240s'}; số lần đỗ "
          f"chờ đăng nhập = {waits} (phải 1); cổng ghi nhận tải bằng phiên của B: "
          f"{by_b or 'không'} (#490)")
