# v3-golden2-leave · Stage 1 · Agent `chat` — DONE (con trỏ)

Nội dung đầy đủ của handoff này nằm ở **`docs/_handoff/v3-golden2-leave-chat-done.md`**
(tên file do orchestrator chỉ định trong prompt của agent `chat`; plan §3 gọi nó là
`v3-golden2-leave-stage-1-chat-done.md`). Giữ **một** bản duy nhất để không lệch nội dung.

Tóm tắt một dòng: G-16…G-22 ✅ · 89 test của slice + 16 test liên quan = **105 passed**
(`-n 2`, PG :5434) · route `/chat` **393 LOC**, 0 tiền tố `/api/` · lint-guardrails **0 BLOCK
trong file của slice** (8 BLOCK còn lại thuộc agent `mcp`/`cowork`) · secret-scan **CLEAN** ·
INTEGRATION REQUESTS: **IR-C1** include router · **IR-C2** `CONVERSATIONAL_SURFACES += cowork`
(+ `test_guard_surfaces.OUTPUT_GUARD_MODULES`) · **IR-C3** contracts/codegen ·
**IR-C4** 3 code lỗi canonical (nên có) · **IR-C5** permission: không cần ·
**IR-C6** refresh error-contract baseline.
