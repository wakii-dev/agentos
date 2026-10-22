#!/usr/bin/env python3
"""teach_recorded_e2e.py — teach a process with recorded steps, end to end, on kind-agentos.

Spec ``docs/specs/teach-recorded-workflow-e2e.html`` §Verification (T-11). The shape under
test is generic (rules §3.2, R-17): *a recorded download run once per row of a list, each
row in its own browser profile and account; one more recorded download in the person's
everyday profile; merge, prepare, reconcile, report, summary, FPT Chat*. Two fixture
variants prove it: ``einvoice`` (e-invoice branches ↔ BI sales) and ``warehouse`` (stock
per warehouse ↔ stock ledger), selected by ``--variant``.

| id | What it proves (spec R-n) |
|----|---------------------------|
| S  | setup: mock sites up, FPT Chat stub reset, the machine links, BI signed in once (R-20a) |
| D-1 | a chat turn sent with ``X-AgentOS-Door: cowork`` reaches the Portal subscriber ≤ 2 s (R-1) |
| T-1 | chat opens a Dạy việc session; propose ⇒ 8 top-level nodes: map(body) + one-shot device + 6 server (R-2) |
| T-2 | recordings saved + bound; deterministic hints = the 3 noise steps; the kept list is a new version (R-3) |
| T-3 | 2 typed date params + the list key as enum/iterate with an account check (R-5, R-8) |
| T-4 | test replay PASS + 5-row preview + no run row; selector break ⇒ FAIL at the right step + screenshot; re-record ⇒ PASS (R-6) |
| T-5 | the list of 3 rows typed before activation; dry run (Mode B) over every node; activation with a schedule + 3 firings (R-7, R-10, R-12) |
| R-* | runs: 3 isolated profiles, wrong account ⇒ account_mismatch, BI never asks, expected_parts=3, report = golden, run_result card, 1 FPT Chat message, no duplicate, "Tôi đã đăng nhập" seen by the other door (R-7, R-8, R-14…R-16, R-20) |
| P-* | schedule with expired sessions: notice before firing, sign-in page in the right profile, run waits then completes (R-13, R-20c) |
| Z-* | no password / captcha in DB, logs or payloads; D-17 metrics on /metrics (R-8, R-18) |

Composer (spec teach-compose-v2 R-14): the lane follows the version the product stamps on a
new session — v1 = the analysis double below; v2 (tenant flag ``teach.compose_v2`` ON) = the
person's description + sample files + scripted answers (``teach_recorded_v2``), graded on the
same business structure, element-id agnostic.

Simulated: the analysis (the T-0 fixture double, as ``device_recon`` / ``mcp_onboarding``),
the person's machine (``teach_recorded_host``: real Chromium profiles, real gateway
channel) and the web systems (``mock_sites/``). Everything else is real.

    python3 scripts/e2e/teach_recorded_e2e.py [--variant einvoice|warehouse] [--only R --only P]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, __file__.rsplit("/", 1)[0])

import device_e2e_lib as L  # noqa: E402
import device_recon_e2e as R  # noqa: E402
import e2e_teardown as T  # noqa: E402
import teach_recorded_api as A  # noqa: E402
import teach_recorded_host as H  # noqa: E402
import teach_recorded_run as RUN  # noqa: E402
import teach_recorded_steps as STEPS  # noqa: E402
import teach_recorded_teach as TEACH  # noqa: E402
from mock_sites import sites as MOCK  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
TENANT = "fptshop"
USER = os.environ.get("E2E_TREC_USER", "e2e-api-peer")  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
PASSWORD = os.environ.get("E2E_TREC_PASSWORD", "demo")  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
PORTS = {"einvoice": (18601, 18602), "warehouse": (18611, 18612)}
#: tenant_config switches the lane turns on for itself and restores afterwards (DATA, not
#: flags): FPT Chat channel on (its base URL is the in-cluster stub — values-local), the
#: verified narrative on (R-14), and a probe lead time short enough for a 3-minute firing.
LANE_CONFIG = {"integrations.fptchat_enabled": "true",
               "run_summary.narrative_enabled": "true",
               "devices.session_probe_lead_minutes": "10"}


def load_variant(name: str) -> dict:
    data = json.loads((REPO / "scripts/e2e/mock_sites/sites_config.json").read_text())
    variant = data[name]
    analysis = json.loads((REPO / variant["analysis"]).read_text(encoding="utf-8"))
    # The person's own description the double was written from — what a v2 session is
    # composed from (teach_recorded_v2); the double itself stays the v1 input + the shape.
    variant["description"] = analysis.get("_description") or ""
    for key in [k for k in analysis if k.startswith("_")]:
        analysis.pop(key)
    # The expected draft shape is DERIVED from the analysis double by the documented
    # structure rules (fails loud when the lane's rule groups do not fit it).
    variant["expect"]["draft"] = STEPS.expected_draft(analysis, data["draft_structure"],
                                                      variant["rules"])
    portal_port, report_port = PORTS[name]
    variant.update(name=name, analysis_doc=analysis,
                   portal_base=f"http://{STEPS.PORTAL_HOST}:{portal_port}",
                   report_base=f"http://{STEPS.REPORT_HOST}:{report_port}",
                   ports=(portal_port, report_port), prefix=f"e2e-trec-{name[:3]}-")
    # Point the analysis double at the mock sites (the composer copies target_url).
    for source in analysis.get("data_sources") or []:
        if source.get("access_method") == "device_recording":
            source["target_url"] = (f"{variant['portal_base']}/login" if source.get("iterate")
                                    else f"{variant['report_base']}/report")
    return variant


async def scenario_setup(ctx: dict, report: L.Report) -> None:
    L.step("S — site giả lập, stub FPT Chat, cấu hình tenant của lane, máy liên kết")
    v = ctx["variant"]
    ctx["sites"] = MOCK.build(v, REPO, portal_port=v["ports"][0], report_port=v["ports"][1])
    A.ensure_fptchat_stub(str(REPO))
    A.fptchat("/__reset", "POST")
    report.record("S-1 stub FPT Chat sẵn sàng, rỗng", A.fptchat("/__messages")["messages"] == [])
    for key, value in LANE_CONFIG.items():
        ctx["restore"][key] = A.tenant_config(TENANT, key, value)
    ctx["secrets_before"] = A.secret_hits(ctx["secrets"], since_s=1)
    rules = (f"MAP {STEPS.PORTAL_HOST} 127.0.0.1, MAP {STEPS.REPORT_HOST} 127.0.0.1")
    browser = H.BrowserHost(Path(tempfile.mkdtemp(prefix="e2e-trec-profiles-")), rules)
    await browser.start()
    ctx["browser"] = browser
    machine = L.Machine(display_name=f"{v['prefix']}may")
    machine.link(ctx["http"], ctx["token"], username=USER)
    await machine.connect()
    ctx["machine"] = machine
    report.record("S-2 máy (Cowork giả lập) liên kết + kênh lên, gói chính sách hợp lệ",
                  machine.pack is not None, f"{machine.device_id} max_level="
                  f"{(machine.pack or {}).get('max_level')}")
    runner = H.HostRunner(machine, browser)
    runner.start()
    ctx["runner"] = runner
    rep = v["report"]
    await browser.person_login("default", f"{v['report_base']}/login",
                               username=rep["account"]["code"],
                               password=rep["account"]["password"], captcha=rep["captcha"])
    jars = ctx["sites"].report.debug()["jars"]
    report.record("S-3 người dùng đã đăng nhập hệ thống báo cáo MỘT lần trong hồ sơ mặc định",
                  len(jars) == 1 and jars[0]["current"] == [rep["account"]["code"]],
                  json.dumps(jars, ensure_ascii=False)[:200])


SCENARIOS = [("S", scenario_setup), ("T", TEACH.scenario_teach), ("R", RUN.scenario_runs),
             ("U", RUN.scenario_portal),
             ("P", RUN.scenario_scheduled), ("Z", RUN.scenario_post)]


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", default="einvoice", choices=sorted(PORTS))
    parser.add_argument("--only", action="append", default=[],
                        help="R (runs), U (Portal Playwright, needs R), P (scheduled + expired sessions), Z (post-lane scan); "
                             "S and T always run")
    args = parser.parse_args()
    L._assert_sandbox()
    variant = load_variant(args.variant)
    print(f"{L.DIM}ingress {L.BASE} · user {USER} · variant {args.variant}{L.RESET}")
    report = L.Report()
    secrets = [a["password"] for a in variant["portal"]["accounts"]] + [
        variant["portal"]["captcha"], variant["report"]["account"]["password"],
        variant["report"]["captcha"]]
    ctx: dict = {"http": L._client(), "token": L.Session(USER, PASSWORD), "report": report,
                 "variant": variant, "restore": {}, "secrets": secrets, "t0": time.time(),
                 "user": USER, "password": PASSWORD, "tenant": TENANT, "repo": REPO}
    prefix = variant["prefix"]
    ctx["published"] = T.Published(ctx["http"], ctx["token"], reason=f"{prefix}lane artefact")
    swept, errors = T.retire_leftovers(ctx["http"], ctx["token"], USER, q=prefix,
                                       match=lambda name: name.startswith(prefix),
                                       reason=f"{prefix}leftover")
    print(f"{L.DIM}teardown sweep: retired {len(swept)} leftover(s){L.RESET}"
          + (f" {L.RED}errors: {errors}{L.RESET}" if errors else ""))
    chosen = [(n, f) for n, f in SCENARIOS
              if n in {"S", "T"} or not args.only or n in args.only]
    try:
        for name, scenario in chosen:
            try:
                await scenario(ctx, report)
            except Exception as exc:  # noqa: BLE001 — one scenario must not hide the rest
                report.record(f"{name} chạy tới cuối", False, f"{type(exc).__name__}: {exc}")
                if name in {"S", "T"}:
                    break
    finally:
        await teardown(ctx, report)
    print(f"\n{'─' * 70}")
    failed = report.failed
    colour = L.RED if failed else L.GREEN
    print(f"{colour}{len(report.rows) - len(failed)}/{len(report.rows)} checks passed{L.RESET}")
    for row in failed:
        print(f"  {L.RED}FAIL{L.RESET} {row.name} — {row.detail}")
    return 1 if failed else 0


async def teardown(ctx: dict, report: L.Report) -> None:
    for stream in ctx.get("streams", []):
        stream.close()
    runner = ctx.get("runner")
    if runner is not None:
        await runner.stop()
        if runner.errors:
            report.record("host giả lập không lỗi nội bộ", False, "; ".join(runner.errors)[:400])
    errors = ctx["published"].retire_all()
    report.record("teardown: mọi quy trình lane đã publish đều được thu hồi", not errors,
                  f"{len(ctx['published'].ids)} id; {errors or 'ok'}")
    for key, value in ctx["restore"].items():
        A.tenant_config(TENANT, key, value or "")
    machine = ctx.get("machine")
    if machine is not None:
        await machine.close()
        ctx["http"].patch(f"/devices/{machine.device_id}", headers=ctx["token"].headers,
                          json={"status": "revoked", "reason": f"{ctx['variant']['prefix']}xong"})
    if ctx.get("browser") is not None:
        await ctx["browser"].close()
    if ctx.get("sites") is not None:
        ctx["sites"].stop()


if __name__ == "__main__":
    _ = R  # shared helpers are reached through the teach/run modules
    sys.exit(asyncio.run(main()))
