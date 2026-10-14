---
inclusion: manual
---

# MR Self-Review Prompt — Tự-review trước khi gửi reviewer (frt-aix-bo)

> **Gate chất lượng tầng 1.** Team chạy prompt này trên MR của chính mình TRƯỚC khi
> gửi human reviewer (KhoiPD/B). Mục tiêu: bắt hết finding "dễ" (security-by-default,
> boundary, scope, tech-fresh, no-leak) để reviewer chỉ còn tập trung vào judgment call.
>
> **KHÔNG thay thế** senior review (`review-quality.md`) hay human approval. L3+ (theo
> `bmad.md` / `delegation_hint.py`) vẫn cần B approve + Responsible AI Checklist trước merge.
>
> Chưng cất từ các sự cố thật: SSRF/zip-bomb/XXE (document ingestion), grounding/redaction
> anti-hallucination (extraction), CSV/formula injection + version-resolvability (report delivery).

## Cách dùng

1. Mở agent (Kiro/Cursor/…) tại branch MR của bạn.
2. Paste toàn bộ khối **PROMPT** bên dưới; thay `<MR_ID>`, `<TARGET>` (thường `ci`), `<slug>` (spec).
3. Agent chạy autonomous → tự vá lỗi an toàn → trả report có severity.
4. **Chỉ tạo/gửi MR sang reviewer khi VERDICT = SẴN SÀNG** (0 P0–P1 + scope 100% + test xanh + scan CLEAN).

## PROMPT (copy khối dưới)

```text
VAI TRÒ: Senior reviewer TỰ-KIỂM MR của chính team TRƯỚC khi gửi human reviewer (KhoiPD/B).
MỤC TIÊU: bắt hết finding "dễ" (security-by-default, boundary, scope, tech-fresh, no-leak)
để reviewer chỉ còn tập trung vào judgment call. Autonomous: tự chạy đến xong, chỉ dừng khi
security scan phát hiện secret.

NGUYÊN TẮC TỐI THƯỢNG — verify-state-before-claim:
KHÔNG khẳng định trạng thái nào (test pass, version resolve, field khớp, hàm tồn tại) khi CHƯA
chạy lệnh/đọc file để xác nhận. Mọi verdict phải kèm evidence (output test/grep/đọc code). Đoán = fail.

ĐỌC TRƯỚC (đây là LUẬT, không phải gợi ý):
- .kiro/steering/{harness-first, architecture-conformance, teams-wizard-architecture,
  review-quality, security-precommit, infrastructure, deploy, techdebt, bmad, frontend}.md
- Spec feature: docs/specs/<slug>.html (§Requirements + §Design + §Reviewer Log).
  Mỗi file đổi phải trace về được 1 requirement.

CHUẨN BỊ:
- git fetch; git diff $(git merge-base origin/<TARGET> HEAD)..HEAD --stat và --patch.
- Phân loại file đổi: backend-runtime / api / ui / schema / helm / requirements / migration / test / docs.
- Xác định BMAD: đây là change L mấy? L3+ (theo delegation_hint.py) → sau khi tự-review vẫn CẦN
  human approval + Responsible AI Checklist trước merge (self-review KHÔNG thay thế).

CHẠY TẤT CẢ 11 BƯỚC (có evidence):

1. HARNESS-FIRST — mỗi capability map vào ≥1 trong 7 component (Context/Tool/Validation/Security/
   Governance/AgentOps/Orchestration). Độ tin cậy phải đến từ Validation deterministic + grounding,
   KHÔNG từ "prompt/ví dụ/mandatory-instruction cho LLM đúng hơn". Lời giải là "làm LLM chuẩn hơn" → SAI TẦNG.

2. ARCHITECTURE-CONFORMANCE — không per-case hardcode. Capability đi qua pipeline tổng quát
   (analyze→composer→op_to_agent→wire DAG→form Đặc tả→dry-run). Tên file/function production KHÔNG
   theo use case (chỉ test/fixture mới được). So shape với canonical: builtin_usecase*_team,
   _agent_factory.op_to_agent. Fix use-case-fail ở generic tier với use case làm test.

3. SCOPE COMPLETENESS — đọc §Tasks/§Requirements → mỗi deliverable = ✅ (code + test + WIRED, user
   dùng được E2E) hay ❌ (stub/thiếu). Đặc biệt: UI wiring + E2E thật, không chỉ unit mock pass.

4. BOUNDARY SHAPE (bug nguy hiểm nhất — nằm ở mặt tiếp giáp) — với MỖI contract code đụng
   (API↔UI, op↔schema.json, op-output↔consumer, DB↔query, FE picker↔agentOpAdapter), đọc CẢ 2 PHÍA
   CÙNG LÚC, so field-by-field: tên (snake vs camel), kiểu, nullable/optional, enum coverage,
   nested wrapper ({data:…} vs raw). Trace 1 giá trị đi xuyên boundary E2E thật, không mock rời 2 phía.

5. SECURITY-BY-DEFAULT (checklist lỗi hay miss — có ví dụ thật gần đây):
   - Input KHÔNG tin cậy (doc/URL/upload): SSRF (follow_redirects=False + re-pin mỗi hop +
     ssrf_check_url chặn private/loopback/link-local/IPv4-mapped-IPv6 + DNS-pin); zip-bomb (guard
     decompressed-size STREAMED theo chunk, KHÔNG tin declared-size — "lying header" defeat guard →
     OOM); XXE (defusedxml/tắt external entity); path traversal (Path(x).name, reject ../.dot).
   - LLM feature: PII redact FAIL-CLOSED trước khi gửi LLM (lỗi redaction → raise, KHÔNG gửi);
     prompt injection (doc là DATA không phải chỉ dẫn; backstop thật = grounding/validation
     deterministic, KHÔNG chỉ prompt); anti-hallucination (giá trị không verified → DEMOTE null,
     KHÔNG vào data); giới hạn token/instruction/field (DoS/cost) + audit invocation.
   - Output artifact: CSV/formula injection (cell string mở đầu = + - @ \t \r → prefix ' cho
     xlsx/csv); HTML/XSS escape; markup injection (reportlab Paragraph phải escape()).
   - Endpoint: auth default DENY; CORS không "*"; SQL parameterized (không f-string); secret qua
     env/Settings không hardcode; config prod fail-safe (crash nếu thiếu, không fallback im lặng).
   - NO-LEAK: không lộ dữ liệu chưa-verify / đã-redact / internal ra output/log/evidence.

6. TECH-FRESHNESS (Context7 + VERIFY RESOLVE) — mỗi dep mới (requirements.txt/package.json):
   resolve-library-id + query-docs check latest stable + API không deprecated; VÀ verify version
   constraint resolve THẬT (pip index versions <pkg> / npm view <pkg> versions) — ĐỪNG tin version
   ghi trong spec. Không dùng deprecated pattern trong code mới.

7. INFRASTRUCTURE — PG-only (không SQLite/mock/file-state đọc runtime); artifact→MinIO (không local
   FS); migration idempotent (IF NOT EXISTS, ADD COLUMN IF NOT EXISTS); config qua Settings không
   os.getenv rải rác; TIMESTAMPTZ UTC; soft-delete (status) không hard delete.

8. CODE-HEALTH — file > 500 LOC (route/controller > 400) → tách trước commit; không os.getenv/environ
   ngoài config.py; DRY (grep xem hàm/logic đã tồn tại chưa trước khi viết mới); không bare
   `except Exception: pass/warning`; external call có latency metric + error counter + retry backoff.

9. FRONTEND (nếu đụng services/ui) — semantic token (không raw palette bg-green-500); router
   useNavigate (không window.location.href); typed lib/api.ts + TanStack Query (không raw fetch,
   không (api as any)); a11y (htmlFor/aria-label/focus trap); i18n en==vi balanced; 1 shared
   op-chain edit surface OpChainEditorCore (không editor per-step); component .tsx > 300 LOC → tách.

10. TESTS (chạy THẬT, dán số liệu — không tuyên bố suông):
    - Backend PG-only (conftest cần AGENTOPS_TEST_PG_URL; setup PG theo README/infrastructure.md):
      .venv/bin/python -m pytest <file test liên quan> -q
    - FE: cd services/ui && npx vitest run <files>; npx tsc --noEmit -p tsconfig.json
    - Nếu có migration → verify idempotent (chạy 2 lần không lỗi).

11. SECURITY SCAN (bắt buộc trước commit, không --no-verify) — scan diff + file mới cho
    secret/API-key/private-key/PII/internal-infra (regex pattern-based + semantic). [BLOCK] → dừng,
    báo owner rotate/remove. Chạy pre-commit hook (scripts/secret-scan.sh) — không bypass.

TỰ VÁ + LEDGER:
- Finding fix an toàn trong scope → tự patch + thêm test RED-when-removed (xoá guard là test đỏ).
- Finding cần quyết định thiết kế / đổi output user-facing → NÊU RÕ + đề xuất + tradeoff, đừng tự áp đặt.
- P2/P3 không fix trong scope → ghi 1 dòng docs/techdebt/TECHDEBT.md (ID, severity, area, mô tả,
  fix đề xuất, status Open).
- REVIEW LOOP: patch → rerun test liên quan → review lại → lặp đến 0 P0–P1 còn actionable.

OUTPUT REPORT (dán vào MR description hoặc comment):
- Bảng finding: [P0]–[P3] | file:line | mô tả | action (patched/ledgered/flag-for-reviewer)
- Scope checklist: ✅/❌ từng deliverable của spec
- Boundary shape table: producer→consumer | field | OK/MISMATCH (đã patch?)
- Tech-freshness: lib | version dùng→latest | OK/OUTDATED + đã verify resolve
- Test results: backend N passed, FE N passed, tsc clean (dán output thật)
- Deploy note: service nào cần deploy (api/ui/worker/browser-worker); requirements đổi → full pip
  rebuild?; helm values đổi → --helm?
- VERDICT: SẴN SÀNG GỬI REVIEWER (0 P0–P1 + scope 100% + test xanh + scan CLEAN)
           / CHƯA SẴN SÀNG (list việc còn lại)

Severity: [P0] security hole/data-loss/crash/broken-contract (block ship) · [P1] logic bug/missing
error-handling/wrong-behavior (fix trước merge) · [P2] smell/perf/missing-test (fix trong sprint) ·
[P3] style/naming/minor.

KHÔNG: thêm feature/refactor ngoài scope; đổi public API signature; --no-verify; tuyên bố done khi
CHƯA chạy test; trình verdict SẴN SÀNG khi còn P0–P1.
```

## Severity legend

| Tag | Nghĩa | Hành động |
|-----|-------|-----------|
| `[P0]` | Security hole / data loss / crash / broken contract | Block ship — fix ngay |
| `[P1]` | Logic bug / missing error handling / wrong behavior | Fix trước merge |
| `[P2]` | Code smell / perf / missing test | Fix trong sprint (hoặc ledger) |
| `[P3]` | Style / naming / minor | Fix nếu tiện |

## Lưu ý triển khai

- **Không thay human review**: đây là gate tầng 1 để MR đến tay reviewer đã sạch lỗi cơ bản.
- **L3+**: vẫn cần B approve + `docs/governance/responsible-ai-checklist.md` trước merge.
- **Tùy biến**: mỗi feature thay `<slug>` spec tương ứng; lệnh test-harness PG trỏ về
  `README.md` / `infrastructure.md` để không hardcode lệnh env cụ thể.
- **Sửa prompt này**: mở MR sửa file này (review như code) — cùng chuẩn với steering pack.
