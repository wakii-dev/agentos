# Generates the 4 layered SVGs (D2, D2a, D2b, D3) — D0/D1 live in gen-v3-overview.py in docs/architecture/v3-digital-workforce-architecture.html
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
LAYERS = [("L0", "Kênh · Trải nghiệm", 20, 192, "var(--l0)"),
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
 "A6": (c5(0), 120, 536, 64, "A6 · BFF (Node · Fastify)", "Token-handler: cookie HttpOnly · token ở server",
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
def _dseg(px, py, a, b):
    (x1, y1), (x2, y2) = a, b; dx, dy = x2 - x1, y2 - y1; L2 = dx * dx + dy * dy
    t = 0 if L2 == 0 else max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / L2))
    return ((px - (x1 + t * dx)) ** 2 + (py - (y1 + t * dy)) ** 2) ** 0.5
def _clear_of_paths(x, y, others, r=12):
    return all(_dseg(x, y, sg[0], sg[1]) >= r for pts in others for sg in zip(pts, pts[1:]))
def _badge(pts, others):
    """badge sits ON its own path, ≥ 12 u from every other arrow and ≥ 19 u from other badges, never inside a box"""
    segs = sorted([(pts[i], pts[i + 1]) for i in range(len(pts) - 1)], key=lambda sg: -abs(sg[1][0] - sg[0][0]) - abs(sg[1][1] - sg[0][1]))
    for strict in (True, False):
        for (x1, y1), (x2, y2) in segs:
            for k in range(0, 14):
                t = 0.5 + (k + 1) // 2 * (0.07 if k % 2 else -0.07)
                if not 0.06 <= t <= 0.94: continue
                x = x1 + (x2 - x1) * t; y = y1 + (y2 - y1) * t
                if _free(x, y) and all((x - bx) ** 2 + (y - by) ** 2 >= 19 ** 2 for bx, by in _badges) and (not strict or _clear_of_paths(x, y, others)):
                    _badges.append((x, y)); return x, y
    # short line (e.g. the 18 u gap A-row ↔ A6): sit beside the midpoint of the first segment, never inside a box
    (x1, y1), (x2, y2) = pts[0], pts[1]; mx, my = (x1 + x2) / 2, (y1 + y2) / 2; vert = abs(x2 - x1) < abs(y2 - y1)
    for dx, dy in ((16, 0), (-16, 0)) if vert else ((0, -16), (0, 16)):
        x, y = mx + dx, my + dy
        if not any(bx0 < x < bx1 and by0 < y < by1 for bx0, by0, bx1, by1 in (_rect(k) for k in B)) and all((x - bx) ** 2 + (y - by) ** 2 >= 19 ** 2 for bx, by in _badges):
            _badges.append((x, y)); return x, y
    L = max(abs(x2 - x1), abs(y2 - y1)) or 1
    x = x1 + (x2 - x1) / L * 14; y = y1 + (y2 - y1) / L * 14; _badges.append((x, y)); return x, y
def arrows(mk, lst):
    _badges.clear(); paths = [route(a, b) for a, b, _ in lst]; out = []
    for (a, b, cls), pts in zip(lst, paths):          # 1) every line first …
        out.append(f'<path class="edge {cls}" style="marker-end:url(#{mk})" d="{_d(pts)}"/>')
    for n, pts in enumerate(paths, 1):                 # 2) … then every badge on top, away from the other lines
        x, y = _badge(pts, [q for q in paths if q is not pts])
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
    s = open(P, encoding="utf-8").read(); old_vi = s
    # D1 (hierarchy) and D0 (one-page overview) are owned by gen-v3-overview.py (vi + en, wide horizontal label band);
    # hier_svg() below is kept only as the legacy reference and is NOT written any more.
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
    s = insert_tables(s, "vi")
    open(P, "w", encoding="utf-8").write(s)
    import subprocess, sys
    subprocess.run([sys.executable, "-I", "docs/architecture/_tools/fit-svg-text.py", P], check=True)  # hard no-overflow guarantee
    project_en(old_vi, open(P, encoding="utf-8").read())
    bad = [(n, a_, b_) for n, lst in (("USE", USE), ("DATA", DATA), ("INT", INT)) for a_, b_, _ in lst if not _ok(route(a_, b_), {a_, b_})]
    print("ok", s.count("<svg"), "collisions:", bad)


# ---------- description tables (vi + en) under D2 / D2a / D2b / D3, and EN projection of the 4 generated SVGs ----------
LANG = "vi"
def T(vi, en): return vi if LANG == "vi" else en
P_EN = "docs/architecture/v3-digital-workforce-architecture.en.html"
STATUS = {"box-new": ("mới", "new"), "box-ext": ("mở rộng", "extended"), "box-gate": ("cổng kiểm", "gate"), "box-dev": ("máy user", "user PC"), "box-out": ("ngoài AgentOS", "external"), "box": ("giữ", "kept")}
# id -> (vi role, en role, code home)   — code home: existing path (kept/extended) or "mới: <path đề xuất trong SDD>"
COMP = {
 "A1": ("Bàn làm việc trên máy user: chat, chip gợi ý, duyệt hiệu ứng ghi (overlay native), Sổ tay; PKCE + keychain", "The user's desktop workstation: chat, suggestion chips, native approval overlay, Notebook; PKCE + keychain", "mới · apps/cowork/ (Tauri 2 Rust + WebView ui-v2)"),
 "A2": ("Portal web cho quản trị và vận hành: /workforce · /workflows · /runs · /inbox · /devices", "Web portal for admin and operations: /workforce · /workflows · /runs · /inbox · /devices", "services/ui-v2/ (mở rộng)"),
 "A5": ("Mobile cùng cây ui-v2: duyệt, theo dõi run, đọc sổ tay; không có runtime trên máy", "Mobile from the same ui-v2 tree: approve, track runs, read the notebook; no local runtime", "mới · apps/cowork/ target iOS/Android"),
 "A3": ("Kênh gửi đi tới nhân viên/sếp qua FPT Chat; chiều vào (webhook) hoãn sau v3", "Outbound channel to staff/managers on FPT Chat; inbound webhook deferred past v3", "services/integrations/fptchat/ (giữ)"),
 "A4": ("Agent/IDE bên ngoài (RAI, Kiro, Claude…) gọi AgentOS qua A2A hoặc MCP tools/call, không qua BFF", "External agents/IDEs (RAI, Kiro, Claude…) calling AgentOS via A2A or MCP tools/call, bypassing the BFF", "—"),
 "A6": ("Token-handler cho 3 kênh first-party: cookie HttpOnly, token ở server, ghép dữ liệu theo màn hình, relay SSE; không logic nghiệp vụ", "Token handler for the 3 first-party channels: HttpOnly cookie, tokens stay server-side, screen-level composition, SSE relay; no business logic", "mới · services/bff/ (Node · Fastify · openid-client) — ADR-0068"),
 "B1": ("Guard vào/ra theo policy-as-data, fail-closed; redact PII trước mọi LLM", "Input/output guard driven by policy-as-data, fail-closed; PII redaction before every LLM", "services/runtime/ai/guard/ · ai/redactor.py (giữ)"),
 "B2": ("Một cửa cho mọi bề mặt: S1 ngữ cảnh → S2 kNN lọc RBAC → S3 T1 readout → S4 JobPlan → S5 policy gate → S6 dispatch → S7 học", "One door for every surface: S1 context → S2 RBAC-filtered kNN → S3 T1 readout → S4 JobPlan → S5 policy gate → S6 dispatch → S7 learning", "mới · services/runtime/ai/intent/ — ADR-0064"),
 "B3": ("Cổng chính sách + HITL: delegation L0–L5, 4 chế độ làm việc dưới trần policy, xem trước + plan_hash, Undo 30 s", "Policy gate + HITL: delegation L0–L5, 4 working modes under the policy cap, preview + plan_hash, 30 s Undo", "services/runtime/policy_dsl.py · agents/delegation_hint.py (mở rộng)"),
 "B4": ("Executor duy nhất: frontier DAG, placement server | device, signal approve / edge_job_update, child run, ghim workflow_version", "The single executor: frontier DAG, placement server | device, approve / edge_job_update signals, child runs, pinned workflow_version", "services/runtime/workflow.py (mở rộng)"),
 "B5": ("A2A server: agent-card JWS per worker, message:send/stream, task = run, tường tenant", "A2A server: JWS agent card per worker, message:send/stream, task = run, tenant wall", "mới · services/api/routes_a2a.py · runtime/a2a/ — ADR-0062"),
 "B6": ("MCP server tools/call theo ADR-0053 (5 bước), TokenVerifier Keycloak, xác nhận ràng buộc plan_hash", "MCP server tools/call per ADR-0053 (5 steps), Keycloak TokenVerifier, confirmation bound to plan_hash", "services/api/routes_mcp.py (mở rộng) · mcp_auth.py (mới) — ADR-0060"),
 "B7": ("Một inbox cho mọi việc cần người: approval · issue · edge_resolution · upgrade_proposal · tool_confirm", "One inbox for everything that needs a human: approval · issue · edge_resolution · upgrade_proposal · tool_confirm", "services/runtime/migrations/human_tasks.py (giữ)"),
 "B8": ("Tiến độ run/bước tới mọi kênh qua Redis fan-out; thẻ chat typed", "Run/step progress to every channel via Redis fan-out; typed chat cards", "services/api/sse_bus_redis.py (giữ)"),
 "C1": ("Worker Python chạy kỹ năng = op xác định (interpreter 12 op kind, csv_io, polars); op KHÔNG chạy trên máy user", "Python worker running skills = deterministic ops (12-kind interpreter, csv_io, polars); ops NEVER run on the user PC", "services/runtime/ (mở rộng)"),
 "C2": ("KB cascade T1 FAQ / T2 compose + verifier số/ngày + persona Tím — giữ nguyên", "KB cascade T1 FAQ / T2 compose + number/date verifier + persona Tím — unchanged", "services/runtime/ai/kb_answer*.py (giữ)"),
 "C3": ("Browser pool trên server cho bước replay không cần máy user", "Server-side browser pool for replay steps that need no user PC", "services/runtime/browser_worker.py (giữ)"),
 "C4": ("Edge Gateway: WSS outbound, challenge Ed25519, lease Redis, outbox per-device (PG = SoT), policy pack ký, revoke ≤ 5 s", "Edge Gateway: outbound WSS, Ed25519 challenge, Redis lease, per-device outbox (PG = SoT), signed policy pack, revoke ≤ 5 s", "mới · services/edge_gateway/ (Rust · tokio + axum) — ADR-0066"),
 "C5": ("Local Runtime trong Tauri: file (grant thư mục), hash, upload presigned, desktop UIA/COM (Win) · AX (mac); không sidecar Python", "Local Runtime inside Tauri: files (folder grants), hashing, presigned upload, desktop UIA/COM (Win) · AX (mac); no Python sidecar", "mới · apps/cowork/src-tauri/ — ADR-0059/0067"),
 "C6": ("Policy Enforcer trên máy: verify chữ ký pack, grants, allowlist domain/app, trần L, deny→ask→allow, overlay native + CSP", "On-device Policy Enforcer: pack signature check, grants, domain/app allowlist, L cap, deny→ask→allow, native overlay + CSP", "mới · apps/cowork/src-tauri/ (enforcer)"),
 "C7": ("Điều khiển trình duyệt bằng extension MV3 (CDP, downloads, native messaging): (B) phiên Chrome/Edge của user · (A) profile Cowork cho lịch", "Browser control via MV3 extension (CDP, downloads, native messaging): (B) the user's Chrome/Edge session · (A) a Cowork profile for schedules", "mới · apps/cowork/extension/ (TS)"),
 "C8": ("Sổ tay cá nhân: brain/*.md trên máy, sync S3, persona_bundle vào kỹ năng, local_only, đề xuất nhớ", "Personal Notebook: brain/*.md on the PC, S3 sync, persona_bundle into skills, local_only, memory proposals", "mới · services/runtime/brain/ + Cowork — ADR-0065"),
 "D1": ("MCP Client Hub: mcp.call idempotent, token user passthrough, đối số gắn principal do server thay, in-doubt → human task", "MCP Client Hub: idempotent mcp.call, user-token passthrough, principal-bound args substituted server-side, in-doubt → human task", "mới · services/runtime/tools/mcp_client_hub.py"),
 "D2": ("Một cổng HTTP ra duy nhất: SSRF guard, DNS pin, timeout, retry jitter, metric", "The single HTTP egress: SSRF guard, DNS pin, timeout, jittered retry, metrics", "services/runtime/tools/http_gateway.py (mở rộng)"),
 "D3": ("FPT Chat client gửi đi: at-most-once, circuit breaker, rate limit", "Outbound FPT Chat client: at-most-once, circuit breaker, rate limit", "services/integrations/fptchat/client.py (giữ)"),
 "D4": ("A2A client: card allowlist, JWKS đăng ký trước, budget, chain, trace_id xuyên", "A2A client: card allowlist, pre-registered JWKS, budget, chain, propagated trace_id", "mới · services/runtime/a2a/client.py"),
 "D5": ("MCP gateway OSS (agentgateway Rust / ContextForge Py) sau Kong OSS → Inside · SSC · HRM · BI; SSO công ty broker vào Keycloak", "OSS MCP gateway (agentgateway Rust / ContextForge Py) behind Kong OSS → Inside · SSC · HRM · BI; company SSO brokered into Keycloak", "mới · infra/helm/mcp-gateway/ — ADR-0061"),
 "E1": ("PostgreSQL của deployment AgentOS: schema sạch (workers, skills, job_roles, runs…), RLS enforce, pgvector", "The AgentOS deployment's PostgreSQL: clean schema (workers, skills, job_roles, runs…), enforced RLS, pgvector", "mới · services/runtime/migrations/ — ADR-0069"),
 "E2": ("Object store S3-compatible: inputs/ artifacts/ evidence/ brain/ releases/; MinIO local, FPT Cloud/AWS prod", "S3-compatible object store: inputs/ artifacts/ evidence/ brain/ releases/; MinIO locally, FPT Cloud/AWS in prod", "services/infra/s3_client.py (mở rộng)"),
 "E3": ("Redis: lease, outbox, deny-version, SSE fan-out, cache; HA Sentinel ở CI/prod", "Redis: lease, outbox, deny-version, SSE fan-out, cache; Sentinel HA in CI/prod", "services/infra/cache.py (giữ)"),
 "E4": ("vLLM Gemma 4 tự host qua ai/gateway: 6 tier + decision (readout logprob); không auto-failover ra ngoài", "Self-hosted vLLM Gemma 4 behind ai/gateway: 6 tiers + decision (logprob readout); no external auto-failover", "services/api/config_llm.py · runtime/ai/gateway.py (mở rộng) — ADR-0057/0063"),
 "E5": ("Chỉ mục KB + sổ tay: pgvector, typed_store ns user:<sub>", "KB + notebook index: pgvector, typed_store ns user:<sub>", "services/runtime/knowledge/ · typed_store (mở rộng)"),
 "E6": ("ToolRegistry + catalog kỹ năng/job_roles/org_units; admission fail-closed (hash + scan)", "ToolRegistry + catalog of skills/job_roles/org_units; fail-closed admission (hash + scan)", "services/runtime/tools/registry.py (mở rộng)"),
 "E7": ("AgentOps v2 chạy song song: nguồn ETL một chiều, chỉ-đọc, tắt sau bộ phận cuối + 30 ngày", "AgentOps v2 running in parallel: one-way ETL source, read-only, off after the last department + 30 days", "repo frt-aix-bo (ngoài)"),
}
XDESC = [("X1", "Danh tính · Chính sách", "Identity · Policy", "SSO công ty broker vào Keycloak; cookie BFF / PKCE keychain; RBAC tenant_of + tenant_scope(HO); policy_dsl L0–L5; policy pack ký EdDSA; guard policy = data", "Company SSO brokered into Keycloak; BFF cookie / PKCE keychain; RBAC tenant_of + tenant_scope(HO); policy_dsl L0–L5; EdDSA-signed policy pack; guard policy = data", "infra/keycloak/ · services/api/auth.py · policy_dsl.py"),
         ("X2", "Quan sát · Audit", "Observability · Audit", "OTel xuyên BFF → core → worker → edge; metric agentos_*; ai_invocations; intent_event; audit_events append-only; guard_event; cross_tenant_access_log", "OTel across BFF → core → worker → edge; agentos_* metrics; ai_invocations; intent_event; append-only audit_events; guard_event; cross_tenant_access_log", "services/infra/metrics.py · runtime/ai/audit.py")]
# per-arrow descriptions: index-aligned with USE / DATA / INT
USE_D = [
 ("User gõ \"Đối soát MBBank hôm nay\" trong RAI Cowork; WebView gọi BFF bằng bearer (PKCE + keychain)", "User types \"Reconcile MBBank today\" in RAI Cowork; the WebView calls the BFF with a bearer (PKCE + keychain)", "POST /chat qua BFF"),
 ("BFF chuyển lượt chat vào core: guard check_input + redact PII trước mọi LLM, fail-closed", "The BFF forwards the turn into core: guard check_input + PII redaction before any LLM, fail-closed", "guard policy = data"),
 ("Cổng ý định S1–S7: kNN lọc RBAC → T1 readout → JobPlan run_workflow(Đối soát MBBank), thiếu 2 đầu vào", "Intent Gateway S1–S7: RBAC-filtered kNN → T1 readout → JobPlan run_workflow(MBBank recon), 2 inputs missing", "intent_event"),
 ("Policy gate: L của quy trình + chế độ làm việc; hiệu ứng ghi phải xem trước", "Policy gate: workflow L + working mode; write effects need a preview", "policy_dsl · delegation"),
 ("Tạo run Temporal ghim workflow_version_id; bước đầu có placement=device", "Create the Temporal run pinned to workflow_version_id; the first step has placement=device", "POST /runs → RunWorkflow"),
 ("Activity edge_dispatch ghi edge_jobs (PG) + outbox per-device; chờ signal edge_job_update", "Activity edge_dispatch writes edge_jobs (PG) + the per-device outbox; waits for the edge_job_update signal", "edge-job.schema.json"),
 ("Edge Gateway đẩy job qua WSS tới máy; Policy Enforcer kiểm pack (grant thư mục, allowlist domain)", "Edge Gateway pushes the job over WSS to the PC; the Policy Enforcer checks the pack (folder grant, domain allowlist)", "edge-frame.schema.json"),
 ("Local Runtime bảo extension MV3 lái Chrome của user tải sao kê (phiên SSO/OTP của chính user)", "Local Runtime asks the MV3 extension to drive the user's Chrome and download the statement (the user's own SSO/OTP session)", "native messaging · CDP"),
 ("Runtime Rust hash file + upload presigned (ct.xlsx, mb.xlsx) làm input + evidence", "The Rust runtime hashes the files + uploads via presigned URL (ct.xlsx, mb.xlsx) as inputs + evidence", "S3 presigned PUT"),
 ("Các bước server: worker chạy kỹ năng reconcile / report (op xác định)", "Server steps: the worker runs the reconcile / report skills (deterministic ops)", "run_skill_spec activity"),
 ("Worker đọc input từ S3, ghi report.xlsx vào artifacts/", "The worker reads inputs from S3 and writes report.xlsx to artifacts/", "S3"),
 ("Tiến độ bước 1/6 … 6/6 phát lên SSE bus", "Step progress 1/6 … 6/6 published on the SSE bus", "/runs/{id}/events"),
 ("BFF relay SSE về Cowork; thẻ run_progress / run_result là frame typed", "The BFF relays SSE to Cowork; run_progress / run_result cards are typed frames", "chat_card.schema.json"),
 ("\"Gửi kết quả cho sếp tôi\" → kind=action → tools/call (ADR-0053): xem trước + xác nhận ràng buộc plan_hash", "\"Send the result to my manager\" → kind=action → tools/call (ADR-0053): preview + confirmation bound to plan_hash", "human_tasks tool_confirm"),
 ("Sau xác nhận: gọi FPT Chat client, idempotency = run_id, at-most-once", "After confirmation: call the FPT Chat client, idempotency = run_id, at-most-once", "tool_invocations"),
 ("Tin nhắn + link kết quả tới sếp trên FPT Chat", "Message + result link to the manager on FPT Chat", "FPT Chat API"),
 ("Nhánh KB (nét đứt): câu hỏi quy định → kb_answer (cascade + verifier), không tạo run", "KB branch (dashed): a policy question → kb_answer (cascade + verifier), no run created", "kb_answer"),
]
DATA_D = [
 ("File trình duyệt tải về (chrome.downloads) → đường dẫn trong thư mục đã grant", "File downloaded by the browser (chrome.downloads) → a path inside the granted folder", "native messaging"),
 ("Upload presigned lên S3 inputs/<tenant>/<draft>/ + evidence", "Presigned upload to S3 inputs/<tenant>/<draft>/ + evidence", "S3 PUT"),
 ("Worker đọc input từ S3 (csv_io, polars)", "The worker reads inputs from S3 (csv_io, polars)", "S3 GET"),
 ("Ghi artifact (report.xlsx) + manifest", "Write the artifact (report.xlsx) + manifest", "artifacts/"),
 ("Link tải presigned ≤ 15 phút, đi thẳng S3, không qua BFF", "Presigned download link ≤ 15 min, straight from S3, not through the BFF", "presigned GET"),
 ("KB cascade truy hồi chunk từ pgvector (RLS theo tenant)", "KB cascade retrieves chunks from pgvector (tenant RLS)", "pgvector"),
 ("Câu trả lời đã verify + trích dẫn → BFF → Portal / Cowork", "Verified answer + citations → BFF → Portal / Cowork", "SSE"),
 ("Sổ tay brain/*.md đồng bộ 2 chiều lên S3 brain/<tenant>/<user>", "Notebook brain/*.md synced two-way to S3 brain/<tenant>/<user>", "/brain/*"),
 ("Indexer: redact + chunk markdown → embedding → typed_store ns user:<sub>", "Indexer: redact + chunk markdown → embeddings → typed_store ns user:<sub>", "indexer job"),
 ("persona_bundle + recall vào S1 Context Assembler (cap 2 500 token)", "persona_bundle + recall into the S1 Context Assembler (2,500-token cap)", "bundle"),
 ("Ghi intent_event; câu đã xác nhận → intent_example owner-scoped", "Write intent_event; confirmed utterances → owner-scoped intent_example", "PG"),
 ("LLM: T1 readout logprob trên tier decision (Gemma 4 tự host)", "LLM: T1 logprob readout on the decision tier (self-hosted Gemma 4)", "ai/gateway"),
 ("LLM cho kỹ năng sinh nội dung (narrative / report), tier standard", "LLM for content-generating skills (narrative / report), standard tier", "ai/gateway"),
 ("Temporal nạp definition theo workflow_version_id đã ghim", "Temporal loads the definition by the pinned workflow_version_id", "load_workflow_def"),
 ("Cập nhật runs / run_steps, audit, ai_invocations", "Update runs / run_steps, audit, ai_invocations", "PG"),
 ("ETL v2 → v3 một chiều, idempotent, watermark, đối soát số dòng / checksum", "One-way v2 → v3 ETL, idempotent, watermark, row-count / checksum reconciliation", "AGENTOS_ETL_SOURCE_*"),
]
INT_D = [
 ("F1 · Cowork đăng nhập PKCE S256 + loopback; refresh token trong keychain; gọi BFF bằng bearer", "F1 · Cowork signs in with PKCE S256 + loopback; refresh token in the keychain; calls the BFF with a bearer", "Keycloak client rai-cowork"),
 ("F1 · Mobile Tauri cùng cách (PKCE + keychain)", "F1 · Tauri mobile the same way (PKCE + keychain)", "Keycloak client rai-cowork"),
 ("BFF chuyển lượt vào Cổng ý định (web dùng cookie HttpOnly)", "The BFF forwards the turn to the Intent Gateway (web uses the HttpOnly cookie)", "BFF → core"),
 ("Ghi intent_event; liên kết máy: POST /devices/enroll lưu edge_devices (pubkey Ed25519)", "Write intent_event; device link: POST /devices/enroll stores edge_devices (Ed25519 pubkey)", "/devices/enroll"),
 ("F2 · Job xuống máy qua WSS outbound; challenge Ed25519 (cnf.jkt)", "F2 · Job down to the PC over outbound WSS; Ed25519 challenge (cnf.jkt)", "wss://…/edge/connect"),
 ("Policy pack ký EdDSA được verify trên máy; deny → ask → allow; overlay native", "The EdDSA-signed policy pack is verified on the PC; deny → ask → allow; native overlay", "policy-pack.schema.json"),
 ("placement=device → edge_dispatch → outbox per-device; kết quả về qua signal edge_job_update", "placement=device → edge_dispatch → per-device outbox; result returns via the edge_job_update signal", "Temporal signal"),
 ("Tiến độ / evidence refs về SSE bus qua gateway", "Progress / evidence refs back to the SSE bus via the gateway", "SSE"),
 ("F3 · Duyệt (human_tasks tool_confirm, plan_hash) → tools/call", "F3 · Approval (human_tasks tool_confirm, plan_hash) → tools/call", "ADR-0053"),
 ("MCP Client Hub: mcp.call idempotent, token user passthrough", "MCP Client Hub: idempotent mcp.call, user-token passthrough", "tool_invocations"),
 ("MCP gateway OSS → Inside / SSC / HRM (SSO công ty broker vào Keycloak)", "OSS MCP gateway → Inside / SSC / HRM (company SSO brokered into Keycloak)", "Kong OSS → gateway"),
 ("F4 vào · FPT Chat webhook → guard (hoãn sau v3)", "F4 inbound · FPT Chat webhook → guard (deferred past v3)", "webhook"),
 ("Agent ngoài đọc agent-card.json (JWS) → message:send / stream", "An external agent reads agent-card.json (JWS) → message:send / stream", "A2A JSON-RPC"),
 ("A2A server tạo task = run → Cổng ý định với principal = agent", "The A2A server creates task = run → Intent Gateway with principal = agent", "a2a_tasks"),
 ("F4 ra · bước delegate → A2A client (card allowlist, budget, chain)", "F4 outbound · delegate step → A2A client (card allowlist, budget, chain)", "activities/a2a_delegate"),
 ("A2A client gọi agent ngoài qua gateway (http_gateway, SSRF guard)", "The A2A client calls the external agent through the gateway (http_gateway, SSRF guard)", "http_gateway"),
]
def esc(t): return t.replace("<", "&lt;").replace(">", "&gt;")
def _name(k):
    t = B[k][4]; return t.split(" · ", 1)[1] if " · " in t else t
def comp_table():
    rows = [f'<tr><th>{T("Mã", "Code")}</th><th>{T("Thành phần", "Component")}</th><th>{T("Vai trò", "Role")}</th><th>{T("Trạng thái", "Status")}</th><th>{T("Code home", "Code home")}</th></tr>']
    for k in B:
        vi, en, home = COMP[k]; st = STATUS[B[k][7]]
        rows.append(f'<tr><td><b>{k}</b></td><td>{esc(_name(k))}</td><td>{esc(T(vi, en))}</td><td>{T(*st)}</td><td><code>{esc(home)}</code></td></tr>')
    for k, nvi, nen, vi, en, home in XDESC:
        rows.append(f'<tr><td><b>{k}</b></td><td>{T(nvi, nen)}</td><td>{esc(T(vi, en))}</td><td>{T("xuyên suốt", "cross-cutting")}</td><td><code>{esc(home)}</code></td></tr>')
    return ('<p class="muted"><b>' + T("Mô tả thành phần (D2 — dùng chung cho D2a / D2b / D3)", "Component descriptions (D2 — shared by D2a / D2b / D3)") + '</b></p>\n    <div class="tablewrap"><table>\n      ' + "\n      ".join(rows) + '\n    </table></div>')
def flow_table(lst, desc, title_vi, title_en):
    rows = [f'<tr><th>#</th><th>{T("Từ → đến", "From → to")}</th><th>{T("Nội dung", "What happens")}</th><th>{T("Hợp đồng / kênh", "Contract / channel")}</th></tr>']
    for n, ((a, b, cls), (vi, en, ch)) in enumerate(zip(lst, desc), 1):
        rows.append(f'<tr><td><b>{n}</b></td><td>{a} → {b}</td><td>{esc(T(vi, en))}</td><td><code>{esc(ch)}</code></td></tr>')
    return ('<p class="muted"><b>' + T(title_vi, title_en) + '</b></p>\n    <div class="tablewrap"><table>\n      ' + "\n      ".join(rows) + '\n    </table></div>')
H3 = {"vi": {"D2": '    <h3>D2 · Kiến trúc tổng v3 theo 5 layer + 2 cột xuyên suốt</h3>', "D2a": '    <h3>D2a · Luồng sử dụng', "D2b": '    <h3>D2b · Luồng dữ liệu', "D3": '    <h3>D3 · Luồng tích hợp F1–F4'},
      "en": {"D2": '    <h3>D2 · v3 overall architecture by 5 layers + 2 cross-cutting columns</h3>', "D2a": '    <h3>D2a · Usage flow', "D2b": '    <h3>D2b · Data flow', "D3": '    <h3>D3 · Integration flows F1–F4'}}
MARK = "<!-- gen-table -->"
def insert_tables(s, lang):
    global LANG; LANG = lang
    tabs = {"D2": comp_table(), "D2a": flow_table(USE, USE_D, "Mô tả từng đường trong D2a (số = badge trên hình)", "Each line in D2a (number = badge on the drawing)"),
            "D2b": flow_table(DATA, DATA_D, "Mô tả từng đường trong D2b", "Each line in D2b"), "D3": flow_table(INT, INT_D, "Mô tả từng đường trong D3", "Each line in D3")}
    for key, tab in tabs.items():
        i = s.index(H3[lang][key]); j = s.index("</svg>", i) + len("</svg>")
        k = s.find(MARK, j)
        if k != -1 and k < s.index("<h3", j):   # replace an existing generated table (idempotent)
            e = s.index("</table></div>", k) + len("</table></div>"); s = s[:j] + "\n    " + MARK + "\n    " + tab + s[e:]
        else:
            s = s[:j] + "\n    " + MARK + "\n    " + tab + s[j:]
    return s
def _svgs(s): return re.findall(r"<svg .*?</svg>", s, flags=re.S)
def _texts(svg): return re.findall(r"<text[^>]*>(.*?)</text>", svg, flags=re.S)
def project_en(old_vi, new_vi):
    """EN SVGs keep VI geometry; only <text> contents differ. Pair old VI ↔ EN texts by index, then rebuild EN from the new VI."""
    en = open(P_EN, encoding="utf-8").read(); ov, nv, oe = _svgs(old_vi), _svgs(new_vi), _svgs(en)
    for key, idx in (("D2", 2), ("D2a", 3), ("D2b", 4), ("D3", 5)):      # positions of the 4 generated SVGs (after D1, D0)
        tv, te, tn = _texts(ov[idx]), _texts(oe[idx]), _texts(nv[idx])
        assert len(tv) == len(te) == len(tn) and tv == tn, (key, len(tv), len(te), len(tn))
        it = iter(te)
        svg_en = re.sub(r"(<text[^>]*>)(.*?)(</text>)", lambda m: m.group(1) + next(it) + m.group(3), nv[idx], flags=re.S)
        lab_en = re.search(r'aria-label="([^"]*)"', oe[idx]).group(1)
        svg_en = re.sub(r'aria-label="[^"]*"', f'aria-label="{lab_en}"', svg_en, 1)
        en = en.replace(oe[idx], svg_en, 1)
    en = insert_tables(en, "en")
    open(P_EN, "w", encoding="utf-8").write(en)
    import subprocess, sys
    subprocess.run([sys.executable, "-I", "docs/architecture/_tools/fit-svg-text.py", P_EN], check=True)

if __name__ == "__main__":
    main()
