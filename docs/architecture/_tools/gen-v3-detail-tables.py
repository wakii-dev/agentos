# Inserts (idempotently) component + flow description tables under the three hand-drawn component diagrams
# D7 (Intent Gateway), D8 (Personal Notebook) and D11 (A2A) in BOTH language editions of
# docs/architecture/v3-digital-workforce-architecture{,.en}.html. The SVGs themselves are not touched.
# Run: python3 -I docs/architecture/_tools/gen-v3-detail-tables.py
DOCS = {"vi": "docs/architecture/v3-digital-workforce-architecture.html", "en": "docs/architecture/v3-digital-workforce-architecture.en.html"}
LANG = "vi"
def T(vi, en): return vi if LANG == "vi" else en
MARK = "<!-- gen-table-static -->"

# (component, vi role, en role, code / contract)
D7_COMP = [
 ("A1 · A2 · A5 → A6 BFF", "Ba kênh first-party vào qua BFF (cookie HttpOnly / bearer); A3 webhook (hoãn) và A4 A2A/MCP vào thẳng core", "The three first-party channels enter through the BFF (HttpOnly cookie / bearer); A3 webhook (deferred) and A4 A2A/MCP go straight into core", "services/bff/ · routes_a2a.py · routes_mcp.py"),
 ("S0 · Guard + Redactor", "check_input có sẵn, fail-closed; redact PII trước khi bất kỳ model nào thấy câu hỏi", "Existing check_input, fail-closed; PII redacted before any model sees the utterance", "ai/guard/ · ai/redactor.py"),
 ("S1 · Context Assembler", "Gom ngữ cảnh xác định: principal, RBAC, nhân viên số đang nói chuyện, kỹ năng/quy trình user được phép, máy đã liên kết, persona_bundle từ sổ tay", "Deterministic context: principal, RBAC, the Digital Worker in the conversation, skills/workflows the user may use, linked devices, persona_bundle from the notebook", "ai/intent/context.py (mới)"),
 ("S2 · T0 Router", "kNN trên intent_example (pgvector), nhãn mở; lọc RBAC trong SQL TRƯỚC khi tính similarity ⇒ không rò nhãn", "kNN over intent_example (pgvector), open labels; RBAC filtered in SQL BEFORE similarity ⇒ no label leak", "ai/intent/router.py (tổng quát hoá kb_answer_router)"),
 ("S3 · T1 Decision", "Readout logprob trên Gemma 4 tự host: Choice giữa top-k (ký hiệu 1 token A/B/C), Noul \"hỏi hay làm\"; chỉ chọn trong ứng viên harness đưa, không bao giờ quyết quyền/L/ngày", "Logprob readout on self-hosted Gemma 4: Choice among top-k (1-token symbols A/B/C), Noul \"ask or act\"; only picks among harness-supplied candidates, never decides rights/L/dates", "llm_decision.py · tier decision — ADR-0063"),
 ("S4 · Plan Compiler", "JobPlan typed từ schema của đích (tham số, thiếu gì); forced tool-call; thiếu ⇒ clarify, không chạy", "Typed JobPlan from the target's schema (params, what is missing); forced tool-call; missing ⇒ clarify, never run", "ai/intent/plan.py (mới) · contracts/"),
 ("S5 · Policy Gate", "policy_dsl + delegation L0–L5 + 4 chế độ làm việc dưới trần policy; hiệu ứng ghi ⇒ xem trước + duyệt (plan_hash)", "policy_dsl + delegation L0–L5 + 4 working modes under the policy cap; write effects ⇒ preview + approval (plan_hash)", "policy_dsl.py · delegation_hint.py"),
 ("S6 · Dispatcher", "Theo kind: kb_answer · run_workflow · run_skill (quy trình tạm) · action (tools/call) · brain · teach · clarify — một executor Temporal", "By kind: kb_answer · run_workflow · run_skill (ephemeral workflow) · action (tools/call) · brain · teach · clarify — one Temporal executor", "ai/intent/dispatch.py (mới)"),
 ("S7 · Trả lời + học + đo", "Giữ chữ tới khi verifier + check_output qua; ghi intent_event + metric; câu đã xác nhận → intent_example owner-scoped (thăng tenant-wide bằng job có re-eval)", "Hold text until verifier + check_output pass; write intent_event + metrics; confirmed utterances → owner-scoped intent_example (tenant-wide promotion by a re-evaluated job)", "intent_event · agentos_intent_route_total"),
 ("Dữ liệu", "intent_example (tenant, owner, label) sinh từ quy trình/kỹ năng/tool/FAQ; Settings ngưỡng τ_intent · τ_clarify · k hiệu chỉnh bằng bake-off; registry workers/workflows/job_roles/skills; chỉ mục sổ tay", "intent_example (tenant, owner, label) generated from workflows/skills/tools/FAQ; threshold Settings τ_intent · τ_clarify · k tuned by bake-off; registry workers/workflows/job_roles/skills; notebook index", "PG + pgvector · Settings"),
 ("Đích thực thi", "kb_answer (cascade + verifier, giữ) · run_workflow / run_skill (Temporal) · action (ADR-0053) · brain (§8) · teach (wizard / ghi thao tác) · clarify (hỏi lại có lựa chọn)", "kb_answer (cascade + verifier, kept) · run_workflow / run_skill (Temporal) · action (ADR-0053) · brain (§8) · teach (wizard / recording) · clarify (ask back with choices)", "workflow.py · routes_mcp.py · brain/"),
]
D7_FLOW = [
 ("Kênh → S0", "Lượt chat vào guard, redact PII ngay tại S0; bị chặn ⇒ trả copy an toàn, không đi tiếp", "The chat turn enters the guard (redaction happens at S0); blocked ⇒ safe copy returned, nothing continues", "check_input"),
 ("S0 → S1 → S2", "Ngữ cảnh + câu đã redact → kNN trả top-k nhãn trong phạm vi RBAC của user", "Context + redacted utterance → kNN returns the top-k labels within the user's RBAC scope", "SQL WHERE tenant/RBAC → ORDER BY cosine"),
 ("S2 → S3", "margin nhỏ hơn τ_clarify ⇒ gọi T1 readout; margin lớn ⇒ bỏ qua T1", "margin below τ_clarify ⇒ call the T1 readout; large margin ⇒ skip T1", "DecisionRequest (1-token symbols)"),
 ("S3 → S4", "Nhãn chọn + Noul → biên dịch JobPlan theo schema đích; thiếu tham số ⇒ clarify về bề mặt", "Chosen label + Noul → compile the JobPlan against the target schema; missing params ⇒ clarify to the surface", "JobPlan JSON Schema"),
 ("S4 → S5 → S6", "Policy gate deny→ask→allow rồi dispatch theo kind; ask ⇒ human_tasks + overlay/inbox", "Policy gate deny→ask→allow, then dispatch by kind; ask ⇒ human_tasks + overlay/inbox", "human_tasks"),
 ("S6 → S7 → kênh", "Kết quả / tiến độ về bề mặt dưới dạng thẻ typed; metric + intent_event", "Result / progress back to the surface as typed cards; metrics + intent_event", "chat_card.schema.json · SSE"),
 ("Nét đứt \"học\"", "Câu user đã xác nhận quay về intent_example (owner-scoped) — độ chính xác tăng bằng dữ liệu, không bằng prompt", "Confirmed utterances flow back into intent_example (owner-scoped) — accuracy grows through data, not prompts", "intent_example origin=confirmed"),
]
D8_COMP = [
 ("~/RAI Cowork/brain/ (máy user)", "Thư mục markdown user sở hữu: BRAIN.md · persona.md · style.md · ways-of-working.md · audiences/ · templates/ · memory/ · notes/; mở bằng editor bất kỳ; injection trong md = DATA", "A user-owned markdown folder: BRAIN.md · persona.md · style.md · ways-of-working.md · audiences/ · templates/ · memory/ · notes/; any editor; injection in md = DATA", "ADR-0065"),
 ("Watcher + Sync client", "Theo dõi thay đổi, đồng bộ 2 chiều với S3; xung đột = giữ cả hai và hỏi user; thư mục \"chỉ trên máy\" (local_only) không rời máy", "Watches changes, two-way sync with S3; conflict = keep both and ask the user; \"local only\" folders never leave the PC", "apps/cowork/src-tauri/brain/"),
 ("Chỉ mục lexical cục bộ", "Trả lời kind=brain khi offline", "Answers kind=brain while offline", "Tauri (Rust)"),
 ("Cowork UI \"Sổ tay của tôi\"", "Xem/sửa, duyệt mục nhớ đề xuất, nhật ký đọc của nhân viên số", "View/edit, review memory proposals, the Digital Worker's read log", "ui-v2 trong WebView"),
 ("Policy Enforcer", "Sổ tay ≠ policy: không mục nào đổi quyền / allowlist / hạ cấp duyệt; policy pack ký luôn thắng", "Notebook ≠ policy: no entry can change rights / allowlists / approval level; the signed policy pack always wins", "C6"),
 ("API /brain/*", "Owner-only, tenant_of, audit; admin chỉ thấy metadata; export / xoá là quyền của user", "Owner-only, tenant_of, audited; admins see metadata only; export / delete belong to the user", "services/api/routes_brain.py (mới)"),
 ("Brain store (S3) + user_brain_files (PG)", "brain/<tenant>/<user_sub>/ có versioning, mã hoá at-rest; PG giữ path · hash · version · local_only", "brain/<tenant>/<user_sub>/ with versioning, encrypted at rest; PG keeps path · hash · version · local_only", "s3_client.py · migrations/brain.py"),
 ("Indexer", "Redact + cap có sẵn → chunk md → embedding → typed_store ns agent_id = user:<sub>; recall theo nghĩa", "Existing redact + cap → chunk md → embeddings → typed_store ns agent_id = user:<sub>; semantic recall", "runtime/brain/indexer.py (mới)"),
 ("Bundle builder", "BRAIN.md + persona/style + audience + recall, cap token; log \"bundle\" vào ai_invocations", "BRAIN.md + persona/style + audience + recall, token-capped; logs \"bundle\" into ai_invocations", "runtime/brain/bundle.py (mới)"),
 ("Style lint (xác định)", "Xưng hô · từ cấm · ngôn ngữ; chỉ quan sát bằng metric, không chặn", "Forms of address · banned words · language; observe-only via metrics, never blocks", "kb_tone (tái dùng)"),
 ("Memory proposal queue", "Agent đề xuất mục nhớ → user xác nhận (auto cho low-risk theo policy, có audit); agent không tự ghi persona/style", "The agent proposes memory items → the user confirms (auto for low-risk per policy, audited); the agent never writes persona/style itself", "human_tasks catalog=memory_proposal"),
 ("Ai dùng persona_bundle", "Cổng ý định S1, kỹ năng sinh nội dung (narrative/report/notify), chat trong Cowork với nhân viên số cá nhân. KHÔNG: KB chính thức (giữ Tím + verifier, OQ-14) và nhân viên số dùng chung (dùng persona chức danh)", "Intent Gateway S1, content-generating skills (narrative/report/notify), Cowork chat with the personal Digital Worker. NOT: the official KB (keeps Tím + verifier, OQ-14) and shared Digital Workers (job-role persona)", "§7 · kỹ năng · Cowork"),
]
D8_FLOW = [
 ("Sửa md → watcher → sync → store", "User sửa style.md; hash đổi; sync đẩy phiên bản mới lên S3 và ghi user_brain_files", "The user edits style.md; the hash changes; sync pushes the new version to S3 and records user_brain_files", "PUT /brain/files/{path}"),
 ("Store → indexer → chỉ mục", "Indexer redact + chunk + embed vào typed_store ns user:<sub>", "The indexer redacts + chunks + embeds into typed_store ns user:<sub>", "typed_store"),
 ("Chỉ mục → bundle → S1 / kỹ năng", "Bundle builder ghép BRAIN.md + persona/style + audience + recall (cap) cho Cổng ý định và kỹ năng sinh nội dung", "The bundle builder assembles BRAIN.md + persona/style + audience + recall (capped) for the Intent Gateway and content skills", "persona_bundle ≤ 2 500 token"),
 ("Agent → proposal queue → user → md", "Nhân viên số đề xuất mục nhớ; user duyệt trong Cowork; mục được ghi vào memory/ và sync", "The Digital Worker proposes a memory item; the user approves in Cowork; the item lands in memory/ and syncs", "memory_proposal"),
 ("Audit", "Mỗi lần đọc/ghi sổ tay ghi sự kiện (file, lý do, run_id) và hiện cho user: \"đã dùng style.md để soạn email này\"", "Every notebook read/write logs an event (file, reason, run_id) shown to the user: \"used style.md to draft this email\"", "brain_access_log"),
]
D11_COMP = [
 ("Registry Agent Card", "Card JWS cho mỗi nhân viên số + card tổng AgentOS; allowlist card ngoài; JWKS đăng ký trước (không TOFU)", "JWS card per Digital Worker + the AgentOS root card; allowlist of external cards; pre-registered JWKS (no TOFU)", "runtime/a2a/cards.py · /.well-known/agent-card.json"),
 ("A2A server (routes_a2a)", "message:send | stream · tasks · push; task state = run state; vào Cổng ý định với principal = agent", "message:send | stream · tasks · push; task state = run state; enters the Intent Gateway with principal = agent", "services/api/routes_a2a.py · a2a-sdk"),
 ("Bước delegate + A2A client", "Kỹ năng archetype action target=agent; child run Temporal; client qua http_gateway (SSRF guard, vault, timeout, budget, retry jitter)", "Action-archetype skill with target=agent; Temporal child run; client via http_gateway (SSRF guard, vault, timeout, budget, jittered retry)", "activities/a2a_delegate.py · runtime/a2a/client.py"),
 ("Policy của callee", "Callee áp L và approver của chính mình; HITL là người, không phải agent; depth cap + budget + delegation_chain", "The callee applies its own L and approvers; HITL is a human, never an agent; depth cap + budget + delegation_chain", "policy_dsl · a2a_tasks"),
 ("Gateway OSS (/a2a, /mcp)", "Token Keycloak (client_credentials hoặc token người ủy quyền) cho agent ngoài; route sau Kong OSS", "Keycloak token (client_credentials or the delegating user's token) for external agents; routed behind Kong OSS", "ADR-0061"),
 ("Tường tenant", "FPTShop ↔ Long Châu mặc định đóng; chỉ mở với hợp đồng allowlist card tường minh + data minimization; HO chỉ đọc/tổng hợp", "FPTShop ↔ Long Châu closed by default; opened only with an explicit card-allowlist contract + data minimization; HO reads/aggregates only", "cross_tenant_policy"),
 ("RAI Cowork trong A2A", "Managed (v3) dùng kênh Edge, không A2A; Standalone (phase 2, AD-11) có agent cục bộ mới nói A2A như agent ngoài", "Managed (v3) uses the Edge channel, not A2A; Standalone (phase 2, AD-11) with a local agent would speak A2A like an external agent", "ADR-0062"),
]
D11_FLOW = [
 ("A2A-1 · nội bộ", "An Soát (Finance) chạy bước delegate → Temporal child run An Nhân (HR) cùng tenant → kết quả + evidence ref về run cha; chain depth 1; audit trace_id chung", "An Soát (Finance) runs a delegate step → Temporal child run An Nhân (HR) in the same tenant → result + evidence ref back to the parent run; chain depth 1; shared audit trace_id", "parent_run_id · delegation_chain"),
 ("A2A-2 · vào", "Agent ngoài đọc card → message:send/stream → task = run → Cổng ý định (principal = agent) → bước ghi dừng ở input-required tới khi người duyệt", "An external agent reads the card → message:send/stream → task = run → Intent Gateway (principal = agent) → write steps stop at input-required until a human approves", "a2a_tasks · human_tasks"),
 ("A2A-3 · ra", "Nhân viên số gọi agent của hệ thống khác: card trong allowlist, token từ vault, qua http_gateway; kết quả = dữ liệu không tin → redact + validate", "A Digital Worker calls another system's agent: card in the allowlist, token from the vault, via http_gateway; the result is untrusted data → redact + validate", "http_gateway · redactor"),
 ("Liên phòng tĩnh", "Quy trình thiết kế sẵn vẫn dùng DAG ghép cross_domain/compile.py; A2A chỉ cho ủy quyền động (callee là run riêng với policy riêng)", "Pre-designed workflows keep the composed DAG of cross_domain/compile.py; A2A is for dynamic delegation only (the callee is its own run with its own policy)", "cross_domain/compile.py"),
]
def esc(t): return t.replace("<", "&lt;").replace(">", "&gt;")
def comp_table(rows, title_vi, title_en):
    out = [f'<tr><th>{T("Thành phần", "Component")}</th><th>{T("Vai trò", "Role")}</th><th>{T("Code / hợp đồng", "Code / contract")}</th></tr>']
    for name, vi, en, code in rows: out.append(f'<tr><td><b>{esc(name)}</b></td><td>{esc(T(vi, en))}</td><td><code>{esc(code)}</code></td></tr>')
    return '<p class="muted"><b>' + T(title_vi, title_en) + '</b></p>\n    <div class="tablewrap"><table>\n      ' + "\n      ".join(out) + '\n    </table></div>'
def flow_table(rows, title_vi, title_en):
    out = [f'<tr><th>{T("Đường / luồng", "Line / flow")}</th><th>{T("Nội dung", "What happens")}</th><th>{T("Hợp đồng / kênh", "Contract / channel")}</th></tr>']
    for name, vi, en, code in rows: out.append(f'<tr><td><b>{esc(name)}</b></td><td>{esc(T(vi, en))}</td><td><code>{esc(code)}</code></td></tr>')
    return '<p class="muted"><b>' + T(title_vi, title_en) + '</b></p>\n    <div class="tablewrap"><table>\n      ' + "\n      ".join(out) + '\n    </table></div>'
def put(s, h3, block):
    i = s.index(h3); j = s.index("</svg>", i) + len("</svg>"); k = s.find(MARK, j)
    if k != -1 and k < s.index("<h3", j):
        e = s.index(MARK + "end", k) + len(MARK + "end"); return s[:j] + "\n    " + MARK + "\n    " + block + "\n    " + MARK + "end" + s[e:]
    return s[:j] + "\n    " + MARK + "\n    " + block + "\n    " + MARK + "end" + s[j:]
def main():
    global LANG
    for lang, p in DOCS.items():
        LANG = lang; s = open(p, encoding="utf-8").read()
        s = put(s, "    <h3>D7 ·", comp_table(D7_COMP, "Mô tả thành phần trong D7", "Components in D7") + "\n    " + flow_table(D7_FLOW, "Mô tả từng đường trong D7", "Each line in D7"))
        s = put(s, "    <h3>D8 ·", comp_table(D8_COMP, "Mô tả thành phần trong D8", "Components in D8") + "\n    " + flow_table(D8_FLOW, "Mô tả từng đường trong D8", "Each line in D8"))
        s = put(s, "    <h3>D11 ·", comp_table(D11_COMP, "Mô tả thành phần trong D11", "Components in D11") + "\n    " + flow_table(D11_FLOW, "Mô tả từng luồng trong D11", "Each flow in D11"))
        open(p, "w", encoding="utf-8").write(s); print(lang, "tables ok")
if __name__ == "__main__":
    main()
