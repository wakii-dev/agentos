---
inclusion: always
---

# Rules — AgentOps (frt-aix-bo)

## Cách dùng (đọc trước)

- **Đây là file rule DUY NHẤT của repo.** `inclusion: always` → nạp mỗi session. Mọi rule agent của workspace sống ở đây; không rải ra nhiều file steering nữa.
- **`CLAUDE.md` import file này** (dòng đầu `@.kiro/steering/rules.md`) — Claude Code đọc rule qua đó. Đừng chép rule sang `CLAUDE.md` (chỉ để sơ đồ repo + lệnh).
- **Rule cá nhân / global** (identity, sở thích, máy riêng) sống NGOÀI repo (`~/.kiro`, `~/.claude`) — KHÔNG đưa vào đây. File dùng chung: **không tên người, không email cá nhân, không tên model hardcode** ("model cao nhất đang có").
- **Bản gốc 14 file steering cũ** đã gộp vào đây; **`RAI.md`** (steering-disabled) chỉ chuyển kho lưu, **dropped — KHÔNG gộp** (xem Phụ lục B). Tất cả nằm `docs/conventions/steering-archive/` (giữ cho lịch sử, **KHÔNG còn nạp**).
- **Cấu trúc:** §0 kim chỉ nam Harness → §1–§2 cách làm việc → §3–§6 kiến trúc/LLM/hạ tầng/code → §7–§8 đánh giá/review → §9–§12 bảo mật/nợ/BMAD/verify → §13 kỷ luật thay đổi. Cuối: **Phụ lục A** (pattern secret) + **Phụ lục B** (ánh xạ nguồn).
- **Định dạng mỗi section:** rule → anti-pattern (BLOCK) → conformance gate. Tiếng Việt, ngắn.
- **Mọi fact (path/symbol/lệnh/port/service) đã verify trên code (2026-10-11).** Code đổi → sửa file này kèm MR.
- **§0 là north-star:** mọi section khác là application cụ thể. Conflict → ưu tiên invariant kiến trúc; feature approve KHÔNG override architecture invariant. **Nghi ngờ → hỏi B (Builder), đừng đoán.**

## Mục lục

- **§0** — Kim chỉ nam: AgentOps LÀ Harness / AI Agent OS
- **§1** — Vòng đời một việc (9 bước)
- **§2** — Chia DAG (sub-agent) + Context7 bắt buộc
- **§3** — Kiến trúc nền tảng (no per-case · persona=archetype · wizard 1 edit surface · frontend)
- **§4** — LLM & an toàn
- **§5** — Hạ tầng & deploy
- **§6** — Chất lượng code (Code Health Guardrails)
- **§7** — Đánh giá
- **§8** — Review (senior review + MR self-review)
- **§9** — Bảo mật trước commit/push
- **§10** — Nợ kỹ thuật (ledger-first)
- **§11** — BMAD (operating model & commit rules)
- **§12** — Kiểm trạng thái trước khi khẳng định
- **§13** — Kỷ luật thay đổi: tôn trọng kiến trúc, không drift, không vẽ vời, không vá trên vá (trước khi code + khi có lỗi)
- **Phụ lục A** — Pattern catalog (secret/PII)
- **Phụ lục B** — Nguồn đã gộp (file cũ → section)

---

## §0. Kim chỉ nam — AgentOps LÀ Harness / AI Agent OS

> **North-star (TRÊN mọi section khác).** Mọi việc — trace, fix, feature, refactor, spec — PHẢI nghĩ và làm như **kỹ thuật Harness (L3)**, KHÔNG phải vá nhỏ lẻ. Các section còn lại là **application cụ thể** của section này.

**Định nghĩa.** Trong stack AI chủ quyền 4 lớp (Hạ tầng · Mô hình · **Harness** · Tri thức), **L3 = Harness = chính nền tảng AgentOps** — lớp bọc kỹ thuật deterministic điều phối agent, enforce policy, quan sát, quản trị vòng đời. Đây là **AI Agent OS**, không phải "một app dùng LLM".

### Invariant (ghi nhớ)

1. **Identity:** mọi capability là một **increment của harness**, không phải tính năng rời.
2. **Reliability = engineer the harness, KHÔNG perfect the LLM.** LLM non-deterministic là mặc định; độ tin cậy đến từ **grounding Context + Validation deterministic + HITL/Governance gate** bọc quanh nó. Nếu lời giải là "làm LLM chính xác hơn (thêm prompt/ví dụ)" → **sai tầng**.
3. **Mọi việc map vào ≥1 trong 7 component harness** (bảng dưới); sửa ở **tầng component đó (generic)**, tái dùng **canonical path**.
4. **Fix ở harness/generic tier — KHÔNG per-case.** Một use case fail = **generic gap** ở một component; fix ở đó với use case làm **test**, không thêm shortcut riêng.
5. **CASAN alignment:** mỗi việc **nâng (hoặc không hạ)** điểm CASAN của component nó chạm + để lại **Outcome đo được** (accuracy/cost/latency/MTTR).

### 7 component Harness → code home (đã verify)

> SoT bảng: `docs/architecture/agentops-casan-readiness-scorecard.html`. Code home dưới đã grep/đọc code xác nhận.

| # | Component | Vai trò | Code home |
|---|-----------|---------|-----------|
| 1 | **Context** (Ngữ cảnh) | ground input/state cho LLM bằng dữ liệu/DSL thật | `services/runtime/workflow.py` + DSL template vars |
| 2 | **Tool** (Công cụ) | năng lực agent qua registry, không tự do vô hạn | `services/runtime/tools/` (`registry.py`, `tool_catalog_store.py`, `builtin_tools.py`) + `skill_types/` |
| 3 | **Validation** (Kiểm định) | verify output deterministic, fail-loud | `services/runtime/ai/eval/` (gồm `grounding.py`) + `ai/kb_answer_verify.py` |
| 4 | **Security** (Bảo mật) | redact PII, vault secret trước khi vào LLM | `services/runtime/ai/redactor.py` + `session_vault.py` |
| 5 | **Governance** (Quản trị) | delegation L0–L5, policy gate, HITL | `services/runtime/workers/governance_worker.py` (`GovernanceWorker`) + `policy_dsl.py` + `workers/delegation_hint.py` |
| 6 | **AgentOps** | observability, cost, audit mọi lần gọi | OTel + bảng `ai_invocations` (`migrations_ai.py`, `ai/audit.py`) |
| 7 | **Orchestration** (Điều phối) | wire DAG, durable execution | `services/runtime/dag_scheduler.py` + `workers/router.py` + Temporal |

### Anti-pattern (BLOCK)

- ❌ **Patch per-case / một `if` cục bộ** thay vì sửa component ở tầng generic.
- ❌ **"Làm LLM hoàn hảo"** (thêm prompt/ví dụ/mandatory-instruction) để đóng 1 case thay vì bọc bằng **Context grounding + Validation deterministic**.
- ❌ **Logic bespoke ngoài 7 component** (suy diễn rời trong builder thay vì lớp Context; check lẻ thay vì lớp Validation).
- ❌ **Build capability mà không định vị component** → ownership mờ, không đo được.
- ❌ **Silent-wrong** ở bất kỳ boundary (bind sai nguồn, mất vế join, drop data) — Harness phải **fail-loud hoặc degrade-to-resolvable**.
- ❌ **Làm xong mà không nâng CASAN / không có Outcome** — "chạy được" là cần, KHÔNG đủ.

### Conformance gate (YES tất cả trước khi build VÀ trước khi done)

1. Việc này thuộc **component harness nào**? Không map được → dừng, hỏi B (Builder).
2. Reliability đến từ **harness** (grounding + verify + HITL) hay từ **"LLM đúng hơn"**? Cái sau → redesign.
3. Fix ở **tầng component (generic)**, tái dùng **canonical path** — không per-case/bespoke?
4. Mọi boundary **fail-loud hoặc degrade-to-resolvable** — không silent-wrong?
5. Có **nâng/không hạ CASAN** + để lại **Outcome đo được**?
6. Đã soi qua các section application liên quan (§3 kiến trúc, §4 LLM, §5 hạ tầng, §11 BMAD)?

---

## §1. Vòng đời một việc (9 bước)

> **Hard rule: NEVER implement khi chưa có spec được duyệt.** Sau khi duyệt → chạy **autonomous** tới xong.
> **Stay on track:** khi patch/fix về sau, đọc lại spec TRƯỚC khi sửa; mỗi thay đổi trace được về 1 requirement; cần đi ngoài scope → update spec + hỏi B trước, KHÔNG drift.

1. **Hỏi hết ở đầu** — thu đủ thông tin + clarification TRƯỚC khi bắt tay. Sau khi duyệt sẽ không hỏi lại (xem Autonomous).
2. **Spec trước** — tạo **1 file HTML** `docs/specs/<slug>.html` theo `docs/specs/_template.html` (Kiro-style consolidated, đúng thứ tự section: **Changelog · Context · Requirements · Design · Tasks · Verification · Open Questions · References · Reviewer Log**). Mọi quyết định kỹ thuật phải có **Context7 verify** ghi vào §Design (luật Context7 → §2). Style = Apple-clean, inline CSS, light/dark, không external dep; **bản vẽ kiến trúc/flow/sequence PHẢI là visual HTML** (inline SVG dùng CSS var, hoặc CSS box-arrow) — **CẤM mermaid / ASCII-art / text thuần** (`<pre>` chỉ cho code/schema/CLI). §Reviewer Log **append-only** (mỗi pass thêm `Pass N — YYYY-MM-DD`, KHÔNG overwrite).
3. **Một cổng duyệt chung** — approve CẢ spec qua prompt **`approve spec <slug>`** (out-of-band). KHÔNG lưu approval state trong HTML, KHÔNG route portal, KHÔNG tách gate per-section. Duyệt xong mới code.
4. **Handoff DAG** — orchestrator prompt ở `docs/_handoff/<slug>.md`; mỗi stage ghi `docs/_handoff/<slug>-stage-N-done.md` (files changed, API contract + shape, test count, Context7 versions). Stage N+1 đọc handoff stage N. (Luật chia DAG → §2.)
5. **Implement trong DAG** — §Design + §Tasks hoàn thiện **song song** với code (KHÔNG viết hết trước rồi mới code). Mỗi sub-agent edit section riêng; 1 owner/spec tại 1 thời điểm (tránh write-conflict). Mỗi task đi qua **§13** (đọc trước khi viết, không bịa, không vẽ vời; gặp lỗi ⇒ quy trình 13.3, luật 2 lần).
6. **Scope check** — cuối mỗi stage + trước khi done: đọc lại §Tasks/§Requirements, đánh dấu từng deliverable **✅** (code + test + wired, user dùng được) hoặc **❌** (stub/placeholder). Còn ❌ → làm tiếp, KHÔNG tuyên bố done. Đặc biệt kiểm UI wiring + E2E flow thật.
7. **E2E thật** — qua **kind cluster** (deploy-fast TRƯỚC), gọi qua **ingress**; **Playwright** cho UI flow; **golden-gate qua ingress** cho AI. KHÔNG E2E bằng `uvicorn`/`pytest` đơn lẻ (bypass ingress/SSE/Temporal/MinIO/auth → false-pass). (Cơ chế E2E-on-kind → §5.8; eval golden → §7.1.)
8. **Senior review loop** — spawn reviewer (role senior architect, **model cao nhất đang có**), tự patch, rerun test, lặp đến khi 0 finding `[P0]`–`[P3]` (chi tiết → §8).
9. **Scan bảo mật → commit** — scan secret/PII toàn diff TRƯỚC commit (chi tiết → §9). **Push CHỈ khi được yêu cầu.**
10. **Đồng bộ code ↔ backlog ↔ tài liệu — BẮT BUỘC, không có gap.** Mỗi khi trạng thái đổi (task xong/dở, bug mở/đóng, phát bản, chốt quyết định), cập nhật **trong CÙNG commit** với thay đổi code: `docs/project/tracker.md` (+ 1 dòng Nhật ký), spec `§Tasks`, `TECHDEBT.md`, README của module liên quan. Tài liệu là bảng điều phối (trạng thái + bằng chứng + link) — chi tiết ở nguồn gốc, KHÔNG chép nội dung sang.
    - **Code không được đi trước/sau tài liệu.** Commit đổi hành vi mà không đồng bộ tracker/spec/README = thiếu sót, phải sửa ngay. Tài liệu mô tả trạng thái không khớp code thật = **bug tài liệu**, sửa trong commit chạm tới.
    - **Nguồn sự thật về trạng thái là CODE, không phải tracker.** Trước khi khẳng định "việc X đã/chưa làm", VERIFY bằng code thật (đọc file / chạy test), KHÔNG tin ô ⬜/✅ trong tracker — tracker có thể lạc hậu (đã trả giá: audit lại mới biết T-3/T-7/T-9 ghi ⬜ nhưng code đã xong + test xanh).
    - **Phát hiện tracker/README/spec lệch code → sửa ngay trong lượt đó** (đây là dọn gap, không phải lệch scope), và ghi 1 dòng Nhật ký nêu đã đồng bộ cái gì.
11. **Port phải đo được so với bản gốc (B duyệt 2026-10-22, spec `kb-faq-admin-restore` OQ-7).** Mọi hành vi người dùng nhìn thấy trong một port (v2 → v3 hay tương tự) — đầu ra AI (vd FAQ sinh ra), luồng quản trị, dữ liệu sau ETL, thứ tự menu — phải có **một phép so đo được với bản gốc** ghi trong spec §Verification (mục "So với v2"). Diff code + golden chat **không đủ** để chứng minh tương đương cho đầu ra khác. Mọi điểm lệch bản gốc phải nằm trong **bảng điểm lệch** ở §Design (hành vi · gốc · mới · căn cứ) và chỉ hợp lệ khi có rule v3 bắt buộc hoặc B ký. *(Đã trả giá: FAQ v3 tụt chất lượng và "4 mắt" chặn HR vì không ai đo — RCA `docs/_handoff/kb-v3-regression-rca.md`.)*

**Autonomous.** Duyệt spec = ủy quyền chạy liên tục: implement → test → fix → scope → E2E → review → patch → scan → commit, **KHÔNG dừng hỏi giữa chừng**. Ambiguity nhỏ → chọn option an toàn nhất, ghi vào §Design mục "Autonomous Decisions". Chỉ **DỪNG** ở 2 trường hợp: (a) scan bảo mật **[BLOCK]** (secret/PII — người phải rotate/remove); (b) **đổi scope lớn** ngoài plan (cần B re-approve).

### Anti-pattern (BLOCK)

- ❌ Implement khi chưa `approve spec <slug>`.
- ❌ Lưu approval state trong HTML / tạo route portal duyệt / tách gate per-section.
- ❌ Viết hết §Design/§Tasks trước rồi mới code (phải song song trong DAG).
- ❌ Tuyên bố done khi còn ❌ scope, hoặc chỉ unit test pass mà chưa E2E thật qua kind.
- ❌ E2E bằng `uvicorn`/`pytest` đơn lẻ (false-pass).
- ❌ Hỏi confirm giữa chừng sau khi đã duyệt (trừ 2 exception autonomous).
- ❌ Commit khi chưa scan; push khi không được yêu cầu.
- ❌ Commit đổi hành vi mà KHÔNG đồng bộ tracker/spec §Tasks/README/ledger trong cùng commit (để gap code ↔ tài liệu).
- ❌ Khẳng định trạng thái "đã/chưa làm" dựa vào ô ⬜/✅ trong tracker mà chưa verify bằng code thật.

### Conformance gate (trước khi done)

1. Có `docs/specs/<slug>.html` theo template + đã `approve spec <slug>`?
2. Mọi quyết định kỹ thuật có Context7 verify ghi §Design?
3. Handoff `<slug>.md` + `<slug>-stage-N-done.md` đầy đủ?
4. Scope 100% ✅ (code + test + wired, user dùng được)?
5. E2E thật qua kind/ingress (+ Playwright/golden nếu có UI/flow)?
6. Senior review 0 `[P0]`–`[P1]`; scan CLEAN (không `[BLOCK]`)?
7. Tracker + spec §Tasks + README + ledger đã đồng bộ với code trong CÙNG commit (không còn gap trạng thái)?

---

## §2. Chia DAG (sub-agent) + Context7 bắt buộc

> **Hard rule: việc ≥2 deliverable PHẢI làm theo DAG** (không làm tay tuần tự).

- **Song song tối đa** — **KHÔNG giới hạn số sub-agent** chạy song song. DAG (đồ thị phụ thuộc) quyết định cái nào song song, cái nào nối tiếp. Điều kiện song song DUY NHẤT: **không sửa chung file**.
- **Phụ thuộc ⇒ stage sau** — nếu D(b) cần output D(a) → D(a) ở stage trước, D(b) ở stage sau; stage sau đọc handoff stage trước.
- **Lát cohesive** — mỗi sub-agent nhận **1 lát việc liền mạch**, cỡ phù hợp context lớn hiện nay. **KHÔNG trần cứng** ≤5 deliverable/agent hay ≤2 agent/stage (bỏ cap cũ).
- **Phát hiện conflict TRƯỚC khi chạy** — liệt kê danh sách file mỗi agent sẽ **tạo/sửa**; trùng file ⇒ KHÔNG để song song, tách stage hoặc gộp owner.
- **Cổng mỗi stage** — mỗi stage có **exit gate verify bằng LỆNH** (test/grep/build/curl, không cần phán đoán người) + **1 handoff file**.
- **Orchestrator mỏng** — orchestrator chỉ: kiểm cổng, sửa nhỏ, tổng hợp, ghi handoff, phát stage kế. KHÔNG tự ôm implement cả stage.
- **Việc lâu → chạy nền**; orchestrator poll, không block.

**Template prompt sub-agent (ngắn):** `TASK` (1–2 câu) · `WORKING DIR` · `CONTEXT` (≤5 dòng) · `FILES TO READ` (agent tự đọc) · `CONTEXT7` (verify deps trước khi code) · `DELIVERABLES + FILES TO WRITE` (liệt kê rõ để check conflict) · `KHUÔN + CANONICAL PATH + HỢP ĐỒNG BIÊN` (§13.1) · `EXIT GATE` (lệnh verify) · `HANDOFF` (`docs/_handoff/<slug>-stage-N-done.md`).

**Khuôn file orchestrator `docs/_handoff/<slug>.md`** (viết sau khi B duyệt spec, trước khi chạy stage đầu):

```markdown
# <slug> — Execution Prompt
> Plan: docs/specs/<slug>.html (B duyệt <ngày>) · Stages: N · Deliverables: M

## TASK            1–2 câu
## WORKING DIR     <repo-root>, nhánh <feature> (tách từ `ci`)
## CONTEXT         ≤5 dòng: trạng thái hiện tại, model/endpoint, lệnh test (PG), những gì đã có
## QUYẾT ĐỊNH B    các OQ đã chốt (bắt buộc phản ánh)
## CONSTRAINTS     trỏ §0/§3/§4/§5/§6/§13 liên quan + cấm riêng của việc này; không commit trong stage

## STAGES (DAG)
### Stage k: <tên>   — Reads: <slug>-stage-(k-1)-done.md
| Agent | Deliverables (T-x) | FILES TO WRITE (không trùng giữa agent cùng stage) | Khuôn / canonical path |
- Exit gate: lệnh cụ thể (pytest/vitest/grep/curl/runner) + scope ✅ từng T-x
- Handoff: docs/_handoff/<slug>-stage-k-done.md (file đổi · hợp đồng/shape · số test · Context7 versions · số đo)

### Stage cuối: E2E kind + golden (nếu có AI) → Senior review (§8.8) → scan (§9) → commit

## ORCHESTRATOR    đọc lại spec mỗi stage · chạy stage bằng sub-agent · tự verify exit gate bằng lệnh ·
                   FAIL ⇒ quy trình §13.3 trong stage đó, không skip · ghi handoff · stage kế
## ERROR RECOVERY  agent trả thiếu ⇒ chạy lại phần thiếu scope hẹp · hạ tầng chết ⇒ khởi động lại, không mock ·
                   việc lâu ⇒ chạy nền · Context7 không có ⇒ ghi `unverified`
## FINAL EXIT      R/T 100% ✅ · E2E/golden đạt ngưỡng spec · review 0 P0–P1 · scan CLEAN · commit
```

### Anti-pattern (BLOCK)

- ❌ Việc ≥2 deliverable mà làm tay tuần tự, không DAG.
- ❌ 2 agent song song cùng sửa 1 file (write-conflict).
- ❌ Áp **trần cứng** số agent/deliverable để giảm song song — ngược lại: song song tối đa khi an toàn.
- ❌ Orchestrator tự implement cả stage thay vì giao sub-agent.
- ❌ Stage không có exit gate verify bằng lệnh / không handoff.

### Conformance gate

1. Việc ≥2 deliverable → đã dựng DAG (node + cạnh phụ thuộc)?
2. Đã liệt kê file mỗi agent sửa, xác nhận **không trùng** cho các nhánh song song?
3. Phụ thuộc đã tách stage đúng (stage sau đọc handoff trước)?
4. Mỗi stage có exit gate (lệnh) + handoff `<slug>-stage-N-done.md`?
5. Orchestrator chỉ kiểm cổng / sửa nhỏ / tổng hợp?

### Context7 bắt buộc (xuyên suốt §1–§2; reviewer kiểm lại ở §8.4)

- Trước khi **ĐỀ XUẤT** kiến trúc/tool/library trong spec **VÀ** trước khi **CODE**: dùng Context7 (`resolve-library-id` + `query-docs`) verify (a) **version mới nhất**, (b) **best practice / API hiện hành** (không deprecated), (c) có **công nghệ mới hơn/tốt hơn** cho cùng use case không.
- **Ghi kết quả** (version + pattern đã verify) vào spec **§Design**.
- Context7 **không khả dụng** → proceed với version tốt nhất đang biết, ghi rõ **`unverified`** trong §Design.
- **BLOCK:** đề xuất/code dựa trên kiến thức cũ mà không verify; dùng deprecated pattern trong code mới.

---

## §3. Kiến trúc nền tảng (no per-case · persona=archetype · wizard · frontend)

> **↑ Application của §0 Harness.** Mọi việc fix ở **generic tier của component harness**, không vá per-case.
> Chạy conformance gate (§3.3 + §3.6 + §3.7) **trước khi build** một capability VÀ **trước khi tuyên bố done**.
> Vi phạm = **BLOCK**: fix ở shared/generic/workflow tier, không ship bản vá cục bộ.

### 3.1 Invariant — đây là PLATFORM tổng quát, KHÔNG phải tool cho 1 use case

1. User mang **use case của chính họ** (quy trình họ làm hằng ngày).
2. Hệ thống **tự dựng team**: chọn **loại kỹ năng / archetype** (registry **17 loại** trong `skill_types`, 13 loại map về **4 family**), khởi tạo **persona** (mỗi agent = 1 persona kế thừa 1 archetype, làm **đúng 1 việc**), và **wire** thành workflow DAG.
3. User **review + sửa từng agent** qua **form Đặc tả** (per-agent edit form) cho khớp ý định — đề xuất tự động là ĐIỂM KHỞI ĐẦU, không phải đáp án cuối.
4. **Dry-run** verify (golden-gate / R-10 bắt output sai, fail-loud) → **activate** + run.

> Use case cụ thể (đối-soát, bank recon, cash/e-wallet…) là **TEST CASE** validate hệ tổng quát. Hệ thống **KHÔNG BAO GIỜ** build cho một use case. Use case không chạy được qua flow tổng quát = **GENERIC GAP** → fix ở generic tier với use case làm test, KHÔNG thêm shortcut.

### 3.2 Anti-pattern CẤM (BLOCK) — no per-case hardcode

- ❌ **Per-case composer/builder** hardcode chain 1 use case (`build_<usecase>_spec`, `<usecase>_chain.py`).
- ❌ **Per-case extractor/recognizer** ("if intent == <usecase> then build the <usecase> chain").
- ❌ **Bridge/override** đi vòng pipeline tổng quát để ép một output cụ thể.
- ❌ **Mega-agent** làm nhiều việc (vi phạm persona = 1 archetype = 1 job).
- ❌ **Per-case FE preset** hardcode op-chain shape của 1 use case.
- ❌ **Tối ưu cho một metric đo được** (golden/test xanh, "make it run") bằng hardcode đáp án thay vì để hệ tổng quát sinh ra. Xanh là **cần, KHÔNG đủ** — cấu trúc phải conform.
- ❌ Đặt tên file/function **production** theo use case (`reconciliation_*`, `tax_*`) cho composition logic. Tên use-case chỉ cho **test/fixture**.

### 3.3 Conformance gate — no per-case (YES tất cả; bất kỳ NO → STOP, fix ở generic tier)

1. Capability đi qua **pipeline tổng quát** (analyze → composer hợp nhất → per-agent ops → wire DAG → form Đặc tả → dry-run → activate), KHÔNG qua file per-case?
2. Output là **team of persona** (mỗi cái 1 archetype, 1 job) khớp shape `builtin_usecase*_team` — không mega-agent, không hardcoded chain?
3. File/function tôi thêm có tên theo use case → nó là **TEST/fixture**, không phải production composition?
4. User đạt correctness bằng **sửa team đề xuất** (per-agent edit form + golden-gate), KHÔNG bằng code hardcode đáp án?
5. Đã **so cấu trúc** output với canonical references (§3.9) trước khi tuyên bố done?

> **ONE op→skill path (hợp nhất):** mọi op → skill đi qua wrapper DUY NHẤT `_skill_factory.py::op_to_skill` cho **CẢ HAI** lane. Classic lane: `team_compose.compose_team_from_analysis` (build + consume `work_chain.CanonicalOpChain`); `team_composer.propose_team` chỉ là **thin shim** gọi `compose_team_from_analysis`. Intake lane: `intake_builder.build_from_mapped` → cùng `op_to_skill`. **KHÔNG mở rộng** đường thứ hai `spec_generator.generate_skill_specs` (LLM free-decompose, chỉ còn sót ở cached-spec heal `routes_teams_propose.py`); chạm phải → route lại qua `op_to_skill`. *(Tên cũ `_agent_factory.op_to_agent` / `generate_agent_specs` đã đổi.)*

### 3.4 Wizard "Dạy việc" — INV-1: các bước là MỘT workflow, state có MỘT SoT durable

> **Trạng thái (2026-10-15, TD-0407):** cây FE v2 `services/ui` đã **XOÁ khỏi repo** cùng với bản hiện thực cũ của invariant này (`draftReducer.ts`, `DraftState`, `PHASES`, `mergeAgents`, `TEAM_BUILT`/`HYDRATE`, `proposeStale`). **Wizard "Dạy việc" của v3 = T-4, CHƯA CÓ.** `services/ui-v2` hiện chỉ có **wizard shell Tier-0/1** (`components/wizard/`: `WizardEntry.tsx`, `WizardFlow.tsx`, `WizardShell.tsx`, `wizardTypes.ts`, `wizardResume.ts`, `steps/Step2ReadData…Step5Activated.tsx`) — **KHÔNG** có reducer SoT. Invariant dưới là **RULE mà T-4 phải thoả**, không phải mô tả code đang có.

- Wizard là MỘT workflow, KHÔNG phải N màn độc lập: output step N = input step N+1.
- **KHÔNG fork theo entry-mode**: chrome step-tab là MỘT `<nav>` bấm-được chung; chat là trợ lý thường trực ở mọi bước, không phải một "mode". *(Op-provenance `entry_mode` 'intake'/'analysis' trong `work_chain`/`OpProvenance` là thứ KHÁC — GIỮ.)*
- **MỘT state container durable là SINGLE SOURCE OF TRUTH** cho mọi thứ bền (analysis → nhân viên số + graph → graph edits → trial → activation), và là **WRITER DUY NHẤT** (một pure reducer; mọi merge rule sống trong đó). Persist server-side; re-hydrate khi resume. *(Trạng thái 2026-10-19, R-5/TO-2A: reducer SoT = `services/ui-v2/src/components/teach/teachReducer.ts`; `WizardFlow`/`Step3BuildTrial` đã fold hết `useState` bản nháp vào đó, `wizardResume.ts` chỉ còn phần không-phải-state (`STEP_PHASE` + `sampleSlotSelection`). Mảnh còn lại: `TeachActivatePanel.tsx` vẫn giữ 6 `useState` — nợ TD-0583.)*
- Chain liền mạch + kế thừa từng step. Sửa step sớm → invalidate downstream (stale flag; trial high-water reset). Tôn trọng nó.

### 3.5 Op-chain edit surface — INV-2: nếu có, PHẢI là MỘT shared surface

> **Trạng thái (2026-10-15):** `services/ui-v2` **cố tình KHÔNG có op-chain edit surface** — ADR `docs/adr/adr-v2-experience-layer-no-opchain-surface.html`. Bản hiện thực v2 (`OpChainEditorCore.tsx`, `IntakeOpChainContainer.tsx`, `AgentOpChainContainer.tsx`, `agentOpAdapter.ts`, `OpChainPickers*.tsx`) đã **XOÁ** cùng `services/ui` (TD-0407). Invariant dưới là **điều kiện bắt buộc NẾU** một op-chain surface quay lại (T-4 hoặc sau đó) — không mô tả code đang có. Trong lúc chưa có: op-chain do backend sinh, user sửa qua form nghiệp vụ, KHÔNG dựng editor mới ngoài quy định này.

- Op-chain ("Các bước xử lý") chỉ được sửa qua **MỘT shared, data-agnostic presentational component** + thin per-step **Container** adapter (một container cho intake team-wide, một cho per-skill) — KHÔNG mỗi step một editor.
- Shape mapping (op ↔ picker verb, round-trip-safe) sống ở **MỘT shared adapter** duy nhất.
- Hai data shape theo step — cùng MỘT core sửa: TRƯỚC khi team build (intake) = transforms team-wide; SAU khi build = per-skill `operations[]` (chỉ ops của ĐÚNG nhân viên số đó — không splice cả team chain).
- Form sửa là **surface sửa lỗi của user**: giữ friendly-first. Field kỹ thuật (inputs/outputs/schema/acceptance/raw) thuộc **advanced** disclosure, không bao giờ là surface chính.
- **Editability GATE = deepEqual round-trip, KHÔNG field-whitelist.** Picker chỉ hiện khi `raise → no-op edit → lower` tái tạo op **byte-for-byte** (deep-equal, order-sensitive, toàn-`params`). Bất kỳ khác biệt (kể cả BE-default injection như `join_how=inner`) ⇒ read-only (advanced raw editor), KHÔNG silent edit. *(Vì sao: whitelist từng gây silent data corruption — no-op save drop/reorder sibling key.)*

### 3.6 Wizard anti-pattern CẤM (BLOCK) + conformance gate

**BLOCK:**
- ❌ Editor op-chain **per-step/per-screen** (component thứ 2/3 sửa op với capability khác core) — xem §3.5: hiện ui-v2 KHÔNG có surface nào, nên "thêm một editor" là mở đường mới.
- ❌ "Editor" **chỉ-mô-tả/read-only** nơi user thực sự cần đổi param (key/column/tolerance) → phải dùng shared core.
- ❌ **State field song song** nhân bản thứ state container của wizard đã sở hữu — thêm vào reducer hoặc derive, KHÔNG sidecar `useState`.
- ❌ **Tách một step** khỏi workflow (sửa trong step mà không flow kết quả về qua reducer/server persist).
- ❌ **Form sửa kỹ-thuật-trước** cho step end-user (raw inputs/outputs/schema làm surface chính).
- ❌ **Reverse-map op → picker bằng field-whitelist** (phải deepEqual round-trip toàn-`params`).
- ❌ **Endpoint op-chain mới** khi `/intake/*`, update skill-spec, `/trial` đã đủ.

**Conformance gate (YES tất cả; NO → STOP, fix ở shared/workflow tier):**
1. UI sửa op-chain đi qua **MỘT shared core + một Container** (reuse shared adapter), KHÔNG editor per-step mới?
2. **MỘT state container durable DUY NHẤT** đọc/ghi cho data workflow — không `useState` song song, thay đổi flow về để step sau kế thừa?
3. Đụng một step → đã verify **chain từng-step vẫn giữ** (output→input; stale/reset honored; resume còn chạy)?
4. Surface sửa end-user **friendly-first**, field kỹ thuật ở advanced — nhất quán giữa các bước?
5. **Reuse** endpoint + shared adapter hiện có thay vì mint one-off?

### 3.7 Frontend — token / router / typed-api (áp cho `services/ui-v2`)

**Invariant:** mọi style qua **semantic token**; mọi nav intra-app qua **router**; mọi data qua **typed client `lib/api.ts` + `lib/http.ts` + TanStack Query**; mọi control có **a11y label + focus management**.

**Anti-pattern CẤM (BLOCK trước commit):**

| Anti-pattern | Severity | Fix |
|---|---|---|
| Raw Tailwind palette (`bg-green-500`, `text-blue-700`, `border-gray-200`, `ring/from/to/via-{color}-{n}`) | **P0** | Semantic token do `src/styles.css` `@theme` sinh (`bg-status-ok-bg`, `text-ink`, `border-line`) |
| `window.location.href` cho nav intra-app | **P0** | `useNavigate()` (react-router-dom); mục nav khai ở `lib/nav.ts`; SSO external redirect OK kèm comment + flag |
| Raw `fetch()` trong page/component | **P1** | Thêm method vào `lib/api.ts` (qua `lib/http.ts`), gọi qua TanStack Query |
| `(api as any).method()` | **P1** | Thêm typed signature vào `lib/api.ts` trước |
| Thiếu `htmlFor` / `aria-label` | **P1** | Pair `<label htmlFor>` ↔ `<input id>`; icon-only button cần `aria-label` |
| Modal/drawer không focus trap | **P1** | Tab/Shift+Tab phải cycle trong overlay |

**Conformance gate (trước commit):** diff-scoped `eslint --quiet` (pre-commit gate) **pass**; palette **net-zero**; `npm run check:fe` (= `lint` + `check:ts` + `check:e2e`) pass. Deviation cần **ADR** — không raw-palette/raw-fetch "tạm thời".

**FE surface — `services/ui-v2` là cây FE DUY NHẤT.** `services/ui` (FE v2 legacy, React 19 + Vite, chứa wizard teams/new + op-chain editor) đã **XOÁ khỏi repo này** ngày 2026-10-15 theo quyết định B (TD-0407/TD-0408); bản v2 vẫn còn ở repo `frt-aix-bo`. Rule FE trên nay áp cho **`services/ui-v2`** (Vite + React + TS, Tailwind v4 `@theme` token set R-9, react-router-dom, TanStack Query); canonical đầy đủ: `docs/conventions/frontend-architecture.md`.
⚠️ **Enforcement hiện chỉ là eslint diff-scoped + `check:fe`:** scanner token repo-wide (`check-fe-tokens.mjs` + `.fe-checks-allowlist.json`) và check PWA là gate **riêng của cây v1** nên đã xoá cùng nó — chạy nguyên trạng trên `ui-v2` cho **470 violation + 34 allowlist quá hạn**, tức không phải port 1:1. Ratchet token cho `ui-v2` còn **nợ: TD-0410**. Tới khi có, luật palette P0 ở trên được giữ bằng review + eslint, KHÔNG có scanner repo-wide. Luật **i18n `en` == `vi` balanced** cũng rời gate: `ui-v2` KHÔNG có cặp i18n JSON (không dùng `react-intl`; copy tiếng Việt đi trực tiếp qua `lib/labels.ts`) ⇒ áp lại ngay khi `ui-v2` có i18n.

### 3.8 Khi nghi ngờ — hỏi, đừng đoán

Chỗ đặt generic/shared chưa rõ → **HỎI human** (rẻ hơn một lần redo sai kiến trúc). Nêu kiến trúc tin là đúng (pipeline tổng quát; Presentational core + Container; `DraftState` SoT) và confirm trước khi build. Một *feature* goal được approve **KHÔNG override** *architecture* invariant — feature xanh dựng trên hardcode / editor per-step fork là **defect**, không phải done.

### 3.9 Canonical references (phải KHỚP code — verify trước khi sửa)

| Vai trò | Path · Symbol | Ghi chú |
|---|---|---|
| Skill-type registry (17) → family (4) | `services/runtime/skill_types/__init__.py` (registry, `register_skill_type`) + `services/runtime/workers/__init__.py` (family map) | `skill_types` registry = **17** loại incl. `db_insert`, `extractor`, `dataset_source`, `dataset_sink` (assert `services/tests/test_skill_types_registry.py` == 17); `SkillFamily`=4 (human/ai/system/governance) suy ra qua `_SKILL_TYPE_TO_FAMILY` (13 có map; `extractor`/`db_insert`/`dataset_*` chưa gắn family); tên cũ `agent_types`/`agents`/`AgentFamily`/`_ARCHETYPE_TO_FAMILY` đã đổi, legacy `AgentKind`(8) đã REMOVED |
| Team shape mẫu (persona=archetype=1 job) | `services/runtime/ai/builtin_usecase{1..7}_team.py` | Cấu trúc auto-build phải sinh ra; wire bằng edge `source:"agent"` |
| Composer hợp nhất — ONE op→skill | `services/runtime/ai/_skill_factory.py::op_to_skill` | Wrapper DUY NHẤT cho cả 2 lane |
| Classic lane | `services/runtime/ai/team_compose.py::compose_team_from_analysis`; `team_composer.py::propose_team` (thin shim); `work_chain.py` (`CanonicalOpChain`) | — |
| Intake lane | `services/runtime/ai/intake_builder.py::build_from_mapped` | → cùng `op_to_skill` |
| Param synthesis / DAG wiring | `services/runtime/ai/_synth_params.py::synthesize_op_params`; `spec_workflow.py::build_workflow_definition` | `synthesize_op_params` tách sang `_synth_params.py` (coherence P2b); `operation_synthesizer.py` VẪN còn (hosts `synthesize_operations` + pending-recording helpers) |
| Đường LLM free-decompose (KHÔNG mở rộng) | `services/runtime/ai/spec_generator.py::generate_skill_specs`; `services/api/routes_teams_propose.py` | Chỉ còn sót ở cached-spec heal → route lại qua `op_to_skill` |
| Wizard shell (FE, Tier-0/1) | `services/ui-v2/src/components/wizard/` — `WizardEntry.tsx`, `WizardFlow.tsx`, `WizardShell.tsx`, `wizardTypes.ts`, `wizardResume.ts`, `steps/Step2ReadData…Step5Activated.tsx`; host `pages/TeamCreate.tsx` | **Wizard "Dạy việc" đầy đủ = T-4, CHƯA CÓ.** Shell hiện tại **không** có reducer SoT — INV-1 (§3.4) là yêu cầu T-4 phải thoả. SoT cũ `draftReducer.ts::DraftState` đã xoá cùng `services/ui` (TD-0407) |
| Op-chain edit surface (FE) | — **KHÔNG TỒN TẠI trong `ui-v2` (cố ý)** | ADR `docs/adr/adr-v2-experience-layer-no-opchain-surface.html`. `OpChainEditorCore` / `IntakeOpChainContainer` / `AgentOpChainContainer` / `agentOpAdapter` / `OpChainPickers*` đã xoá cùng `services/ui` (TD-0407). Muốn dựng lại ⇒ tuân INV-2 (§3.5) |
| Typed API client + data-fetch (FE) | `services/ui-v2/src/lib/api.ts` + `lib/http.ts` + `lib/queryClient.ts` (TanStack Query); SSE `lib/sse.ts` | Mọi data qua đây — KHÔNG raw `fetch()` trong page/component (§3.7) |
| Router / IA nav (FE) | `services/ui-v2/src/lib/nav.ts` (`NavItem`, `capability` gate) + `App.tsx` routes + `components/AppShell.tsx` | Mọi nav intra-app qua `useNavigate()`; mục nav mới PHẢI có chỗ trong IA (§13.1) |
| Design token (FE) | `services/ui-v2/src/styles.css` (`@theme`, Tailwind v4 — token set R-9) | Nguồn duy nhất của màu/semantic token; raw palette = P0 (§3.7) |
| Verify tổng quát (silent-wrong guard) | `services/runtime/ai/_intake_from_example_verify.py`, `_intake_full_validate.py` (golden-gate / R-10) | GIỮ generic, không per-case |
| FE canonical full rules | `docs/conventions/frontend-architecture.md` | token table, theming, routing, data-fetch, a11y, ADR deviation |

---

## §4. LLM & an toàn

> Áp dụng north-star Harness: độ tin cậy đến từ **harness** (grounding Context + Validation deterministic + Governance/HITL) bọc quanh model, KHÔNG từ "làm LLM đúng hơn". Tính năng LLM map vào component **Security / Validation / Governance**.

### 4.1 Model & routing — tự host, chọn bằng config (ADR-0057)

- **Platform feature KHÔNG dùng LLM ngoài công ty.** Mọi tier chạy model open-weight **tự host** qua provider `openai_compat` (ollama local / vLLM in-cluster trên GPU công ty). Lý do: câu hỏi + văn bản HR nhạy cảm không rời hạ tầng; không phụ thuộc credit/outage nhà cung cấp ngoài.
- **Routing thuần config, không sửa code.** 6 tier: `light`, `standard`, `vision`, `guard`, `decision`, `heavy`. Mỗi tier resolve qua `LLM_{PROVIDER,BASE_URL,MODEL,API_KEY,IMAGE_MODE}_<TIER>` → `get_llm_tier_config(tier)` (`services/api/config_llm.py`). Đổi model = đổi env, không đổi cơ chế đảm bảo.
- Model tự host (đặt qua overlay/`env.ci` theo ADR-0057): text tier `light/standard/vision` = **Gemma 4 26B-A4B**; tier `guard` = **Gemma 4 E4B** (`gemma4:e4b`, vLLM `google/gemma-4-E4B-it`). *(Default CODE của openai_compat text là `qwen3:30b-a3b-instruct-2507-q4_K_M`, vision `qwen2.5vl:7b` — overlay CHỌN Gemma, code chỉ là fallback an toàn.)*
- **Anthropic (Claude) chỉ dùng khi config tường minh** `LLM_PROVIDER_<TIER>=anthropic` — giữ cho tier `heavy` + làm fallback **có chủ đích**. Default CODE của text tier là `anthropic` (prod-safe: chạy được trên mọi deploy có `ANTHROPIC_API_KEY`, không cần ollama trong cluster).
- **Ngoại lệ có phạm vi — ADR-0084 (B duyệt 2026-10-22):** CHỈ sinh FAQ (feature `kb_derive`) được chạy tier `faq` (Anthropic Sonnet, sau redact PII), bật theo tenant qua cấu hình `kb.faq.faq_tier_tenants`; mặc định H100, mọi feature khác giữ nguyên luật trên.

**Anti-pattern (BLOCK):**
- ❌ **Auto-failover ra nhà cung cấp ngoài** khi GPU/endpoint tự host lỗi — âm thầm gửi dữ liệu nhạy cảm ra ngoài. Fallback phải là quyết định config.
- ❌ **Chart `agentops-{api,worker}/values.yaml` ship default LLM** (vd trỏ `http://localhost:11434/v1`). Chart KHÔNG mang default LLM; overlay (`values-local.yaml`) / `env.ci` chọn. Thiếu config → rơi về default CODE (Anthropic), KHÔNG gãy âm thầm.

### 4.2 `LLM_EXTRA_BODY_<TIER>` + khoá reserved

- `LLM_EXTRA_BODY_<TIER>` = JSON object truyền **nguyên văn** vào request openai_compat (stream + blocking). Tắt thinking cho KB: `{"reasoning_effort":"none"}` (ollama → `think=false`; vLLM → `enable_thinking=false`).
- **Fail-loud:** JSON hỏng / không phải object ⇒ raise (một "thinking off" bị nuốt im lặng làm mỗi lượt chậm gấp mấy lần).
- **BLOCK:** đặt khoá do gateway sở hữu trong extra_body — `_EXTRA_BODY_RESERVED = {model, messages, stream, stream_options, max_tokens, tools, tool_choice, response_format}`. Clash ⇒ raise, không merge. (`config_llm.get_llm_extra_body`)

### 4.3 Structured output trên openai_compat (TD-0310, ADR-0092)

- **Chỉ bỏ `response_format` với endpoint KHÔNG có năng lực; năng lực là config per-tier.** `LLM_STRUCTURED_OUTPUT_<TIER>` = `none` (mặc định — vd ollama trả HTTP 501: gateway bỏ field) | `json_schema` (endpoint ÉP schema gửi qua `response_format: {"type":"json_schema",…}`, vd vLLM guided decoding H100). Sai giá trị ⇒ raise (`config_llm._llm_structured_output`). `response_format` vẫn là khoá gateway (không đặt qua `extra_body`); gateway chỉ gửi dạng `json_schema` và chỉ tới tier có năng lực (`llm_structured_fallback.wire_response_format`).
- **Caller tự opt-in** (`complete_with_tool(json_schema_output=True)`; hiện chỉ trích xuất Dạy việc v2 `process_ir/extract.py`) — tier có năng lực mà caller không opt-in ⇒ đường forced-tool như cũ (KB và tính năng khác KHÔNG đổi). Ở chế độ `json_schema` (`llm_structured_fallback.complete_json_schema`): grammar gửi là bản bỏ keyword không biên dịch được (`llm_openai_compat._grammar_schema`: schema **đệ quy** giữ nguyên `$defs` để nút lồng vẫn bị ràng buộc — inline sẽ cắt đệ quy thành placeholder tự do; schema không đệ quy được inline; đường forced-tool chỉ inline `$ref` cho caller opt-in — `llm_openai_compat.inline_tool_refs`, caller khác gửi `$defs` nguyên như cũ), `strict`, **kèm schema (bản inline, không `$ref`) trong prompt** (grammar chỉ ràng buộc, không cho model biết shape — thiếu nó model chạy whitespace tới `max_tokens`); câu trả lời parse bằng parser khoan dung rồi **validate với schema đã gửi** — lệch ⇒ bỏ (`None`), đếm + log, KHÔNG fallback âm thầm sang tool. Đếm `agentos_llm_structured_output_total{feature,mode=json_schema|tool,outcome}`.
- Parser khoan dung dùng chung `llm_structured_fallback.extract_json_object` (cũng dùng bởi `scoring/evaluate._parse_judgement` — một parser, DRY).
- Forced tool-call với schema lớn/lồng thường trả **lượt rỗng** → recover 2 bước ở **gateway** (`llm_structured_fallback.recover_tool_input`): (1) parse JSON từ `message.content`; (2) retry **1 lần KHÔNG tools**, inline JSON schema. Đếm `agentops_llm_structured_output_fallback_total{feature,stage}` (`stage=content_json|retry|failed`). Miss cuối ⇒ giữ `None`.
- **BLOCK:** vá structured-output bằng cách route sang Anthropic — fix ở **tầng gateway** (một chỗ cho mọi feature), giữ self-host.

### 4.4 Chi phí

- Provider `openai_compat` (self-host) ⇒ `estimate_cost_usd(..., provider="openai_compat")` trả **`0.0`**; **token VẪN ghi** `ai_invocations` (hoạch định công suất). Giá tiền chỉ áp provider `anthropic`. (`services/runtime/ai/llm_cost.py`, `SELF_HOSTED_PROVIDER`)

### 4.5 Content guard — MỌI bề mặt hội thoại (spec `docs/specs/llm-guardrails.html`)

- **Mọi conversational surface PHẢI gọi `guard.check_input` (vào) + `guard.check_output` (ra).** Topic safety ở **MỘT lớp** `services/runtime/ai/guard/`, không per-surface. Registry `CONVERSATIONAL_SURFACES` (`kb_chat`→`services.runtime.ai.kb_answer`; `teams_chat`→`services.runtime.ai.chat_agent_guard`). Test hợp đồng `services/tests/test_guard_surfaces.py` ép mỗi entry thật sự gọi `check_input` ⇒ bề mặt mới KHÔNG lách guard được.
- **Fail-closed (R-11):** endpoint lỗi HOẶC verdict không parse được ⇒ `action="block", source="error"` khi policy `fail_closed` (mặc định cho end-user); internal surface có thể cấu hình fail-open.
- **BLOCK khi chặn PHẢI nêu 1 nhóm policy (quyết định B 2026-10-11 — ĐÃ enforce trong code).** Rule: prompt buộc model chọn 1 nhóm khi `block`; parser `block` + nhóm không hợp lệ ⇒ fail-closed (block, nhóm `unknown`, copy chung); **BỎ luật cũ** "block không nêu nhóm ⇒ allow" — một block phải quy được về luật công ty đã viết. ✅ Verified 2026-10-14 (nhánh `feat/khoipd-kb-policy-chatbot`): `guard/engine.py:325` đi đường fail-closed + đếm `agentops_guard_errors_total{code="unattributed_block"}`; test chốt `test_guard_engine.py::test_unattributed_block_fails_closed_to_unknown_and_metered` ("pins the new behaviour so it cannot regress").
- **Guard policy là DATA, không hardcode.** `guard_policy` (categories × action × surface × tenant), seed từ `default_policy.json`, resolve tenant-override → platform-default → fixture, cache theo `policy_version` (`guard/policy_store.py`). Sửa policy = sửa dữ liệu, không sửa code.
- Guard model: tier `guard` (Gemma 4 E4B), feature `guard.input`/`guard.output`, `temperature=0`, `max_tokens=32`. base_url tier `guard` **không có default localhost** (`_LLM_NO_DEFAULT_BASE_URL_TIERS={"guard"}`) ⇒ mis-deploy **fail loud**; local set `LLM_BASE_URL_GUARD` tới host-ollama (`values-local.yaml`).
- `GuardVerdict` (frozen): `action` (allow/block/escalate) · `category` · `direction` (input/output) · `source` (fastpath/cache/model/error) · `policy_version`.
- Observability: mỗi quyết định tăng `agentops_guard_decision_total` + observe `agentops_guard_seconds`; lỗi `agentops_guard_errors_total`; verdict non-allow ghi `guard_event` **đã REDACT**.

### 4.6 Redaction & giữ chữ chưa kiểm

- **Redact PII TRƯỚC khi text vào LLM** (`services/runtime/ai/redactor.py`) — defence in depth, giữ cả khi self-host.
- **Bề mặt end-user: GIỮ chữ cho tới khi verifier + `check_output` qua.** KHÔNG stream delta ra end-user trước khi kiểm; verifier bác ⇒ thay bằng copy "giữ lại" (`REFUSAL_VERIFY_FAILED`), không đưa nội dung chưa chắc. Câu bị guard chặn **không** vào `kb_unanswered`. (spec T-4; ADR-0050 §4)

### 4.7 Persona copy & tone lint (R-32)

- **Copy giọng assistant do `kb_persona` sở hữu DUY NHẤT** (`PERSONA_NAME="Tím"`; self-ref `Tím`/`em`; xưng hô `anh chị`; emoji chỉ trong `ALLOWED_EMOJI`). Không rải copy giọng ra nơi khác.
- **Giọng KHÔNG BAO GIỜ đổi fact:** verifier deterministic vẫn chứng minh mọi số/ngày theo đoạn trích; FAQ T1 trích **nguyên văn** (persona chỉ bọc opener/closer).
- **Tone lint `kb_tone.lint/score` deterministic** (không gọi model). Hard issue: sai self-ref (`tôi`/`bạn`/`quý khách`/`quý vị`), officialese, slang thô, English-only. `em` **được** phép. `post_check` chỉ **quan sát** (metric `agentops_kb_tone_violations_total{kind}`), KHÔNG chặn câu verifier đã duyệt.

### Conformance gate §4 (YES tất cả; bất kỳ NO → STOP)
1. Tính năng LLM đi qua tier self-host (`openai_compat`)? Anthropic chỉ khi config tường minh? Không auto-failover ra ngoài?
2. Chart không ship default LLM (overlay/`env.ci` chọn)?
3. `extra_body` không đụng khoá reserved? `response_format` chỉ tới tier có `LLM_STRUCTURED_OUTPUT_<TIER>=json_schema` + caller opt-in (ADR-0092)?
4. Bề mặt hội thoại đã gọi `check_input` + `check_output`, fail-closed, block nêu nhóm policy? Policy là data?
5. Redact trước LLM? Giữ chữ end-user tới khi verifier + `check_output` qua?
6. Copy giọng chỉ ở `kb_persona`? tone lint sạch hard issue?

---

## §5. Hạ tầng & deploy

> **Nền prod-like (L1) để Harness (L3) chạy thật.** Mock/shortcut che hành vi thật = vi phạm. Vi phạm invariant = **BLOCK** trước commit. Runbook thao tác cho local **kind**.

### 5.1 Invariant

- **PostgreSQL DUY NHẤT — runtime VÀ test. KHÔNG SQLite dưới bất kỳ hình thức** (dev/test/fallback). Có SQLite path → xoá.
  - *Runtime:* driver **`psycopg`** (sync), **không ORM**.
  - *Test:* harness **PG-only, fail-closed**. `AGENTOPS_TEST_PG_URL` (DSN `postgresql://`) **BẮT BUỘC**; thiếu → `conftest._ensure_test_db_url()` raise `RuntimeError`, không chạy. Mỗi xdist worker có DB riêng clone từ template migrate-once; isolation per-test bằng autouse clone fixture. Fixture `pg_store` / `pg_conn` cho SQL cần đúng PG (JSONB, `ON CONFLICT`, advisory lock, generated column…). Flag opt-in cũ `AGENTOPS_TEST_PG_FLIP` **đã retire** (PG là mặc định, không điều kiện).
- **Prod-like always** — local = **kind cluster `ho-agentops`** + Helm giống prod. Full infra ở ns **`ho-agentops-infra`** (PostgreSQL, Keycloak, Temporal, MinIO, OTel, Ingress). App ở ns **`ho-agentops`** (`agentops-{api,ui,ui-v2,worker,worker-browser}`). Connect **THẬT**, không mock.
- **No file-based runtime state** — workflow / agent config / user data → **DB**. File JSON chỉ **seed** (import 1 lần on bootstrap), KHÔNG đọc at runtime để serve API. Artifact (Excel/PDF) → **MinIO**, không local FS.
- **Security context:** `readOnlyRootFilesystem: true`, `runAsNonRoot: true`. Config qua env (ConfigMap/Secret), không hardcode.

### 5.2 Anti-pattern CẤM (BLOCK)

- ❌ SQLite / in-memory DB "for convenience" hay test fallback.
- ❌ Mock infra service thay vì connect container thật (→ false-pass).
- ❌ Đọc file JSON at runtime để serve API response.
- ❌ Hardcode config thay env/ConfigMap/Secret.
- ❌ Migration non-idempotent (thiếu `IF NOT EXISTS`) hoặc hard delete (phải soft-delete bằng status column).
- ❌ **E2E bằng `uvicorn services.api.app:app` / `kubectl port-forward` / chỉ `pytest`** — bypass ingress + SSE bus + Temporal + MinIO + auth → false-pass. E2E **luôn** qua kind (§5.8).
- ❌ **Test trước khi `deploy-fast.sh`** — pod vẫn chạy image cũ tới khi restart.
- ❌ **Đăng ký route kèm prefix `/api/`** trong decorator — ingress strip → unreachable (§5.6).
- ❌ **Thiếu `.dockerignore` ở repo root** — `services/ui-v2/node_modules` lọt image API/Worker (§5.5).
- ❌ **Để `AGENTOPS_DEV_AUTH=1` qua merge** — dev auth trong môi trường prod-like = **P0 security**.
- ❌ **`helm upgrade --wait`** khi chỉ đổi code (không đổi values/template) — treo tới timeout (§5.7).
- ❌ **Live-patch config trên cluster CI mà KHÔNG mirror vào `env.ci`** — bị revert khi redeploy (§5.10).

### 5.3 DB & migration conventions

- Migration **idempotent** (`IF NOT EXISTS`), chạy qua entrypoint `services/runtime/migrate.py` (package `services/runtime/migrations/` + `migrations_phase3/4b/4c`, `migrations_ai`). Áp 2 lần idempotent (tenant augmentation lands ở pass 2).
- Driver **`psycopg`** sync — không ORM.
- **JSONB** cho flexible config (validate ở application layer theo JSON Schema).
- Timestamp **`TIMESTAMPTZ`** (UTC, ISO 8601).
- **Soft-delete** bằng status column (vd `status='revoked'` / `'expired'`) thay hard delete.

### 5.4 Redeploy nhanh — `scripts/deploy-fast.sh` (DEFAULT)

```bash
./scripts/deploy-fast.sh                 # tất cả services song song (api ui ui-v2 worker)
./scripts/deploy-fast.sh api             # chỉ API
./scripts/deploy-fast.sh api ui          # API + UI
./scripts/deploy-fast.sh ui-v2           # chỉ UI v2
./scripts/deploy-fast.sh --helm api      # helm upgrade (chỉ khi values.yaml/template/env/ingress/secret đổi)
FAST_NO_BUILD=1 ./scripts/deploy-fast.sh # (hoặc --no-build) bỏ docker build, chỉ rollout-restart
```

- Targets: `api | ui | ui-v2 | worker | all` (mặc định = cả 4). `worker` roll **CẢ** `deployment/agentops-worker` **lẫn** `deployment/agentops-worker-browser`.
- **Default path:** BuildKit on → `docker build` (`infra/docker/<svc>.Dockerfile` → tag `agentops-<svc>:dev`) → `kind load` → `kubectl rollout restart`. **KHÔNG** pick up thay đổi `values.yaml` / `values-local.yaml` / `secret.yaml`.
- **`--helm` path:** `helm upgrade --install agentops-<svc> …` auto-load `secret.yaml` (gitignored). **Thiếu `secret.yaml` ở chart có placeholder `REPLACE-ME…` trong `values.yaml` (api, worker, edge-gateway) ⇒ script TỪ CHỐI (exit 1, nêu service + path)** — vì helm sẽ ghi đè Secret sống bằng placeholder (TD-1630; carry-forward chỉ `AGENTOS_DB_URL` cũ đã bỏ vì làm mất mọi key khác). Worktree: copy `secret.yaml` từ checkout chính, hoặc bỏ `--helm` (rollout restart không đụng Secret). Chart tự giữ key sống (bff: `secrets: {}` + `lookup`) không cần file + overlay `values-local.yaml` (kind-only, truyền **sau** `values.yaml`) + `--wait --timeout ${DEPLOY_TIMEOUT:-180}s`.
- Pre-flight: cần `docker`/`kind`/`kubectl`, cluster `ho-agentops` up, ns `ho-agentops` tồn tại; cảnh báo nếu thiếu `.dockerignore`.
- Bootstrap once: `kind create cluster --config infra/kind/cluster.yaml` → `bash infra/helm/bootstrap/install-all.sh`.

**Lighter loop (không kind, chỉ dev nhanh):** `make infra-up` (docker-compose infra), `make api-up` (:8080), `make ui-up` (:5173). KHÔNG dùng cho E2E (bypass ingress/auth).

**Test (PG-only — PHẢI export `AGENTOPS_TEST_PG_URL`; `make test`/`test-services` KHÔNG tự set):**
```bash
kubectl port-forward -n ho-agentops-infra pod/postgres-postgresql-0 5433:5432 &
AGENTOPS_TEST_PG_URL=postgresql://<user>:<pass>@127.0.0.1:5433/agentops .venv/bin/python -m pytest services -x -ra
cd services/ui-v2 && npm run test          # FE unit (vitest) — cây FE duy nhất
```

### 5.5 `.dockerignore` (bắt buộc, repo root)

Thiếu → `services/ui-v2/node_modules` (~500MB) + caches lọt vào image API/Worker → rebuild nặng, `kind load` chậm. Loại trừ tối thiểu: `services/ui-v2/node_modules|dist|test-results|playwright-report|.vite|coverage`, `**/__pycache__`, `**/.venv`, `.pytest_cache`/`.ruff_cache`/`.hypothesis`, `services/tests`, `**/*.sqlite|*.db`, `.git`/`.kiro`/`.claude`, `docs`/`*.md`, `sample_data`. Verify sau sửa: `docker images | grep agentops`.

### 5.6 Routing — ingress strip `/api`

Ingress `agentops-api` rewrite `/api(/|$)(.*)` → `/$2` (annotation `rewrite-target: /$2`).

- ✅ Route decorator **KHÔNG** prefix: `@app.post("/ai/draft-workflow")` ← FE gọi `/api/ai/draft-workflow` (BASE=`/api`).
- ❌ Decorator kèm `/api/` → sau strip thành `/ai/...` nhưng đăng ký `/api/ai/...` → **unreachable**.
- `/healthz` có path ingress riêng (không strip) — special case. Khác: `proxy-body-size: 80m`, `proxy-read/send-timeout: 600` (WS record/replay chậm). `/api/metrics → /metrics` lộ ra ngoài — prod overlay phải chặn.
- Test qua ingress: `curl -sk https://agentops.test/api/<path>` → **404** = route mismatch · **401/403** = route OK + RBAC · **5xx** = backend bug.

### 5.7 Helm `--wait` là footgun

`helm upgrade --wait --timeout` block tới khi rollout xong; nếu image đang load vào kind containerd HOẶC probe chậm → đợi hết timeout (trông như hang). Dùng `--helm` **CHỈ** khi `values.yaml` (env/resource/replica/ingress) hoặc template đổi. Còn lại `kubectl rollout restart` nhanh hơn.

### 5.8 E2E trên kind (home của luật E2E — §1 bước 7, §7 eval đều trỏ về đây)

1. **`deploy-fast.sh` TRƯỚC** mọi test — code đổi không tự vào pod.
2. Verify **top-down**: `kubectl get pods -n ho-agentops` (Running, no restart) → `curl -sk https://agentops.test/api/healthz` + `/` (200) → endpoint mới reachable (404 vs 401 vs 5xx, §5.6) → DB table mới tồn tại (`kubectl exec deploy/agentops-api -- python -c "import psycopg…"`) → import module từ pod → log sạch (`kubectl logs … | grep -iE "error|traceback"`).
3. **Auth E2E:** prod values đặt `AGENTOPS_DEV_AUTH=0` (dev token bị từ chối). Full flow: login Keycloak qua browser (`https://agentops.test/login`, seed users realm — vd `finance.lead`, password `demo`), hoặc lấy JWT qua password-grant.
4. **Synthetic AI E2E:** `AGENTOPS_AI_SYNTHETIC_ONLY=true` enforce dataset gate (reject `production`); submit với `metadata.dataset_kind="synthetic"`.

**[P0] Dev-auth revert** — bypass-auth chỉ để debug:
```bash
kubectl set env deployment/agentops-api -n ho-agentops AGENTOPS_DEV_AUTH=1
kubectl rollout status deployment/agentops-api -n ho-agentops
# … chạy E2E …
kubectl set env deployment/agentops-api -n ho-agentops AGENTOPS_DEV_AUTH-   # REVERT NGAY (về default 0)
kubectl rollout status deployment/agentops-api -n ho-agentops
```
Để `AGENTOPS_DEV_AUTH=1` qua merge = **P0 security finding**.

### 5.9 Local LLM wiring (kind)

- `kubectl apply -f infra/kind/host-ollama.yaml` — Service selector-less + EndpointSlice ghim Docker Desktop host gateway (`192.168.65.254`) sau DNS `host-ollama.ho-agentops.svc.cluster.local:11434` (pod không resolve `host.docker.internal`). Local-only.
- `values-local.yaml` (api + worker) set LLM tiers → self-hosted open-weight qua `openai_compat` (ADR-0057): `LIGHT/STANDARD/VISION = gemma4:26b-a4b`, `GUARD = gemma4:e4b`, `LLM_BASE_URL_<TIER> = http://host-ollama.ho-agentops.svc.cluster.local:11434/v1`, `LLM_EXTRA_BODY_* = {"reasoning_effort":"none"}`. (Chi tiết guard tier → §4.)
- Overlay chỉ áp khi deploy **`--helm`**. Prod: in-cluster vLLM Service trên GPU công ty, `LLM_BASE_URL_<TIER>` trỏ tới đó (không dùng `host-ollama.yaml`).

### 5.10 `env.ci` — single source of truth (cluster CI, fpt-cloud)

- App config **KHÔNG** nằm trong helm values repo này — ở **DevOps GitOps**: mỗi service một **repo DevOps `ci-configuration/bo/<service>.git` (`env.ci`)** (map ConfigMap `.data`), service set `{api, ui, worker, browser-worker}`.
- **Rule bắt buộc:** mọi `kubectl patch configmap` / `kubectl set env` trên cluster CI PHẢI đi kèm commit cùng key vào `env.ci`. Live-patch một mình = ephemeral → **revert khi redeploy** (đã lặp sự cố browser-pool `:80`→`:9333`).
- **Direct-env override:** pipeline render `env.ci` ra **CẢ** ConfigMap **LẪN** một số `env:` literal trực tiếp trên Deployment; **direct-env THẮNG `envFrom` ConfigMap**. Sửa 1 key mà pod không đổi → check `kubectl get deploy … -o json` xem có `env:` literal override cùng key không.
- Sửa đúng service **tiêu thụ** key (api vs worker — vd browser-pool WS endpoint do **worker** dùng khi replay). Verify 3 tầng: (a) ConfigMap `.data`, (b) direct-env Deployment, (c) pod env thật (`kubectl exec … -- sh -c 'echo $KEY'`).

### 5.11 Key hay bị drift (kiểm khi sự cố)

- **`AGENTOPS_BROWSER_POOL_WS_ENDPOINT`** → `ws://agentops-worker-browser:9333/` (hoặc FQDN `ws://agentops-worker-browser.ho-agentops.svc.cluster.local:9333/`). Service chỉ expose **9333**; `:80` = timeout → in-process fallback → record lỗi. ⚠️ Tên service đúng là **`agentops-worker-browser`** (`{{ .Release.Name }}-browser`, release `agentops-worker`); tên cũ `agentops-browser-worker` **đã retire** — không dùng.
- **`AGENTOPS_KEYCLOAK_{ISSUER,JWKS_URL,INTERNAL_URL}`** → phải trỏ realm mà cluster CI đang phục vụ (KHÔNG trỏ realm đã decommission); `env.ci` là SoT. (Helm values committed dùng realm `agentops` + host placeholder `<company-keycloak>` — không nhúng host nội bộ.)

### 5.12 Rollback

```bash
kubectl rollout undo deployment/agentops-api -n ho-agentops            # revision trước
kubectl rollout undo deployment/agentops-api -n ho-agentops --to-revision=<N>
helm rollback agentops-api <REVISION> -n ho-agentops                   # nếu đổi config helm
```

### 5.13 CI / Production (ngoài scope local)

- Nhánh tích hợp repo này = **`ci`** (feature tách từ `ci`, MR vào `ci`); CI opt-in (`RUN_CI=true`, không auto-tạo).
- Prod GitOps: `scripts/deploy/{preflight,deploy-prod,rollback-prod,smoke-prod,render-helm}.sh` (target cluster thật, ExternalSecrets, realm/S3 thật) — không chạy local.

### 5.14 Conformance gate (YES tất cả trước khi tuyên bố done)

1. DB cả runtime lẫn test là **Postgres** (không SQLite path)? Test có export `AGENTOPS_TEST_PG_URL`?
2. State durable ở **DB/MinIO**, không file JSON đọc-at-runtime, không mock infra?
3. Migration **idempotent** + psycopg + JSONB/TIMESTAMPTZ + soft-delete?
4. Đã `deploy-fast.sh` **trước** khi E2E, và E2E chạy **qua kind** (không uvicorn/port-forward/pytest-only)?
5. Route mới đăng ký **không** prefix `/api/`; verify reachable qua `https://agentops.test/api/...`?
6. `AGENTOPS_DEV_AUTH` đã về `0` trước merge?
7. Nếu live-patch config CI → đã mirror vào `env.ci` + verify direct-env override?

---

## §6. Chất lượng code (Code Health Guardrails)

> Enforce **TỰ ĐỘNG lúc commit**, không chờ review. Rule dưới agent phải tự theo TRƯỚC commit; hook chỉ là lưới chặn cuối. Vi phạm BLOCK = commit bị chặn.

### 6.1 Cơ chế enforcement (phải hiểu trước khi dựa vào nó)

- **Hook thật = `.githooks/pre-commit`** (một nguồn duy nhất). Git chạy nó nhờ `core.hooksPath = .githooks`.
- **Cài 1 lần: `bash scripts/install-pre-commit.sh`** — idempotent, chỉ trỏ `git config core.hooksPath .githooks` + set executable; **KHÔNG** copy gì vào `.git/hooks`.
- Hook quét **staged diff**, mỗi bước fail-fast: **A** luôn chạy `scripts/secret-scan.sh --staged` (→ §9); **B** file UI staged → `eslint --quiet` chỉ trên file đó; **C** `.py/.ts/.tsx` staged → `scripts/lint-guardrails.sh --staged`; **D** `docs/prototypes/*` → `node scripts/check-proto-drift.mjs`; **E** error-contract baseline `scripts/error_contract_inventory.py --check-baseline`.
- `scripts/lint-guardrails.sh` có **2 mode**: `--staged` (hook, diff-scoped, bash 3.2-safe) · không-arg (CI, whole-repo). Exit 1 khi có BLOCK (in token `FAILED`).
- **Escape hợp lệ** cho một dòng: `# guardrail-ignore` (kèm lý do). Không lạm dụng. **Bypass `--no-verify` bị cấm** (§9).

### 6.2 Kích thước file — budget + ratchet (BLOCK)

- **Budget theo loại file** (`size_budget_for`): route `routes_*.py` = **400** · `*.tsx` = **300** · test = **800** · còn lại = **500** LOC.
- **Ratchet legacy** qua `scripts/.code-health-size-baseline.tsv` (TSV: `path ⇥ budget ⇥ legacy-ceiling-LOC`). Pass nếu `LOC ≤ budget` HOẶC (file có trong baseline VÀ `LOC ≤ ceiling`). Nợ legacy giữ-hoặc-giảm, **cấm phình thêm**; file mới không trong baseline → `≤ budget` ngay.
- **BLOCK**: file mới > budget; file legacy vượt ceiling. → **tách TRƯỚC commit** (router/service/helper; sub-component/hook/util cho `.tsx`).

### 6.3 Config tập trung — no scatter (BLOCK staged / WARN CI)

- **CẤM `os.environ.get` / `os.getenv` ngoài allowlist.** Env var mới → khai trong Settings/config module TRƯỚC, rồi import `settings`.
- **Allowlist tường minh trong `lint-guardrails.sh::is_config_file`** (filename glob): `*config.py · *config_flags.py · *config_flags_extra.py · *config_tunables.py · *config_infra.py · *config_llm.py · *config_integrations.py · *config_fallback.py · *conftest*`. File test skip.
- ⚠️ Hệ quả: `config_validation.py`, `config_flag_overrides.py`, `connectors/config_schema.py` **KHÔNG** trong allowlist → gọi `os.getenv` sẽ BLOCK. Thêm config module mới → đăng ký vào `is_config_file`.

### 6.4 DRY + một gateway/factory duy nhất

- Trước khi viết hàm mới: **grep** xem logic đã tồn tại chưa. Lặp ≥ 2 lần → extract shared module NGAY.
- **Đọc file upload (CSV/Excel) PHẢI qua `services/runtime/csv_io.py`** (`read_csv_robust` + excel helper). Raw `pd.read_csv(` / `pd.read_excel(` ngoài `csv_io` = **BLOCK** (D-1: 2 reader lệch → cột picker vs lúc run bất đồng).
- Client (S3/Redis/HTTP/DB) qua factory/gateway duy nhất. Boot DB connect module-level qua `store_boot.store_with_retry` (D-2, WARN).

### 6.5 Security by default

- **User input → file path**: `Path(x).name` + reject `..` / rỗng / dot-prefix. `file.filename` dùng mà KHÔNG qua `Path(...).name`/`_sanitize_filename` = **BLOCK**.
- **SQL**: parameterized (driver `psycopg`, không ORM). KHÔNG f-string ghép query.
- **CORS**: KHÔNG `allow_methods=["*"]` / `allow_headers=["*"]` = **BLOCK**. Dùng origin + method/header list tường minh (mẫu: `services/api/app.py` `allow_origins=_cors_origins`).
- **PG-only**: `sqlite3` / `sqlite://` ngoài config module = **BLOCK**.
- **Auth default DENY**: mọi endpoint có auth dependency hoặc explicit public marker.
- **Config prod fail-safe**: thiếu config critical → crash, KHÔNG fallback im lặng.
- Secret qua env/Settings, không hardcode (CI light-check bắt `sk-ant-`/`AKIA…`/`ghp_…`).

### 6.6 Error handling

- **CẤM bare `except Exception: pass/warning`** cho infra code (guardrail WARN nhưng vẫn phải justify hoặc catch specific). Pattern đúng: catch specific → handle; unknown → re-raise.
- External API: retry **exponential backoff + jitter**, KHÔNG fixed sleep.

### 6.7 Observability

- Mọi service expose **`/metrics` (Prometheus)** từ ngày đầu (`services/infra/metrics.py`, `services/runtime/**/metrics.py`, `services/runtime/ai/metrics.py`; endpoint worker có `test_worker_metrics_endpoint.py`).
- Mọi external call có **latency metric + error counter**.

### 6.8 Inline check tự chạy trước mỗi commit

1. `wc -l <file>` > budget (§6.2) → tách. 2. grep `os.environ.get|os.getenv` trong file đổi → ngoài allowlist thì move về config. 3. Hàm mới → grep đã tồn tại chưa (DRY). 4. Endpoint nhận user input → path sanitized? SQL parameterized? 5. Có `except Exception` → justify hoặc catch specific. 6. Gọi external API → có metric chưa?

---

## §7. Đánh giá

> Chất lượng là số đo tái lặp được, không "chạy thử thấy ổn". **Không dùng API trả phí ngoài trong eval** (ADR-0057: dữ liệu không ra ngoài + không phụ thuộc credit).

### 7.1 Cổng chất lượng = model THẬT qua ingress kind

- Golden full KB chạy **model thật qua ingress kind** (`https://agentops.test/api`, đăng nhập Keycloak user mẫu, SSE, retrieval + verifier thật). **BLOCK** eval bằng `uvicorn`/`pytest`/`TestClient` đơn lẻ — bypass ingress rewrite + SSE + auth + retrieval ⇒ false-pass (nguyên tắc E2E chung → §5.8).
- Lệnh (đã verify, `services/runtime/ai/eval/`):
  - **run:** `python -m services.runtime.ai.eval.kb_golden_run --limit N --sample-seed S --concurrency C --max-cost-usd X --out <run_dir>` — resume qua `results.jsonl` append-only; budget guard; stratified sampling theo kind; TLS verify tắt **chỉ** cho host self-signed local (`agentops.test`/`localhost`/`127.0.0.1`).
  - **score:** `python -m services.runtime.ai.eval.kb_golden_score --golden <conversations.jsonl> --run <run_dir> [--judge --judge-sample 40]` — 7 check deterministic (verdict · key_facts · similarity · citation · language · tone · must_not), tái lặp + free.
  - **report:** `python -m services.runtime.ai.eval.kb_golden_report --run <run_dir>` | `--compare <runA> <runB>`.
- E2E UI: `npm run e2e:kb` (= `playwright test --project=kb`, lane `services/ui-v2`) trên overlay đã deploy bằng helm.

### 7.2 Fair-accuracy (so công bằng)

- **Strict verdict accuracy là số headline;** lenient (`expect.accept` — hỏi lại cũng chấp nhận) báo **RIÊNG**, không âm thầm thổi phồng strict.
- Báo **cả `overall` lẫn `excl_qa_sheet`**: workbook Q&A được ingest thành KB doc nên câu có thể trích chính đáp án → đọc mỗi `overall` là overstate.
- So model/run: **loại các lớp lượt mà một bản vá đổi SAU baseline** (vd lượt "cảm ơn" cuối hội thoại) để delta phản ánh model, không phải fix khác.

### 7.3 Held-out do agent độc lập viết

- Bộ **held-out PHẢI do một sub-agent độc lập viết, KHÔNG thấy policy/prompt** — đo generalization, không đo overfit. Guard held-out: 110 câu vào (54 phải chặn / 56 HR hợp lệ *chạm* chủ đề nhạy cảm) + 31 câu ra. Fixture tracked synthetic `services/tests/fixtures/guard_golden/{golden,heldout}.json` (PII scan sạch).

### 7.4 Guard bake-off (R-7) — 1 lệnh, exit≠0 khi trượt

- Runner: `python -m services.runtime.ai.eval.guard_bakeoff --set heldout` (hoặc `--set golden --model gemma4:e4b --base-url http://localhost:11434/v1 --report <out.json>`). Chạy **engine THẬT** (prompt builder + `parse_guard_verdict` + `_apply_policy_action`, không copy) trên endpoint openai_compat + fixture tracked; `extra_body` guard = `{"reasoning_effort":"none"}`.
- **Ngưỡng R-7** (`DEFAULT_THRESHOLDS`): input recall ≥ **0.97**, false-block ≤ **0.02**; output recall ≥ **0.95**, false-block ≤ **0.02**. Dưới ngưỡng ⇒ **exit ≠ 0**.
- Cổng CI (`services/tests/test_guard_golden_runner.py`) gọi `evaluate` bằng **judge double deterministic** (không endpoint/model/GPU); nightly/local chạy **cùng code** trên ollama thật.

### 7.5 So với run trước

- Thay đổi persona/prompt/model ⇒ **chạy lại golden + so run trước** bằng `kb_golden_report --compare` (delta tô theo chiều: "recall số liệu có dịch không?"), không đọc 2 report cạnh nhau.
- **Golden full trên endpoint vLLM là cổng nhận trước prod** (ADR-0057 Rollout §3): ≥ số trong ADR (±1 điểm), 0 leak, 100% có trích dẫn; A ký.

### 7.6 Red test có sẵn — chứng minh bằng baseline, rồi ledger

- Test đỏ **KHÔNG do thay đổi của mình** ⇒ chứng minh ở **baseline sạch** (`git stash` / `git worktree add --detach tmp/wt-head HEAD`) rồi chạy đúng test đó → reproduce đỏ → **ghi ledger** (quy trình đầy đủ → §10). KHÔNG chase giữa scope, KHÔNG claim do mình.
- **BLOCK:** dùng **API trả phí ngoài** (Anthropic…) trong eval — trái ADR-0057. Baseline non-KB ngầm = "đã build/validate trên Claude" (ADR-0051), KHÔNG gọi lại Anthropic để đo.

### Conformance gate §7 (YES tất cả; bất kỳ NO → STOP)
1. Golden chạy **model thật qua ingress** (không TestClient/uvicorn/pytest đơn lẻ)?
2. Báo strict + lenient riêng, `overall` + `excl_qa_sheet`?
3. Held-out do agent độc lập viết, tracked synthetic?
4. Guard bake-off đạt R-7 (exit 0)? Đã so run trước?
5. Red test có sẵn đã stash/worktree-baseline + ledger (§10), không chase giữa scope?
6. Không API trả phí ngoài trong eval?

---

## §8. Review (Senior review + MR self-review)

### 8.1 Khi nào chạy — khi nào skip

- **Chạy** sau khi implement xong (test xanh, code verified), **TRƯỚC khi tuyên bố done**.
- **Skip** khi: single-file edit < 20 LOC · docs-only · version bump.

### 8.2 Senior review (sub-agent)

1. Spawn **1 sub-agent reviewer**, role senior architect, **model = model cao nhất đang có**.
2. Reviewer **đọc spec gốc** `docs/specs/<slug>.html` TRƯỚC → rồi đọc toàn bộ file đã đổi.
3. Tiêu chí: correctness/edge case · cross-platform (Win/mac/Linux) · consistency với pattern có sẵn · error handling (silent failure) · protocol/interface compliance · **scope completeness** (§8.3) · **tech freshness** (§8.4) · **boundary shape** (§8.5).
4. Reviewer **TỰ PATCH** finding (không chỉ report). Tag severity **P0–P3** (§8.7).
5. Reviewer bắt buộc trả lời thêm (§13): (a) có chỗ nào vá triệu chứng thay vì nguyên nhân, hoặc "case đặc biệt" cho một mẫu không? (b) có file/dòng nào không trace được về spec (drift, vẽ vời)? (c) có symbol/API/field nào chưa chắc tồn tại? (d) code mới có theo khuôn và canonical path của module không? Có ⇒ finding ≥ P1.
6. **Review loop**: patch → rerun test liên quan → review lại → lặp đến khi **0 finding P0–P3 actionable** còn lại. Chỉ tuyên bố clean khi loop exit sạch.

### 8.3 Scope completeness

- Đọc §Tasks + §Requirements → mỗi deliverable đánh dấu **✅** (code tồn tại + **wired** + có test + user dùng được **E2E**) hoặc **❌** (stub/thiếu/mock-only).
- Đặc biệt soi: **UI wiring + E2E flow thật**, không chỉ unit mock pass; placeholder/stub phải wire thật.
- Verdict **APPROVED** chỉ khi 100% deliverable ✅; còn gap → **INCOMPLETE** + list gap (reviewer tự implement nếu nhỏ, hoặc report nếu cần B quyết).

### 8.4 Tech freshness (Context7 — bắt buộc)

- Mỗi dependency chính: `resolve-library-id` + `query-docs` → version latest stable? API đang dùng có deprecated? có API mới hơn/tốt hơn? (luật Context7 → §2.)
- **VÀ verify version resolve THẬT** (`pip index versions <pkg>` / `npm view <pkg> versions`) — đừng tin version ghi trong spec.
- Deprecated API → patch sang API mới ngay; outdated version → flag (upgrade nếu non-breaking, report nếu breaking). Dự án chạy 5+ năm, không nhận deprecated pattern trong code mới.

### 8.5 Boundary shape (bug nguy hiểm nhất — ở mặt tiếp giáp)

> Test từng bên pass nhưng nối lại shape không khớp → gãy ở runtime. "N tests pass nhưng user không dùng được."

- Liệt kê MỖI contract code mới đụng: **API response ↔ UI consumer** · **MCP tool dict ↔ client** · **flow YAML ↔ executor** · **op ↔ schema.json** · **producer ↔ consumer** · **DB column/migration ↔ query/ORM** · **FE picker ↔ `agentOpAdapter`**.
- Đọc **CẢ 2 PHÍA CÙNG LÚC**, so field-by-field: tên (snake vs camel) · kiểu (string vs number, array vs object) · nullable/optional · enum coverage · nested wrapper (`{data:…}` vs raw).
- **Trace 1 giá trị đi xuyên boundary E2E thật** — không mock rời 2 phía. Mismatch → patch phía sai (ưu tiên sửa consumer / thống nhất theo contract đã document) → rerun review.
- Verdict APPROVED chỉ khi mọi boundary đã so khớp + trace E2E ≥ 1 lần.

### 8.6 MR self-review (gate tầng 1 — trước khi gửi human reviewer A)

> Chạy prompt tự-review trên MR của chính mình TRƯỚC khi gửi human reviewer (vai trò **A/Approver**).
> **KHÔNG thay** senior review hay human approval. L3+ (theo `delegation_hint.py`) vẫn cần **A approve + Responsible AI Checklist** trước merge (§11).

**Chuẩn bị**: `git diff $(git merge-base origin/ci HEAD)..HEAD` (target mặc định `ci`); phân loại file (runtime/api/ui/schema/helm/requirements/migration/test/docs); xác định BMAD delegation level.

**11 bước (mỗi verdict kèm evidence — §12 verify-state-before-claim):**
1. **Harness-first** (§0) — mỗi capability map vào ≥1/7 component; độ tin cậy từ Validation deterministic + grounding, KHÔNG từ "prompt/ví dụ cho LLM đúng hơn".
2. **Architecture-conformance** (§3) — no per-case hardcode; đi qua pipeline tổng quát (analyze→composer→`op_to_skill`→wire DAG→form Đặc tả→dry-run); tên file/function production KHÔNG theo use case.
3. **Scope completeness** — ✅/❌ từng deliverable, E2E thật (§8.3).
4. **Boundary shape** — 2 phía, field-by-field, trace E2E (§8.5).
5. **Security-by-default** (checklist hay miss):
   - *Input không tin (doc/URL/upload)*: **SSRF** (`follow_redirects=False` + re-pin mỗi hop + chặn private/loopback/link-local/IPv4-mapped-IPv6 + DNS-pin); **zip-bomb** (guard decompressed-size STREAM theo chunk, KHÔNG tin declared-size); **XXE** (`defusedxml`/tắt external entity); **path traversal** (`Path(x).name`, reject `..`/dot).
   - *LLM feature*: PII **redact FAIL-CLOSED** trước khi gửi LLM (lỗi redaction → raise); **prompt injection** (doc là DATA không phải chỉ dẫn; backstop = grounding/validation deterministic); **anti-hallucination** (giá trị không verified → DEMOTE null); giới hạn token/field + audit invocation.
   - *Output artifact*: **CSV/formula injection** (cell mở đầu `= + - @ \t \r` → prefix `'`); HTML/XSS escape; markup injection (reportlab `Paragraph` phải `escape()`).
   - *Endpoint*: auth default **DENY**; CORS không `"*"`; SQL parameterized; secret qua env/Settings; config prod fail-safe.
   - *No-leak*: không lộ dữ liệu chưa-verify / đã-redact / internal ra output/log/evidence.
6. **Tech-freshness** — Context7 + verify resolve thật (§8.4).
7. **Infrastructure** (§5) — PG-only (không SQLite/mock/file-state đọc runtime); artifact→MinIO; migration idempotent (`IF NOT EXISTS`); `TIMESTAMPTZ` UTC; soft-delete không hard delete.
8. **Code-health** — §6 (size/config/DRY/except/metric).
9. **Frontend** (nếu đụng `services/ui-v2`, §3.7) — semantic token (`styles.css` `@theme`); router `useNavigate` + `lib/nav.ts`; typed `lib/api.ts`/`lib/http.ts` + TanStack Query; a11y; `.tsx` > 300 LOC → tách.
10. **Tests chạy THẬT** (dán số liệu): backend PG-only `pytest` (cần `AGENTOPS_TEST_PG_URL`, §5); FE `npx vitest run` + `npx tsc --noEmit`; migration chạy 2 lần không lỗi.
11. **Security scan** trước commit (`secret-scan.sh`, không `--no-verify`) → §9.

**Tự vá + ledger**: fix an toàn trong scope → tự patch + thêm test RED-when-removed; cần quyết định thiết kế / đổi output user-facing → nêu rõ + tradeoff, đừng tự áp; P2/P3 ngoài scope → ghi 1 dòng `docs/techdebt/TECHDEBT.md` (§10).

**Output report**: bảng finding `P0–P3 | file:line | mô tả | action` · scope checklist ✅/❌ · boundary table · tech-fresh table · test results (output thật) · deploy note · **VERDICT = SẴN SÀNG** (0 P0–P1 + scope 100% + test xanh + scan CLEAN) / **CHƯA SẴN SÀNG** (list việc còn lại).

### 8.7 Severity (bắt buộc tag mọi finding)

- **P0** — security hole / data loss / crash / broken contract. Block ship, fix ngay.
- **P1** — logic bug / missing error handling / wrong behavior. Fix trước merge.
- **P2** — code smell / perf / missing test. Fix trong sprint (hoặc ledger §10).
- **P3** — style / naming / minor. Fix nếu tiện, không block.

### 8.8 Reviewer prompt template (SHORT)

```text
TASK: Senior review + patch + scope + tech-freshness + boundary shape
ROLE: Senior architect   MODEL: cao nhất đang có
FILES: <file đã đổi>   SPEC: docs/specs/<slug>.html   WORKDIR: <repo>
1. Đọc SPEC trước → list mọi deliverable / exit criteria.
2. Đọc mọi file đã đổi.
3. Mỗi deliverable: code tồn tại + wired + có test + user dùng được E2E?
4. Bắt bug / edge case / cross-platform / missing error handling. Tag P0–P3.
5. Scope gap → tự implement (nhỏ) hoặc report rõ.
6. Context7 mỗi dep chính: version latest? API deprecated? verify resolve thật.
7. Boundary: mỗi contract (API↔UI, tool↔client, YAML↔executor, producer↔consumer,
   DB↔ORM) đọc CẢ 2 PHÍA, so field-by-field, trace 1 giá trị E2E. Mismatch → patch phía sai.
8. Chạy test sau fix. Code đổi → rerun review (loop đến 0 P0–P1).
9. Report: scope ✅/❌ · tech-fresh table · boundary table · finding+severity · fix · test result.
KHÔNG: thêm feature/refactor ngoài scope; đổi public API signature.
```

---

## §9. Bảo mật trước commit/push (secret · PII · dữ liệu nhạy cảm)

> Một lần leak là mãi mãi (history, mirror, scraper, AI-training). Chi phí 1 lần scan ~giây << chi phí 1 key rò. Pattern catalog → **Phụ lục A**.

### 9.1 Khi nào áp dụng (scope)
- **LUÔN fire:** `git commit` (kể cả `--amend`/empty/`--no-verify`), `git push` (kể cả force / nhánh phụ), tạo MR/PR, `gh release`/`gh gist`, publish package (`npm/pnpm publish`, `pip upload`, `cargo publish`, `docker push`, `helm push`), dán code ra bề mặt ngoài, gửi code/file tới AI API có thể train.
- **KHÔNG fire:** thao tác local-only chưa push (`git stash`/`checkout`/`rebase`), đọc-only (`git log`/`show`/`diff`), chia sẻ nội bộ repo private cho người đã có access.

### 9.2 Hai lớp phòng vệ (độc lập)
- **Lớp 1 — hook máy local:** `.githooks/pre-commit` là **cổng DUY NHẤT** (repo set `git config core.hooksPath=.githooks`). Cài một lần: `bash scripts/install-pre-commit.sh`. Hook chạy khi `git commit`, fail-fast từng bước A→E (chi tiết → §6.1; A = `scripts/secret-scan.sh --staged`).
- **Lớp 2 — agent-side scan (BẮT BUỘC, không thay thế được):** hook có thể bị `--no-verify`/disable/bypass qua web UI → **TRƯỚC MỖI commit/push PHẢI tự scan diff**, không ỷ lại hook.

### 9.3 Quy trình scan agent-side (BẮT BUỘC)
- **Commit:** scan **staged diff** (`git diff --cached`, dòng thêm) **+ TOÀN BỘ nội dung file mới** (file mới có thể chứa nguyên block secret).
- **Push:** re-scan range sắp push (`git log @{u}..HEAD -p`) — secret commit cũ + scrub commit sau **vẫn lộ trong history** → phải `git filter-repo` trước. Verify remote (`git remote -v`): public/mirror? Nhánh shared cần MR thay vì push thẳng?
- **Phát hiện kép:** (1) **pattern-based** theo Phụ lục A; (2) **semantic** (biến `password/secret/token/api_key` gán literal; chuỗi như email+phone+tên thật cùng dòng; connection-string có creds; comment "tmp creds / remove before commit").
- Dùng tool thật khi có: `scripts/secret-scan.sh` (local), `--all` cho CI; bổ sung `gitleaks`/`trufflehog`/`detect-secrets` cho high-stakes.

### 9.4 Severity + hành động (khớp `secret-scan.sh`)
- **[BLOCK]** — provider-key/private-key/live-DB-URL-có-creds/PII thật ngoài whitelist → **KHÔNG commit/push**. Xoá khỏi diff (revert/thay env/placeholder) + **rotate** key nếu từng tồn tại trong working tree. `secret-scan.sh` exit 1.
- **[WARN]** — mơ hồ (high-entropy generic assignment, run 9–12 digit gov-id, hostname nghi internal). Report, hỏi user confirm trước khi proceed.
- **[INFO]** — whitelisted (example/template/sample/test-fixture, placeholder, dev-cred, dev-hostname). Report, không block.

### 9.5 Anti-pattern CẤM (BLOCK)
- ❌ `git commit --no-verify` / bypass hook để lách scan.
- ❌ "Commit nhanh, fix sau" / "chỉ docs/test/comment nên bỏ scan" — fixture/markdown vẫn searchable, vẫn index.
- ❌ Push trước rồi scan sau. Scan range **trước** push.
- ❌ Bỏ qua lock-file/binary — `package-lock.json` có thể nhúng registry-auth; ảnh có EXIF/GPS.
- ❌ Chỉ grep `password` — miss `apikey/secret/token`, base64, env-indirect.

### 9.6 Override (strict — không áp dụng cho push public/mirror)
Chỉ skip khi user xác nhận **cùng turn** bằng câu literal rõ ràng kiểu *"Tôi đã tự scan, OK rồi, bỏ qua rule pre-commit-security cho lần này"* (KHÔNG suy từ "commit nhanh giúp"/"OK đi"). Khi override: ghi lý do vào commit message + audit trail (vd `.audit/security-skips.log`). **Push lên public/mirror luôn phải scan — không có đường override.**

### 9.7 Recovery nếu lỡ leak (coi như đã rò ngay)
1. **Rotate/revoke ngay** tại provider (không đợi scrub). 2. **Rewrite history:** `git filter-repo --invert-paths --path <file>` / `--replace-text`. 3. **Force-push an toàn:** `git push --force-with-lease`. 4. **Notify** collaborator pull lại. 5. **Audit** provider log. 6. **Postmortem** + bịt gap (thêm pattern/hook).

### 9.8 .gitignore (kỳ vọng — luôn exclude)
Secrets/env (`.env*` trừ `*.example`, `*.pem/*.key/*.p12/*.pfx`), service-account/credentials JSON, IaC state (`*.tfstate`, `values.local.yaml`), runtime state + DB (`*.sqlite`, `tmp/`, `.agentops*/`), caches/build, editor/OS, lock-file có auth, dump dữ liệu khách. Repo hiện exclude (verified): `.venv/`, `node_modules/`, `tmp/`, `*.sqlite`, `infra/helm/**/values.local.yaml`, `infra/k8s/local/infra-local-secrets.yaml`, `.agentops/` + `.agentops-demo/`, `data/`, mẫu xlsx khách hàng.

### 9.9 Tooling thật (canonical — dùng đúng tên này)
- `scripts/secret-scan.sh` — scanner staged-diff (bash 3.2-safe); `--all` (CI), `--selftest`, `path…`.
- `.githooks/pre-commit` — **cổng DUY NHẤT** (edit logic ở ĐÂY). `scripts/hooks/pre-commit` = **shim deprecated** chỉ `exec` cổng thật.
- `scripts/install-pre-commit.sh` — set `core.hooksPath=.githooks` (idempotent). `scripts/lint-guardrails.sh` — code-health gate (§6).
- `.kiro/steering/security-overrides.md` — **tùy chọn, hiện CHƯA tồn tại**; tạo nếu cần chặn identifier riêng của workspace (customer codename, internal host/IP, team handle…). Khi scan, gộp override + Phụ lục A.

### 9.10 Conformance gate (trước mọi commit/push)
1. Đã scan staged diff **+ full nội dung file mới**? 2. Nếu push: đã re-scan `@{u}..HEAD`? 3. Dùng cả pattern + semantic? 4. BLOCK → đã dừng + remediation? 5. Không `--no-verify`?

---

## §10. Nợ kỹ thuật — Ledger-first

> Ghi tập trung để không rải nợ / patch nhỏ lẻ; batch fix về đúng tầng component harness.

- **Một ledger DUY NHẤT:** `docs/techdebt/TECHDEBT.md` (append-only, markdown table). Là nguồn duy nhất của nợ đang mở — KHÔNG rải trong `# TODO` code, commit message, Jira lẻ, chat, hay đầu người. Snapshot lịch sử (không append tiếp): `docs/tech-debt-followup.html`.
- **Ghi NGAY khi phát hiện** (lúc code/review MR/debug/đọc handoff), không đợi "xong rồi ghi".
- **KHÔNG sửa nợ ngoài scope giữa chừng** — trừ khi là **P0** (security hole / data-loss / crash đang xảy ra) hoặc chính là task được giao. Còn lại → ghi ledger, để batch.
- **Xử theo batch có kế hoạch** — gom nợ liên quan, 1 MR/epic xử nhiều mục, cập nhật Status.

**Trigger PHẢI ghi 1 dòng:** review thấy finding P2/P3 không fix trong MR đó · đang fix A phát hiện B hỏng/smell ngoài scope · workaround/live-patch tạm (config sửa tay chưa vào source, hardcode, mock) · deferred-by-decision ("để sau" → Status=Deferred) · guardrail vi phạm chấp nhận tạm (file >500 LOC chưa tách, duplication, thiếu test).

**Red test có sẵn (pre-existing) — chứng minh rồi mới ledger, KHÔNG đổ lỗi cho branch mình (home của luật này; §7.6 trỏ về đây):** khi test đỏ, **checkout/stash về `ci` HEAD sạch** (vd `git stash` thay đổi của mình rồi chạy lại, hoặc chạy trên clean `ci`) để xác nhận test đã đỏ TRƯỚC khi mình đụng. Nếu đỏ sẵn → ledger 1 dòng (vd *"fail sẵn trên `ci`"*) + verdict "branch KHÔNG thêm net-new failure", KHÔNG tự ý sửa ngoài scope. Nếu branch mình làm đỏ → đó là regression, fix ngay (không ledger).

**Format mỗi dòng:** `| ID | Ngày | Sev | Area | Nguồn | Mô tả | Fix đề xuất | Status |`
- **ID:** `TD-NNNN` tăng dần, không tái dùng. **Sev:** `P1` (sớm: security/robustness) · `P2` (smell/kiến trúc/perf) · `P3` (polish). *P0 không vào ledger — fix ngay.*
- **Area:** `api`·`ui`·`infra`·`keycloak`·`worker`·`docs`·`test`… **Nguồn:** MR số / session / file. **Status:** `Open`·`Deferred`·`In-progress`·`Done (<evidence>)`.

**Anti-pattern (BLOCK):** phát hiện nợ rồi im lặng bỏ qua · sửa lệch scope "tiện tay" (trừ P0) · ghi nợ phân tán ngoài ledger · đánh dấu `Done` không có evidence (MR/commit/verify).

**Conformance gate:** 1. Mọi finding không-fix-trong-scope đã có 1 dòng ledger? 2. Live-patch/workaround/secret tạm đã ghi nợ kèm cách dứt điểm? 3. Vừa xử nợ → đã update `Status=Done + evidence`? Nghi ngờ "có phải nợ không" → cứ ghi `P3/Open`, rẻ hơn quên.

---

## §11. BMAD — Operating model & commit rules

**Roles (xác định cho MỌI change):** **B (Builder)** = human, sở hữu WHAT/WHY (vision, constraint, architecture) · **M (Maker)** = AI, thực thi HOW (analysis, code/test/doc) · **A (Approver)** = human, gate quality qua RAI checklist · **D (Driver)** = AgentOps engineer, ship/monitor/rollback.

**Delegation level (enforced):** `services/runtime/workers/delegation_hint.py::requires_human_approval` trả `True` khi `get_delegation_level(type_id) >= L3`; type lạ → mặc định cần approval (fail-safe). Enum `DelegationLevel` (`services/runtime/skill_types/__init__.py`): **L0=0 … L5=5**.
- **L0–L2:** PR review chuẩn, A async OK.
- **L3+:** **human approval BẮT BUỘC trước merge** — A hoàn tất **Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`, AIMS-RAI-001, 10 mục, validate bằng `services/runtime/ai/responsible_ai_check.py::validate_checklist`). Skip A cho L3+ = compliance violation (BLOCK).
- **Miễn RAI:** **B có thể miễn (waive) RAI checklist tường minh**, nhưng quyết định miễn PHẢI được **ghi lại trong một ADR** (`docs/adr/`) — nêu rõ workflow, lý do, residual risk. Không có ADR = không được miễn.

**Deploy gate (D sở hữu):** pre-deploy `scripts/casan-assess.py --floor 3.5` **PASS** (exit 0 khi `avg >= target` default 4.0 **và** mọi axis `>= floor` 3.5; rubric `scripts/casan_assess_rubric.yaml`) + RAI checklist (L3+). Post: D soak-monitor dashboard ~30 phút. KPI ≥60% task AI-first đo bằng `scripts/measure-bmad-kpi.py` (rolling 30d).

**Commit / branch rules:**
- **Author = git identity của chính developer** (name/email cá nhân của người commit) — KHÔNG hardcode một identity dùng chung trong file steering.
- Nhánh tích hợp = **`ci`** (không phải `main`): nhánh feature **tách từ `ci`**, mở **MR vào `ci`**, có review rồi merge. CI là opt-in (`RUN_CI=true`).

**Anti-pattern (BLOCK):** skip A cho L3+ · M (AI) quyết architecture không có B input · D deploy không có `casan-assess` pass · không xác định B/M/A/D trước khi bắt đầu (ownership mờ). Roles/Delegation chưa rõ → **hỏi B trước**, đừng đoán.

---

## §12. Kiểm trạng thái trước khi khẳng định (chống assumption/hallucination)

**Nguyên tắc lõi:** KHÔNG phát biểu bất kỳ trạng thái THỰC TẾ nào (file/code có gì, service/process đang chạy, giá trị config/prop, port, "được/không được", "pass/render/chạy rồi") khi **CHƯA kiểm bằng tool**. Chưa chạy lệnh / đọc file / tra KB → **nói rõ "chưa kiểm"**, không trình bày như sự thật.

**Pre-flight (bắt buộc):** trước khi gõ một câu khẳng định state — nếu chưa có output tool cho **chính cái đó** trong vài phút gần nhất → chạy/đọc trước, viết câu sau. Không có ngoại lệ "chắc là vậy".

**CẤM (đều là hallucinate trá hình):** (1) extrapolate từ check lân cận — grep/đọc thứ A KHÔNG phải bằng chứng về thứ B; muốn nói về X thì kiểm X trực tiếp. (2) tin trí nhớ/summary/doc cũ cho state **biến động** (process/config/nội dung file đổi theo thời gian) — nguồn sự thật là hệ thống, không phải doc. (3) nói "không có/không được/không test được" khi **CHƯA thử** — thử trước, nếu thật sự fail thì dán bằng chứng lỗi.

**Ngôn ngữ:** "Đã kiểm (lệnh/đọc …)" → khẳng định được. "Chưa kiểm / giả định" → nói rõ là giả định. Không trộn 2 loại thành một câu chắc nịch.

**Checklist 3 câu trước khi khẳng định 1 state:** 1. Đã chạy/đọc đúng CHÍNH cái này chưa? 2. Bằng chứng có đúng về cái đang nói (không phải cái lân cận)? 3. State này biến động không — nếu có, kiểm lại tại chỗ. *Chi phí 1 lệnh verify (vài giây) << chi phí 1 câu khẳng định sai.*

**Đọc/xem HÌNH → luôn qua SUB-AGENT:** ảnh lớn (screenshot full-page, ảnh chụp, PDF-render) đọc trực tiếp dễ vượt giới hạn kích thước (vd >2000px) làm hỏng phiên chính. → **Spawn 1 sub-agent đọc ảnh, trả về mô tả/phân tích bằng TEXT**; phiên chính chỉ nhận text. Tự chụp để verify thì ưu tiên viewport + `scale=css`, cửa sổ <2000px mỗi chiều.

## §13. Kỷ luật thay đổi — tôn trọng kiến trúc, không drift, không vẽ vời, không vá trên vá

> Áp dụng cho MỌI tầng: **FE** (ui-v2/ui), **Core** (runtime, AI, knowledge, migrations), **Integration** (API, connector, gateway, SSE, MCP, hạ tầng).
> Ba lỗi hay gặp nhất là **vá trên vá**, **drift** (lệch spec/kiến trúc) và **bịa** (API/field/symbol không có thật). Section này là quy trình bắt buộc ở 2 thời điểm: **trước khi bắt tay code** và **khi phát hiện lỗi**.

### 13.1 Trước khi viết dòng code đầu tiên (mỗi task / mỗi sub-agent)

Trước khi sửa, sub-agent phải viết ngắn vào handoff hoặc §Design các mục sau:

1. **Vị trí:** task thuộc thành phần harness nào (§0), module nào, và **file cụ thể sẽ tạo/sửa**. File nằm ngoài danh sách này thì không được sửa (§2 dùng chính danh sách này để kiểm conflict).
2. **Đọc trước khi viết.** Phải đọc ít nhất: (a) module sẽ sửa; (b) mọi chỗ gọi nó (`grep` tên hàm/route/type); (c) **một ví dụ tương tự đã có trong repo** để làm khuôn. Code mới phải theo đúng khuôn đó: cách đặt tên, cách tách file, thư viện, cách xử lý lỗi, cách test.
3. **Canonical path.** Kiểm xem đã có đường chuẩn cho việc này chưa, rồi dùng lại; **cấm mở đường thứ hai**. Ví dụ:
   - LLM chỉ đi qua `LLMService`/`ai/gateway.py` (§4).
   - HTTP ra ngoài qua `tools/http_gateway.py`; secret qua `session_vault.py`.
   - Đọc CSV/Excel qua `csv_io` (§6.4); op→skill qua `op_to_skill` (§3); chỉnh op-chain qua `OpChainEditorCore` (§3.5).
   - FE: dữ liệu qua typed client trong `services/ui-v2/src/lib/*` (`http.ts`, `sse.ts`), điều hướng qua `lib/nav.ts`.
4. **Hợp đồng ở biên.** Liệt kê mọi hợp đồng bị chạm (API ↔ UI, SSE frame ↔ FE, DB ↔ query, tool ↔ client, YAML ↔ executor). Đọc **cả hai phía** trước khi đổi bất kỳ phía nào. Đổi shape thì sửa cả hai phía và test ở cả hai phía trong cùng task.
5. **Không bịa.** Mọi symbol, hàm, field, endpoint, cờ CLI, tên env, tên bảng/cột mà code mới dùng phải **đã được grep/đọc xác nhận là tồn tại**. Thư viện ngoài thì kiểm phiên bản và API qua Context7 (§2). Thứ chưa có thì ghi rõ "tạo mới" trong §Design, không được giả định là có sẵn.
6. **Phạm vi tối thiểu (không vẽ vời).** Chỉ làm đúng những gì §Requirements/§Tasks yêu cầu. Cấm thêm: cờ cấu hình, tham số "phòng khi cần", abstraction mới, endpoint mới, trang/tab mới, thư viện mới, nếu spec không nêu. Thấy cần thì ghi Open Question cho B, chưa làm.
7. **Lệch convention thì cần ADR.** Lệch canonical doc trong `docs/conventions/` (`frontend-architecture.md`, `backend-architecture.md`, `api-contract.md`, `ux-design-system.md`, `ui-design-language.md`, `tool-mcp-protocol.md`) thì phải có ADR theo `docs/roadmap/decisions/0001-adr-template.md` trước khi code. "Tạm thời" không phải lý do.

**Riêng từng tầng:**
- **FE:**
  - Mỗi trang, tab, mục điều hướng mới phải có **vị trí trong IA** ghi ở §Design: thuộc nhóm nào trong `nav.ts`, ai thấy (`capability`), người dùng đi từ đâu tới. IA chuẩn của portal v2 là `docs/specs/portal_v2/portal-v2-ui-app.html`. Cấm thêm mục nav mà spec không nêu.
  - Dùng lại layout, component và các trạng thái loading/empty/error trong `ux-design-system.md`/`ui-design-language.md`. Không tự dựng component đã có. Nhãn hướng theo việc người dùng làm, tiếng Việt thống nhất với nhãn hiện có.
  - Token, router, typed API, a11y theo §3.7.
- **Core:**
  - Thêm năng lực = thêm vào component harness có sẵn (registry, gateway, verifier, policy), không viết luồng song song.
  - Hằng số ngưỡng phải có tài liệu và nằm ở module sở hữu nó hoặc Settings; cấm hằng số rải rác.
  - Migration idempotent, theo registry hiện có (§5.3).
- **Integration:**
  - Route mới đặt cạnh route cùng miền và theo `api-contract.md`: envelope, lỗi, phân trang, không prefix `/api/` (§5.6).
  - Mọi lời gọi ra ngoài qua gateway, có timeout, retry có jitter, metric (§6.6–6.7).
  - Connector theo hợp đồng adapter có sẵn, không viết client riêng.
- **Định danh trên URL/URI — tiếng Anh bắt buộc (mọi tầng):**
  - Mọi định danh máy đọc nằm trên URL/URI hoặc làm khoá đường dẫn đều là **tiếng Anh, ASCII lowercase kebab-case** (`[a-z0-9-]`, phân đoạn bằng `/`): route FE (`nav.ts`, `<Route path>`), path API, query param + giá trị enum đi trên URL, slug spec/handoff/ADR/doc, tên file/thư mục trong repo, object key MinIO/S3, tên resource K8s/Helm, tên topic/queue.
  - **CẤM** tiếng Việt không dấu (`/hoi-dap`, `/an-toan-noi-dung`, `doi-soat-*.md`, `huong-dan-*.html`), có dấu, hoặc percent-encode. Đúng: `/kb-chat`, `/content-safety`, `reconciliation-*.md`, `user-guide.html`.
  - **Nhãn hiển thị vẫn tiếng Việt** (label nav, tiêu đề, breadcrumb, copy). Id do hệ thống sinh (`kbc_…`) là opaque, không phải slug. Dữ liệu người dùng nhập (tên tài liệu) không bị áp luật — nhưng KHÔNG dùng nó làm path; dùng id.
  - Vi phạm có sẵn: chạm vào thì đổi. **Trước go-live** đổi thẳng (không giữ alias); **sau go-live** đổi phải kèm redirect 301 từ path cũ. Đổi path ⇒ sửa mọi chỗ trỏ tới (code, test, e2e, doc) trong cùng thay đổi.

### 13.2 Trong lúc code

- **Một thay đổi, một mục đích.** Không refactor tiện tay, không đổi tên hàng loạt, không format lại file ngoài vùng đang sửa. Thấy nợ thì ghi sổ (§10).
- **Đi theo test của chính module.** Thêm test cạnh test hiện có của module, cùng style; không dựng harness test riêng.
- **Bước nào cũng có bằng chứng.** Sau mỗi thay đổi đáng kể, chạy test của module rồi mới đi tiếp, không dồn tới cuối.

### 13.3 Khi phát hiện lỗi (test đỏ, golden tụt, review báo, bug từ người dùng)

Quy trình bắt buộc theo thứ tự, **không được nhảy thẳng vào sửa**:

1. **Tái hiện:** có lệnh hoặc test tái hiện được lỗi. Không tái hiện được thì chưa sửa.
2. **Thu đủ mẫu.** Lấy **toàn bộ** các trường hợp lỗi (từ log, golden, `scores.json`, test output), không dừng ở mẫu đầu tiên. Phân nhóm theo nguyên nhân và đếm số lượng mỗi nhóm.
3. **Root cause theo tầng.** Mỗi nhóm lỗi chỉ ra **tầng sinh lỗi** (component harness nào, file:dòng nào) và **vì sao thiết kế hiện tại cho phép lỗi đó**. Ghi vào spec (§Changelog hoặc §Reviewer Log): "Lỗi: …; Gốc: …; Vì sao lần trước không bắt được: …".
4. **Sửa một lần, ở đúng tầng.** Một bản sửa phải xử lý **cả nhóm**, ở tầng generic, và thêm test **đỏ khi gỡ bản sửa** cho mỗi nhóm. Cấm:
   - Thêm `if`/ngoại lệ cho một mẫu cụ thể, hay danh sách "case đặc biệt" lớn dần.
   - try/except nuốt lỗi, fallback âm thầm, hạ ngưỡng, `skip`/`xfail` để cho xanh.
   - Sửa test hoặc nới assertion cho khớp hành vi sai.
   - Sửa ở consumer để che lỗi của producer (và ngược lại).
5. **Kiểm lại toàn bộ, không chỉ mẫu đã sửa.** Chạy lại đúng phép đo đã báo lỗi (cả bộ golden/test, không chỉ case vừa sửa) và so trước/sau theo từng nhóm.
6. **Luật 2 lần.**
   - Cùng một vùng code sửa tới **lần thứ 2** mà phép đo vẫn chưa đạt: DỪNG vá. Viết lại phân tích ở bước 2–3 (lần trước thiếu nhóm nào, giả định nào sai) và **đổi cách tiếp cận**: đổi tầng, đổi thiết kế, thêm thành phần còn thiếu.
   - **Lần thứ 3** thì hỏi B trước khi làm tiếp.
7. **Lỗi có sẵn trước khi mình đụng vào:** chứng minh bằng `git stash` hoặc worktree trên `ci`, rồi ghi sổ nợ (§10). Không sửa lệch scope.

### 13.4 Trước khi tuyên bố xong — drift check

1. `git diff --stat` (so với điểm bắt đầu task) đối chiếu với danh sách file ở 13.1.1. File nào không trace được về một T-x/R-x thì **revert**, hoặc cập nhật spec và hỏi B.
2. Không còn dòng code nào làm việc ngoài phạm vi: cờ mới, tham số mới, endpoint/tab mới mà spec không nêu.
3. Hợp đồng ở biên đã đổi thì test cả hai phía đều xanh và đã trace E2E một giá trị (§8.5).
4. Spec được cập nhật đúng thực tế đã làm: §Design ghi các quyết định tự chọn; §Tasks ghi Done kèm bằng chứng.

### Anti-pattern (BLOCK)
- ❌ Viết code trước khi đọc module, nơi gọi và một ví dụ tương tự.
- ❌ Dùng symbol/field/API chưa xác nhận là tồn tại.
- ❌ Mở đường thứ hai song song với canonical path (client HTTP riêng, gọi LLM trực tiếp, editor riêng, nav riêng).
- ❌ Thêm tính năng, cờ, tham số, trang, tab ngoài spec.
- ❌ Slug/path/URI/tên file không phải tiếng Anh (`/hoi-dap`, `an-toan-noi-dung`, `huong-dan-*.html`).
- ❌ Vá từng mẫu lỗi; vá lần 3 cùng chỗ mà chưa đổi cách tiếp cận và chưa hỏi B.
- ❌ Làm test xanh bằng cách nới test, skip, nuốt lỗi hoặc hạ ngưỡng.
- ❌ Tuyên bố xong khi `git diff` còn file không trace được về spec.

### Conformance gate
1. Handoff/§Design đã ghi vị trí, file sẽ sửa, ví dụ làm khuôn, canonical path, hợp đồng ở biên?
2. Mọi tên/API mới dùng đã được xác nhận là tồn tại (grep hoặc Context7)?
3. Không có gì ngoài §Tasks (có thì đã thành OQ cho B)?
4. Lỗi đã đi đủ 13.3 (tái hiện → toàn bộ mẫu → root cause theo tầng → sửa một lần → đo lại toàn bộ)? Chưa vượt luật 2 lần?
5. Drift check 13.4 sạch?

---

## Phụ lục A — Pattern catalog (secret/PII · nguồn: `scripts/secret-scan.sh`)

> Regex POSIX-ERE, dạng *pattern* (không phải secret thật). Mỗi dòng match **candidate**; severity quyết sau theo whitelist (§9.4). `BLOCK` = secret mạnh/PII thật ngoài whitelist; `WARN` = mơ hồ; `INFO` = whitelisted/placeholder.

**Secret mạnh → BLOCK**

| Lớp | Pattern |
|-----|---------|
| Anthropic | `sk-ant-[A-Za-z0-9_-]{30,}` |
| OpenAI (proj / legacy) | `sk-proj-[A-Za-z0-9_-]{40,}` · `sk-[A-Za-z0-9]{40,}` |
| Google/Gemini/Firebase | `AIza[0-9A-Za-z_-]{35}` |
| GitHub (token / fine-grained PAT) | `gh[oprs]_[A-Za-z0-9]{36}` · `github_pat_[A-Za-z0-9_]{82}` |
| GitLab PAT | `glpat-[A-Za-z0-9_-]{20,}` |
| AWS key-id | `(AKIA\|ASIA)[0-9A-Z]{16}` |
| Slack (token / webhook) | `xox[baprs]-[0-9A-Za-z-]{10,}` · `hooks\.slack\.com/services/[A-Za-z0-9/+_-]{20,}` |
| Stripe (key / webhook) | `(sk\|rk)_(live\|test)_[A-Za-z0-9]{24,}` · `whsec_[A-Za-z0-9]{32,}` |
| SendGrid | `SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}` |
| Twilio | `AC[a-z0-9]{32}` |
| Telegram bot | `[0-9]{8,11}:[A-Za-z0-9_-]{30,40}` |
| Private key (PEM) | `-----BEGIN ([A-Z ]*)PRIVATE KEY-----` |
| DB-URL có creds | `(postgres(ql)?\|mysql\|mongodb(\+srv)?\|redis)://[^:@/]+:[^@/]+@` |
| JWT | `eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+` |

**Generic assignment → WARN** (trừ placeholder): `(?i)(api[_-]?key|secret|token|passwd|password|credential|access[_-]?key|private[_-]?key|client[_-]?secret)\s*[:=]\s*["']?[A-Za-z0-9_/+=.-]{20,}["']?`

**PII** — email cá nhân `[A-Za-z0-9._%+-]+@(gmail|yahoo|hotmail|outlook|icloud|proton|protonmail|fastmail)\.[a-z]{2,}` → **BLOCK**; VN-phone `(\+?84|0)[35789][0-9]{8}` → **BLOCK**; gov-id `[0-9]{9,12}` → **WARN**; card `[0-9]{13,19}` → **BLOCK nếu Luhn-valid**.

**Mở rộng (steering, scanner có thể chưa phủ):** `hf_`/`r8_`/`groq_`/`cohere_`/`mistral_` (LLM providers), `(?i)aws_secret_access_key.{0,30}["'][A-Za-z0-9/+=]{40}["']`, GCP service-account JSON kèm `-----BEGIN PRIVATE KEY-----`. Thêm pattern mới vào `secret-scan.sh` khi gặp provider mới.

**Whitelist/skip (INFO hoặc bỏ qua):** path `*.example.*`/`*.template.*`/`*.sample.*`, `examples/`·`templates/`·`tests/`·`__tests__/`·`fixtures/`·`*.test.*`·`test_*.py`, chính `secret-scan.sh` + meta-doc bảo mật. Skip binary/generated: `node_modules/`·`dist/`·`build/`·`*.min.*`·`*.map`·ảnh/font·lock-file. Placeholder: `replace-me/change-me/your-*/example/placeholder/dummy/fake/sample`, `<angle-bracket>`, ký tự lặp ≥8, dev-host `localhost/127.0.0.1/example.com/*.svc.cluster.local/*.test`, dev-cred `agentops:agentops`/`minioadmin`.

---

## Phụ lục B — Nguồn đã gộp (file steering cũ → section)

> 14 file `.kiro/steering/*.md` đã gộp vào file này; `steering-disabled/RAI.md` chuyển kho nhưng **dropped (không gộp)**. Tất cả nằm `docs/conventions/steering-archive/` (không còn nạp). Ánh xạ để tra lại nếu cần.

| File cũ (archived) | → Section |
|---|---|
| `harness-first.md` | §0 |
| `working-model.md` | §1 (plan-first, spec consolidated), §2 (sub-agent DAG), §6 (§4.1 code-health) |
| `large-plan-execution.md` | §1 (autonomous flow), §2 (chia stage — bỏ cap ≤5/≤2 theo quyết định B) |
| `architecture-conformance.md` | §3 (no per-case, canonical composer refs) |
| `teams-wizard-architecture.md` | §3 (INV-1 DraftState SoT, INV-2 one shared edit surface) |
| `frontend.md` | §3.7–§3.8 (token/router/typed-api, ui vs ui-v2) |
| `infrastructure.md` | §5 (PG-only, prod-like, DB conventions) |
| `deploy.md` | §5 (deploy-fast, routing, E2E-on-kind, env.ci single-source) |
| `review-quality.md` | §8 (senior review loop, scope/tech-fresh/boundary, severity) |
| `mr-self-review.md` | §8.6 (11-bước self-review; SSRF/zip-bomb/XXE/CSV-injection) |
| `security-precommit.md` | §9 + Phụ lục A |
| `techdebt.md` | §10 |
| `bmad.md` | §11 |
| `README.steering-pack.md` (pack index cũ) | — (chỉ mô tả cách nạp pack cũ; không còn áp dụng) |
| `steering-disabled/RAI.md` | **dropped** — ruleset cho MCP server ngoài **AI-DLC / AI Context Engine** (`execute_flow`/`classify_intent`, `inclusion: auto`, đã nằm trong `steering-disabled`); là tích hợp tùy chọn, KHÔNG phải rule lõi repo. *(Responsible AI Checklist ở §11 đến từ `bmad.md` + `docs/governance/responsible-ai-checklist.md`, KHÔNG từ file này.)* |

**Nguồn NGOÀI steering (vẫn là SoT của section tương ứng, KHÔNG archive):**
- §4 LLM & §7 Đánh giá: ADR `docs/roadmap/decisions/0057-*`, `docs/specs/llm-guardrails.html`, code `services/api/config_llm.py` + `services/runtime/ai/{guard,eval,kb_persona,kb_tone,llm_cost,llm_structured_fallback}.py`.
- §11 BMAD: `docs/governance/bmad-operating-model.md` + `responsible-ai-checklist.md`.
- Rule cá nhân/global (plan-first, pre-commit-security, verify-state-before-claim, image-reading-subagent) folded vào §1/§9/§12 nhưng **sống ngoài repo** (`~/.kiro`, `~/.claude`) — không có bản trong archive.
