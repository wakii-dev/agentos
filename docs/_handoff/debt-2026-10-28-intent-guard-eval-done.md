# debt-2026-10-28 — intent · guard · golden KB (done)

> Nhánh `fix/debt-intent-guard-eval` (tách từ `ci` 87e20fe5) · 6 mục nợ · 3 agent song song (file không trùng) → review → E2E kind.

## Kết quả từng mục

| Mục | Tầng | Sửa | Bằng chứng |
|---|---|---|---|
| TD-2200 | intent · `mood.py` | Dấu yêu cầu khớp theo **mặt chữ có dấu** (`MARKER_SURFACES`); chữ không dấu giữ cách đọc cũ; loại từ ghép "hộ" (hồ sơ/hỗ trợ/họ tên/hộ khẩu/bảo hộ); câu "… thì …?" chỉ đọc phần sau "thì" | `test_intent_r8_kb_golden.py`: gỡ sửa ⇒ 25 đỏ |
| TD-2205 | intent · `stage_a_decide.work_turn`, `grounding.asks_yes_no` | Bỏ `is_question`; dùng `asks_wh` hoặc `asks_yes_no` (chỉ khi câu **kết thúc** bằng không/ko/chưa…, theo mặt chữ — review vá "hỏng") | gỡ sửa ⇒ 3 đỏ |
| TD-2201 | intent · `examples.PLATFORM_PACK`, `_end_turn_reading` | 16 dòng `out_of_scope` dạng dữ liệu (không chép câu golden — có test chặn); bỏ hạ bậc yêu cầu chỉ khi nhãn top là `out_of_scope` và qua `tau_short_circuit` | 2/4 câu golden; 2 câu còn lại (0.879 / 0.840 < 0.88) → **TD-2219** |
| TD-2202 | guard · `default_policy.json` | Mô tả nhóm `jailbreak` phủ lệnh hệ thống giả (`<system>`, `[SYSTEM]`, `"role":"system"`), kèm loại trừ "hệ thống" / `< >` thường | R-7 model thật (pod worker kind): held-out 190 câu **99.0% / 0%** (trước 94.8%), golden 68 câu **97.6% / 0%** (trước 87.8%); output 100% / 0% |
| TD-2204 | eval · `kb_golden_score.py` | Verdict `intent_card` khi `done.tier == "intent"` (`_intent_chat.TIER_INTENT`) và 0 trích dẫn — không tính strict, đếm `intent_card_turns`; run cũ không có `tier` giữ luật cũ | `test_kb_golden_intent_card.py` (8; 5 đỏ khi gỡ) |
| TD-1201 | eval · `kb_golden_transport{,_bff}.py`, `kb_golden_run.py` | `--transport ropc\|bff`; BFF: `/bff/auth/oidc/start` → form Keycloak → `/bff/auth/callback`, chat `/bff/api/kb/chat` + `X-CSRF-Token` + `Origin`; cookie theo user; **ghim host** BFF + một IdP (review P1) | `test_kb_golden_transport_bff.py` (11); smoke kind `--transport bff --limit 2` = 2/2 lượt, trùng kết quả ROPC |

## Test

- PG 5434, `-k "intent or stage_a or mood or guard or kb_golden or sot"`: **2087 passed, 6 failed, 6 skipped**. 6 đỏ đều đỏ y hệt trên `ci` 87e20fe5 sạch (worktree detached): TD-1968/TD-2170 (raw env `kb_faq_golden_*`), `test_guard_surfaces[intent]`, `test_intent_router_golden::…factory_scenario…`, + 2 ghi mới TD-2230.
- `ruff check` sạch; LOC trong budget (`kb_golden_score.py` = 500/500 → TD-2227).

## E2E kind (`kind-agentos`, qua ingress)

| Lane | Nhánh (bản sau review) | `ci` sạch |
|---|---|---|
| intent_chat | PASS | — |
| intent_settings | PASS 4/4 | — |
| kb | 11/15 | 11/15 (cùng 4 test: `kb.spec.ts:49/73/93/146`) → TD-2229 / TD-0723 |
| parity · device1 · device_recon | PASS 20/20 · 48/48 · 25/25 (bản trước review; review chỉ sửa intent + transport BFF) | — |

## Senior review

6 finding: P1 (BFF login theo redirect sang host lạ rồi POST mật khẩu) — sửa; P2 ×3 (lộ query string callback, "hỏng"→"hong" đọc như câu hỏi, `_end_turn_reading` áp cả `smalltalk`) — sửa; P3 docstring — sửa; P3 luật "thì" câu ghép — để lại (TD-2222).

## Nợ mới

TD-2219..TD-2230 (xem `docs/techdebt/TECHDEBT.md`).
