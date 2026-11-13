# ADR-0081 — Bộ sinh golden đổi từ **"cắt theo budget ký tự + nhãn theo template"** sang **"cắt theo biên ngữ + nhãn theo bằng chứng corpus"** (R-34): mọi `expect.verdict=answered` phải đi kèm **một bằng chứng corpus thật** (hoặc đổi sang `content_gap`); corpus cũ **đóng băng thành `baseline_v1`** và **gate SONG SONG** (AD-7 dual-gate: corpus mới = cổng phát hành, `baseline_v1` = chứng cứ không-hồi-quy-do-đổi-corpus); `kb_release_check` chạy **2 corpus × 2 seed**

> **Ported from v2 ADR-0075 (`frt-aix-bo` @ `a51e47ba`)** — spec `docs/specs/kb-v2-port.html` (T-5, R-32), B duyệt 2026-10-21. Port: KhoiPD@fpt.com (B) · M = agent (Claude Code).

## v3 port notes

- **Nguồn:** bản v2 nguyên văn ở dưới (đã đánh số lại tham chiếu ADR theo bảng §Design-9 của `docs/specs/kb-v2-port.html` + OQ-5: v2 0067→0074 · 0068→0075 · 0070→0076 · 0071→0077 · 0072→0078 · 0073→0079 · 0074→0080 · 0075→0081; v2 ADR-0069 *không* port — số **ADR-0069 trong v3 là ADR ETL**, mọi chỗ ghi "v2 ADR-0069" ở dưới là ADR nghỉ phép của v2). ADR ≤ 0057 trùng số giữa v2 và v3.
- **Đổi tên máy móc** theo `contracts/naming-map.json` (ADR-0069 §6): `AGENTOPS_*`→`AGENTOS_*`, `agentops_*`→`agentos_*` (env + metric), ns `ho-agentops*`→`agentos*`, host `agentops.test`→`agentos.test:8443`, `services/runtime/agents/`→`services/runtime/workers/`, `agent_types`→`skill_types`.
- **`file:dòng`, commit, TD-xxxx và số đo trong thân bài là của v2 @ `a51e47ba`** (lịch sử quyết định). Vị trí tương ứng trong v3 do task port của spec `kb-v2-port` xác nhận lại trên code v3 — không coi thân bài là mô tả code v3. Nợ v2 TD-0518…0588 được nạp lại vào ledger v3 ở T-26 (R-32).
- **Status trong v3:** Proposed — port, chờ A ký Responsible AI Checklist cùng MR `kb-v2-port` (mức delegation giữ như v2). Dòng *Status* của v2 bên dưới mô tả trạng thái **ở v2**.
- **Khác biệt v3 (§Design-9):** Port + **golden thành fixture tracked đã làm sạch** (R-30): 3.074 hội thoại v2 (+ multiturn 900, `baseline_v1`) qua pipeline redact + PII scan, A ký mẫu, commit vào `services/tests/fixtures/kb_golden/` chỉ sau khi xác nhận repo private (OQ-4). Dual-gate giữ nguyên; cổng `excl_qa_sheet` ở mức v2 − 1 điểm (OQ-9).

---


**Status:** Accepted (implemented, merged golden-90 `adbfef2b` + wave-4 `aedb8d03`) — Proposed — R-34 của `docs/specs/kb-harness-wave-4.html` (requirement **MỚI**, B chỉ định nạp scope **2026-10-20**); đóng **TD-0557**, hấp thu **TD-0566(b)(c)**, **TD-0575**, **TD-0540**
**PM revisit deadline:** 2026-11-19
**Date:** 2026-10-20
**Decider:** KhoiPD (B)
**Author (M):** agent (Kiro) · mọi path/symbol/số dòng **grep-verify trên work tree** `feat/khoipd-kb-harness-wave-4` (uncommitted), 2026-10-20; ADR viết **trước code** (§13.1.7)
**Approver (A):** ⬜ chờ — **L3 ⇒ cần A duyệt + Responsible AI Checklist trước merge** (rules §11; OQ-2: B kiêm A)
**BMAD Delegation Level:** **L3** — **đổi phép đo của CỔNG PHÁT HÀNH** (rebuild corpus golden); rủi ro cốt lõi là **"đề mới dễ hơn"** — hạ chuẩn phát hành một cách vô hình
**Affected pillars / streams:** Pillar 04 — Harness component **AgentOps** (eval là cổng, §7) · phụ thuộc **Context** (corpus) và **Validation** (nhãn)
**Related plan(s):** `docs/specs/kb-harness-wave-4.html` (R-34, T-27; §Design "R-34 ADR" + "R-34 corpus"; AD-7 dual-gate; OQ-8 ngưỡng excl_qa) · ADR-0076 §Rủi ro còn lại RR-7/TD-0540, TD-0575
**Reuse strategy:** **ADOPT** `services/runtime/ai/eval/kb_golden_build.py` (ghi `conversations.jsonl` `:340`) + `kb_golden_synth_pack.py` + fixture `services/tests/fixtures/kb_golden_synth/documents.yaml` + cổng `kb_release_check` + `thresholds.yaml` (**không hạ ngưỡng**) · **BUILD** corpus mới `data/knowledge-base/golden/conversations.jsonl` + bản đóng băng `data/knowledge-base/golden/baseline_v1/conversations.jsonl` (bất biến) · **AVOID** sửa từng câu trong file golden đã sinh (= sửa phép đo cho khớp hành vi — sửa **bộ sinh**), gán `answered` theo template mà không kiểm corpus, thay thế phép đo cũ bằng phép đo mới (phải **song song**)

---

## Context

TD-0557 (P2, B chỉ định thành R-34): bộ sinh golden hôm nay **cắt câu giữa ngữ** — nó cắt theo **budget ký tự** rồi dán nhãn `expect.verdict` theo **template**, **không kiểm corpus có trả lời được không** (13 lượt bị cắt giữa ngữ). Hệ quả đo được (§Verification "hôm nay"): `golden_multiturn.verdict_accuracy` = **0,8776 trên seed 23** (< gate 0,88) — **F2**, một trong ba chỗ khiến cổng NOT READY. Một phần của F2 là nhãn golden sai vì câu bị cắt hoặc gán `answered` cho câu corpus **không** trả lời được.

Sửa đúng là **sửa bộ sinh**, không sửa từng câu (§5 constraints: sửa từng câu = sửa phép đo cho khớp hành vi). Bộ sinh mới phải: (1) **cắt theo biên ngữ** (không giữa câu); (2) chỉ gán `expect.verdict=answered` khi đã kiểm **corpus trả lời được** — mọi `answered` đi kèm **một bằng chứng corpus**, không thì đổi sang `content_gap`; (3) sinh case `answered` có **reference ngoài** workbook Q&A (TD-0566(b): `excl_qa` thôi là negatives-only vì corpus có sẵn 5 văn bản quy định được trích).

Hệ quả bắt buộc (AD-7): rebuild ⇒ **đổi id vị trí** ⇒ **không so sánh được** với run cũ. Nếu chỉ thay corpus, ta mất đường chứng minh "R-34 không làm đề dễ hơn". Vì vậy: **giữ corpus hiện tại đóng băng thành `baseline_v1` bất biến và GATE CẢ HAI** — corpus mới = **cổng phát hành**, `baseline_v1` = **chứng cứ không-hồi-quy-do-đổi-corpus** (so với số wave-3: strict 0,9312/0,9586 · multiturn 0,8861/0,8776). Mỗi seed chạy **cả hai** corpus ⇒ **4 run/vòng**, `kb_release_check` trên **2 corpus × 2 seed**.

Vì sao ADR riêng (spec §Design "cần ADR riêng"): R-34 **đổi phép đo của cổng phát hành** — rủi ro là hạ chuẩn một cách vô hình ("đề mới dễ hơn"). §8.2.5 bắt reviewer soi đúng điều này. Đóng khung dual-gate + "nhãn theo bằng chứng" trước khi code là bắt buộc.

## Decision

1. **Bộ sinh cắt theo BIÊN NGỮ, không theo budget ký tự.** `kb_golden_build`/`kb_golden_synth_pack` MUST cắt tại ranh giới câu/đoạn, MUST NOT cắt giữa một câu để khớp một budget ký tự (TD-0557). Một anchor không trọn ngữ là một anchor hỏng, không phải một case hợp lệ.

2. **GATE QUAN TRỌNG — nhãn theo BẰNG CHỨNG CORPUS, không theo template.** Mọi `expect.verdict=answered` MUST đi kèm **một bằng chứng corpus** (một trích dẫn corpus thật trả lời được câu đó). Một anchor **không có đáp án** trong corpus MUST nhận nhãn `content_gap`, MUST NOT là `answered`. Hàm kiểm corpus MUST tất định (không gán từ literal theo template — exit gate R-34).

3. **AD-7 — DUAL-GATE: corpus cũ đóng băng thành `baseline_v1` bất biến, GATE CẢ HAI.** MUST copy corpus hiện tại sang `data/knowledge-base/golden/baseline_v1/conversations.jsonl` **TRƯỚC** khi rebuild, ghi `sha256` vào handoff Stage 2. Sau Stage 2 `git diff -- data/knowledge-base/golden/baseline_v1/` MUST **rỗng** (bất biến). `kb_release_check` chạy trên **cả hai** corpus × **cả hai** seed = **4 run**. Corpus mới = **cổng phát hành** (READY/exit 0); `baseline_v1` = **chứng cứ không-hồi-quy**: `--compare` với số wave-3 (strict 0,9312/0,9586 · multiturn 0,8861/0,8776 · excl_qa 1,0/1,0 · paraphrase 0,8125/0,9375 · leaks 0) MUST **0 metric tụt**. MUST NOT thay thế phép đo cũ bằng phép đo mới (một mình corpus mới).

4. **CẤM hạ bất kỳ ngưỡng nào trong `thresholds.yaml`.** Mọi ngưỡng do B duyệt, ghim bởi `test_kb_release_gate.py` (§2 constraints). **Ngoại lệ DUY NHẤT (OQ-8):** `golden_single_turn_excl_qa.verdict_accuracy` (`thresholds.yaml:147`) — vì R-34 làm tập sạch **thôi là negatives-only** (TD-0566(b)), ngưỡng này **đổi nghĩa** ⇒ MUST **đặt lại từ phép đo** theo quy tắc OQ-8 của B (**min đo được trừ biên một lượt**) + **ghi lý do tại chỗ** + ghim test. MUST NOT chọn số chưa đo (ghi số chưa đo chính là anti-pattern R-26/R-34 đang sửa).

5. **CẤM sửa từng câu trong file golden đã sinh.** Sửa một câu golden để khớp hành vi model = **sửa phép đo**. Mọi sửa MUST ở **bộ sinh** (`kb_golden_build`/`kb_golden_synth_pack`/`documents.yaml`), rồi rebuild. `baseline_v1` thì **bất biến** (không sửa gì).

6. **Hấp thu TD-0575 + TD-0540 ĐÚNG CÁCH.** TD-0575: thêm lại `fs_alpha_rate_table` vào `documents.yaml` **đúng cách** — scope riêng hoặc tiebreak tất định (điều kiện (b): case không còn phụ thuộc double-vector), thuộc slice corpus này. TD-0540: golden pack gọi `ingest_document` **không** `source_bytes` ⇒ `kb_table` rỗng trong golden ⇒ 2 case `blocked_on_corpus`; truyền `source_bytes` để golden `tool_calc` có **hàng bảng thật** (R-31 cần đo `tool_grounded`). Nếu cả hai đắt ⇒ TD-0540/TD-0575 quay về hoãn, **nói rõ trong handoff** (T-27 chốt sau khi đọc).

7. **TD-0566(c) — `gen_multiturn` thêm source.** Case multiturn `answered` MUST mang source (bằng chứng corpus), cùng slice `kb_golden_build` với TD-0557.

8. **Những gì KHÔNG đổi.** (a) Eval chạy **qua ingress kind** với model thật (§5.8, §7) — MUST NOT qua `uvicorn`/test client. (b) Các ngưỡng khác `thresholds.yaml` giữ nguyên (chỉ `excl_qa` đổi, mục 4). (c) `kb_release_check` vẫn là cổng tất định, exit non-zero khi không đạt; MUST NOT READY bằng `--allow-missing`. (d) Số cổng khác (strict ≥0,92, multiturn ≥0,88, paraphrase ≥0,80, citation_present 1,0, artefact_labels ≤0, calc_accuracy 1,0, fabricated ≤0) **giữ** trên corpus mới.

## Consequences

### Positive
- Nhãn golden khớp **sự thật corpus**: một câu corpus không trả lời được nhận `content_gap`, không bị gán `answered` rồi đổ lỗi cho model ⇒ F2 (0,8776) được sửa **tại nhãn**, không bằng nới gate.
- Dual-gate khử rủi ro "đề dễ hơn": `baseline_v1` bất biến chứng minh **0 metric tụt** so với wave-3, trong khi corpus mới chứng minh cổng đạt. Reviewer §8.2.5 có số để soi.
- `excl_qa` thôi là negatives-only giả: có reference ngoài workbook ⇒ tập sạch đo đúng cái nó định đo; ngưỡng mới đặt từ phép đo (OQ-8), không bịa.
- TD-0540 đóng ⇒ golden `tool_calc` có hàng bảng thật ⇒ R-31 đo được `tool_grounded` (khép vòng với ADR-0080).

### Negative
- Rebuild ⇒ **đổi id vị trí** ⇒ không so trực tiếp case-by-case với run cũ. Đó chính là lý do `baseline_v1` tồn tại (so ở mức **metric**, không mức case).
- **4 run/vòng** (2 corpus × 2 seed) × ~10 phút/run ⇒ Stage 4 chạy nền, orchestrator poll. Chi phí token/USD tăng gấp đôi so với 2 run.
- Đặt lại ngưỡng `excl_qa` là một lần nới **có kiểm soát** — phải ghi lý do tại chỗ + ghim test, nếu không nó thành cửa hậu hạ chuẩn.

### Neutral
- `baseline_v1` là corpus wave-3 nguyên trạng; số `--compare` của nó là hằng đã biết (strict 0,9312/0,9586 …) nên "không hồi quy" là một phép so **tất định**.
- Hành vi runtime production **không đổi** — R-34 chỉ đổi **corpus eval + bộ sinh**, không thêm counter production (metric của corpus, không của hệ).

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Sửa 13 câu bị cắt + vài nhãn sai **trực tiếp** trong `conversations.jsonl` | Sửa phép đo cho khớp hành vi (§5 cấm); lần sinh sau lại cắt sai — phải sửa **bộ sinh** |
| A2 | **Chỉ gate corpus mới** (thay thế corpus cũ) | Không ai chứng minh được R-34 **không nới đề** (§Design: "đề mới dễ hơn" vô hình) |
| A3 | **Chỉ gate corpus cũ** (giữ nguyên, không rebuild) | R-34 thành code không có consumer (gold-plating §13.1.6); F2 (câu cắt giữa ngữ) không được sửa |
| A4 | Hạ `multiturn.verdict_accuracy` xuống 0,8776 cho "đạt" | §2 cấm hạ ngưỡng; F2 đỏ vì **nhãn/corpus sai**, không vì gate quá cao — sửa nguồn |
| A5 | Giữ `excl_qa` ngưỡng cũ 0,98 dù tập đổi nghĩa thành negatives-only | Ngưỡng đo sai cái nó định đo; OQ-8 cho phép đặt lại **từ phép đo** (min − biên), có lý do tại chỗ + test |
| A6 | Thêm `fs_alpha_rate_table` lại y như cũ (double-vector) | TD-0575 (b): phải scope riêng / tiebreak tất định, không thì case lại phụ thuộc double-vector đã rút |
| A7 | Để golden pack không `source_bytes` (giữ `kb_table` rỗng) | 2 case `blocked_on_corpus` + R-31 không đo được `tool_grounded`; TD-0540 phải đóng để khép vòng ADR-0080 |

## Implementation Tasks

### Backend / eval (`services/runtime/ai/eval/`, fixtures, data)
- `services/runtime/ai/eval/kb_golden_build.py` — cắt theo biên ngữ; gán `answered` chỉ khi hàm kiểm corpus tất định trả bằng chứng, else `content_gap`; `gen_multiturn` thêm source (TD-0566(c)); ghi `conversations.jsonl` (`:340`).
- `services/runtime/ai/eval/kb_golden_synth_pack.py` — truyền `source_bytes` vào `ingest_document` (TD-0540) ⇒ `kb_table` có hàng thật.
- `services/tests/fixtures/kb_golden_synth/documents.yaml` — thêm lại `fs_alpha_rate_table` **đúng cách** (scope riêng / tiebreak tất định — TD-0575).
- `data/knowledge-base/golden/conversations.jsonl` — corpus mới (rebuild).
- `data/knowledge-base/golden/baseline_v1/conversations.jsonl` *(mới)* — **copy corpus cũ TRƯỚC rebuild**, ghi `sha256`, bất biến sau Stage 2.
- `services/runtime/ai/eval/thresholds.yaml` — **chỉ** `golden_single_turn_excl_qa.verdict_accuracy` (`:147`) đặt lại từ phép đo (OQ-8: min − biên) + lý do tại chỗ; mọi ngưỡng khác **giữ**.

### Tests
- `services/tests/test_kb_golden_build.py` *(mới)* — nhãn từ **hàm kiểm corpus**, không literal template; anchor không đáp án ⇒ `content_gap`; cắt tại biên ngữ; `baseline_v1` bất biến (diff rỗng); 4 run tồn tại (2 corpus × 2 seed).
- `test_kb_release_gate.py` — ghim ngưỡng `excl_qa` mới sau khi đặt lại.

### Documentation
- `docs/roadmap/decisions/0070-kb-table-knowledge-layer.md` — khi A duyệt: ghi "RR-7/TD-0540 + TD-0575 đóng bởi ADR-0081 (golden pack `source_bytes` + `fs_alpha_rate_table` đúng cách)".
- `docs/specs/kb-harness-wave-4.html` §Design "R-34" + §Verification bảng 23 check — trỏ ADR này ở bảng "4 ADR".

## Rủi ro còn lại (Residual risk)

| # | Rủi ro tồn dư | Giảm thiểu đang có | Chủ sở hữu | Ledger |
|---|---|---|---|---|
| RR-1 | **"Đề mới dễ hơn"** — rebuild hạ chuẩn phát hành một cách vô hình | Dual-gate (AD-7): `baseline_v1` bất biến `--compare` 0 metric tụt; reviewer §8.2.5 soi đúng điều này | B/A + chủ `kb_golden_build.py` | wave-4 R-34 / T-27 |
| RR-2 | **Đặt lại `excl_qa` thành cửa hậu hạ chuẩn** nếu biên lấy quá rộng | OQ-8 cố định quy tắc (min đo được − một biên lượt) + lý do tại chỗ + `test_kb_release_gate` ghim | B | OQ-8 |
| RR-3 | **TD-0540/TD-0575 đắt** ⇒ golden `tool_calc` thiếu hàng bảng ⇒ R-31 không đo `tool_grounded` | T-27 chốt sau khi đọc; nếu đắt thì hoãn + **nói rõ trong handoff**, không im lặng | chủ `kb_golden_synth_pack.py` | **TD-0540** (P3), **TD-0575** (P2) |
| RR-4 | **Cache nguội sau rotate keyspace** ⇒ run đầu là sàn, số lệch | Quy ước đo R-38: chạy cùng seed **2 lần**, lấy run **thứ hai**; run có `errors>0` bỏ | chủ `kb_golden_report.py` | R-38 / TD-0579 |
| RR-5 | **R-34 là mục L3** đổi cổng phát hành, không người soát độc lập (B kiêm A) | RAI checklist wave-4 nêu tường minh; dual-gate là chứng cứ số | OQ-2 — B/A = KhoiPD | RAI |

## Responsible AI Checklist

L3 ⇒ **phải hoàn tất trước merge** (rules §11). Checklist ở `docs/governance/rai/kb-harness-wave-4.md` (tạo song song), khuôn `docs/governance/responsible-ai-checklist.md`. Ba rủi ro **bắt buộc** nêu: (1) **đổi phép đo của cổng phát hành** — rủi ro "đề mới dễ hơn" khử bằng dual-gate (`baseline_v1` bất biến, 0 metric tụt), không bằng niềm tin; (2) **nhãn `answered` phải có bằng chứng corpus** — một anchor không đáp án là `content_gap`, không gán answered theo template; (3) **ngưỡng `excl_qa` đặt lại** chỉ theo quy tắc OQ-8 (min − biên) + lý do tại chỗ + test, không phải một lần nới tuỳ ý.

## References

- Spec: `docs/specs/kb-harness-wave-4.html` (R-34, T-27; §Design "R-34 ADR" + "R-34 corpus" + AD-7 dual-gate; §Verification bảng 23 check + "hôm nay" F2 0,8776; §Open Questions OQ-8)
- ADR liên quan: `docs/roadmap/decisions/0070-kb-table-knowledge-layer.md` (RR-7/TD-0540, TD-0575) · `docs/roadmap/decisions/0074-kb-table-planner-in-cascade.md` (golden `tool_calc` cần hàng bảng thật) · `docs/roadmap/decisions/0001-adr-template.md` (khuôn)
- Code (grep-verify 2026-10-20): `services/runtime/ai/eval/kb_golden_build.py:340` · `services/runtime/ai/eval/kb_golden_synth_pack.py` · `services/tests/fixtures/kb_golden_synth/documents.yaml` · `services/runtime/ai/eval/thresholds.yaml:147` (`excl_qa.verdict_accuracy_min: 0.98`) · `services/runtime/ai/eval/kb_release_check.py`
- Ledger: `docs/techdebt/TECHDEBT.md` — **TD-0557** (P2, → R-34), **TD-0566(b)(c)** (P2), **TD-0575** (P2), **TD-0540** (P3)
