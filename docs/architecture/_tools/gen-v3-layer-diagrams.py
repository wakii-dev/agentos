# Generates the 4 layered SVGs (D2, D2a, D2b, D3) in docs/architecture/v3-digital-workforce-architecture.html
# from ONE shared layout, so high-level and flow views stay consistent (same boxes, same ids A1..E7).
# Run (idempotent):  python3 -I docs/architecture/_tools/gen-v3-layer-diagrams.py
# Typography is class-driven (see the <style> block in the HTML): .zl 13/700, .bt 12/700, .bd 10.5, .chip 8/700,
# .badge-t 9.5/700, .el 10.5. Every text line here is kept <= 30 chars so it fits a 215-unit column at those sizes;
# L0 row 1 uses a 5-column grid (C5X, width 172) so lines there are kept <= 25 chars.
# Polyglot (ADR-0067) + BFF (ADR-0068) edition 2026-10-14: L0 row 2 = A6 BFF band under the 3 first-party clients
# (A1 Cowork · A2 Portal · A5 Mobile); A3/A4 keep a free vertical channel to L1 because they bypass the BFF.
import re, textwrap

P = "docs/architecture/v3-digital-workforce-architecture.html"
W, H = 1000, 1150          # D2 (no caption)
H_FLOW = 1230              # D2a/D2b/D3: room for up to 6 caption lines
CAP_Y0, CAP_LH = 1146, 14  # caption baseline + line height
COLX = [80, 310, 540, 770]
C5X = [80, 262, 444, 626, 808]   # L0 row 1: 5 clients, width 172
CW = 215
# (id, label, y0, y1, colour var)
LAYERS = [("L0", "Kênh · Trải nghiệm", 20, 186, "var(--l0)"),
          ("L1", "Ý định · Điều phối", 208, 388, "var(--l1)"),
          ("L2", "Thực thi", 410, 618, "var(--l2)"),
          ("L3", "Tích hợp", 640, 806, "var(--l3)"),
          ("L4", "Dữ liệu · Mô hình", 828, 1004, "var(--l4)")]
XBAND = (1026, 1126)
def c(i): return COLX[i]
def c5(i): return C5X[i]
# id -> (x, y, w, h, title, desc1, desc2, cls)
B = {
 # L0 row 1 — 5 kênh (w=172); row 2 — A6 BFF chỉ nằm dưới 3 kênh first-party, chừa kênh dọc cho A3/A4
 "A1": (c5(0), 36, 172, 66, "A1 · RAI Cowork", "Tauri 2 (Rust) + ext TS", "Bàn làm việc trên máy", "box-dev"),
 "A2": (c5(1), 36, 172, 66, "A2 · Portal web", "ui-v2 (TS · React)", "/workforce · /runs", "box-ext"),
 "A5": (c5(2), 36, 172, 66, "A5 · Mobile (Tauri)", "iOS · Android · TS", "duyệt · theo dõi", "box-new"),
 "A3": (c5(3), 36, 172, 66, "A3 · FPT Chat", "gửi: client có sẵn", "nhận: hoãn sau v3", "box-out"),
 "A4": (c5(4), 36, 172, 66, "A4 · Agent ngoài", "RAI · Kiro · khác", "A2A · MCP client", "box-out"),
 "A6": (c5(0), 112, 536, 64, "A6 · BFF (Node · Fastify)", "Token-handler: cookie HttpOnly · token ở server",
        "Ghép dữ liệu theo màn hình · relay SSE · không logic nghiệp vụ", "box-new"),
 "B1": (c(0), 224, CW, 66, "B1 · Guard + Redactor", "check_input / check_output", "Redact PII trước LLM", "box-gate"),
 "B2": (c(1), 224, CW, 66, "B2 · Cổng ý định (D7)", "S1–S7 · T0 kNN · T1 readout", "JobPlan · 4 chế độ · dispatch", "box-new"),
 "B3": (c(2), 224, CW, 66, "B3 · Policy Gate · HITL", "policy_dsl · delegation L0–L5", "Xem trước · Undo 30 s", "box-gate"),
 "B4": (c(3), 224, CW, 66, "B4 · Temporal RunWorkflow", "placement: server | device", "signal · child run", "box-ext"),
 "B5": (c(0), 312, CW, 60, "B5 · A2A server (D11)", "message:send/stream · tasks", "", "box-new"),
 "B6": (c(1), 312, CW, 60, "B6 · MCP tools/call", "ADR-0053 · 5 bước", "", "box-new"),
 "B7": (c(2), 312, CW, 60, "B7 · human_tasks", "signal approve · overlay", "", "box"),
 "B8": (c(3), 312, CW, 60, "B8 · SSE bus (tiến độ)", "/runs/{id}/events", "", "box"),
 "C1": (c(0), 436, CW, 66, "C1 · Worker: kỹ năng (op)", "Interpreter 12 op kind", "op xác định chỉ ở server", "box-ext"),
 "C2": (c(1), 436, CW, 66, "C2 · KB cascade + verifier", "T1 FAQ · T2 compose", "Giữ nguyên", "box"),
 "C3": (c(0), 524, CW, 62, "C3 · Browser pool (server)", "Replay cho bước server", "", "box"),
 "C4": (c(1), 524, CW, 62, "C4 · Edge Gateway (Rust)", "tokio + axum · WSS /edge", "lease Redis · dispatcher", "box-new"),
 "C5": (c(2), 436, CW, 66, "C5 · Local Runtime (Rust)", "Tauri: file · desktop UIA/AX", "KHÔNG sidecar Python", "box-new"),
 "C6": (c(3), 436, CW, 66, "C6 · Policy Enforcer", "grants · allowlist", "Trần L · overlay duyệt", "box-new"),
 "C7": (c(2), 524, CW, 62, "C7 · Trình duyệt · file", "Extension TS MV3 · CDP", "phiên user (B) / profile (A)", "box"),
 "C8": (c(3), 524, CW, 62, "C8 · Sổ tay cá nhân (D8)", "brain/*.md · sync 2 chiều", "", "box-dev"),
 "D1": (c(0), 656, CW, 62, "D1 · MCP Client Hub", "mcp.call · idempotency", "", "box-new"),
 "D2": (c(1), 656, CW, 62, "D2 · http_gateway", "1 cổng ra · SSRF guard", "", "box-ext"),
 "D3": (c(2), 656, CW, 62, "D3 · FPT Chat client", "Circuit breaker · rate limit", "", "box"),
 "D4": (c(3), 656, CW, 62, "D4 · A2A client", "Card allowlist · budget", "", "box-new"),
 "D5": (c(0), 740, 905, 50, "D5 · MCP gateway OSS → hệ thống công ty",
        "ContextForge (Py) / agentgateway (Rust) · auth Keycloak · Inside · SSC · HRM · BI · portal MBBank / ZaloPay (replay)", "", "box-out"),
 "E1": (c(0), 844, CW, 66, "E1 · PostgreSQL AgentOS", "DB mới · schema sạch", "workers · skills · runs", "box-ext"),
 "E2": (c(1), 844, CW, 66, "E2 · Object store S3", "MinIO local · FPT Cloud/AWS", "inputs/ · artifacts/ · brain/", "box-ext"),
 "E3": (c(2), 844, CW, 66, "E3 · Redis", "Lease · cache · SSE fan-out", "", "box"),
 "E4": (c(3), 844, CW, 66, "E4 · vLLM + ai/gateway", "6 tier + decision (readout)", "Không auto-failover", "box-ext"),
 "E5": (80, 932, 290, 56, "E5 · Chỉ mục KB + sổ tay", "pgvector · typed_store ns user", "", "box-ext"),
 "E6": (385, 932, 290, 56, "E6 · ToolRegistry · catalog", "kỹ năng · job_roles · phòng ban", "", "box-ext"),
 "E7": (690, 932, 295, 56, "E7 · AgentOps v2 (song song)", "ETL 1 chiều · run cũ chỉ-đọc", "", "box-out"),
}
XROWS = [("X1 · Danh tính · Chính sách", 1042, ["SSO công ty → broker", "Keycloak", "BFF cookie", "RBAC tenant_of", "L0–L5 · policy_dsl", "pack ký"]),
         ("X2 · Quan sát · Audit", 1082, ["ai_invocations", "audit agent+skill", "intent_event", "metrics", "OTel BFF→edge", "guard_event"])]
# (vi label, colour, en label) — chip width is sized for the LONGER of vi/en so the EN twin (text-only translation) fits.
CHIP = {"box-new": ("MỚI", "var(--new)", "NEW"), "box-ext": ("MỞ RỘNG", "var(--ext)", "EXTENDED"), "box-gate": ("CỔNG", "var(--err)", "GATE"),
        "box-dev": ("MÁY USER", "var(--warn)", "USER PC"), "box-out": ("NGOÀI", "var(--out)", "EXTERNAL"), "box": ("GIỮ", "var(--muted)", "KEEP")}
# sub-zone title boxes are routing obstacles (not drawn as boxes)
OBST = {"ZT1": (405, 420, 528, 436), "ZT2": (860, 420, 988, 436)}

def box(id_):
    x, y, w, h, t, d1, d2, cls = B[id_]
    label, col, en = CHIP[cls]; cw = max(len(label), len(en)) * 6.4 + 12
    s = f'<rect class="box {cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="11"/>'
    s += f'<rect class="chip-bg" x="{x + w - cw - 7:.0f}" y="{y + 5}" width="{cw:.0f}" height="12" fill="{col}" opacity=".92"/>'
    s += f'<text class="chip" x="{x + w - cw / 2 - 7:.0f}" y="{y + 13.8}" text-anchor="middle" fill="#fff">{label}</text>'
    s += f'<text class="bt" x="{x + 10}" y="{y + 31}">{t}</text>'
    if d1: s += f'<text class="bd" x="{x + 10}" y="{y + 46}">{d1}</text>'
    if d2: s += f'<text class="bd" x="{x + 10}" y="{y + 59}">{d2}</text>'
    return s

def layout():
    out = []
    for lid, lab, y0, y1, col in LAYERS:
        out.append(f'<rect x="70" y="{y0}" width="925" height="{y1 - y0}" rx="12" fill="{col}" opacity=".07"/>'
                   f'<rect x="70" y="{y0}" width="925" height="{y1 - y0}" rx="12" fill="none" stroke="{col}" stroke-opacity=".35"/>')
        out.append(f'<rect x="10" y="{y0}" width="48" height="{y1 - y0}" rx="10" fill="{col}" opacity=".16"/>'
                   f'<rect x="10" y="{y0}" width="4" height="{y1 - y0}" rx="2" fill="{col}"/>')
        out.append(f'<text class="zl" transform="translate(36 {(y0 + y1) / 2}) rotate(-90)" text-anchor="middle" fill="{col}">{lid} · {lab}</text>')
    out.append('<rect class="zone zone-sub" x="75" y="420" width="455" height="182" rx="9"/>'
               '<text class="zs" x="525" y="432" text-anchor="end">Cluster AgentOS</text>')
    out.append('<rect class="zone zone-sub" x="535" y="420" width="455" height="182" rx="9"/>'
               '<text class="zs" x="985" y="432" text-anchor="end">Máy user · RAI Cowork</text>')
    for k in B: out.append(box(k))
    y0, y1 = XBAND
    out.append(f'<rect x="70" y="{y0}" width="925" height="{y1 - y0}" rx="12" fill="var(--l4)" opacity=".06"/>'
               f'<rect x="70" y="{y0}" width="925" height="{y1 - y0}" rx="12" fill="none" stroke="var(--l4)" stroke-opacity=".35" stroke-dasharray="4 3"/>')
    out.append(f'<rect x="10" y="{y0}" width="48" height="{y1 - y0}" rx="10" fill="var(--l4)" opacity=".16"/><rect x="10" y="{y0}" width="4" height="{y1 - y0}" rx="2" fill="var(--l4)"/>'
               f'<text class="zl" transform="translate(36 {(y0 + y1) / 2}) rotate(-90)" text-anchor="middle" fill="var(--l4)">Xuyên suốt</text>')
    for lab, y, items in XROWS:
        out.append(f'<text class="bt" x="82" y="{y + 19}">{lab}</text>')
        x = 300
        for it in items:
            w = len(it) * 6.2 + 20
            out.append(f'<rect class="box" x="{x:.0f}" y="{y}" width="{w:.0f}" height="28" rx="14"/><text class="bd" x="{x + w / 2:.0f}" y="{y + 18}" text-anchor="middle">{it}</text>')
            x += w + 8
    return "\n      ".join(out)

# ---------- routing ----------
def _rect(k):
    if k in OBST: return OBST[k]
    x, y, w, h = B[k][:4]; return (x, y, x + w, y + h)
def _hits(seg, skip):
    (x1, y1), (x2, y2) = seg; xa, xb = min(x1, x2), max(x1, x2); ya, yb = min(y1, y2), max(y1, y2)
    for k in list(B) + list(OBST):
        if k in skip: continue
        bx0, by0, bx1, by1 = _rect(k)
        if xa < bx1 - 0.5 and xb > bx0 + 0.5 and ya < by1 - 0.5 and yb > by0 + 0.5: return k
    return None
def _ok(pts, skip): return all(_hits((pts[i], pts[i + 1]), skip) is None for i in range(len(pts) - 1))
def edge(k):
    x, y, w, h = B[k][:4]
    return dict(l=(x, y + h / 2), r=(x + w, y + h / 2), t=(x + w / 2, y), b=(x + w / 2, y + h), cx=x + w / 2, cy=y + h / 2, x=x, y=y, w=w, h=h)
def _layer(k):
    y = B[k][1]; return [i for i, l in enumerate(LAYERS) if l[2] <= y < l[3]][0]
def _gapy(i): return (LAYERS[i][3] + LAYERS[i + 1][2]) / 2
def _sidex(k, right):
    x, y, w, h = B[k][:4]; return x + w + 7 if right else x - 7
def route(a, b):
    A, T = edge(a), edge(b); skip = {a, b}; la, lb = _layer(a), _layer(b); cands = []
    if la == lb and abs(A['cy'] - T['cy']) < 4:
        cands.append([A['r'], T['l']] if A['cx'] < T['cx'] else [A['l'], T['r']])
    elif la == lb:
        right = T['cx'] >= A['cx']; down = T['cy'] > A['cy']
        mid = (A['y'] + A['h'] + T['y']) / 2 if down else (T['y'] + T['h'] + A['y']) / 2
        cands.append([A['b'] if down else A['t'], (A['cx'], mid), (T['cx'], mid), T['t'] if down else T['b']])
        for gx in (_sidex(a, right), _sidex(b, not right)):
            cands.append([A['r'] if right else A['l'], (gx, A['cy']), (gx, T['cy']), T['l'] if gx < T['cx'] else T['r']])
    else:
        down = la < lb
        g1 = _gapy(la) if down else _gapy(la - 1); g2 = _gapy(lb - 1) if down else _gapy(lb)
        src = A['b'] if down else A['t']; dst = T['t'] if down else T['b']
        sides_a = [(A['r'], _sidex(a, True)), (A['l'], _sidex(a, False))]
        sides_b = [(T['l'], _sidex(b, True)), (T['r'], _sidex(b, False))]  # tx right of target -> enter from right edge
        sides_b = [(T['r'], _sidex(b, True)), (T['l'], _sidex(b, False))]
        if abs(la - lb) == 1:
            cands.append([src, (src[0], g1), (dst[0], g1), dst])
            for sa, sx in sides_a:
                cands.append([sa, (sx, A['cy']), (sx, g1), (dst[0], g1), dst])
                for tb, tx in sides_b: cands.append([sa, (sx, A['cy']), (sx, g1), (tx, g1), (tx, T['cy']), tb])
            for tb, tx in sides_b: cands.append([src, (src[0], g1), (tx, g1), (tx, T['cy']), tb])
        else:
            ch = 64
            cands.append([src, (src[0], g1), (ch, g1), (ch, g2), (dst[0], g2), dst])
            for sa, sx in sides_a:
                cands.append([sa, (sx, A['cy']), (sx, g1), (ch, g1), (ch, g2), (dst[0], g2), dst])
                for tb, tx in sides_b: cands.append([sa, (sx, A['cy']), (sx, g1), (ch, g1), (ch, g2), (tx, g2), (tx, T['cy']), tb])
            for tb, tx in sides_b: cands.append([src, (src[0], g1), (ch, g1), (ch, g2), (tx, g2), (tx, T['cy']), tb])
    for cnd in cands:
        if _ok(cnd, skip): return cnd
    return cands[0]
def _d(pts, r=7):
    if len(pts) < 3: return "M" + " L".join(f"{x:g} {y:g}" for x, y in pts)
    out = [f"M{pts[0][0]:g} {pts[0][1]:g}"]
    for i in range(1, len(pts) - 1):
        (x0, y0), (x1, y1), (x2, y2) = pts[i - 1], pts[i], pts[i + 1]
        l1 = max(abs(x1 - x0), abs(y1 - y0)); l2 = max(abs(x2 - x1), abs(y2 - y1)); rr = min(r, l1 / 2, l2 / 2)
        if rr < 1: out.append(f"L{x1:g} {y1:g}"); continue
        ax = x1 - (x1 - x0) / l1 * rr; ay = y1 - (y1 - y0) / l1 * rr; bx = x1 + (x2 - x1) / l2 * rr; by = y1 + (y2 - y1) / l2 * rr
        out.append(f"L{ax:g} {ay:g} Q{x1:g} {y1:g} {bx:g} {by:g}")
    out.append(f"L{pts[-1][0]:g} {pts[-1][1]:g}")
    return " ".join(out)
_badges = []
def _free(x, y):
    return not any(bx0 - 9 < x < bx1 + 9 and by0 - 9 < y < by1 + 9 for bx0, by0, bx1, by1 in (_rect(k) for k in list(B) + list(OBST)))
def _badge(pts):
    segs = sorted([(pts[i], pts[i + 1]) for i in range(len(pts) - 1)], key=lambda sg: -abs(sg[1][0] - sg[0][0]) - abs(sg[1][1] - sg[0][1]))
    for (x1, y1), (x2, y2) in segs:
        for k in range(0, 10):
            t = 0.5 + (k + 1) // 2 * (0.12 if k % 2 else -0.12)
            if not 0.1 <= t <= 0.9: continue
            x = x1 + (x2 - x1) * t; y = y1 + (y2 - y1) * t
            for cx, cy in ((x, y), (x, y - 13), (x, y + 13), (x + 13, y), (x - 13, y), (x, y - 24), (x, y + 24), (x, y - 46), (x, y + 46)):
                if _free(cx, cy) and all((cx - bx) ** 2 + (cy - by) ** 2 >= 19 ** 2 for bx, by in _badges):
                    _badges.append((cx, cy)); return cx, cy
    (x1, y1), (x2, y2) = pts[0], pts[1]; L = max(abs(x2 - x1), abs(y2 - y1)) or 1
    x = x1 + (x2 - x1) / L * 14; y = y1 + (y2 - y1) / L * 14; _badges.append((x, y)); return x, y
def arrows(mk, lst):
    _badges.clear(); out = []
    for n, (a, b, cls) in enumerate(lst, 1):
        pts = route(a, b)
        out.append(f'<path class="edge {cls}" style="marker-end:url(#{mk})" d="{_d(pts)}"/>')
        x, y = _badge(pts)
        out.append(f'<circle class="badge" cx="{x:g}" cy="{y:g}" r="8.5"/><text class="badge-t" x="{x:g}" y="{y + 3.4:g}" text-anchor="middle">{n}</text>')
    return "\n      ".join(out)
def caption(txt):
    lines = textwrap.wrap(txt, 92)
    bottom = CAP_Y0 + CAP_LH * (len(lines) - 1) + 6   # +6 = descender room
    assert bottom <= H_FLOW, f"caption needs {bottom} > H_FLOW={H_FLOW} ({len(lines)} lines) — shorten it"
    return "".join(f'<text class="el" x="80" y="{CAP_Y0 + CAP_LH * i}">{l}</text>' for i, l in enumerate(lines))
def svg(mk, title, extra="", h=H):
    return (f'<svg viewBox="0 0 {W} {h}" role="img" aria-label="{title}">\n      <defs><marker id="{mk}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" style="fill:var(--muted)"/></marker></defs>\n      '
            + layout() + ("\n      " + extra if extra else "") + '\n    </svg>')

USE = [("A1", "A6", "msg-dev"), ("A6", "B1", ""), ("B1", "B2", ""), ("B2", "B3", ""), ("B3", "B4", ""), ("B4", "C4", "edge-new"),
       ("C4", "C5", "edge-new"), ("C5", "C7", "msg-dev"), ("C5", "E2", "msg-dev"), ("B4", "C1", ""), ("C1", "E2", ""),
       ("B8", "A6", "msg-ret"), ("A6", "A1", "msg-ret"), ("B2", "B6", ""), ("B6", "D3", "edge-out"), ("D3", "A3", "edge-out"), ("B2", "C2", "msg-ret")]
DATA = [("C7", "C5", "msg-dev"), ("C5", "E2", "msg-dev"), ("E2", "C1", ""), ("C1", "E2", ""), ("E2", "A1", "msg-ret"), ("E5", "C2", ""), ("C2", "A6", "msg-ret"),
        ("C8", "E2", "msg-dev"), ("E2", "E5", ""), ("E5", "B2", ""), ("B2", "E1", "edge-new"), ("E4", "B2", "msg-ret"), ("E4", "C1", "msg-ret"),
        ("E1", "B4", ""), ("B4", "E1", "edge-new"), ("E7", "E1", "edge-out")]
INT = [("A1", "A6", "msg-dev"), ("A5", "A6", "msg-dev"), ("A6", "B2", ""), ("B2", "E1", "edge-new"), ("C4", "C5", "edge-new"), ("C5", "C6", "edge-new"),
       ("B4", "C4", "edge-new"), ("C5", "B8", "msg-ret"), ("B3", "B6", ""), ("B6", "D1", "edge-out"), ("D1", "D5", "edge-out"),
       ("A3", "B1", "edge-out"), ("A4", "B5", "edge-out"), ("B5", "B2", ""), ("B4", "D4", ""), ("D4", "D5", "edge-out")]
USE_L = ("Luồng sử dụng golden 1: 1 chat trong Cowork → 2 BFF token-handler (cookie/bearer) → 3 guard + redact → 4 ý định → policy "
         "→ 5 tạo run Temporal → 6 dispatch bước device → 7 job xuống máy → 8 extension TS lái Chrome của user → 9 upload input + evidence "
         "→ 10 bước server → 11 report lên S3 → 12–13 SSE qua BFF về Cowork → 14 \"gửi sếp\" → 15–16 FPT Chat (gửi đi) · 17 (đứt) kb_answer")
DATA_L = ("Luồng dữ liệu: 1–2 file máy → MinIO · 3–4 worker đọc/ghi MinIO · 5 link tải (presigned, đi thẳng S3, không qua BFF) · 6–7 KB index → cascade "
          "→ BFF → Portal · 8–10 sổ tay sync → chỉ mục → Cổng ý định · 11 học intent_example · 12–13 LLM qua ai/gateway · 14–15 run ↔ PG · "
          "16 ETL v2 → v3 một chiều, idempotent, đối soát số dòng/checksum (run cũ hơn 90 ngày ở lại v2 chỉ-đọc). Mọi bước ghi X2.")
INT_L = ("Luồng tích hợp: F1 liên kết máy = 1 Cowork + 2 mobile (PKCE + keychain) → 3 BFF → Cổng ý định → 4 ghi intent_event · enroll edge_devices "
         "· F2 bước trên máy = 5 job WSS → 6 policy pack tại máy → 7 dispatch placement=device → 8 tiến độ về SSE "
         "· F3 ghi hệ thống công ty = 9 duyệt → tools/call → 10 MCP Client Hub → 11 MCP gateway OSS "
         "· F4 vào = 12 FPT Chat inbound (hoãn sau v3), 13–14 agent ngoài → A2A server → Cổng ý định · ra = 15–16 A2A client → gateway")


# ---------- §1 hierarchy diagram (same visual system) ----------
HL = [("T0", "Pháp nhân", 20, 110, "var(--l4)"), ("T1", "Khối · Phòng ban", 122, 212, "var(--l0)"), ("T2", "Bộ phận", 224, 314, "var(--l0)"),
      ("T3", "Chức danh", 326, 416, "var(--l1)"), ("T4", "Nhân viên số = Agent", 428, 530, "var(--accent)"),
      ("T5", "Quy trình", 542, 644, "var(--l2)"), ("T6", "Kỹ năng (catalog ẩn)", 656, 746, "var(--l3)")]
HB = {
 "P1": (c(0), 36, 445, 62, "FPTShop", "tenant_id từ token Keycloak · tường dữ liệu", "", "box"),
 "P2": (c(2), 36, 445, 62, "Long Châu", "pháp nhân độc lập · RBAC riêng", "", "box"),
 "K1": (c(0), 138, CW, 62, "Tài chính – Kế toán", "departments · HRM sync", "", "box-dev"),
 "K2": (c(1), 138, CW, 62, "Nhân sự", "departments · HRM sync", "", "box-dev"),
 "K3": (c(2), 138, CW, 62, "Vận hành cửa hàng", "departments · HRM sync", "", "box-dev"),
 "K4": (c(3), 138, CW, 62, "Bất kỳ phòng (cá nhân)", "nhân viên số do 1 người tạo", "", "box-dev"),
 "U1": (c(0), 240, CW, 62, "Đối soát thanh toán", "parent_slug → Tài chính", "", "box"),
 "U2": (c(1), 240, CW, 62, "C&amp;B", "parent_slug → Nhân sự", "", "box"),
 "U3": (c(2), 240, CW, 62, "Báo cáo", "parent_slug → Vận hành", "", "box"),
 "U4": (c(3), 240, CW, 62, "—", "không bắt buộc với cá nhân", "", "box"),
 "R1": (c(0), 342, CW, 62, "Kế toán đối soát", "job_roles · L mặc định L3", "", "box-new"),
 "R2": (c(1), 342, CW, 62, "Chuyên viên C&amp;B", "job_roles · L mặc định L3", "", "box-new"),
 "R3": (c(2), 342, CW, 62, "Chuyên viên BI", "job_roles · L mặc định L2", "", "box-new"),
 "R4": (c(3), 342, CW, 62, "Trợ lý cá nhân", "job_roles · L mặc định L1", "", "box-new"),
 "W1": (c(0), 444, CW, 72, "An Soát · dùng chung", "QL: Trưởng BP đối soát", "nơi làm: cluster", "box-ext"),
 "W2": (c(1), 444, CW, 72, "An Phép · dùng chung", "QL: Trưởng phòng Nhân sự", "nơi làm: cluster", "box-ext"),
 "W3": (c(2), 444, CW, 72, "An Báo · dùng chung", "QL: Trưởng BP báo cáo", "nơi làm: cluster", "box-ext"),
 "W4": (c(3), 444, CW, 72, "An Thư · cá nhân", "Chủ: người dùng tạo ra", "nơi làm: Bàn làm việc (Cowork)", "box-dev"),
 "F1": (c(0), 558, CW, 72, "Đối soát MBBank · ZaloPay", "ALEPAY · lịch hằng ngày", "bước device + server", "box-ext"),
 "F2": (c(1), 558, CW, 72, "Xin nghỉ phép", "Hỏi đáp quy định (KB)", "MCP Inside · SSC · duyệt", "box-ext"),
 "F3": (c(2), 558, CW, 72, "Báo cáo doanh thu D-1", "lịch · report → MinIO", "", "box-ext"),
 "F4": (c(3), 558, CW, 72, "Soạn email · tổng hợp Excel", "dùng sổ tay cá nhân (§8)", "file trên máy", "box-dev"),
 "S1": (c(0), 672, 905, 60, "Kỹ năng = archetype đã cấu hình, không tên người", "fetch · transform · aggregate · reconcile · report · approval · notify · mcp.call · evaluator · … (7 nhóm kỹ thuật chỉ hiện trong màn dạy việc / Admin)", "", "box-out"),
}
def hier_svg():
    out = []
    for lid, lab, y0, y1, col in HL:
        out.append(f'<rect x="70" y="{y0}" width="925" height="{y1 - y0}" rx="12" fill="{col}" opacity=".07"/>'
                   f'<rect x="70" y="{y0}" width="925" height="{y1 - y0}" rx="12" fill="none" stroke="{col}" stroke-opacity=".35"/>')
        out.append(f'<rect x="10" y="{y0}" width="48" height="{y1 - y0}" rx="10" fill="{col}" opacity=".16"/><rect x="10" y="{y0}" width="4" height="{y1 - y0}" rx="2" fill="{col}"/>')
        out.append(f'<text class="zl" transform="translate(36 {(y0 + y1) / 2}) rotate(-90)" text-anchor="middle" fill="{col}">{lab}</text>')
    saved = dict(B); B.clear(); B.update(HB)
    for k in HB: out.append(box(k))
    B.clear(); B.update(saved)
    # "thuộc về" connectors: same column, adjacent tiers
    cols = [["K1","U1","R1","W1","F1"],["K2","U2","R2","W2","F2"],["K3","U3","R3","W3","F3"],["K4","U4","R4","W4","F4"]]
    for colk in cols:
        for a, b in zip(colk, colk[1:]):
            xa, ya, wa, ha = HB[a][:4]; xb, yb = HB[b][:2]
            out.append(f'<path class="edge" style="marker-end:url(#arrH)" d="M{xa + wa / 2:g} {ya + ha:g} L{xb + wa / 2:g} {yb:g}"/>')
    for k, tgt in (("P1", "K1"), ("P1", "K2"), ("P2", "K3")):
        xa, ya, wa, ha = HB[k][:4]; xb, yb, wb, hb = HB[tgt][:4]
        out.append(f'<path class="edge msg-ret" style="marker-end:url(#arrH)" d="M{xb + wb / 2:g} {ya + ha:g} L{xb + wb / 2:g} {yb:g}"/>')
    for k in ("F1", "F2", "F3", "F4"):
        xa, ya, wa, ha = HB[k][:4]
        out.append(f'<path class="edge edge-out" style="marker-end:url(#arrH)" d="M{xa + wa / 2:g} {ya + ha:g} L{xa + wa / 2:g} 672"/>')
    out.append('<text class="el" x="80" y="762">Mũi tên liền = "thuộc về" (cây tổ chức thật, đồng bộ từ HRM / SSO Inside) · nét đứt = pháp nhân chứa phòng ban · tím = quy trình dùng kỹ năng từ catalog.</text>')
    out.append('<text class="el" x="80" y="776">Ca làm / Bước (run · step) và Bàn làm việc (edge_devices) là thuộc tính vận hành của Nhân viên số, không phải tầng tổ chức.</text>')
    return ('<svg viewBox="0 0 1000 790" role="img" aria-label="Hierarchy Digital Workforce theo layer">\n      <defs><marker id="arrH" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" style="fill:var(--muted)"/></marker></defs>\n      '
            + "\n      ".join(out) + '\n    </svg>')

def main():
    s = open(P, encoding="utf-8").read()
    h0 = s.index('    <h3>D1 · Hierarchy theo layer (cùng hệ hình với D2)</h3>') if '<h3>D1 · Hierarchy theo layer' in s else s.index('    <div class="tree">')
    h1 = s.index('    <h3>Định nghĩa và ánh xạ vào code (refactor v3)</h3>')
    s = s[:h0] + '    <h3>D1 · Hierarchy theo layer (cùng hệ hình với D2)</h3>\n    ' + hier_svg() + '\n\n' + s[h1:]
    a = s.index('    <h3>D2 · Kiến trúc tổng v3 theo 5 layer + 2 cột xuyên suốt</h3>')
    b = s.index('    <div class="legend"><span class="l-new">Xây mới</span>')
    new = ('    <h3>D2 · Kiến trúc tổng v3 theo 5 layer + 2 cột xuyên suốt</h3>\n'
           '    <p class="muted">Một bố cục duy nhất, mã thành phần A1…E7 / X1–X2 dùng chung cho D2a, D2b, D3 và các sơ đồ chi tiết D7–D11. Chip góc phải = trạng thái so với v2 (Mới · Mở rộng · Giữ · Cổng kiểm · Máy user · Ngoài AgentOS). Mới ở vòng 3: <b>A6 BFF (Node · Fastify)</b> là cửa duy nhất của 3 kênh first-party (A1 Cowork · A2 Portal · A5 Mobile) vào core — A3/A4 không đi qua BFF (webhook / A2A); <b>C4 Edge Gateway viết Rust</b>; <b>C5 Local Runtime = Tauri Rust</b> (không còn sidecar Python) điều khiển trình duyệt qua <b>extension TS</b> (C7); <b>D5 = MCP gateway OSS</b>; <b>E1 là DB mới</b> của deployment AgentOS chạy song song <b>E7 AgentOps v2</b> với đường ETL một chiều.</p>\n    '
           + svg("arrL", "Kiến trúc tổng v3 theo layer")
           + '\n\n    <h3>D2a · Luồng sử dụng (golden 1 — Đối soát MBBank từ RAI Cowork) trên cùng bố cục</h3>\n    '
           + svg("arrU", "Luồng sử dụng golden 1", arrows("arrU", USE) + "\n      " + caption(USE_L), h=H_FLOW)
           + '\n\n    <h3>D2b · Luồng dữ liệu trên cùng bố cục</h3>\n    '
           + svg("arrD", "Luồng dữ liệu", arrows("arrD", DATA) + "\n      " + caption(DATA_L), h=H_FLOW) + '\n')
    s = s[:a] + new + s[b:]
    c = s.index('    <h3>D3 · Luồng tích hợp F1–F4 trên cùng bố cục</h3>')
    c2 = s.index('    <h3>F1 · Liên kết Bàn làm việc (RAI Cowork → AgentOS)</h3>')
    s = s[:c] + ('    <h3>D3 · Luồng tích hợp F1–F4 trên cùng bố cục</h3>\n    '
                 + svg("arrI", "Luồng tích hợp F1–F4", arrows("arrI", INT) + "\n      " + caption(INT_L), h=H_FLOW)
                 + '\n    <p class="muted">Chi tiết từng bước của F1–F4 ở dưới; số trên hình = thứ tự trong chú thích.</p>\n\n') + s[c2:]
    open(P, "w", encoding="utf-8").write(s)
    import subprocess, sys
    subprocess.run([sys.executable, "-I", "docs/architecture/_tools/fit-svg-text.py", P], check=True)  # hard no-overflow guarantee
    bad = [(n, a_, b_) for n, lst in (("USE", USE), ("DATA", DATA), ("INT", INT)) for a_, b_, _ in lst if not _ok(route(a_, b_), {a_, b_})]
    print("ok", s.count("<svg"), "collisions:", bad)

if __name__ == "__main__":
    main()
