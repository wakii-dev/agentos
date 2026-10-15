# Generates, for BOTH docs/architecture/v3-digital-workforce-architecture.html (vi) and .en.html (en):
#   D0 · one-page detailed overview of the whole v3 system (all components A..E + X bands + deployment)
#   D1 · hierarchy by layer (label band is horizontal + 108 wide so long tier names never overflow)
# Same visual system as gen-v3-layer-diagrams.py (classes .box/.chip/.bt/.bd/.zl/.el, CHIP colours).
# Every text line is width-checked against its box (est() = same estimator as fit-svg-text.py); a line that
# does not fit raises at generation time, and fit-svg-text.py still runs afterwards as the hard guarantee.
# Run (idempotent):  python3 -I docs/architecture/_tools/gen-v3-overview.py
import re, sys, subprocess

DOCS = {"vi": "docs/architecture/v3-digital-workforce-architecture.html",
        "en": "docs/architecture/v3-digital-workforce-architecture.en.html"}
LANG = "vi"
def T(vi, en): return vi if LANG == "vi" else en

SIZE = {"zl": 13, "bt": 12, "bd": 10.5, "el": 10.5, "zs": 10.5, "chip": 9.5, "lb": 12}
BOLD = {"zl", "bt", "zs", "chip", "lb"}
def est(txt, cls):
    t = re.sub(r"&[a-z]+;", "x", txt); t = re.sub(r"<[^>]+>", "", t)
    f = 0.60 if cls in BOLD else 0.56
    return (len(t) * f + sum(1 for ch in t if ch.isupper()) * 0.08) * SIZE[cls]

CHIP = {"box-new": ("MỚI", "var(--new)", "NEW"), "box-ext": ("MỞ RỘNG", "var(--ext)", "EXTENDED"), "box-gate": ("CỔNG", "var(--err)", "GATE"),
        "box-dev": ("MÁY USER", "var(--warn)", "USER PC"), "box-out": ("NGOÀI", "var(--out)", "EXTERNAL"), "box": ("GIỮ", "var(--muted)", "KEEP")}

# ---------- generic box with N description lines (height derived from line count) ----------
LH = 13
ERR = []
def box_h(n): return 30 + LH * n + 16 if n else 36
def wrap(ln, cls, avail):
    """greedy word-wrap by estimated width (keeps content, grows the box)"""
    words = ln.split(" "); out = []; cur = ""
    for wd in words:
        cand = (cur + " " + wd).strip()
        if cur and est(cand, cls) > avail: out.append(cur); cur = wd
        else: cur = cand
    if cur: out.append(cur)
    return out
def box(x, y, w, cls, title, lines, id_=None):
    lines = [l2 for l1 in lines for l2 in wrap(l1, "bd", w - 18)]
    h = box_h(len(lines)); vi, col, en = CHIP[cls]; cw = max(est(vi, "chip"), est(en, "chip")) * 1.15 + 16; chip = T(vi, en)
    s = f'<rect class="box {cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="11"/>'
    s += f'<rect class="chip-bg" x="{x + w - cw - 7:.0f}" y="{y + 5}" width="{cw:.0f}" height="12" fill="{col}" opacity=".92"/>'
    s += f'<text class="chip" x="{x + w - cw / 2 - 7:.0f}" y="{y + 13.8}" text-anchor="middle" fill="#fff">{chip}</text>'
    if est(title, "bt") > w - 20: ERR.append(f"title too long for {w}px ({est(title, 'bt'):.0f}): {title}")
    s += f'<text class="bt" x="{x + 10}" y="{y + 29}">{title}</text>'
    for i, ln in enumerate(lines):
        if est(ln, "bd") > w - 18: ERR.append(f"line too long for {w}px ({est(ln, 'bd'):.0f}): {ln}")
        s += f'<text class="bd" x="{x + 10}" y="{y + 44 + LH * i}">{ln}</text>'
    return s, h

def band(x, y, w, h, col, lines, dashed=False):
    """Left label band: tinted rect + colour bar + horizontal label lines (never rotated, never overflows)."""
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{col}" opacity=".16"/><rect x="{x}" y="{y}" width="4" height="{h}" rx="2" fill="{col}"/>'
    n = len(lines); y0 = y + h / 2 - (n - 1) * 8
    for i, ln in enumerate(lines):
        avail = w - 16; attr = f' textLength="{avail:.0f}" lengthAdjust="spacingAndGlyphs"' if est(ln, "lb") > avail else ""
        s += f'<text class="zl" x="{x + 10}" y="{y0 + 16 * i + 4.5:g}" fill="{col}" style="font-size:12px"{attr}>{ln}</text>'
    return s
def zone(x, y, w, h, col, dashed=False):
    da = ' stroke-dasharray="4 3"' if dashed else ""
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{col}" opacity=".07"/>'
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="none" stroke="{col}" stroke-opacity=".35"{da}/>')

# =====================================================================================
# D1 · hierarchy (same data as gen-v3-layer-diagrams.HB, geometry shifted right by DX for the wide band)
# =====================================================================================
DX = 70
H_W = 1080
COLX = [80 + DX, 310 + DX, 540 + DX, 770 + DX]; CW = 215
def c(i): return COLX[i]
HL = [("Pháp nhân", "Legal entity", 20, 110, "var(--l4)"), ("Khối ·|Phòng ban", "Division ·|Department", 122, 212, "var(--l0)"),
      ("Bộ phận", "Section", 224, 314, "var(--l0)"), ("Chức danh", "Job role", 326, 416, "var(--l1)"),
      ("Nhân viên số|= Agent", "Digital Worker|= Agent", 428, 530, "var(--accent)"), ("Quy trình", "Workflow", 542, 644, "var(--l2)"),
      ("Kỹ năng|(catalog ẩn)", "Skills|(hidden|catalog)", 656, 746, "var(--l3)")]
def HB():
    return [
     (c(0), 36, 445, "box", "FPTShop", [T("tenant_id từ token Keycloak · tường dữ liệu", "tenant_id from Keycloak token · data wall")]),
     (c(2), 36, 445, "box", "Long Châu", [T("pháp nhân độc lập · RBAC riêng", "independent entity · own RBAC")]),
     (c(0), 138, CW, "box-dev", T("Tài chính – Kế toán", "Finance–Accounting"), [T("departments · HRM sync", "departments · HRM sync")]),
     (c(1), 138, CW, "box-dev", T("Nhân sự", "HR"), ["departments · HRM sync"]),
     (c(2), 138, CW, "box-dev", T("Vận hành cửa hàng", "Store Operations"), ["departments · HRM sync"]),
     (c(3), 138, CW, "box-dev", T("Bất kỳ phòng (cá nhân)", "Any dept (personal)"), [T("nhân viên số do 1 người tạo", "Digital Worker by 1 user")]),
     (c(0), 240, CW, "box", T("Đối soát thanh toán", "Payment recon"), [T("parent_slug → Tài chính", "parent_slug → Finance")]),
     (c(1), 240, CW, "box", "C&amp;B", [T("parent_slug → Nhân sự", "parent_slug → HR")]),
     (c(2), 240, CW, "box", T("Báo cáo", "Reports"), [T("parent_slug → Vận hành", "parent_slug → Ops")]),
     (c(3), 240, CW, "box", "—", [T("không bắt buộc với cá nhân", "not required for personal")]),
     (c(0), 342, CW, "box-new", T("Kế toán đối soát", "Recon accountant"), [T("job_roles · L mặc định L3", "job_roles · default L3")]),
     (c(1), 342, CW, "box-new", T("Chuyên viên C&amp;B", "C&amp;B specialist"), [T("job_roles · L mặc định L3", "job_roles · default L3")]),
     (c(2), 342, CW, "box-new", T("Chuyên viên BI", "BI specialist"), [T("job_roles · L mặc định L2", "job_roles · default L2")]),
     (c(3), 342, CW, "box-new", T("Trợ lý cá nhân", "Personal asst."), [T("job_roles · L mặc định L1", "job_roles · default L1")]),
     (c(0), 444, CW, "box-ext", T("An Soát · dùng chung", "An Soát · shared"), [T("QL: Trưởng BP đối soát", "Mgr: head of Recon"), T("nơi làm: cluster", "wkplace: cluster")]),
     (c(1), 444, CW, "box-ext", T("An Phép · dùng chung", "An Phép · shared"), [T("QL: Trưởng phòng Nhân sự", "Mgr: head of HR dept"), T("nơi làm: cluster", "wkplace: cluster")]),
     (c(2), 444, CW, "box-ext", T("An Báo · dùng chung", "An Báo · shared"), [T("QL: Trưởng BP báo cáo", "Mgr: head of Reports"), T("nơi làm: cluster", "wkplace: cluster")]),
     (c(3), 444, CW, "box-dev", T("An Thư · cá nhân", "An Thư · private"), [T("Chủ: người dùng tạo ra", "Owner: creating user"), T("nơi làm: Bàn làm việc (Cowork)", "wkplace: Workstation (Cowork)")]),
     (c(0), 558, CW, "box-ext", T("Đối soát MBBank · ZaloPay", "MBBank · ZaloPay recon"), [T("ALEPAY · lịch hằng ngày", "ALEPAY · daily schedule"), T("bước device + server", "device+server steps")]),
     (c(1), 558, CW, "box-ext", T("Xin nghỉ phép", "Leave request"), [T("Hỏi đáp quy định (KB)", "Policy Q&amp;A (KB)"), T("MCP Inside · SSC · duyệt", "MCP Inside · SSC · appr.")]),
     (c(2), 558, CW, "box-ext", T("Báo cáo doanh thu D-1", "D-1 revenue report"), [T("lịch · report → MinIO", "cron · report → MinIO")]),
     (c(3), 558, CW, "box-dev", T("Soạn email · gộp Excel", "Draft email · Excel digest"), [T("dùng sổ tay cá nhân (§8)", "Personal Notebook (§8)"), T("file trên máy", "local files")]),
     (c(0), 672, 905, "box-out", T("Kỹ năng = archetype đã cấu hình, không tên người", "Skill = configured archetype, no person name"),
      [T("fetch · transform · aggregate · reconcile · report · approval · notify · mcp.call · evaluator · … (7 nhóm kỹ thuật chỉ hiện ở màn dạy việc / Admin)",
         "fetch · transform · aggregate · reconcile · report · approval · notify · mcp.call · evaluator · … (7 technical groups · teach screen / Admin only)")]),
    ]
def hier_svg():
    out = []
    for vi, en, y0, y1, col in HL:
        out.append(zone(70 + DX, y0, 925, y1 - y0, col))
        out.append(band(10, y0, 108, y1 - y0, col, T(vi, en).split("|")))
    rows = HB(); geo = []
    for x, y, w, cls, title, lines in rows:
        s, h = box(x, y, w, cls, title, lines)
        h_fixed = max(h, 62)
        s = s.replace(f'height="{h}"', f'height="{h_fixed}"', 1); out.append(s); geo.append((x, y, w, h_fixed))
    # "belongs to" connectors: same column, adjacent tiers (K→U→R→W→F), entity→dept dashed, workflow→skill catalog purple
    idx = {k: i for i, k in enumerate("P1 P2 K1 K2 K3 K4 U1 U2 U3 U4 R1 R2 R3 R4 W1 W2 W3 W4 F1 F2 F3 F4 S1".split())}
    def g(k): return geo[idx[k]]
    for colk in (["K1", "U1", "R1", "W1", "F1"], ["K2", "U2", "R2", "W2", "F2"], ["K3", "U3", "R3", "W3", "F3"], ["K4", "U4", "R4", "W4", "F4"]):
        for a, b in zip(colk, colk[1:]):
            xa, ya, wa, ha = g(a); xb, yb, wb, hb = g(b)
            out.append(f'<path class="edge" style="marker-end:url(#arrH)" d="M{xa + wa / 2:g} {ya + ha:g} L{xb + wb / 2:g} {yb:g}"/>')
    for k, tgt in (("P1", "K1"), ("P1", "K2"), ("P2", "K3")):
        xa, ya, wa, ha = g(k); xb, yb, wb, hb = g(tgt)
        out.append(f'<path class="edge msg-ret" style="marker-end:url(#arrH)" d="M{xb + wb / 2:g} {ya + ha:g} L{xb + wb / 2:g} {yb:g}"/>')
    for k in ("F1", "F2", "F3", "F4"):
        xa, ya, wa, ha = g(k)
        out.append(f'<path class="edge edge-out" style="marker-end:url(#arrH)" d="M{xa + wa / 2:g} {ya + ha:g} L{xa + wa / 2:g} 672"/>')
    leg = [T('Mũi tên liền = "thuộc về" (cây tổ chức thật, đồng bộ từ HRM / SSO Inside) · nét đứt = pháp nhân chứa phòng ban · tím = quy trình dùng kỹ năng từ catalog.',
                                                              'Solid arrow = "belongs to" (real org tree, synced from HRM / Inside SSO) · dashed = entity contains division · purple = workflow uses skills from the catalog.'), T('Ca làm / Bước (run · step) và Bàn làm việc (edge_devices) là thuộc tính vận hành của Nhân viên số, không phải tầng tổ chức.',
                                                              'Shift / Step (run · step) and Workstation (edge_devices) are operational attributes of a Digital Worker, not organisational tiers.')]
    ly = 762
    for l1 in leg:
        for l2 in wrap(l1, "el", H_W - 80 - DX - 60): out.append(f'<text class="el" x="{80 + DX}" y="{ly}">{l2}</text>'); ly += 14
    return (f'<svg viewBox="0 0 {H_W} {ly + 2}" role="img" aria-label="' + T("Hierarchy Digital Workforce theo layer", "Digital Workforce hierarchy by layer") + '">\n      '
            '<defs><marker id="arrH" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" style="fill:var(--muted)"/></marker></defs>\n      '
            + "\n      ".join(out) + '\n    </svg>')

# =====================================================================================
# D0 · one-page detailed overview
# =====================================================================================
W0 = 1500; X0 = 160; NCOL = 5; GAP = 15; RM = 48   # left gutter 118..148 and right gutter hold the arrow trunk lanes
CWD = (W0 - RM - X0 - GAP * (NCOL - 1)) / NCOL   # 246
def cx(i): return X0 + i * (CWD + GAP)
def span(i, n): return n * CWD + (n - 1) * GAP
ROWGAP = 36; LAYGAP = 44

def D0_DATA():
    """Returns list of layers: (label vi|en, colour, rows) where a row is a list of (id, col, ncols, cls, title, lines)."""
    L0 = [[("A1", 0, 1, "box-dev", "A1 · RAI Cowork (Tauri 2)", [T("WebView ui-v2 (TS) · host Rust", "WebView ui-v2 (TS) · Rust host"), T("PKCE + keychain · overlay duyệt native", "PKCE + keychain · native approval overlay"), T("Chat · chip gợi ý · Sổ tay · Bàn làm việc", "Chat · chips · Notebook · Workstation")]),
           ("A2", 1, 1, "box-ext", "A2 · Portal web (ui-v2)", ["/workforce · /workflows · /runs", "/inbox · /devices · /notebook", T("i18n vi + en · cookie HttpOnly qua BFF", "i18n vi + en · HttpOnly cookie via BFF")]),
           ("A5", 2, 1, "box-new", "A5 · Mobile (Tauri 2)", [T("iOS · Android · cùng cây ui-v2", "iOS · Android · same ui-v2 tree"), T("duyệt · theo dõi · sổ tay chỉ-đọc", "approve · track · notebook read-only"), T("không runtime trên máy", "no local runtime")]),
           ("A3", 3, 1, "box-out", "A3 · FPT Chat", [T("gửi đi: client có sẵn (D3)", "outbound: existing client (D3)"), T("chiều vào: hoãn sau v3", "inbound: deferred after v3")]),
           ("A4", 4, 1, "box-out", T("A4 · Agent / IDE ngoài", "A4 · External agent / IDE"), ["RAI · Kiro · Claude · ...", T("A2A client → B5 · MCP client → B6", "A2A client → B5 · MCP client → B6"), T("không qua BFF", "bypasses the BFF")])],
          [("A6", 0, 3, "box-new", "A6 · BFF (Node · Fastify · openid-client)", [T("Token-handler: cookie HttpOnly/Secure/SameSite · token không bao giờ ở trình duyệt · CSRF double-submit + Origin", "Token handler: HttpOnly/Secure/SameSite cookie · tokens never in the browser · CSRF double-submit + Origin"),
                                                                                      T("Ghép dữ liệu theo màn hình · relay SSE · Cowork/mobile gọi cùng endpoint bằng bearer · KHÔNG logic nghiệp vụ, KHÔNG gọi LLM", "Screen-level composition · SSE relay · Cowork/mobile call the same endpoints with a bearer · NO business logic, NO LLM calls")]),
           ("A7", 3, 2, "box-out", T("A7 · Kênh vào thẳng core (không BFF)", "A7 · Channels straight into core (no BFF)"), [T("A3 webhook (hoãn) · A4 A2A JSON-RPC/REST + MCP tools/call", "A3 webhook (deferred) · A4 A2A JSON-RPC/REST + MCP tools/call"), T("xác thực bằng JWT Keycloak / card JWS", "authenticated by Keycloak JWT / JWS card")])]]
    L1 = [[("B0", 0, 1, "box-ext", "B0 · Domain API (Python)", ["FastAPI + Granian · /workers · /skills", "/workflows · /runs · /devices · /brain", "/catalog · /issues · /mcp · /a2a", T("vòng đời: publish · pin · clone · deprecate", "lifecycle: publish · pin · clone · deprecate")]),
           ("B1", 1, 1, "box-gate", "B1 · Guard + Redactor", ["check_input / check_output", T("policy guard = data · fail-closed", "guard policy = data · fail-closed"), T("redact PII trước mọi LLM · NER fail-closed", "redact PII before every LLM · NER fail-closed")]),
           ("B2", 2, 2, "box-new", T("B2 · Cổng ý định S0–S7 (D7)", "B2 · Intent Gateway S0–S7 (D7)"), [T("S0 guard+redact · S1 state · S2 kNN pgvector lọc RBAC trong SQL · S3 T1 readout logprob (ký hiệu 1 token A/B/C)", "S0 guard+redact · S1 state · S2 pgvector kNN, RBAC filtered in SQL · S3 T1 logprob readout (1-token symbols A/B/C)"),
                                                                                       T("S4 tham số/thiếu · S5 policy gate deny→ask→allow · S6 dispatch kb_answer | run_workflow | run_skill | action | teach | brain | clarify", "S4 params/missing · S5 policy gate deny→ask→allow · S6 dispatch kb_answer | run_workflow | run_skill | action | teach | brain | clarify"),
                                                                                       T("S7 học owner-scoped → thăng tenant-wide có re-eval · nhãn = dữ liệu · T1 không bao giờ quyết quyền/L/ngày", "S7 learning owner-scoped → tenant-wide with re-eval · labels = data · T1 never decides rights/L/dates")]),
           ("B3", 4, 1, "box-gate", "B3 · Policy Gate · HITL", ["policy_dsl · delegation L0–L5", T("4 chế độ: hỏi · kế hoạch · an toàn · tự chạy", "4 modes: ask · plan · safe-auto · autonomous"), T("xem trước + plan_hash · Undo 30 s", "preview + plan_hash · Undo 30 s")])],
          [("B4", 0, 1, "box-ext", "B4 · Temporal RunWorkflow", [T("frontier DAG · placement server | device", "frontier DAG · placement server | device"), T("signal approve / edge_job_update", "signals approve / edge_job_update"), T("child run (A2A) · ghim workflow_version", "child run (A2A) · pins workflow_version")]),
           ("B5", 1, 1, "box-new", "B5 · A2A server (D11)", ["a2a-sdk · JSON-RPC + REST", T("agent-card JWS per worker · task = run", "JWS agent card per worker · task = run"), T("tường tenant · chain/depth/budget", "tenant wall · chain/depth/budget")]),
           ("B6", 2, 1, "box-new", "B6 · MCP server tools/call", [T("SDK mcp chính thức · TokenVerifier Keycloak", "official mcp SDK · Keycloak TokenVerifier"), "RFC 9728 well-known · ADR-0053 5 bước" if LANG == "vi" else "RFC 9728 well-known · ADR-0053 5 steps", T("xác nhận ràng buộc plan_hash · 1 lần · TTL", "confirmation bound to plan_hash · single-use · TTL")]),
           ("B7", 3, 1, "box", "B7 · human_tasks", [T("catalog: approval · issue · edge_resolution", "catalog: approval · issue · edge_resolution"), T("upgrade_proposal · tool_confirm · elicitation", "upgrade_proposal · tool_confirm · elicitation"), T("1 inbox · overlay Cowork = cùng bản ghi", "1 inbox · Cowork overlay = same record")]),
           ("B8", 4, 1, "box", "B8 · SSE bus (Redis)", ["/runs/{id}/events", T("tiến độ bước · thẻ chat typed", "step progress · typed chat cards"), T("relay qua BFF · fan-out nhiều pod", "relayed via BFF · multi-pod fan-out")])]]
    L2 = [[("C1", 0, 1, "box-ext", T("C1 · Worker: kỹ năng (op)", "C1 · Worker: skills (ops)"), [T("Python · interpreter 12 op kind · polars", "Python · interpreter 12 op kinds · polars"), T("csv_io · reconcile · report · evaluator", "csv_io · reconcile · report · evaluator"), T("op xác định CHỈ chạy ở server", "deterministic ops run ONLY on the server")]),
           ("C2", 1, 1, "box", "C2 · KB cascade + verifier", [T("T1 FAQ · T2 compose · verifier số/ngày", "T1 FAQ · T2 compose · number/date verifier"), T("persona Tím · tone lint · giữ nguyên v2", "persona Tím · tone lint · unchanged from v2")]),
           ("C3", 2, 1, "box", "C3 · Browser pool (server)", [T("Playwright run-server · replay bước server", "Playwright run-server · server-step replay"), T("recording · session vault", "recordings · session vault")]),
           ("C5", 3, 1, "box-new", "C5 · Local Runtime (Rust)", [T("Tauri: file (grant thư mục) · hash · upload", "Tauri: files (folder grants) · hash · upload"), T("desktop UIA/COM (Win) · AX (mac)", "desktop UIA/COM (Win) · AX (mac)"), T("journal · evidence · KHÔNG sidecar Python", "journal · evidence · NO Python sidecar")]),
           ("C6", 4, 1, "box-new", "C6 · Policy Enforcer", [T("verify chữ ký pack (EdDSA) · hết hạn", "verifies pack signature (EdDSA) · expiry"), T("grants · allowlist domain/app · trần L", "grants · domain/app allowlist · L cap"), T("deny→ask→allow · overlay native · CSP", "deny→ask→allow · native overlay · CSP")])],
          [("C4", 0, 3, "box-new", "C4 · Edge Gateway (Rust · tokio + axum)", [T("WSS /edge/connect outbound · JWT Keycloak + challenge Ed25519 (cnf.jkt) · credential máy EdDSA · long-poll dự phòng", "Outbound WSS /edge/connect · Keycloak JWT + Ed25519 challenge (cnf.jkt) · EdDSA device credential · long-poll fallback"),
                                                                                T("lease Redis per máy · outbox per-device (PG = SoT) · policy pack ký server · revoke ≤ 5 s + thu hồi phiên Keycloak · chaos: kill pod/Redis", "per-device Redis lease · per-device outbox (PG = SoT) · server-signed policy pack · revoke ≤ 5 s + Keycloak session revoke · chaos: kill pod/Redis")]),
           ("C7", 3, 1, "box", T("C7 · Trình duyệt (ext. TS MV3)", "C7 · Browser (TS MV3 ext.)"), [T("chrome.debugger CDP · downloads", "chrome.debugger CDP · downloads"), T("(B) phiên Chrome/Edge của user · (A) profile Cowork", "(B) user's Chrome/Edge session · (A) Cowork profile"), T("native messaging → Tauri · login_required", "native messaging → Tauri · login_required")]),
           ("C8", 4, 1, "box-dev", T("C8 · Sổ tay cá nhân (D8)", "C8 · Personal Notebook (D8)"), ["brain/*.md · watcher · sync S3", T("persona_bundle vào kỹ năng · local_only", "persona_bundle into skills · local_only"), T("đề xuất nhớ, không tự ghi", "memory proposals, never auto-written")])]]
    L3 = [[("D1", 0, 1, "box-new", "D1 · MCP Client Hub", ["mcp.call · tool_invocations idempotent", T("token user passthrough · in-doubt → task", "user-token passthrough · in-doubt → task"), T("đối số gắn principal do server thay", "principal-bound args substituted server-side")]),
           ("D2", 1, 1, "box-ext", "D2 · http_gateway", [T("1 cổng ra · SSRF guard · DNS pin", "single egress · SSRF guard · DNS pin"), T("timeout · retry jitter · metric", "timeout · jittered retry · metrics")]),
           ("D3", 2, 1, "box", "D3 · FPT Chat client", [T("gửi đi · at-most-once · circuit breaker", "outbound · at-most-once · circuit breaker"), T("\"không chắc đã gửi\" thay vì gửi 2 lần", "\"unsure it was sent\" instead of double-send")]),
           ("D4", 3, 1, "box-new", "D4 · A2A client", [T("card allowlist · JWKS đăng ký trước", "card allowlist · pre-registered JWKS"), T("budget · chain · trace_id xuyên", "budget · chain · trace_id propagated")]),
           ("D7", 4, 1, "box-new", "D7 · ETL v2 → v3", [T("idempotent · watermark · đối soát checksum", "idempotent · watermark · checksum reconciliation"), T("workflow+version · recording · KB · user", "workflow+version · recordings · KB · users"), T("run 90 ngày · chuyển theo bộ phận", "runs ≤ 90 days · department-by-department")])],
          [("D5", 0, 5, "box-out", T("D5 · MCP gateway OSS (agentgateway Rust / ContextForge Py) sau Kong OSS → hệ thống công ty", "D5 · OSS MCP gateway (agentgateway Rust / ContextForge Py) behind Kong OSS → company systems"),
            [T("Inside (leave_balance) · SSC (ticket) · HRM (manager_of) · BI · portal MBBank / ZaloPay / cổng thuế (replay trên máy) · SSO công ty → broker vào Keycloak để token user tới được hệ thống nội bộ · spike passthrough trước", "Inside (leave_balance) · SSC (ticket) · HRM (manager_of) · BI · MBBank / ZaloPay / tax portals (device replay) · company SSO brokered into Keycloak so the user token reaches internal systems · passthrough spike first")])]]
    L4 = [[("E1", 0, 2, "box-ext", T("E1 · PostgreSQL AgentOS (DB mới, schema sạch, RLS enforce)", "E1 · AgentOS PostgreSQL (new DB, clean schema, enforced RLS)"),
            [T("tenants (fptshop · long_chau · ho) · org_units · job_roles · workers · skills + skill_versions · workflows + workflow_versions (bất biến)", "tenants (fptshop · long_chau · ho) · org_units · job_roles · workers · skills + skill_versions · workflows + workflow_versions (immutable)"),
             T("runs/run_steps (ghim version) · schedules pin_policy · issues · upgrade_proposals · human_tasks · edge_devices/jobs/policy_packs", "runs/run_steps (pinned version) · schedules pin_policy · issues · upgrade_proposals · human_tasks · edge_devices/jobs/policy_packs"),
             T("intent_example (pgvector) · intent_event · mcp_servers/tools · tool_invocations · a2a_tasks · cross_tenant_policy/log · audit append-only", "intent_example (pgvector) · intent_event · mcp_servers/tools · tool_invocations · a2a_tasks · cross_tenant_policy/log · append-only audit")]),
           ("E2", 2, 1, "box-ext", "E2 · Object store S3", ["MinIO (kind) · FPT Cloud / AWS (prod)", "inputs/ · artifacts/ · evidence/", "brain/ · releases/ · presigned URL"]),
           ("E3", 3, 1, "box", "E3 · Redis", [T("lease · outbox · deny-version", "lease · outbox · deny-version"), T("SSE fan-out · cache · HA (Sentinel)", "SSE fan-out · cache · HA (Sentinel)")]),
           ("E4", 4, 1, "box-ext", "E4 · vLLM Gemma 4 + ai/gateway", [T("tier light · standard · vision · guard", "tiers light · standard · vision · guard"), T("decision (readout logprob) · heavy", "decision (logprob readout) · heavy"), T("tự host · không auto-failover ra ngoài", "self-hosted · no external auto-failover")])],
          [("E5", 0, 1, "box-ext", T("E5 · Chỉ mục KB + sổ tay", "E5 · KB + notebook index"), ["pgvector · e5 / bge-m3 (bake-off)", "typed_store ns user:&lt;sub&gt;"]),
           ("E6", 1, 1, "box-ext", "E6 · ToolRegistry · catalog", [T("kỹ năng · job_roles · org_units", "skills · job_roles · org_units"), T("admission hash + scan fail-closed", "fail-closed admission: hash + scan")]),
           ("E8", 2, 1, "box-ext", "E8 · Keycloak (realm AgentOS)", [T("client rai-cowork · bff · mcp-gateway", "clients rai-cowork · bff · mcp-gateway"), T("broker SSO công ty · claim worker_id", "brokers company SSO · claim worker_id")]),
           ("E9", 3, 1, "box", "E9 · Temporal server", [T("namespace agentos · schedules", "namespace agentos · schedules"), T("history · replay test", "history · replay tests")]),
           ("E7", 4, 1, "box-out", "E7 · AgentOps v2 (song song)" if LANG == "vi" else "E7 · AgentOps v2 (in parallel)", [T("nguồn ETL một chiều · chỉ-đọc", "one-way ETL source · read-only"), T("tắt sau bộ phận cuối + 30 ngày", "off after last department + 30 days")])]]
    return [(T("L0|Kênh ·|Trải nghiệm", "L0|Channels ·|Experience"), "var(--l0)", L0),
            (T("L1|Ý định ·|Điều phối", "L1|Intent ·|Orchestration"), "var(--l1)", L1),
            (T("L2|Thực thi", "L2|Execution"), "var(--l2)", L2),
            (T("L3|Tích hợp", "L3|Integration"), "var(--l3)", L3),
            (T("L4|Dữ liệu ·|Mô hình", "L4|Data ·|Models"), "var(--l4)", L4)]

def XBANDS():
    return [(T("X1 · Danh tính · Chính sách", "X1 · Identity · Policy"),
             [T("SSO công ty → broker Keycloak", "Company SSO → Keycloak broker"), T("BFF cookie · PKCE keychain", "BFF cookie · PKCE keychain"), "RBAC tenant_of · tenant_scope(HO)", "policy_dsl L0–L5", T("policy pack ký EdDSA", "EdDSA-signed policy pack"), T("guard policy = data", "guard policy = data"), T("DPIA ×3 · RAI checklist · A = CTO", "3 DPIAs · RAI checklist · A = CTO")]),
            (T("X2 · Quan sát · Audit", "X2 · Observability · Audit"),
             ["OTel BFF → core → worker → edge", "metrics agentos_* · /metrics", "ai_invocations · intent_event", "audit_events append-only", "guard_event · cross_tenant_access_log", T("eval liên tục run thật", "continuous eval of live runs")]),
            (T("X3 · Triển khai", "X3 · Deployment"),
             [T("kind ho-agentops: ns agentos + agentos-infra", "kind ho-agentops: ns agentos + agentos-infra"), "agentos-api · bff · ui · worker · edge-gateway · mcp-gateway", "host agentos.test → prod DevOps GitOps", T("contract-first: OpenAPI + JSON Schema → codegen TS/Rust/Py", "contract-first: OpenAPI + JSON Schema → TS/Rust/Py codegen"), T("ký số Win/mac · updater minisign", "Win/mac signing · minisign updater")])]

GEO = {}    # id -> (x, y, w, h)
BORDERS = []   # zone / sub-zone frames (x0, y0, x1, y1)
def overview_svg():
    out = []; boxes = []; y = 20; GEO.clear(); BORDERS.clear()
    for label, col, rows in D0_DATA():
        ly0 = y + 0; y += 16
        for row in rows:
            hmax = 0; cells = []
            for id_, colno, n, cls, title, lines in row:
                x = cx(colno); w = span(colno, n); s, h = box(x, y, w, cls, title, lines)
                cells.append(s); GEO[id_] = (x, y, w, h); hmax = max(hmax, h)
            # equalise heights within a row (visual rhythm)
            for id_ in [r[0] for r in row]:
                x, yy, w, h = GEO[id_]; GEO[id_] = (x, yy, w, hmax)
            cells = [re.sub(r'height="(\d+)" rx="11"', f'height="{hmax}" rx="11"', s_, 1) for s_ in cells]
            boxes.extend(cells); y += hmax + ROWGAP
        ly1 = y - ROWGAP + 12
        BORDERS.append((X0 - 12, ly0, W0 - 3, ly1))
        out.insert(0, zone(X0 - 12, ly0, W0 - 3 - (X0 - 12), ly1 - ly0, col) + band(10, ly0, 108, ly1 - ly0, col, label.split("|")))
        y = ly1 + LAYGAP
    # sub-zone titles for L2 (cluster vs user machine)
    cx0, cy0, cw0, ch0 = GEO["C1"]; x5, y5, w5, h5 = GEO["C5"]; x4, y4, w4, h4 = GEO["C4"]; x8, y8, w8, h8 = GEO["C8"]
    BORDERS.append((cx0 - 6, cy0 - 4, x4 + w4 + 6, y4 + h4 + 4)); BORDERS.append((x5 - 6, y5 - 4, x8 + w8 + 6, y8 + h8 + 4))
    out.append(f'<rect class="zone zone-sub" x="{cx0 - 6}" y="{cy0 - 4}" width="{x4 + w4 - cx0 + 12}" height="{y4 + h4 - cy0 + 8}" rx="9" fill="none"/>'
               f'<text class="zs" x="{x4 + w4 + 3}" y="{cy0 - 7}" text-anchor="end">' + T("Cluster AgentOS", "AgentOS cluster") + '</text>')
    out.append(f'<rect class="zone zone-sub" x="{x5 - 6}" y="{y5 - 4}" width="{x8 + w8 - x5 + 12}" height="{y8 + h8 - y5 + 8}" rx="9" fill="none"/>'
               f'<text class="zs" x="{x8 + w8 + 3}" y="{y5 - 7}" text-anchor="end">' + T("Máy user · RAI Cowork", "User PC · RAI Cowork") + '</text>')
    out.extend(boxes)
    # cross-cutting bands
    for label, items in XBANDS():
        # lay pills out first (wrapping onto extra lines when the band is full), then draw the band at the measured height
        x = X0 + 225; line = 0; pills = []
        for it in items:
            w = est(it, "bd") + 22
            if x + w > W0 - 12: x = X0 + 225; line += 1
            pills.append((x, line, w, it)); x += w + 8
        h = 44 + 34 * line
        out.append(zone(X0 - 12, y, W0 - 3 - (X0 - 12), h, "var(--l4)", dashed=True))
        out.append(f'<text class="bt" x="{X0}" y="{y + 27}">{label}</text>')
        for px, ln, w, it in pills:
            py = y + 8 + 34 * ln
            out.append(f'<rect class="box" x="{px:.0f}" y="{py}" width="{w:.0f}" height="28" rx="14"/><text class="bd" x="{px + w / 2:.0f}" y="{py + 18}" text-anchor="middle">{it}</text>')
        y += h + 10
    # arrows (structural: who talks to whom), routed through the gaps between layers / columns
    USED.clear()
    for bx0, by0, bx1, by1 in BORDERS:           # reserve the border lines so no arrow is painted on (or hugs) a frame
        for d in (-6, -3, 0, 3, 6):
            USED.append(("v", bx0 + d, by0, by1)); USED.append(("v", bx1 + d, by0, by1))
            USED.append(("h", by0 + d, bx0, bx1)); USED.append(("h", by1 + d, bx0, bx1))
    for a, b, cls in ARROWS:
        out.append(f'<path class="edge {cls}" style="marker-end:url(#arrO)" d="{_d(route(a, b))}"/>')
    y += 6
    cap = T("Một trang, toàn bộ thành phần v3 (A..E, X1–X3). Mã thành phần trùng với D2/D2a/D2b/D3/D7–D11; chip = trạng thái so với v2. Mũi tên = kênh gọi chính (xanh lá = đường mới tới máy user, tím = ra/vào hệ thống ngoài, cam = kênh first-party qua BFF); luồng chi tiết và phản hồi xem D2a/D2b/D3.",
            "One page, every v3 component (A..E, X1–X3). Component codes match D2/D2a/D2b/D3/D7–D11; chip = status vs v2. Arrows = main call paths (green = new path to the user PC, purple = to/from external systems, orange = first-party channel via the BFF); detailed flows and responses are in D2a/D2b/D3.")
    import textwrap
    for i, ln in enumerate(textwrap.wrap(cap, 150)):
        out.append(f'<text class="el" x="{X0}" y="{y + 12 + 14 * i}">{ln}</text>')
    H = y + 14 * (i + 1) + 14
    return (f'<svg viewBox="0 0 {W0} {H:.0f}" role="img" aria-label="' + T("D0 toàn cảnh chi tiết v3 một trang", "D0 one-page detailed overview of v3") + '">\n      '
            '<defs><marker id="arrO" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" style="fill:var(--muted)"/></marker></defs>\n      '
            + "\n      ".join(out) + '\n    </svg>')

# ---------- routing on GEO (orthogonal, through gaps; collision-checked) ----------
ARROWS = [("A1", "A6", "msg-dev"), ("A6", "B0", ""), ("A4", "B5", "edge-out"), ("A4", "B6", "edge-out"),
          ("B0", "B1", ""), ("B1", "B2", ""), ("B2", "B3", ""), ("B3", "B4", ""), ("B4", "C1", ""), ("B4", "C4", "edge-new"),
          ("C4", "C5", "edge-new"), ("C5", "C7", "edge-new"), ("C7", "D5", "edge-out"), ("B6", "D1", "edge-out"), ("D1", "D5", "edge-out"),
          ("C1", "E2", ""), ("B4", "E1", ""), ("E7", "D7", "edge-out"), ("D7", "E1", "edge-out")]
def _rect(k): x, y, w, h = GEO[k]; return (x, y, x + w, y + h)
def _hits(seg, skip):
    (x1, y1), (x2, y2) = seg; xa, xb = min(x1, x2), max(x1, x2); ya, yb = min(y1, y2), max(y1, y2)
    for k in GEO:
        if k in skip: continue
        bx0, by0, bx1, by1 = _rect(k)
        if xa < bx1 - 0.5 and xb > bx0 + 0.5 and ya < by1 - 0.5 and yb > by0 + 0.5: return k
    return None
USED = []   # (orientation, coord, lo, hi) of segments already drawn — a new path may not run on top of one
def _shared(pts):
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if abs(x1 - x2) + abs(y1 - y2) < 10: continue
        if abs(x1 - x2) < 0.5:
            lo, hi = sorted((y1, y2))
            for o, c, a, b in USED:
                if o == "v" and abs(c - x1) < 3.5 and lo < b - 2 and hi > a + 2: return True
        else:
            lo, hi = sorted((x1, x2))
            for o, c, a, b in USED:
                if o == "h" and abs(c - y1) < 3.5 and lo < b - 2 and hi > a + 2: return True
    return False
def _conf(pts):
    r = set()
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if abs(x1 - x2) + abs(y1 - y2) < 10: continue
        for o, c, a_, b_ in USED:
            if abs(x1 - x2) < 0.5 and o == "v" and abs(c - x1) < 3.5 and min(y1, y2) < b_ - 2 and max(y1, y2) > a_ + 2: r.add(("V", round(c), round(a_), round(b_)))
            if abs(x1 - x2) >= 0.5 and o == "h" and abs(c - y1) < 3.5 and min(x1, x2) < b_ - 2 and max(x1, x2) > a_ + 2: r.add(("H", round(c), round(a_), round(b_)))
    return sorted(r)
def _nshared(pts): return len(_conf(pts))
def _use(pts):
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if abs(x1 - x2) + abs(y1 - y2) < 10: continue
        if abs(x1 - x2) < 0.5: USED.append(("v", x1, *sorted((y1, y2))))
        else: USED.append(("h", y1, *sorted((x1, x2))))
def _ok(pts, skip): return all(_hits((pts[i], pts[i + 1]), skip) is None for i in range(len(pts) - 1))
def _e(k):
    x, y, w, h = GEO[k]
    return dict(l=(x, y + h / 2), r=(x + w, y + h / 2), t=(x + w / 2, y), b=(x + w / 2, y + h), cx=x + w / 2, cy=y + h / 2, x=x, y=y, w=w, h=h)
def _gaps():
    """(mid, lo, hi) of the free horizontal corridors between consecutive box rows (any layer)"""
    ys = sorted({(y, y + h) for x, y, w, h in GEO.values()})
    out = []
    for (a0, a1), (b0, b1) in zip(ys, ys[1:]):
        if b0 > a1 + 8: out.append(((a1 + b0) / 2, a1 + 4, b0 - 4))
    return out
def _offs(g):
    """bus offsets inside a corridor, 4 u apart, centre first"""
    mid, lo, hi = g; out = [0]; k = 6
    while mid + k <= hi or mid - k >= lo:
        if mid + k <= hi: out.append(k)
        if mid - k >= lo: out.append(-k)
        k += 6
    return out
def _dxs(w):
    out = [0]; k = 24
    while k <= w / 2 - 18: out += [k, -k]; k += 24
    return out
def _cands(a, b):
    """lazy candidate generator: direct → corridor buses (offset variants) → trunk lanes; exits/entries spread along edges"""
    A, Tt = _e(a), _e(b); gaps = _gaps()
    down = Tt['cy'] > A['cy']
    if abs(A['cy'] - Tt['cy']) < 4:
        for dy in (0, -14, 14):
            yield [(A['r'][0], A['cy'] + dy), (Tt['l'][0], Tt['cy'] + dy)] if A['cx'] < Tt['cx'] else [(A['l'][0], A['cy'] + dy), (Tt['r'][0], Tt['cy'] + dy)]
    sy = A['y'] + A['h'] if down else A['y']; ty = Tt['y'] if down else Tt['y'] + Tt['h']
    G1 = min([g for g in gaps if (g[0] > A['cy']) == down] or [(sy, sy, sy)], key=lambda g: abs(g[0] - sy))
    G2 = min([g for g in gaps if (g[0] < Tt['cy']) == down] or [(ty, ty, ty)], key=lambda g: abs(g[0] - ty))
    same = abs(G1[0] - G2[0]) < 1
    offs = [(o, o) for o in _offs(G1)] if same else [(o1, o2) for o1 in _offs(G1) for o2 in _offs(G2)]
    sx_r = A['x'] + A['w'] + 7; sx_l = A['x'] - 7; tx_r = Tt['x'] + Tt['w'] + 7; tx_l = Tt['x'] - 7
    lanes = [A['x'] - 7, A['x'] + A['w'] + 7, Tt['x'] - 7, Tt['x'] + Tt['w'] + 7]
    lanes += [cx(i) - GAP / 2 + d for i in range(1, NCOL) for d in (0, -5, 5)]
    xr = cx(NCOL - 1) + CWD + 7
    lanes += [X0 - 13, X0 - 19, X0 - 25, X0 - 31, X0 - 37, xr + 6, xr + 12, xr + 18, xr + 24, xr + 30]
    for (o1, o2) in offs:
        g1 = G1[0] + o1; g2 = G2[0] + o2
        for dxs in _dxs(A['w']):
            for dxt in _dxs(Tt['w']):
                src = (A['cx'] + dxs, sy); dst = (Tt['cx'] + dxt, ty)
                if same:
                    yield [src, (src[0], g1), (dst[0], g1), dst]
                else:
                    for ch in lanes: yield [src, (src[0], g1), (ch, g1), (ch, g2), (dst[0], g2), dst]
        for dy in (0, -14, 14):
            for sa, sx in (((A['x'] + A['w'], A['cy'] + dy), sx_r), ((A['x'], A['cy'] + dy), sx_l)):
                for dxt in _dxs(Tt['w']):
                    dst = (Tt['cx'] + dxt, ty)
                    if same: yield [sa, (sx, sa[1]), (sx, g1), (dst[0], g1), dst]
                    else:
                        for ch in lanes: yield [sa, (sx, sa[1]), (sx, g1), (ch, g1), (ch, g2), (dst[0], g2), dst]
                for dyt in (0, -14, 14):
                    for tb, tx in (((Tt['x'] + Tt['w'], Tt['cy'] + dyt), tx_r), ((Tt['x'], Tt['cy'] + dyt), tx_l)):
                        if same: yield [sa, (sx, sa[1]), (sx, g1), (tx, g1), (tx, tb[1]), tb]
                        else:
                            for ch in lanes: yield [sa, (sx, sa[1]), (sx, g1), (ch, g1), (ch, g2), (tx, g2), (tx, tb[1]), tb]
def route(a, b):
    skip = {a, b}; best = None; n_ok = 0
    for cnd in _cands(a, b):
        if not _ok(cnd, skip): continue
        if not _shared(cnd): _use(cnd); return cnd
        n_ok += 1
        if n_ok <= 400:
            n = _nshared(cnd)
            if best is None or n < best[0]: best = (n, cnd)
    if best:
        print("WARN shared lane", a, b, "min conflicts", best[0], _conf(best[1])[:4], file=sys.stderr); _use(best[1]); return best[1]
    print("WARN no collision-free route", a, b, file=sys.stderr); return next(_cands(a, b))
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

# ---------- splice into the docs ----------
H3_D1 = {"vi": "    <h3>D1 · Hierarchy theo layer (cùng hệ hình với D2)</h3>", "en": "    <h3>D1 · Hierarchy by layer (same scheme as D2)</h3>"}
H3_D0 = {"vi": "    <h3>D0 · Toàn cảnh chi tiết — một trang, mọi thành phần</h3>", "en": "    <h3>D0 · Detailed overview — one page, every component</h3>"}
P_D0 = {"vi": '    <p class="muted">Bức tranh tổng hợp để đọc một lần: 5 layer, 2 vùng thực thi (cluster · máy user), 3 băng xuyên suốt (danh tính · quan sát · triển khai) và mọi thành phần với công nghệ đã chốt ở vòng 3 (BFF Fastify, Edge Gateway Rust, Local Runtime Tauri Rust + extension TS, DB mới, ETL từ v2). D2 bên dưới là bản rút gọn cùng mã thành phần; D2a/D2b/D3 chiếu luồng lên cùng bố cục.</p>',
        "en": '    <p class="muted">The whole picture in one read: 5 layers, 2 execution zones (cluster · user PC), 3 cross-cutting bands (identity · observability · deployment) and every component with the round-3 technology decisions (Fastify BFF, Rust Edge Gateway, Tauri Rust Local Runtime + TS extension, new DB, ETL from v2). D2 below is the condensed view with the same component codes; D2a/D2b/D3 project the flows onto that layout.</p>'}
H3_DELTA = {"vi": "    <h3>Kiến trúc đổi gì từ v2 → v3 (để chạy được §9/§10/§11)</h3>", "en": "    <h3>What changes in the architecture from v2 → v3 (to make §9/§10/§11 work)</h3>"}

def splice(lang):
    global LANG; LANG = lang
    p = DOCS[lang]; s = open(p, encoding="utf-8").read()
    # D1: replace the svg right after its h3
    i = s.index(H3_D1[lang]); j = s.index("</svg>", i) + len("</svg>")
    k = s.index("<svg", i)
    s = s[:k] + hier_svg() + s[j:]
    # D0: insert (or replace) before the delta table h3 in §2
    blk = H3_D0[lang] + "\n" + P_D0[lang] + "\n    " + overview_svg() + "\n\n"
    if H3_D0[lang] in s:
        a = s.index(H3_D0[lang]); b = s.index(H3_DELTA[lang]); s = s[:a] + blk + s[b:]
    else:
        b = s.index(H3_DELTA[lang]); s = s[:b] + blk + s[b:]
    if ERR:
        print("\n".join(ERR)); sys.exit(f"{len(ERR)} text overflow(s) in {lang} — shorten the strings above")
    s = _put_table(s, H3_D1[lang], d1_table()); s = _put_table(s, H3_D0[lang], d0_table())
    open(p, "w", encoding="utf-8").write(s)
    subprocess.run([sys.executable, "-I", "docs/architecture/_tools/fit-svg-text.py", p], check=True)
    bad = [(a, b) for a, b, _ in ARROWS if not _ok(route(a, b), {a, b})]
    print(lang, "ok · D0 boxes:", len(GEO), "· arrow collisions:", bad)


# ---------- description tables under D0 (every component) and D1 (every tier) ----------
import importlib.util as _ilu
_spec = _ilu.spec_from_file_location("_layers", "docs/architecture/_tools/gen-v3-layer-diagrams.py"); _layers = _ilu.module_from_spec(_spec); _spec.loader.exec_module(_layers)
STATUS = _layers.STATUS
TECH = {"A1": "Rust · Tauri 2 + WebView TS", "A2": "TypeScript · React (ui-v2)", "A5": "Rust · Tauri 2 (iOS/Android)", "A3": "FPT Chat API", "A4": "A2A / MCP client", "A6": "TypeScript · Node · Fastify",
        "A7": "HTTPS · JSON-RPC", "B0": "Python · FastAPI + Granian", "B1": "Python", "B2": "Python + pgvector", "B3": "Python (policy_dsl)", "B4": "Python · Temporal SDK", "B5": "Python · a2a-sdk", "B6": "Python · mcp SDK",
        "B7": "PostgreSQL", "B8": "Redis pub/sub", "C1": "Python · polars", "C2": "Python", "C3": "Python · Playwright", "C4": "Rust · tokio + axum", "C5": "Rust (Tauri)", "C6": "Rust (Tauri)", "C7": "TypeScript · MV3",
        "C8": "Rust + Markdown", "D1": "Python", "D2": "Python · httpx", "D3": "Python", "D4": "Python", "D5": "Rust / Python (OSS)", "D7": "Python (job)", "E1": "PostgreSQL + pgvector", "E2": "S3 API",
        "E3": "Redis 7", "E4": "vLLM (GPU)", "E5": "pgvector", "E6": "PostgreSQL", "E7": "AgentOps v2", "E8": "Keycloak", "E9": "Temporal"}
EXTRA = {
 "A7": ("Kênh vào core không qua BFF: webhook FPT Chat (hoãn) và A2A / MCP từ agent ngoài; xác thực JWT Keycloak hoặc card JWS", "Channels into core that bypass the BFF: FPT Chat webhook (deferred) and A2A / MCP from external agents; authenticated by Keycloak JWT or JWS card", "services/api/routes_a2a.py · routes_mcp.py"),
 "B0": ("Domain API: resource không tiền tố version (/workers · /skills · /workflows · /runs · /devices · /brain · /catalog · /issues); vòng đời publish · pin · clone · deprecate", "Domain API: version-less resources (/workers · /skills · /workflows · /runs · /devices · /brain · /catalog · /issues); lifecycle publish · pin · clone · deprecate", "services/api/ (mở rộng, codemod tên mới)"),
 "D7": ("Job ETL v2 → v3: idempotent, watermark per entity, đối soát số dòng / checksum; workflow + version, recording, KB, user/role/tenant, run ≤ 90 ngày; chuyển theo bộ phận", "v2 → v3 ETL job: idempotent, per-entity watermark, row-count / checksum reconciliation; workflows + versions, recordings, KB, users/roles/tenants, runs ≤ 90 days; department by department", "mới · services/etl/ — ADR-0069"),
 "E8": ("Keycloak realm AgentOS: client rai-cowork (PKCE), bff, mcp-gateway; broker SSO công ty; claim worker_id cho service principal", "AgentOS Keycloak realm: clients rai-cowork (PKCE), bff, mcp-gateway; brokers company SSO; worker_id claim for service principals", "infra/keycloak/ (mở rộng)"),
 "E9": ("Temporal server riêng của deployment AgentOS: namespace agentos, schedules, history, replay test", "The AgentOS deployment's own Temporal server: namespace agentos, schedules, history, replay tests", "infra/temporal/ · agentos-infra"),
}
XDESC0 = list(_layers.XDESC) + [("X3", "Triển khai", "Deployment", "kind ho-agentops: namespace agentos + agentos-infra, host agentos.test; chart agentos-api · bff · ui · worker · edge-gateway · mcp-gateway; contract-first (OpenAPI + JSON Schema → codegen TS/Rust/Py); ký số Win/mac, updater minisign", "kind ho-agentops: namespaces agentos + agentos-infra, host agentos.test; charts agentos-api · bff · ui · worker · edge-gateway · mcp-gateway; contract-first (OpenAPI + JSON Schema → TS/Rust/Py codegen); Win/mac signing, minisign updater", "infra/helm/ · contracts/ — ADR-0069")]
def esc(t): return t.replace("<", "&lt;").replace(">", "&gt;")
def d0_table():
    rows = [f'<tr><th>{T("Mã", "Code")}</th><th>{T("Thành phần", "Component")}</th><th>{T("Công nghệ", "Technology")}</th><th>{T("Vai trò", "Role")}</th><th>{T("Trạng thái", "Status")}</th><th>{T("Code home", "Code home")}</th></tr>']
    for label, col, layer_rows in D0_DATA():
        for row in layer_rows:
            for id_, colno, n, cls, title, lines in row:
                vi, en, home = (_layers.COMP.get(id_) or EXTRA[id_]); st = STATUS[cls]
                name = title.split(" · ", 1)[1] if " · " in title else title
                rows.append(f'<tr><td><b>{id_}</b></td><td>{esc(name)}</td><td>{TECH[id_]}</td><td>{esc(T(vi, en))}</td><td>{T(*st)}</td><td><code>{esc(home)}</code></td></tr>')
    for k, nvi, nen, vi, en, home in XDESC0:
        rows.append(f'<tr><td><b>{k}</b></td><td>{T(nvi, nen)}</td><td>—</td><td>{esc(T(vi, en))}</td><td>{T("xuyên suốt", "cross-cutting")}</td><td><code>{esc(home)}</code></td></tr>')
    return ('<p class="muted"><b>' + T("Mô tả từng thành phần trong D0", "Each component in D0") + '</b></p>\n    <div class="tablewrap"><table>\n      ' + "\n      ".join(rows) + '\n    </table></div>')
D1_ROWS = [
 ("Pháp nhân", "Legal entity", "tenants (fptshop · long_chau · ho)", "tenant_id lấy từ token Keycloak; tường dữ liệu tuyệt đối giữa hai pháp nhân; HO chỉ đọc/tổng hợp theo policy", "tenant_id comes from the Keycloak token; absolute data wall between the two entities; HO reads/aggregates only under policy", "FPTShop · Long Châu"),
 ("Khối · Phòng ban", "Division · Department", "org_units (kind=division|department)", "Cây tổ chức thật, đồng bộ từ HRM / claim SSO Inside, admin sửa được; không còn 7 category kỹ thuật", "The real org tree, synced from HRM / Inside SSO claims, editable by admins; no more 7 technical categories", "Tài chính – Kế toán · Nhân sự"),
 ("Bộ phận", "Section", "org_units (parent_id)", "Đơn vị con của phòng ban; không bắt buộc với nhân viên số cá nhân", "Child unit of a department; optional for personal Digital Workers", "Đối soát thanh toán · C&amp;B"),
 ("Chức danh", "Job role", "job_roles (default_level, default_skill_types)", "Mức tự chủ mặc định L0–L5 và bộ kỹ năng mặc định của một vị trí; thay cột archetype cũ", "Default autonomy L0–L5 and the default skill set of a position; replaces the old archetype column", "Kế toán đối soát (L3)"),
 ("Nhân viên số = Agent", "Digital Worker = Agent", "workers (persona, manager_sub, owner_sub, workplace, visibility)", "Danh tính bền có persona \"An X\", có quản lý là người, sở hữu nhiều quy trình; dùng chung (bộ phận) hoặc cá nhân (một người tạo)", "A durable identity with an \"An X\" persona, a human manager, owning many workflows; shared (department) or personal (created by one user)", "An Soát · An Thư"),
 ("Quy trình", "Workflow", "workflows + workflow_versions (bất biến) · schedules", "DAG Temporal thuộc một nhân viên số; run ghim phiên bản; bước placement server | device", "A Temporal DAG owned by one Digital Worker; runs pin a version; steps are placed server | device", "Đối soát MBBank · Xin nghỉ phép"),
 ("Kỹ năng", "Skill", "skills + skill_versions · skill_types (archetype)", "Node của quy trình = archetype đã cấu hình, không tên người; catalog theo scope personal/department/tenant/ho; 7 nhóm kỹ thuật chỉ hiện trong màn dạy việc / Admin", "A workflow node = a configured archetype with no person name; catalog scoped personal/department/tenant/ho; the 7 technical groups appear only in the teach screen / Admin", "fetch · reconcile · report · mcp.call"),
 ("Ca làm / Bước · Bàn làm việc", "Shift / Step · Workstation", "runs · run_steps · edge_devices", "Thuộc tính vận hành của nhân viên số (không phải tầng tổ chức): mỗi lần chạy là một Ca làm; máy user đã liên kết là Bàn làm việc", "Operational attributes of a Digital Worker (not organisational tiers): each run is a Shift; a linked user PC is a Workstation", "run wf_… · máy của Lan"),
]
def d1_table():
    rows = [f'<tr><th>{T("Tầng", "Tier")}</th><th>{T("Bảng / code", "Table / code")}</th><th>{T("Ý nghĩa", "Meaning")}</th><th>{T("Ví dụ trên hình", "Example on the drawing")}</th></tr>']
    for vi, en, code, dvi, den, ex in D1_ROWS:
        rows.append(f'<tr><td><b>{T(vi, en)}</b></td><td><code>{esc(code)}</code></td><td>{esc(T(dvi, den))}</td><td>{ex}</td></tr>')
    return ('<p class="muted"><b>' + T("Mô tả từng tầng trong D1", "Each tier in D1") + '</b></p>\n    <div class="tablewrap"><table>\n      ' + "\n      ".join(rows) + '\n    </table></div>')
MARK = "<!-- gen-table -->"
def _put_table(s, h3, tab):
    i = s.index(h3); j = s.index("</svg>", i) + len("</svg>"); k = s.find(MARK, j)
    if k != -1 and k < s.index("<h3", j):
        e = s.index("</table></div>", k) + len("</table></div>"); return s[:j] + "\n    " + MARK + "\n    " + tab + s[e:]
    return s[:j] + "\n    " + MARK + "\n    " + tab + s[j:]

if __name__ == "__main__":
    for lang in (sys.argv[1:] or ("vi", "en")): splice(lang)
