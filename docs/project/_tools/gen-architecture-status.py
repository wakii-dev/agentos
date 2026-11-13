#!/usr/bin/env python3
"""Generate docs/project/architecture-status.html — the v3 architecture (D2) coloured
by delivery status.

The diagram is READ from docs/architecture/v3-digital-workforce-architecture.html
(never edited — that file is the architecture SoT and B's own WIP). Status lives in
STATUS below: one line per component, with the evidence it is based on. Update a
line when the state changes (same commit as the change, rules §1 step 10), then:

    python3 docs/project/_tools/gen-architecture-status.py
"""
from __future__ import annotations

import html
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[3]
SRC = ROOT / "docs/architecture/v3-digital-workforce-architecture.html"
OUT = ROOT / "docs/project/architecture-status.html"

# done = code + test + wired + E2E · partial = works for part of the scope · todo = not built
STATUS: dict[str, tuple[str, str]] = {
    # L0 — channels
    "A1": ("partial", "0.1.17: chat · form · duyệt native · PKCE · keychain · updater · liên kết máy · ghi thao tác (KB-1…KB-6 máy thật ✅); deep link rai-cowork://record (nhánh feat/v3-tax-recon-onboarding, chưa merge). Chưa: tray (T-8), ký số (T-21)"),
    "A2": ("partial", "ui-v2 vitest 580: /workforce, /workflows/new (Dạy việc), /devices, KB chat; Tím qua Cổng ý định + Dạy việc đề xuất bước máy + nút Ghi (nhánh feat/v3-tax-recon-onboarding, chưa merge). Chưa: TeachActivatePanel còn useState (TD-0583), FE vòng đời (T-32), picker skill (T-27)"),
    "A5": ("todo", "T-45"),
    "A3": ("todo", "fptchat.send chưa làm (T-16 phần sau)"),
    "A4": ("todo", "A2A/MCP vào chưa làm (T-19)"),
    "A6": ("partial", "Token-handler, cookie HttpOnly, CSRF, refresh chủ động (TD-0436 Done), vitest 138. Chưa: endpoint ghép theo màn hình (T-36)"),
    "A8": ("todo", "T-47…T-52"),
    # L1 — intent / orchestration
    "B1": ("done", "check_input/check_output mọi surface (kb_chat, teams_chat, cowork) + redact; test_guard_surfaces; lượt Portal qua S0 guard của Cổng ý định (nhánh feat/v3-tax-recon-onboarding, chưa merge)"),
    "B2": ("partial", "S0–S7 + T1 chạy, đứng trước Portal Tím + chat Cowork (nhánh feat/v3-tax-recon-onboarding, chưa merge); nhãn teach/status, golden chat 70 câu (77 test xanh). Chưa: golden ý định ≥300 + runner exit≠0 (T-15)"),
    "B3": ("partial", "Approval barrier + delegation L0–L5 + tách người xin/duyệt (TD-0465). Chưa: xem trước + Undo 30 s (T-44)"),
    "B4": ("partial", "placement=server (Golden 2) + placement=device qua edge_dispatch (KB-4 máy thật); bước máy chạy theo bản ghi (nhánh feat/v3-tax-recon-onboarding, chưa merge). Chưa: child run (T-19), Golden E2E máy (T-13)"),
    "B5": ("todo", "T-19"),
    "B6": ("todo", "/mcp chỉ có tools/list (catalog); tools/call vào chưa làm (T-19)"),
    "B7": ("done", "human_tasks + chat_confirm (plan_hash, TOCTOU, Idempotency-Key)"),
    "B8": ("done", "/runs/{id}/events + relay run_status trong /chat"),
    # L2 — execution
    "C1": ("done", "Interpreter op kế thừa v2 + activity mcp_call"),
    "C2": ("done", "KB cascade + verifier, giữ chữ tới khi kiểm xong (Golden 2 b1–b4)"),
    "C3": ("done", "agentos-worker-browser Running"),
    "C4": ("done", "WSS /edge/connect, Ed25519 challenge, seq theo máy + resume/ack, đẩy policy_pack, thu hồi ≤5 s; cargo test 82; 2 pod Running; KB-1…KB-6 máy thật ✅"),
    "C5": ("partial", "Rust trong Cowork: supervisor, journal, enforcer, file_read/replay_web/record_web; cargo test 294+18+8; KB-4/KB-5 máy thật ✅. Chưa: file_write (T-11), desktop_action (T-22)"),
    "C6": ("partial", "Enforcer deny-by-default + policy pack ký Ed25519 (devices/policy_pack.py ↔ policy.rs), từ chối level/grant/allowlist; KB-4/KB-6 máy thật ✅. Chưa: duyệt trên máy dùng chung human_tasks với Portal (T-12), 4 chế độ (T-44)"),
    "C7": ("partial", "Extension MV3 (chrome.debugger, downloads, native messaging): vitest 136 + Chrome thật 60/60 (replay 17, ghi 43); ghi cổng thuế thật KB-2 ✅. Chưa: ghi file (T-11), 2 chế độ phiên (T-43)"),
    "C8": ("todo", "T-18"),
    # L3 — integration
    "D1": ("done", "mcp_client_hub + mcp_call: policy-as-data, idempotency, SSRF qua http_gateway (Golden 2, mock MCP)"),
    "D2": ("done", "http_gateway — cổng ra duy nhất"),
    "D3": ("partial", "Client kế thừa v2, chưa kiểm lại trong v3"),
    "D4": ("todo", "T-19"),
    "D5": ("partial", "Chỉ mock Inside/SSC có hợp đồng (OQ-41: chưa có SSO/metadata thật)"),
    "D8": ("todo", "T-50"),
    # L4 — data / models
    "E1": ("partial", "Schema v3 migrate ×2 xanh; + seq máy, teach_step_recordings (nhánh feat/v3-tax-recon-onboarding, chưa merge); còn runs.workflow_version_id NULLABLE (TD-0382)"),
    "E2": ("done", "MinIO: artifact + feed cập nhật Cowork"),
    "E3": ("done", "Redis Running (cache, SSE fan-out)"),
    "E4": ("partial", "Tier LLM qua FPT Cloud trên local; prod chưa có vLLM self-host (TD-0306, OQ-40)"),
    "E5": ("partial", "pgvector KB chạy; sổ tay cá nhân chưa (T-18)"),
    "E6": ("partial", "Registry + routes_skills BE xong; catalog/embedding chưa (T-27, T-30)"),
    "E7": ("partial", "ETL idempotent chạy 2 lần; cutover theo bộ phận chưa (T-41)"),
    "E10": ("todo", "T-47"),
    # cross-cutting
    "X1": ("partial", "Keycloak + PKCE rai-cowork + RBAC + tách nhiệm vụ + policy pack ký (thiết bị). Chưa: broker SSO công ty (OQ-41)"),
    "X2": ("partial", "ai_invocations, audit_events, tool_invocations, metric agentos_*. Chưa: dashboard đủ (T-40)"),
}

# Cross-cutting pills (X1/X2 rows), by their label text.
PILLS: dict[str, str] = {
    "SSO công ty → broker": "todo", "Keycloak": "done", "BFF cookie": "partial",
    "RBAC tenant_of": "done", "L0–L5 · policy_dsl": "done", "pack ký": "done",
    "ai_invocations": "done", "audit agent+skill": "done", "intent_event": "done",
    "metrics": "partial", "OTel BFF→edge": "partial", "guard_event": "done",
}

COLOR = {"done": "#1d8a4e", "partial": "#d97706", "todo": "#94a3b8"}
LABEL = {"done": "Đã xong", "partial": "Một phần", "todo": "Chưa làm"}


def main() -> None:
    src = SRC.read_text(encoding="utf-8")
    style = re.search(r"<style[^>]*>.*?</style>", src, re.S).group(0)
    start = src.index("D2 · Kiến trúc tổng v3 theo 5 layer")
    svg = src[start:][src[start:].index("<svg"):]
    svg = svg[: svg.index("</svg>") + 6]

    seen: set[str] = set()

    def paint(match: re.Match) -> str:
        rect, rest = match.group(1), match.group(2)
        cid = re.search(r'class="bt"[^>]*>([A-Z]\d+)\s·', rest)
        if not cid or cid.group(1) not in STATUS:
            return match.group(0)
        key = cid.group(1)
        if key.startswith("X"):          # cross-cutting rows are painted below
            return match.group(0)
        seen.add(key)
        state, note = STATUS[key]
        x, y, w, h = (float(re.search(fr'{a}="([\d.]+)"', rect).group(1)) for a in ("x", "y", "width", "height"))
        c = COLOR[state]
        styled = rect.replace("/>", f' style="fill:color-mix(in srgb,{c} 16%,var(--card));stroke:{c};stroke-width:2.6"/>', 1)
        # Colour lives on the box itself (fill + stroke); a dot or strip covered
        # the chips/text of the original layout. Hover shows the evidence.
        styled = styled.replace("/>", f"><title>{html.escape(key)} — {LABEL[state]}: {html.escape(note)}</title></rect>", 1)
        badge = ""
        return styled + rest + badge

    svg = re.sub(r'(<rect class="box[^"]*"[^>]*/>)((?:(?!<rect class="box).)*?class="bt"[^>]*>[^<]*</text>)',
                 paint, svg, flags=re.S)
    # Cross-cutting rows: a label followed by pill boxes, not one box per id.
    def paint_row(svg: str, key: str, nxt: str | None) -> str:
        a = svg.index(f'>{key} · ')
        b = svg.index(f'>{nxt} · ') if nxt else svg.index("</svg>")
        c = COLOR[STATUS[key][0]]
        def pill(m: re.Match) -> str:
            label = re.sub(r"<[^>]+>", "", m.group(2)).strip()
            pc = COLOR[PILLS.get(label, STATUS[key][0])]
            return (m.group(1) + f' style="fill:color-mix(in srgb,{pc} 16%,var(--card));stroke:{pc};stroke-width:2.2"/>'
                    + m.group(2))
        body = re.sub(r'(<rect class="box[^"]*"[^>]*)/>(<text[^>]*>.*?</text>)', pill, svg[a:b], flags=re.S)
        seen.add(key)
        return svg[:a] + body + svg[b:]

    svg = paint_row(svg, "X1", "X2")
    svg = paint_row(svg, "X2", None)
    missing = sorted(set(STATUS) - seen)
    if missing:
        raise SystemExit(f"components not found in D2: {missing}")

    counts = {k: sum(1 for s, _ in STATUS.values() if s == k) for k in COLOR}
    rows = "\n".join(
        f'<tr><td><span class="dot" style="background:{COLOR[s]}"></span>{k}</td>'
        f"<td>{LABEL[s]}</td><td>{html.escape(n)}</td></tr>"
        for k, (s, n) in STATUS.items())
    legend = " ".join(
        f'<span class="lg"><span class="dot" style="background:{COLOR[k]}"></span>{LABEL[k]} · {counts[k]}</span>'
        for k in COLOR)
    OUT.write_text(f"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AgentOS v3 — Trạng thái theo kiến trúc</title>
{style}
<style>
 body{{max-width:1100px;margin:0 auto;padding:24px}}
 .lg{{display:inline-flex;align-items:center;gap:6px;margin-right:18px;font-weight:600}}
 .dot{{display:inline-block;width:12px;height:12px;border-radius:50%;margin-right:6px;vertical-align:-1px}}
 table.st{{width:100%;border-collapse:collapse;font-size:13px;margin-top:16px}}
 table.st td{{border-top:1px solid var(--line);padding:6px 8px;vertical-align:top}}
 table.st td:first-child{{white-space:nowrap;font-weight:600}}
</style></head><body>
<h1>AgentOS v3 — Trạng thái theo sơ đồ kiến trúc D2</h1>
<p>Màu mỗi ô = trạng thái giao hàng hiện tại. Rê chuột lên ô để xem bằng chứng.
Nguồn sơ đồ: <code>docs/architecture/v3-digital-workforce-architecture.html</code> (D2). Nguồn trạng thái:
<code>docs/project/_tools/gen-architecture-status.py</code> · bảng việc: <code>docs/project/tracker.md</code>.</p>
<p>{legend}</p>
{svg}
<table class="st"><tr><td>Thành phần</td><td>Trạng thái</td><td>Bằng chứng / còn thiếu</td></tr>
{rows}
</table>
</body></html>
""", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} — {counts}")


if __name__ == "__main__":
    main()
