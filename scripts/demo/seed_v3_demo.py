#!/usr/bin/env python3
"""seed_v3_demo.py — prepare the dev EKS env for the team demo.

What it prepares, and nothing else (`docs/demo/agentos-v3-local-demo.md` is the
script the demo follows; this file only makes its preconditions true):

1. **Two synthetic sample files** in ``docs/demo/samples/`` — a bank statement and
   an accounting ledger that reconcile on ``ref``, with ONE deliberate 1.000 ₫
   mismatch and ONE row missing from the ledger. They are what the "Dạy việc"
   demo drops into the chat, so the system has real columns to ground on.
2. **One demo digital employee + its roster** — created by ``finance.lead``, so
   that account OWNS it and may therefore manage the member list (a seeded
   worker has no owner, so nobody can: verified ``can_manage: false`` on
   ``wk_fs_recon`` for ``finance.lead``). The roster is what the permission demo
   shows: an assigned *người dùng*, an assigned *người duyệt*, and an account
   that is deliberately NOT on the list.
3. **A read-only precondition report** — the published "Xin nghỉ phép" process
   and at least one published FAQ, both of which arrive from the boot-time demo
   packs (``AGENTOS_SEED_DEMO_PACKS=1`` in ``infra/helm/agentos-api/values-local.yaml``),
   not from here. Reporting them keeps the demo from starting on a cluster where
   step 1 of the script cannot work.

**API ONLY, through the ingress.** Every call is an ordinary ``https://<env host>/api/...``
request (dialled through the local ingress port-forward, ``Host`` kept) with a real token
from the env's realm — no DB connection, no ``kubectl exec``, no dev-auth. A seeder that
writes straight to Postgres can create rows the API would have refused, and then the demo
"works" on data the product cannot produce (rules.md §5.8). Target, accounts and tokens
come from the ONE E2E resolver (``scripts/e2e/e2e_target.py``, set by
``scripts/lib/e2e-target.sh``); the kind sandbox it used to target was removed (GitLab #1588).

**SYNTHETIC DATA ONLY.** No customer file, no real person, no real amount. Names
are ``*Demo*``-marked so a human can tell at a glance what this script owns.

**IDEMPOTENT.** Run it as often as you like: the sample files are rewritten only
when their bytes differ, the digital employee is looked up by name before it is
created, and every roster row is checked before it is granted (the API is
idempotent too — re-posting a live assignment answers 200 instead of 201).

USAGE (the resolver env + the dial come from scripts/lib/e2e-target.sh; E2E_DIAL=public by
default = the public host directly, e2e_pf_start is then a no-op; E2E_DIAL=nginx opens the
ingress port-forward)
    bash -c '. scripts/lib/e2e-target.sh && e2e_target_init &&
             e2e_pf_start tmp/seed-demo-pf.log &&
             .venv/bin/python scripts/demo/seed_v3_demo.py [--dry-run | --check]; e2e_pf_stop'
    (no flag = seed, idempotent · --dry-run = plan only, 0 writes · --check = read-only verdict)

Exit codes: 0 everything in place · 1 cluster/auth problem · 2 a seed step failed.
"""
from __future__ import annotations

import argparse
import difflib
import json
import socket
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "e2e"))
import e2e_target as T  # noqa: E402 — the ONE target/accounts resolver (spec dev-env-eks T-5)

# ── target: the env's ingress, exactly where a browser lands ─────────────────
HOST = T.HOST
#: The socket goes to the resolver's dial (public host, or the local ingress port-forward on
#: E2E_DIAL=nginx); URLs and ``Host`` keep HOST.
PORT = T.dial_port("https")
BASE = "/api"
SAMPLES_DIR = REPO_ROOT / "docs" / "demo" / "samples"

# ── what the demo needs to exist ─────────────────────────────────────────────
#: The owner persona (its realm login comes from the resolver's accounts file). It must be
#: the one that CREATES the worker: ownership, not a permission, is what opens the member
#: list (`routes_worker_members._can_manage`).
OWNER = "finance.lead"
#: Unique display name (the roster rejects a duplicate case-insensitively, which is
#: exactly what makes "create if absent" safe to re-run).
DEMO_WORKER = "An Demo Đối Soát"
#: `visibility: tenant` so every demo account can SEE it; `OWNER` holds
#: `workers.publish` (verified via GET /auth/me) which that visibility requires.
DEMO_WORKER_VISIBILITY = "tenant"
#: (account, role) — role vocabulary is `worker_members.MEMBER_ROLES`
#: = owner | user | approver. `finance.auditor` is deliberately absent: the demo
#: needs someone who is NOT on the roster.
DEMO_ROSTER: tuple[tuple[str, str], ...] = (
    (OWNER, "user"),
    ("finance.approver", "approver"),
)
#: Published by the boot-time demo packs; the leave-request demo starts from it.
EXPECTED_WORKFLOW = "wf_leave_request"

SAMPLES: dict[str, str] = {
    # Bank statement: what the bank exports. `TX-1002` is 1.000 ₫ above the ledger
    # and `TX-1005` has no ledger row at all — the two findings the demo talks about.
    "bank-statement.csv": (
        "ref,ngay,dien_giai,so_tien\n"
        "TX-1001,2026-10-01,Thu tien ban hang ca sang,15000000\n"
        "TX-1002,2026-10-01,Thu tien ban hang ca chieu,7250000\n"
        "TX-1003,2026-10-02,Phi dich vu ngan hang,-350000\n"
        "TX-1004,2026-10-02,Thu tien ban hang ca sang,9800000\n"
        "TX-1005,2026-10-03,Hoan tien khach huy don,-1200000\n"
    ),
    # Accounting ledger: deliberately DIFFERENT column names for the date and the
    # amount, so the demo shows the system matching columns rather than relying on
    # two files that already agree.
    "accounting-ledger.csv": (
        "ref,ngay_ghi,tai_khoan,so_tien_ghi\n"
        "TX-1001,2026-10-01,1121,15000000\n"
        "TX-1002,2026-10-01,1121,7249000\n"
        "TX-1003,2026-10-02,6427,-350000\n"
        "TX-1004,2026-10-02,1121,9800000\n"
    ),
}

# ── sandbox guard: AgentOps v2 is LIVE on this machine, never a target ───────
T.assert_sandbox()

# Pin just the env's host to the resolver's dial host — the same thing
# `curl --connect-to <host>:443:127.0.0.1:<dial>` does on E2E_DIAL=nginx; on public the dial
# host IS the host (real DNS), so the pin is the identity.
_real_getaddrinfo = socket.getaddrinfo


def _pin_host_to_dial(host: str, port: Any, *a: Any, **k: Any):
    if host == HOST:
        return _real_getaddrinfo(T.DIAL_HOST, port, *a, **k)
    return _real_getaddrinfo(host, port, *a, **k)


socket.getaddrinfo = _pin_host_to_dial  # type: ignore[assignment]
_TLS = T.dial_tls()  # verified on public (Cloudflare edge); off on the forwarded nginx


# ── reporting ────────────────────────────────────────────────────────────────
_PROBLEMS: list[str] = []


def log(msg: str) -> None:
    print(f"[seed-demo] {msg}", flush=True)


def step(msg: str) -> None:
    print(f"\n[seed-demo] ── {msg} " + "─" * max(0, 56 - len(msg)), flush=True)


def ok(msg: str) -> None:
    print(f"[seed-demo]   OK      {msg}", flush=True)


def made(msg: str) -> None:
    print(f"[seed-demo]   CREATED {msg}", flush=True)


def bad(msg: str) -> None:
    _PROBLEMS.append(msg)
    print(f"[seed-demo]   FAIL    {msg}", flush=True)


def note(msg: str) -> None:
    print(f"[seed-demo]           · {msg}", flush=True)


# ── transport ────────────────────────────────────────────────────────────────

def api(method: str, path: str, token: str | None = None, body: Any = None,
        *, query: dict[str, Any] | None = None, timeout: int = 60) -> tuple[int, Any]:
    """One request through the ingress → ``(status, parsed-or-text)``.

    ``query`` is percent-encoded here and nowhere else. A caller that pasted a
    Vietnamese display name straight into the path raised
    ``UnicodeEncodeError: 'ascii' codec can't encode characters`` inside
    ``http.client`` — which this function then reported as a transport blip
    (HTTP 0) and retried three times. One encoder, applied at the only place
    that builds a request line, closes that class of bug rather than this case.

    Transport errors are retried twice: a port-forward or ingress blip is not a verdict
    about the seed. A status code — including a 4xx — is returned as-is on the first try.
    """
    import http.client

    headers = {"Content-Type": "application/json", "Host": HOST}   # route on the public name
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    target = BASE + urllib.parse.quote(path)
    if query:
        target += "?" + urllib.parse.urlencode(query)
    last: tuple[int, Any] = (0, "")
    for _attempt in (1, 2, 3):
        conn = http.client.HTTPSConnection(HOST, PORT, context=_TLS, timeout=timeout)
        try:
            conn.request(method, target, payload, headers)
            response = conn.getresponse()
            text = response.read().decode("utf-8", "replace")
            status = response.status
        except Exception as exc:  # noqa: BLE001 - transport blip, retried below
            last = (0, f"{type(exc).__name__}: {exc}")
            time.sleep(3)
            continue
        finally:
            conn.close()
        try:
            return status, json.loads(text)
        except ValueError:
            return status, text
    return last


def login(persona: str) -> str | None:
    """A real token for ``persona`` from the env's realm (``e2e_target.mint_token``)."""
    try:
        return T.mint_token(persona, timeout=40)
    except SystemExit as exc:            # the resolver fails loud; report it as a seed problem
        bad(f"đăng nhập {persona} thất bại: {exc} — kiểm E2E_PASSWORD_FILE")
        return None


def realm_login(persona: str) -> str:
    """The realm login name behind ``persona`` — what a roster row stores (``member_ref``).
    A persona the accounts file does not list keeps its own name (it cannot be on the
    roster through this script either)."""
    try:
        return T.username(persona)
    except SystemExit:
        return persona


def problem(data: Any) -> str:
    """A short, printable reason out of an RFC 9457 problem body."""
    if not isinstance(data, dict):
        return str(data)[:160]
    body = data.get("detail") if isinstance(data.get("detail"), dict) else data
    for key in ("detail", "message", "title", "code"):
        value = body.get(key)
        if isinstance(value, str) and value:
            return value[:160]
    return json.dumps(body, ensure_ascii=False)[:160]


# ── step 1 · sample files ────────────────────────────────────────────────────

def seed_samples(*, apply: bool) -> None:
    step("File mẫu tổng hợp → docs/demo/samples/")
    for name, content in SAMPLES.items():
        path = SAMPLES_DIR / name
        rel = path.relative_to(REPO_ROOT)
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == content:
            ok(f"{rel} đã đúng nội dung ({len(content.splitlines()) - 1} dòng dữ liệu)")
            continue
        if current is not None:
            # Say WHAT differs. A silent overwrite of a file someone edited by hand
            # during a demo rehearsal is the kind of help nobody asked for.
            diff = list(difflib.unified_diff(current.splitlines(), content.splitlines(),
                                             "hiện có", "sẽ ghi", lineterm="", n=0))
            note(f"{rel} khác nội dung chuẩn: " + " | ".join(diff[2:8]))
        if not apply:
            made(f"{rel} (dry-run: chưa ghi)")
            continue
        SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        made(f"{rel} ({len(content.encode())} B)")


# ── step 2 · the demo digital employee + its roster ─────────────────────────

def find_worker(token: str, display_name: str) -> dict | None:
    """The worker with exactly this display name, or ``None``.

    ``q`` is a substring search, so the exact match is re-checked here: a future
    ``An Demo Đối Soát (cũ)`` must not be mistaken for this one.
    """
    status, data = api("GET", "/workers", token, query={"q": display_name, "limit": 200})
    if status != 200 or not isinstance(data, dict):
        bad(f"GET /workers trả HTTP {status}: {problem(data)}")
        return None
    for row in data.get("items") or []:
        if str(row.get("display_name") or "").strip().lower() == display_name.lower():
            return row
    return None


def ensure_worker(token: str, *, apply: bool) -> str | None:
    step(f"Nhân viên số demo “{DEMO_WORKER}” (chủ: {OWNER})")
    existing = find_worker(token, DEMO_WORKER)
    if existing:
        worker_id = str(existing.get("worker_id") or "")
        ok(f"đã có: {worker_id} · visibility={existing.get('visibility')}")
        return worker_id
    if not apply:
        made(f"{DEMO_WORKER} (dry-run: chưa tạo)")
        return None
    status, data = api("POST", "/workers", token,
                       {"display_name": DEMO_WORKER, "visibility": DEMO_WORKER_VISIBILITY})
    if status != 201 or not isinstance(data, dict):
        bad(f"POST /workers trả HTTP {status}: {problem(data)}")
        return None
    worker_id = str(data.get("worker_id") or "")
    made(f"{DEMO_WORKER} → {worker_id} (visibility={DEMO_WORKER_VISIBILITY})")
    return worker_id


def ensure_roster(token: str, worker_id: str, *, apply: bool) -> None:
    step("Người được giao (demo phân quyền)")
    status, data = api("GET", f"/workers/{worker_id}/members", token)
    if status != 200 or not isinstance(data, dict):
        bad(f"GET /workers/{worker_id}/members trả HTTP {status}: {problem(data)}")
        return
    if not data.get("can_manage"):
        bad(f"{OWNER} không sửa được danh sách của {worker_id} (can_manage=false) — "
            f"nhân viên số này không do {OWNER} tạo?")
        return
    live = {(str(m.get("member_kind")), str(m.get("member_ref")), str(m.get("role")))
            for m in data.get("members") or [] if not m.get("revoked_at")}
    for persona, role in DEMO_ROSTER:
        member_ref = realm_login(persona)
        if ("user", member_ref, role) in live:
            ok(f"{member_ref} đã được giao vai trò '{role}'")
            continue
        if not apply:
            made(f"{member_ref} → '{role}' (dry-run: chưa giao)")
            continue
        st, body = api("POST", f"/workers/{worker_id}/members", token,
                       {"member_kind": "user", "member_ref": member_ref, "role": role})
        if st not in (200, 201):
            bad(f"POST members {member_ref}/{role} trả HTTP {st}: {problem(body)}")
            continue
        # 201 = a new row, 200 = the API found the live row and changed nothing.
        (made if st == 201 else ok)(f"{member_ref} → '{role}' (HTTP {st})")


def verify_roster(token: str, worker_id: str) -> None:
    """Read the roster back through the API — the demo screen reads the same door."""
    status, data = api("GET", f"/workers/{worker_id}/members", token)
    if status != 200 or not isinstance(data, dict):
        bad(f"đọc lại roster trả HTTP {status}: {problem(data)}")
        return
    rows = [m for m in data.get("members") or [] if not m.get("revoked_at")]
    shown = " · ".join(f"{m.get('member_ref')}={m.get('role')}" for m in rows)
    want = len(DEMO_ROSTER)
    if len(rows) == want and data.get("has_roster"):
        ok(f"roster sống = {len(rows)}/{want}: {shown}")
    else:
        bad(f"roster sống = {len(rows)}, cần {want} (has_roster={data.get('has_roster')}): {shown}")
    if any(str(m.get("member_ref")) == realm_login("finance.auditor") for m in rows):
        bad("finance.auditor LẠI có trong roster — vế âm của demo phân quyền mất")
    else:
        ok("finance.auditor KHÔNG có trong roster (đúng — dùng làm vế âm khi demo)")


# ── step 3 · preconditions this script does not own ─────────────────────────

def check_preconditions(token: str) -> None:
    step("Tiền đề do boot seed (chỉ ĐỌC, script này không tạo)")
    status, data = api("GET", "/workflows", token, query={"limit": 200})
    items = data.get("items") if isinstance(data, dict) else None
    if status != 200 or items is None:
        bad(f"GET /workflows trả HTTP {status}: {problem(data)}")
    else:
        row = next((w for w in items if str(w.get("id")) == EXPECTED_WORKFLOW), None)
        if row and str(row.get("status")) == "published":
            ok(f"quy trình “{row.get('name')}” ({EXPECTED_WORKFLOW}) đã published "
               f"· {row.get('step_count')} bước")
        else:
            bad(f"{EXPECTED_WORKFLOW} chưa published ({row}) — cụm thiếu "
                f"AGENTOS_SEED_DEMO_PACKS=1? deploy lại api bằng --helm")

    status, data = api("GET", "/kb/faq", token, query={"status": "published"})
    faq = data.get("faq") if isinstance(data, dict) else None
    if status != 200 or faq is None:
        bad(f"GET /kb/faq trả HTTP {status}: {problem(data)}")
    elif len(faq) >= 1:
        ok(f"kho văn bản có {len(faq)} FAQ đã xuất bản (câu hỏi quy định có căn cứ)")
    else:
        bad("chưa có FAQ nào xuất bản — màn “Hỏi đáp quy định” sẽ từ chối trả lời")


# ── main ─────────────────────────────────────────────────────────────────────

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true",
                        help="in kế hoạch, KHÔNG ghi gì (file lẫn API)")
    parser.add_argument("--check", action="store_true",
                        help="chỉ đọc + kết luận (không ghi, không tạo)")
    args = parser.parse_args(argv)
    apply = not (args.dry_run or args.check)
    mode = "check" if args.check else ("dry-run" if args.dry_run else "apply")

    log(f"đích: {T.ORIGIN}{BASE} (dev EKS, dial {T.DIAL_MODE} {T.DIAL_HOST}:{PORT}) · chế độ: {mode}")

    status, data = api("GET", "/healthz", timeout=20)
    if status != 200 or (isinstance(data, dict) and data.get("status") != "ok"):
        log(f"✗ ingress không khoẻ (HTTP {status}: {str(data)[:120]})")
        log(f"  dial {T.DIAL_MODE}: nginx cần port-forward ingress (e2e_pf_start) → xem USAGE")
        log("  cụm chưa dựng? → bash infra/helm/bootstrap/install-all.sh")
        return 1
    ok("ingress /api/healthz = ok")

    token = login(OWNER)
    if not token:
        return 1
    ok(f"đăng nhập thật qua realm của môi trường: {OWNER} (token không in ra)")

    if not args.check:
        seed_samples(apply=apply)
    worker_id = (find_worker(token, DEMO_WORKER) or {}).get("worker_id") if args.check \
        else ensure_worker(token, apply=apply)
    if args.check and not worker_id:
        bad(f"chưa có nhân viên số “{DEMO_WORKER}” — chạy script này không kèm --check")
    if worker_id:
        worker_id = str(worker_id)
        if not args.check:
            ensure_roster(token, worker_id, apply=apply)
        verify_roster(token, worker_id)
    check_preconditions(token)

    print()
    if _PROBLEMS:
        log(f"✗ {len(_PROBLEMS)} việc chưa đạt:")
        for line in _PROBLEMS:
            log(f"    - {line}")
        return 2
    if apply:
        log("✓ sẵn sàng demo — xem docs/demo/agentos-v3-local-demo.md")
    else:
        log(f"✓ {mode}: không ghi gì, mọi thứ kiểm được đều đạt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
