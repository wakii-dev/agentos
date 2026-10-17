# v3-golden2-leave · Stage 1 · Agent `kb-seed` — DONE (con trỏ)

> Bản đầy đủ: **`docs/_handoff/v3-golden2-leave-kb-seed-done.md`**
> (Plan §3 ghi tên `…-stage-1-kb-seed-done.md`, prompt chạy ghi tên `…-kb-seed-done.md`; giữ cả hai để Stage 2 đọc đường nào cũng thấy.)

Tóm tắt cho orchestrator:

- **Scope 5/5 ✅** G-11…G-15. Chỉ tạo file trong FILES TO WRITE của `kb-seed`; **0** file dùng chung bị sửa.
- **Test**: `33 passed` (`test_kb_pack_seed.py` 19 + `test_intent_examples_seed.py` 14), PG :5434, `-n 2`, **0 skipped**. Suite liên quan: `138 passed`.
- **Số đo**: kNN trên bộ nhúng production `intfloat/multilingual-e5-base` → **7/8** câu golden chưa từng thấy tách được bằng cosine (margin 0.037–0.064); câu thứ 8 là ca **mood-ambiguous đã biết** → cổng trả `t1/ambiguous` (hỏi lại), **không** route sai. Đỏ-khi-gỡ đã chứng minh bằng probe.
- **Cổng**: `secret-scan` CLEAN · `grep INSERT INTO intent_example` = 0 · AST tên use case trong file production = 0 · `kb_pack.py` 499/500 LOC · 0 guardrail finding thuộc kb-seed.
- **INTEGRATION REQUESTS**: IR-KB-1 `config_flags.kb_seed_demo_packs_enabled()` · IR-KB-2 gọi `seed_kb_pack` cuối `_app_bootstrap.seed_registries` · IR-KB-3 `AGENTOS_SEED_DEMO_PACKS: "1"` trong `values-local.yaml`. **Không cần sửa Dockerfile** (đã verify `COPY services /app/services`).
- **Nợ (không thuộc kb-seed)**: `lint-guardrails.sh` whole-repo đang FAILED 7 error — tất cả ở file của agent `mcp` (`activities/mcp_call.py`, `tools/mcp_policy.py`) và `cowork` (`src-tauri/src/http.rs`). Chuyển cho chủ sở hữu, kb-seed không sửa (ranh giới file).
- **KHÔNG commit, KHÔNG push.**
