#!/usr/bin/env python3
"""v3-teach-byot O-3 … O-7 end to end, THROUGH THE INGRESS.

WHAT THIS PROVES (spec ``docs/specs/v3-teach-byot.html`` §Requirements):

  O-3  a digital worker with an assigned roster is runnable ONLY by the people assigned
       to it — a tenant peer who holds ``runs.trigger`` is refused at ``POST /runs``, is
       not offered the process as an intent label, and is refused at the chat-confirm door.
  O-4  an L3+ step goes to the worker's ASSIGNED approver: the ticket is in that person's
       inbox only, and another holder of the approver ROLE is 403.
  O-5  BYOT — a shift uses the login session of THE PERSON IT RUNS FOR. A's session is
       never borrowed by B's shift: it parks (``awaiting_login`` + a "Cần đăng nhập …"
       task for B) and B's own login resumes it from the step it stopped on.
  O-6  a service identity is LICENSED per read tool; a write tool can never be licensed;
       every tool call records which identity it used.
  O-7  publishing a process with no owning digital worker is refused in Vietnamese, and
       no published row is left ownerless.

WHY THROUGH THE INGRESS (rules.md §5.8): a TestClient or a local uvicorn bypasses the
ingress rewrite, the real Keycloak auth, the SSE plumbing, Temporal and the mock MCP
servers — each of which carries part of these outcomes. Every assertion prints one
``[id] PASS|FAIL …`` line; the script exits non-zero if any failed.

USAGE   python scripts/e2e/teach_byot_e2e.py [--only o3|o4|o5|o6|o7] [--keep]

REQUIRES a bootstrapped kind-agentos cluster with ``./scripts/deploy-fast.sh api worker``
run AFTER the last code change (a pod keeps its old image until restarted — testing
before that is a false pass), the read-back DSN in ``~/.agentos/v3-local-dsn``
(``kubectl port-forward … 5435:5432``), and realm ``agentos`` seed users plus the three
``e2e-api-*`` probe accounts below. Everything created here is named ``e2e-api-*`` so it
cannot collide with the UI/device E2E agents on the same cluster, and ``cleanup()``
undoes it even after a failure.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import ssl
import sys
import time
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

# ── target ───────────────────────────────────────────────────────────────────
# Host + accounts from the ONE resolver (e2e_target; kind defaults). This lane reads the
# kind DB through DSN_FILE, so scripts/e2e-local.sh runs it on kind only.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import e2e_target as T  # noqa: E402

HOST = T.HOST
PORT = T.PORT
BASE = "/api"
DSN_FILE = Path.home() / ".agentos" / "v3-local-dsn"

# Sandbox guard: AgentOps v2 is LIVE on this machine and must never be a target.
if "agentops" in (os.environ.get("E2E_HOST") or HOST):  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
    sys.exit("refusing to run against an agentops (v2) target")

# ── principals (realm agentos; roles verified via GET /auth/me) ──────────────
LEAD = T.username("finance.lead")          # finance.tax_lead + finance.operator → runs.trigger
PEER = "e2e-api-peer"            # finance.tax_lead  → runs.trigger, NOT on the roster
APPROVER = T.username("finance.approver")  # finance.approver  → the ASSIGNED approver (O-4)
APPROVER2 = "e2e-api-approver"   # finance.approver  → must be refused (O-4)
ADMIN = "e2e-api-admin"          # platform.admin    → grants roster + licences

# ── fixtures already in the cluster (verified by SQL, not assumed) ───────────
TENANT = "fptshop"
WK_RECON = "wk_fs_recon"              # "An Đối Soát" — the O-3 subject
WF_RECON = "wf_8ef4f5b32949"          # one of its published processes
WK_LEAVE = "wk_hr_leave_v1"           # "An Phép" — Golden 2, has an approval step
WF_LEAVE = "wf_leave_request"
WF_LEAVE_LABEL = "workflow:wf_leave_request"
WK_TTOL = "wk_fs_recon"               # owns the recording-replay process (O-5)
WF_TTOL = "wf_dca5c4387790"           # LienNTK13_DS_TTOL_L4
TTOL_FETCH_STEP = "report_frt_portal"  # its browser-recording fetch skill == worker id
PORTAL = "report_frt"                 # source_system of that portal
PORTAL_URL = "https://report.frt.vn/"
READ_TOOL = ("inside", "leave_balance")    # effects=read  → licensable
WRITE_TOOL = ("ssc", "ticket_create")      # effects=write → never licensable

sys.path.insert(0, str(Path(__file__).resolve().parent))
# Run as a script this module is ``__main__``; the scenarios import it by NAME, which
# would load a SECOND copy with its own ``_FAILED`` — so failures recorded by a scenario
# were invisible to the summary and the exit code (observed: 3 FAIL lines, "PASS" verdict,
# exit 0). Registering this object under the imported name keeps ONE tally.
sys.modules.setdefault("teach_byot_e2e", sys.modules[__name__])

_FAILED: list[str] = []
_ONLY: str | None = None


# ── reporting ────────────────────────────────────────────────────────────────

def _p(line: str) -> None:
    print(line, flush=True)


def check(gid: str, ok: bool, msg: str) -> bool:
    _p(f"[{gid}] {'PASS' if ok else 'FAIL'} {msg}")
    if not ok:
        _FAILED.append(gid)
    return ok


def note(msg: str) -> None:
    _p(f"      · {msg}")


def section(title: str) -> None:
    _p(f"\n── {title} " + "─" * max(0, 68 - len(title)))


# ── transport: HTTPS to the ingress, exactly like `curl --resolve` ───────────
# Self-signed cert for agentos.test ⇒ verification off, name pinned to the loopback the
# kind node publishes 8443 on. Same hop the browser takes (ingress rewrite + auth + SSE).
_real_getaddrinfo = socket.getaddrinfo


def _pin_host_to_loopback(host: str, port: Any, *a: Any, **k: Any):
    if host == HOST:
        return _real_getaddrinfo("127.0.0.1", port, *a, **k)
    return _real_getaddrinfo(host, port, *a, **k)


socket.getaddrinfo = _pin_host_to_loopback  # type: ignore[assignment]
_TLS = ssl._create_unverified_context()  # noqa: S323 - self-signed local ingress


def api(method: str, path: str, token: str | None = None, body: Any = None,
        *, timeout: int = 60, headers: dict[str, str] | None = None,
        raw: bool = False) -> tuple[int, Any]:
    """One request through the ingress → ``(status, parsed-or-text)``; retries transport."""
    import http.client

    hdrs = {"Content-Type": "application/json"}
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    hdrs.update(headers or {})
    payload = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    last: tuple[int, Any] = (0, "")
    for attempt in (1, 2, 3):
        conn = http.client.HTTPSConnection(HOST, PORT, context=_TLS, timeout=timeout)
        try:
            conn.request(method, BASE + path, payload, hdrs)
            resp = conn.getresponse()
            text = resp.read().decode("utf-8", "replace")
            status = resp.status
        except Exception as exc:  # transport blip — not a verdict about the product
            last = (0, f"{type(exc).__name__}: {exc}")
            time.sleep(3)
            continue
        finally:
            conn.close()
        if raw:
            return status, text
        try:
            return status, json.loads(text)
        except ValueError:
            return status, text
    return last


def login(user: str) -> str:
    """Token for ``user``. Fatal if unobtainable: an anonymous run proves nothing."""
    status, data = api("POST", "/auth/login",
                       body=T.account(user)._asdict(), timeout=40)
    token = (data or {}).get("access_token") if isinstance(data, dict) else None
    if not token:
        sys.exit(f"[fatal] login failed for {user} (status={status})")
    return str(token)


# ── read-back: the DB is the evidence, never the API's own story ─────────────

def sql(query: str, params: tuple = ()) -> list[dict]:  # noqa: D401
    import psycopg

    dsn = DSN_FILE.read_text(encoding="utf-8").strip()
    with psycopg.connect(dsn, connect_timeout=15) as conn, conn.cursor() as cur:
        cur.execute(query, params)
        cols = [c.name for c in (cur.description or [])]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


def one(query: str, params: tuple = ()) -> Any:
    rows = sql(query, params)
    if not rows:
        return None
    return next(iter(rows[0].values()))


def problem_fields(data: Any) -> tuple[str, str, dict]:
    """``(code, detail, extensions)`` of an RFC 9457 problem, tolerant of the legacy
    ``{"detail": {...}}`` wrapper FastAPI puts around HTTPException."""
    if not isinstance(data, dict):
        return "", str(data), {}
    body = data
    inner = data.get("detail")
    if isinstance(inner, dict):
        body = {**inner, **{k: v for k, v in data.items() if k != "detail"}}
    code = str(body.get("code") or body.get("error") or "")
    detail = body.get("detail") if isinstance(body.get("detail"), str) else ""
    detail = detail or str(body.get("message") or body.get("title") or "")
    # RFC 9457 §3.1: extension members are TOP-LEVEL keys (``error_handlers.build_problem_dict``
    # serialises ``AppException.extensions`` that way); an ``extensions`` object is kept only
    # as a tolerated legacy shape. Reading only the nested object missed every reason code.
    ext = dict(body.get("extensions")) if isinstance(body.get("extensions"), dict) else {}
    for key in ("reason", "worker_id"):
        if key in body and key not in ext:
            ext[key] = body[key]
    return code, detail, ext


def wait_for(fn: Callable[[], Any], *, timeout: float, every: float = 2.0) -> Any:
    """Poll ``fn`` until truthy; value or None (the caller turns that into PASS/FAIL)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(every)
    return None


# ── chat (SSE): the Cowork door, parsed the same way golden2-leave.sh does ───

def chat_cards(token: str, conversation_id: str, message: dict,
               *, timeout: int = 180) -> tuple[int, list[dict], str]:
    """One chat turn → ``(status, cards, raw)``; cards are ``data-chat_card`` in order."""
    status, text = api("POST", "/chat", token,
                       {"surface": "cowork", "conversation_id": conversation_id,
                        "message": message},
                       timeout=timeout, raw=True,
                       headers={"Idempotency-Key": f"e2e-api-{uuid.uuid4().hex[:12]}"})
    cards: list[dict] = []
    for line in (text or "").splitlines():
        if not line.startswith("data: ") or "[DONE]" in line:
            continue
        try:
            frame = json.loads(line[6:])
        except ValueError:
            continue
        if frame.get("type") == "data-chat_card":
            cards.append(frame.get("data") or {})
    return status, cards, text or ""


def card(cards: list[dict], kind: str) -> dict | None:
    return next((c for c in cards if c.get("card") == kind), None)


def next_tuesday() -> str:
    """What "thứ 3 tuần sau" means, computed here so the assertion does not grade the
    server against itself."""
    from zoneinfo import ZoneInfo
    from datetime import datetime

    today: date = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    monday_next = today + timedelta(days=7 - today.weekday())
    return (monday_next + timedelta(days=1)).isoformat()


# runner

def _scenarios() -> dict[str, Callable[[dict], None]]:
    """The five groups, imported late so the harness module has no import cycle with
    the scenarios that consume its helpers."""
    import teach_byot_scenarios as sc

    return {"o3": sc.scenario_o3, "o4": sc.scenario_o4, "o5": sc.scenario_o5,
            "o6": sc.scenario_o6, "o7": sc.scenario_o7}


def cleanup(ctx: dict) -> None:
    """Undo every artifact this run created, newest first. Runs even after a failure: a
    left-behind roster row would change what the NEXT run (and golden2-leave.sh) sees.

    Each undo is VERIFIED by its HTTP status — a silent transport failure during a pod
    rollout once left a live licence behind, reported only as "dirty cluster".
    """
    section("dọn dẹp (revoke roster · cấp phép · phiên · nháp)")
    errors = 0
    for label, undo in reversed(ctx["cleanups"]):
        for attempt in (1, 2, 3):
            try:
                status, _ = undo()
            except Exception as exc:  # noqa: BLE001 - report, keep undoing the rest
                status, _ = 0, None
                note(f"dọn '{label}' lỗi: {type(exc).__name__}: {exc}")
            if 200 <= int(status or 0) < 300:
                break
            if attempt < 3:
                time.sleep(4)
        else:
            errors += 1
            note(f"dọn '{label}' KHÔNG thành công (HTTP {status}) — cần dọn tay")
    left_members = one("SELECT count(*) FROM worker_members WHERE revoked_at IS NULL "
                       "AND worker_id IN (%s, %s)", (WK_RECON, WK_LEAVE))
    left_grants = one("SELECT count(*) FROM worker_service_grants "
                      "WHERE revoked_at IS NULL AND granted_by=%s", (ADMIN,))
    check("clean", int(left_members or 0) == 0 and int(left_grants or 0) == 0 and errors == 0,
          f"không còn roster sống ({left_members}) hay cấp phép sống ({left_grants}) "
          f"của agent này; lỗi khi dọn = {errors}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    scenarios = _scenarios()
    parser.add_argument("--only", choices=sorted(scenarios), help="run one group")
    parser.add_argument("--keep", action="store_true", help="skip cleanup")
    args = parser.parse_args()

    _p(f"=== v3-teach-byot E2E · O-3…O-7 · {time.strftime('%F %T')} "
       f"· https://{HOST}:{PORT}{BASE} ===")
    status, health = api("GET", "/healthz", timeout=30)
    if not (isinstance(health, dict) and health.get("status") == "ok"):
        return int(bool(sys.stderr.write(
            f"[fatal] ingress not healthy (HTTP {status}: {health}) — "
            "run ./scripts/deploy-fast.sh first\n"))) or 1
    if not DSN_FILE.exists():
        sys.stderr.write(f"[fatal] missing {DSN_FILE} (port-forward 5435 + DSN file)\n")
        return 1

    ctx: dict = {"tok": {u: login(u) for u in (LEAD, PEER, APPROVER, APPROVER2, ADMIN)},
                 "cleanups": []}
    note("đăng nhập thật qua Keycloak cho 5 tài khoản (token không bao giờ in ra)")

    try:
        for name, fn in scenarios.items():
            if args.only and name != args.only:
                continue
            try:
                fn(ctx)
            except Exception as exc:  # noqa: BLE001 - one group must not hide the rest
                import traceback
                check(name, False, f"nhóm {name} vỡ: {type(exc).__name__}: {exc}")
                traceback.print_exc()
    finally:
        if not args.keep:
            cleanup(ctx)

    section("kết quả")
    if _FAILED:
        _p(f"FAIL — {len(_FAILED)} mục: {', '.join(_FAILED)}")
        return 1
    _p("PASS — tất cả mục đã kiểm đều đạt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
