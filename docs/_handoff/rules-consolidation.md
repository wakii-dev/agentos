# rules-consolidation — Execution Prompt

> Plan: B duyệt dàn ý 2026-10-11 (chat). Gom TOÀN BỘ rule agent của repo về MỘT file `.kiro/steering/rules.md`.
> Variant A — Kiro CLI, DAG 3 stage.

## TASK
Gộp 14 file `.kiro/steering/*.md` + phần trùng của steering global (`~/.kiro/steering/workflow.md`, `PROMPT_TEMPLATE.md`, `pre-commit-security.md`) + `CLAUDE.md` thành một file chuẩn duy nhất, đúng với code hiện tại, kèm các rule mới 09–11/10.

## WORKING DIR
`<repo-root>` (frt-aix-bo), nhánh `feat/khoipd-kb-policy-chatbot`.

## QUYẾT ĐỊNH CỦA B (bắt buộc phản ánh)
- MỘT file duy nhất `.kiro/steering/rules.md` (front-matter `inclusion: always`). File cũ → `docs/conventions/steering-archive/` (git mv), không còn nạp.
- `CLAUDE.md` = import `@.kiro/steering/rules.md` + sơ đồ repo ngắn đã sửa đúng (ui-v2, LLM tự host, guard, lệnh test PG, ≥16 agent types…).
- Mọi việc ≥2 deliverable PHẢI làm theo DAG. **Không giới hạn số sub-agent song song** — song song tối đa để tiết kiệm thời gian, miễn không conflict (không sửa chung file); DAG là thứ quyết định cái nào song song, cái nào nối tiếp. Mỗi sub-agent một lát cohesive cỡ phù hợp context lớn hiện nay (không trần cứng ≤5 deliverable).
- **Context7 bắt buộc** để verify phiên bản/best practice/công nghệ mới nhất trước khi đề xuất trong spec và trước khi code; reviewer kiểm lại (tech freshness). Không nới.
- Nhánh tích hợp = **`ci`** (không phải main): nhánh feature tách từ `ci`, MR vào `ci`.
- 1 cổng duyệt chung cho cả spec ("approve spec <slug>"); không có route portal duyệt.
- Không tên người, không email cá nhân, không tên model hardcode ("model cao nhất đang có") trong file dùng chung.
- Không đụng file cá nhân `~/.kiro`, `~/.claude` (chưa được B cho phép).

## DÀN Ý (B đã duyệt) — mỗi mục là một section của rules.md
§0 Kim chỉ nam Harness · §1 Vòng đời một việc (9 bước) · §2 Chia DAG · §3 Kiến trúc nền tảng (no per-case, persona=archetype, wizard 1 edit surface, frontend) · §4 LLM & an toàn · §5 Hạ tầng & deploy · §6 Chất lượng code · §7 Đánh giá · §8 Review · §9 Bảo mật commit/push (+ phụ lục pattern) · §10 Nợ kỹ thuật · §11 BMAD · §12 Kiểm trước khi khẳng định.

## CONSTRAINTS cho mọi agent
- Mỗi fact (đường dẫn, symbol, lệnh, port, tên service, flag) PHẢI được verify bằng grep/read code trước khi ghi. Không chép mù từ file cũ.
- Tiếng Việt, ngắn, dạng rule + anti-pattern (BLOCK) + conformance gate; bỏ lịch sử sự cố dài (giữ 1 dòng "vì sao" nếu cần).
- Không sửa code sản phẩm (trừ comment/tham chiếu tới file steering cũ ở Stage 2).
- Không commit.

## EXECUTION — 3-STAGE DAG

### Stage 1 — viết section (6 agent song song, mỗi agent ghi file riêng `tmp/rules-parts/NN-*.md`, không conflict)
- A `00-02`: §0 (harness-first.md), §1 (working-model.md §1–2, global workflow.md §1–2, PROMPT_TEMPLATE.md autonomous flow), §2 (large-plan-execution.md + PROMPT_TEMPLATE.md rules tách stage → viết lại theo quyết định B) + Context7.
- B `03`: §3 (architecture-conformance.md, teams-wizard-architecture.md, frontend.md) — verify mọi canonical reference.
- C `04-07`: §4 LLM & an toàn (ADR-0057, docs/specs/llm-guardrails.html, guard/, config_llm.py, kb_persona) + §7 Đánh giá (golden/held-out/git-stash baseline).
- D `05`: §5 (infrastructure.md, deploy.md incl. §12 env.ci, host-ollama.yaml, values-local) — sửa `agentops-browser-worker`→`agentops-worker-browser` nếu đúng là sai.
- E `06-08`: §6 (working-model.md §4.1) + §8 (review-quality.md + mr-self-review.md checks SSRF/zip-bomb/XXE/CSV injection).
- F `09-12`: §9 + phụ lục pattern (security-precommit.md, global pre-commit-security.md — dedupe, sửa tham chiếu script thật `scripts/secret-scan.sh`/`install-pre-commit.sh`), §10 (techdebt.md), §11 (bmad.md; ghi B có thể miễn RAI có ghi ADR), §12 (verify-state-before-claim.md rút gọn).
- Exit: 6 file part tồn tại; mỗi part có mục "Nguồn đã gộp" + "Fact đã verify".

### Stage 2 — hợp nhất (1 agent)
- Ghép `rules.md` (front-matter, mục lục, §0…§12, phụ lục), khử trùng lặp giữa part, đích ~600–900 dòng.
- `git mv` 14 file cũ + `steering-disabled/RAI.md` → `docs/conventions/steering-archive/` (+ README 5 dòng: đã thay bằng rules.md).
- Viết lại `CLAUDE.md` (import + sơ đồ repo đúng). Sửa comment stale `services/tests/conftest.py` (SQLite default → PG-only).
- Cập nhật tham chiếu tới file steering cũ trong repo (grep `\.kiro/steering/` và tên file trong code/docs/specs/README) → `rules.md §N`; sửa cite sai "harness-first §1.4".
- Exit: không còn file .md nào khác trong `.kiro/steering/` ngoài rules.md; grep tham chiếu cũ = 0 (trừ archive/lịch sử).

### Stage 3 — review đối chiếu (1 agent)
- Bảng ánh xạ: mọi rule của 14 file cũ + global → vị trí trong rules.md hoặc lý do bỏ; không mất rule quan trọng.
- Verify lại fact trên code; mâu thuẫn nội bộ = 0; quyết định B có đủ.
- Tự sửa rules.md; báo cáo.

Sau Stage 3: orchestrator scan bảo mật → commit riêng.
