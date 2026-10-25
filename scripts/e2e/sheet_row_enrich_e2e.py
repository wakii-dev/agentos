#!/usr/bin/env python3
"""sheet_row_enrich_e2e.py — "read each row's page, write the numbers into a copy", end to end.

Spec ``docs/specs/cowork-sheet-row-enrich.html`` Stage 3 (O1). Everything goes through the
ingress of the kind cluster ``agentos`` (real Keycloak login, no dev auth): the Cowork door
(``POST /api/uploads`` with ``conversation_id`` → ``POST /api/chat`` attachment turn → plan
→ confirm → ``POST /api/devices/site-grants`` → the same confirm), the real planner, the
real Temporal worker (input-fed map, collect, report ``update_by_key``), the real
``edge_jobs`` outbox, the real gateway channel and presigned MinIO PUT/GET.

Simulated: the person's machine — ``device_e2e_lib.Machine`` (real Ed25519 link, policy
pack verified + enforced: level rule ``device_e2e_policy``, origin/folder rule
``sheet_row_enrich_lib.web_denial`` = ``web_scope.rs``) driving ``teach_recorded_host``,
which replays every step in a REAL Chromium (``navigate ${url}`` + ``capture_page``,
logged out). And one synthetic web site (``mock_sites/posts.py``, SR-2/SR-3/SR-4).

| id | What it proves |
|----|----------------|
| SR-1 | the sample file + its 3 REAL public links (B authorised): preview → plan (3 rows, ``Link``, www.facebook.com) → confirm asks for the site, starts nothing → grant → same confirm starts ONE run → 3 pages captured logged out → copy: numbers, notes, stamp; nothing else touched |
| SR-2 | 200 synthetic rows: 1 page without data + 1 link on another host (never navigated) ⇒ ``partially_failed``, exact summary, copy = mock data, timing |
| SR-3 | safety: no grant ⇒ the plan asks + nothing runs; a grant revoked while jobs wait ⇒ the host refuses them ``allowlist_miss``; after the revoke the next turn asks again |
| SR-4 | 12 rows (R-6/R-9): a duplicate link read once; 3 consecutive blocked pages ⇒ the breaker stops, the rest ``paused_after_failures`` (never dispatched); jobs paced; pages healed ⇒ the retry chip sent twice at once starts ONE run over the failed rows on the previous copy ⇒ final copy has every row |
| SR-5 | a synthetic sheet (Link · Tiêu đề · Lượt xem · Lượt thích · Bình luận · Chia sẻ) + 3 REAL public TikTok videos (B authorised): plan (3 rows, www.tiktok.com, reader ``tiktok-video``) → grant → run logged out → copy: int counts (or kept + note), the site-rounded likes in the ~ format + note, titles = escaped non-empty strings, Link untouched, diff ``new`` a string for the title |

    python3 scripts/e2e/sheet_row_enrich_e2e.py [--only SR-1 --only SR-2 ...]
"""
from __future__ import annotations

import argparse
import asyncio
import glob
import os
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path

sys.path.insert(0, __file__.rsplit("/", 1)[0])

import device_e2e_lib as L  # noqa: E402
import sheet_row_enrich_lib as X  # noqa: E402
import sheet_row_enrich_scenarios as S  # noqa: E402
import sheet_row_enrich_sr4 as SR4  # noqa: E402
import sheet_row_enrich_sr5 as SR5  # noqa: E402
import teach_recorded_host as H  # noqa: E402
from mock_sites import posts as POSTS  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
USER = os.environ.get("E2E_SRE_USER", "finance.lead")  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
PASSWORD = os.environ.get("E2E_SRE_PASSWORD", "demo")  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
CHROMIUM = os.environ.get("E2E_CHROMIUM_EXECUTABLE", "")  # guardrail-ignore: standalone E2E CLI, local browser build override — TD-0366
POSTS_PORT = 18743
PREFIX = "e2e-sre-"
OTHER_HOST = "other.example.test"
#: Every origin a scenario grants — revoked before and after the lane.
LANE_ORIGINS = (S.FB_ORIGIN, S.POSTS_ORIGIN, SR5.TT_ORIGIN)


def chromium_executable() -> str | None:
    """``$E2E_CHROMIUM_EXECUTABLE``, else the newest cached headless shell (the Python
    Playwright here may pin a build that is not downloaded — stage-1A note)."""
    if CHROMIUM:
        return CHROMIUM
    found = sorted(glob.glob(os.path.expanduser(
        "~/Library/Caches/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/"
        "chrome-headless-shell")))
    return found[-1] if found else None


async def setup(ctx: dict, report: L.Report) -> None:
    L.step("S — đăng nhập, site giả lập, máy liên kết + thư mục tải về, Chromium thật")
    http, s = ctx["http"], ctx["token"]
    for origin in LANE_ORIGINS:
        X.revoke_origin(http, s, origin)
    report.record("S-1 không còn quyền đọc trang nào của lane (bắt đầu sạch)",
                  not [g for g in X.grants(http, s)
                       if g["origin"] in LANE_ORIGINS])
    site = POSTS.PostsSite(port=POSTS_PORT, hosts=(POSTS.HOST, OTHER_HOST)).start()
    ctx["site"] = site
    folder = Path(tempfile.mkdtemp(prefix="e2e-sre-downloads-"))
    ctx["folder"] = folder
    machine = L.Machine(display_name=f"{PREFIX}may")
    machine.link(http, s, username=USER,
                 requested_caps=["file.write", "record_web", "replay_web"])
    put = http.put(f"/devices/{machine.device_id}/grants", headers=s.headers,
                   json={"grants": [{"root": str(folder), "mode": "read_write"}]})
    report.record("S-2 máy liên kết (khoá Ed25519 thật) + thư mục tải về đọc-ghi",
                  put.status_code == 200, f"{machine.device_id} grants={put.status_code}")
    X.install_web_scope(machine, ctx["denials"])
    await machine.connect()
    ctx["machine"] = machine
    pack = machine.pack or {}
    report.record("S-3 gói chính sách ký hợp lệ: ghi tệp được, thư mục có trong gói",
                  (pack.get("approval") or {}).get("write_effects") == "grant"
                  and any(g.get("root") == str(folder) for g in pack.get("grants") or []),
                  f"write_effects={(pack.get('approval') or {}).get('write_effects')} "
                  f"read_origins={X.read_origins(pack)}")
    rules = site.host_rules()
    browser = H.BrowserHost(Path(tempfile.mkdtemp(prefix="e2e-sre-profiles-")), rules,
                            executable_path=chromium_executable(), ignore_https_errors=True)
    await browser.start()
    ctx["browser"] = browser
    runner = H.HostRunner(machine, browser)
    runner.start()
    ctx["runner"] = runner


SCENARIOS = [("SR-1", S.scenario_sample), ("SR-2", S.scenario_many), ("SR-3", S.scenario_safety),
             ("SR-4", SR4.scenario_retry), ("SR-5", SR5.scenario_tiktok)]


async def teardown(ctx: dict, report: L.Report) -> None:
    runner = ctx.get("runner")
    if runner is not None:
        await runner.stop()
        if runner.errors:
            report.record("host giả lập không lỗi nội bộ", False, "; ".join(runner.errors)[:400])
    http, s = ctx["http"], ctx["token"]
    for origin in LANE_ORIGINS:
        try:
            X.revoke_origin(http, s, origin)
        except Exception as exc:  # noqa: BLE001 — teardown reports, never hides the lane result
            print(f"{L.RED}teardown: revoke {origin} failed: {exc}{L.RESET}")
    machine = ctx.get("machine")
    if machine is not None:
        await machine.close()
        http.patch(f"/devices/{machine.device_id}", headers=s.headers,
                   json={"status": "revoked", "reason": f"{PREFIX}xong"})
    if ctx.get("browser") is not None:
        await ctx["browser"].close()
    if ctx.get("site") is not None:
        ctx["site"].stop()
    for key in ("folder", "workdir"):
        if ctx.get(key):
            shutil.rmtree(ctx[key], ignore_errors=True)


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", action="append", default=[],
                        choices=[n for n, _ in SCENARIOS], help="scenario(s) to run")
    args = parser.parse_args()
    L._assert_sandbox()
    print(f"{L.DIM}ingress {L.BASE} · user {USER} · run {uuid.uuid4().hex[:6]}{L.RESET}")
    report = L.Report()
    ctx: dict = {"http": L._client(), "token": L.Session(USER, PASSWORD), "report": report,
                 "denials": [], "repo": REPO, "workdir": Path(tempfile.mkdtemp(prefix=PREFIX)),
                 "numbers": {}, "t0": time.time()}
    chosen = [(n, f) for n, f in SCENARIOS if not args.only or n in args.only]
    try:
        await setup(ctx, report)
        for name, scenario in chosen:
            try:
                await scenario(ctx, report)
            except Exception as exc:  # noqa: BLE001 — one scenario must not hide the rest
                report.record(f"{name} chạy tới cuối", False, f"{type(exc).__name__}: {exc}")
    except Exception as exc:  # noqa: BLE001 — setup failure is a red check, then teardown
        report.record("S chạy tới cuối", False, f"{type(exc).__name__}: {exc}")
    finally:
        await teardown(ctx, report)
    S.print_numbers(ctx)
    print(f"\n{'─' * 70}")
    failed = report.failed
    colour = L.RED if failed else L.GREEN
    print(f"{colour}{len(report.rows) - len(failed)}/{len(report.rows)} checks passed{L.RESET}")
    for row in failed:
        print(f"  {L.RED}FAIL{L.RESET} {row.name} — {row.detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
