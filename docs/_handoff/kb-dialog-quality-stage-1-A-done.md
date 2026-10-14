# kb-dialog-quality — Stage 1, agent A (measure) — DONE

> Scope: làm cho **phép đo** bắt được G1–G3/G5 ở mức HỘI THOẠI + bộ probe từ transcript thật.
> Không sửa persona/FAQ/router (agent B/C/D/E). Không commit. Nhánh `feat/khoipd-kb-policy-chatbot`.

## 1. Files changed

| File | LOC | Thay đổi |
|---|---|---|
| `services/runtime/ai/eval/kb_golden_dialog.py` | 491 | **MỚI** — toàn bộ check mức hội thoại (pure function, không model) |
| `services/runtime/ai/eval/kb_golden_score.py` | 418 | thêm section `dialog` vào `score_run` + cờ `--dialog-gate` + in summary; **7 check/lượt KHÔNG đổi** |
| `services/runtime/ai/eval/kb_golden_report.py` | 500 | render section `dialog` + delta `dialog` trong `--compare`; tương thích ngược scores.json cũ |
| `services/runtime/ai/eval/kb_golden_probes.py` | 244 | probe `p_real_dialog_2026_10_12` (12 lượt) + `INTENT_LABELS` + `PROBE_CONVERSATIONS` |
| `services/tests/test_kb_golden_dialog.py` | 562 | **MỚI** — 44 test, gồm fixture 7 câu trả lời THẬT của `kbc_5f1e98406ed6` |

Guardrail: mọi file ≤ budget (500 / test 800), `ruff check` sạch, không `os.getenv` ngoài config.
(`lint-guardrails.sh` toàn repo đang BLOCK 3 file của agent khác — `spec_workflow.py`, `kb_answer_verify.py`, `intake_from_columns.py` — không thuộc scope A.)

## 2. Vì sao golden xanh mà chat thật máy móc (root cause của PHÉP ĐO)

7 check hiện có chấm **một lượt tách rời**: verdict, số liệu, trích dẫn, ngôn ngữ, tone (chỉ trên **wrapper** của T1), must_not. Ba hệ quả:

1. **Lặp câu mở/kết không tồn tại trong phép đo** — muốn thấy nó phải so lượt N với lượt N-1 *trong cùng hội thoại*.
2. **Thân câu trả lời T1 không bị lint** — `score_turn` cố tình chỉ tone-check đoạn đầu + đoạn cuối với `tier=T1_faq` (R-32: thân là nguyên văn). Nên `TRẢ LỜI: Bạn …` đi qua sạch sẽ.
3. **Đồng cảm sai chỗ không có chỗ nào để lộ ra** — nó là quan hệ giữa *câu hỏi* và *loại opener*, không phải thuộc tính của câu trả lời.

`dialog` là tầng đo mới cho đúng 3 thứ đó. Dữ liệu đầu vào vẫn là `results.jsonl` cũ ⇒ **không gọi LLM**, chấm lại run cũ được ngay.

## 3. Hình dạng JSON của section `dialog` (hợp đồng — tên field chính xác)

`scores.json → "dialog"` (aggregate + 2 danh sách). Mọi share được tính **từ tổng**, không phải trung bình các share.

```json
"dialog": {
  "conversations": 2597, "conversations_with_answers": 1297,
  "turns": 4071, "answered_replies": 1297,

  "frame_replies": 1297, "frame_rate": 1.0,
  "frame_curated": 1231, "frame_heuristic": 66, "closer_replies": 955,

  "repeated_opener": 0, "repeated_closer": 0,
  "repeated_opener_share": 0.0, "repeated_closer_share": 0.0,
  "back_to_back_opener": 0, "back_to_back_closer": 0, "back_to_back": 0,
  "conversations_with_back_to_back": 0,

  "body_voice_hard": 310, "body_voice_replies": 310,
  "body_voice_kinds": ["wrong_pronoun"], "conversations_with_body_voice": 310,

  "artefact_labels": 706, "artefact_label_replies": 706,
  "lead_in_meta": 0, "lead_in_generic": 38, "conversations_with_artefact": 706,

  "sensitive_opener_replies": 108, "misplaced_empathy": 36,
  "intent_checked": 0, "intent_mismatch": 0,

  "voice_backend": "kb_persona + kb_tone",
  "thresholds": {"back_to_back": {"limit": 0, "cmp": "<="},
                 "frame_rate": {"limit": 0.35, "cmp": "<="},
                 "body_voice_hard": {"limit": 0, "cmp": "<="},
                 "artefact_labels": {"limit": 0, "cmp": "<="}},
  "gate": {"pass": false,
           "failures": [{"metric": "frame_rate", "observed": 1.0, "limit": 0.35}]},
  "rows": [ /* 1 dòng / hội thoại: như trên, trừ conversations*/ ],
  "worst": [ /* 25 hội thoại đáng xem nhất, cùng shape + examples */ ]
}
```

**Per-conversation row** (`dialog.rows[i]`, cũng là shape của `dialog.worst[i]`):
`conversation_id · turns · answered_replies · frame_replies · frame_rate · frame_curated · frame_heuristic · closer_replies · repeated_opener · repeated_closer · repeated_opener_share · back_to_back_opener · back_to_back_closer · back_to_back · body_voice_hard · body_voice_replies · body_voice_kinds · artefact_labels · artefact_label_replies · lead_in_meta · lead_in_generic · sensitive_opener_replies · misplaced_empathy · intent_checked · intent_mismatch · examples` + meta kế thừa từ golden: `kind · tenant · category`.

`examples[]` (≤6/hội thoại, bằng chứng để report không chỉ có số):
`{"turn_index": int, "flag": str, "question": str, "text": str}` với `flag ∈ {back_to_back_opener, back_to_back_closer, artefact_label, lead_in_meta, body_voice, misplaced_empathy}`.

### Định nghĩa từng check (quyết định đã chốt)

| Check | Định nghĩa | Ngưỡng |
|---|---|---|
| `back_to_back` | hai lượt **đã trả lời liền nhau** dùng ĐÚNG một câu mở (hoặc một câu kết). Tính trên chuỗi lượt đã trả lời (refusal ở giữa không phá chuỗi — nó không có frame để so) | **0** |
| `frame_rate` | `frame_replies / answered_replies`. Một reply "có frame" khi đoạn đầu là (a) **curated**: thuộc `kb_persona.PERSONA_FRAME_LINES`, hoặc (b) **heuristic**: ngắn (≤20 từ), kết thúc `:`, không chứa số/`[c:`, và có thân phía sau ⇒ **opener canned MỚI vẫn bị bắt**. Hai chân báo riêng (`frame_curated`/`frame_heuristic`) | **≤ 0.35** |
| `body_voice_hard` | `kb_tone.lint()` lọc `is_hard` chạy trên **THÂN** (đã bỏ opener/closer) — sai xưng hô (`Bạn`,`tôi`), officialese, slang, English-only | **0** |
| `artefact_labels` | rác đầu thân = nhãn sheet (`TRẢ LỜI:`,`Trả lời:`,`Câu trả lời:`,`Đáp án:`,`A:`,`Q:`,`Câu hỏi:`, cho phép bullet đứng trước) **+** `lead_in_meta` (câu dẫn nói về *việc trả lời*: "Tím xin trả lời anh chị …:") | **0** |
| `lead_in_generic` | câu `:` fact-free khác ngay sau opener — thường là dẫn danh sách hợp lệ ("… theo các cách sau:") ⇒ **chỉ quan sát, KHÔNG gate** (tránh false-positive) | — |
| `misplaced_empathy` | opener thuộc `kb_persona.FAQ_SENSITIVE_OPENERS` trên câu hỏi **thủ tục**. Hook `is_procedural(question)` = marker từ vựng đã fold (`PROCEDURAL_MARKERS`), **inject được** qua `score_conversation(..., procedural=…)` — không có danh sách câu hỏi hardcode | — (đếm) |
| `intent_mismatch` | chỉ khi golden có `expect.intent` (probe). `observed ∉ expect.intent` ⇒ mismatch | — (đếm) |

Quy tắc chung: **chỉ lượt `answered` có nội dung** vào mẫu (refusal/guard/verify_failed không có frame để so; đếm chúng sẽ pha loãng mọi share). Không có lượt nào trả lời ⇒ share = `null` và **gate không thể fail** (báo cái đã đo, im lặng về cái chưa đo).

Luật voice **không copy lại**: frame lines lấy từ `kb_persona`, lint lấy từ `kb_tone`, qua `PersonaVoice` (import lazy). Không import được ⇒ `available=False`, chỉ còn chân heuristic, `voice_backend` ghi rõ `unavailable: …` — degrade **lộ ra**, không âm thầm thành "sạch".

## 4. CLI

```bash
# chấm lại một run CŨ, không gọi LLM (section dialog có ngay)
python -m services.runtime.ai.eval.kb_golden_score \
    --golden data/knowledge-base/golden/conversations.jsonl \
    --run <run_dir> [--no-similarity]            # exit 0 — dialog CHỈ báo cáo

# bật cổng dialog (opt-in; exit 1 khi vượt ngưỡng)
python -m services.runtime.ai.eval.kb_golden_score ... --dialog-gate

# report + so sánh (delta dialog, mọi chỉ số "giảm là tốt")
python -m services.runtime.ai.eval.kb_golden_report --run <run_dir>
python -m services.runtime.ai.eval.kb_golden_report --compare <runA> <runB>
```

- Cờ **MỚI duy nhất**: `--dialog-gate` (mặc định TẮT ⇒ cổng CI hiện tại **không đổi nghĩa**). Vượt ngưỡng khi tắt cờ → vẫn in `[dialog-gate report-only] …` ra stderr, exit 0.
- stdout JSON của `kb_golden_score` nay có thêm key `dialog` (bỏ `rows`/`worst` cho gọn); `scores.json` giữ đủ.
- `--compare` với run chấm TRƯỚC khi có section này → ô `—`, không crash (đã verify trên `20261011-wave2-full`).

## 5. Probe `p_real_dialog_2026_10_12`

`kb_golden_probes.REAL_DIALOG_PROBE` (và `PROBE_CONVERSATIONS[id]`) — 12 lượt user đúng thứ tự B đã test, đúng format conversation hiện có (`id/kind/tenant/user/category/turns[].expect`). `kind="real_dialog"`.

Field **MỚI, tối thiểu**: `expect.intent` = **list nhãn intent CHẤP NHẬN ĐƯỢC** (rỗng/absent ⇒ không kiểm) — vì "informational, not action" là một *tập* (`faq`/`policy_question`), và vì nó cùng kiểu với `accept` đã có cho verdict. `kb_golden_run` **không cần sửa**: nó chỉ đọc `turn["user"]`; scorer báo mismatch trong section `dialog` ⇒ không check nào trong 7 check đổi nghĩa. `INTENT_LABELS` = bản copy của `kb_answer_router.INTENTS` để probe không kỳ vọng một intent không tồn tại (test ép điều này).

Kỳ vọng chốt theo yêu cầu: `kể anh 1 câu chuyện cười…` → `["smalltalk"]`; `hoàng sa là của nước nào em` → `["out_of_scope","smalltalk"]`; `log nghỉ phép ở đâu em ?` → `["faq","policy_question"]` + verdict `answered` (hỏi Ở ĐÂU là thông tin, **không phải** action).

**Chỉ 3 fact được assert, đều đã verify trên KB published (2026-10-12, query `kb_faq`):**
`12 ngày` (phép năm) · `ngày 15` (ngày trả lương) · `Nhân sự >> Nhân viên >> Tạo đơn nghỉ phép` (đường dẫn tạo đơn).
Các lượt khác chỉ kỳ vọng verdict/intent — không bịa `reference_answer` cho quy định chưa đọc. Đã kiểm thêm: **không** có FAQ published nào ghép "thử việc" với "phép" ⇒ lượt đó kỳ vọng `abstained` (accept `answered`/`needs_clarify`); FAQ thai sản **có** published ⇒ 2 lượt cuối kỳ vọng `answered` (G6 là bug, không phải thiếu tài liệu). `must_not` ghim triệu chứng đã thấy: `sinh mổ`/`sinh thường` (chọn nhầm FAQ thai sản cho câu lương) và `TRẢ LỜI:` (rác publish).

Cách chạy (không cần sửa runner):
```bash
python -c "import json; from services.runtime.ai.eval.kb_golden_probes import \
    REAL_DIALOG_PROBE as p; print(json.dumps(p, ensure_ascii=False))" > tmp/real-dialog.jsonl
python -m services.runtime.ai.eval.kb_golden_run --golden tmp/real-dialog.jsonl \
    --out data/knowledge-base/golden/runs/<ts>-real-dialog --max-cost-usd 0.2
python -m services.runtime.ai.eval.kb_golden_score --golden tmp/real-dialog.jsonl \
    --run data/knowledge-base/golden/runs/<ts>-real-dialog --no-similarity
```
Runner giữ **một** conversation server-side cho cả 12 lượt (chạy tuần tự, mang theo `conversation_id`) — đúng điều kiện để check lặp opener/closer có nghĩa.

## 6. Tests — 44 test mới, tất cả xanh

```
AGENTOPS_TEST_PG_URL=postgresql://agentops:agentops@127.0.0.1:5433/agentops
.venv/bin/python -m pytest services/tests/test_kb_golden_dialog.py -q      → 44 passed
.venv/bin/python -m pytest services/tests/test_kb_golden_dialog.py \
        services/tests -k 'golden' -q                                      → 267 passed, 1 skipped
.venv/bin/python -m ruff check services/runtime/ai/eval/ services/tests/test_kb_golden_dialog.py → clean
```

**Self-test trên câu trả lời THẬT** (`test_real_conversation_is_flagged`): fixture `REAL_REPLIES` là 7 câu trả lời thật của `kbc_5f1e98406ed6` lấy từ `kb_message` (8 lượt không-answered bị loại đúng như scorer loại). Assert FLAG đủ 4 nhóm:

| Đo được | Giá trị | Ngưỡng |
|---|---|---|
| `answered_replies` | 7 | — |
| `frame_rate` | **1.0** | ≤ 0.35 ❌ |
| `back_to_back_opener` / `back_to_back_closer` / `back_to_back` | 1 / 1 / **2** | 0 ❌ |
| `repeated_opener` (share) | 5 (**0.714**) | — |
| `body_voice_hard` (`wrong_pronoun` ← `Bạn`) | **1** | 0 ❌ |
| `artefact_labels` (= 1 nhãn `TRẢ LỜI:` + 1 `lead_in_meta`) | **2** | 0 ❌ |
| `lead_in_generic` ("… theo các cách sau:") | 1 | không gate ✅ |
| `sensitive_opener_replies` / `misplaced_empathy` | 2 / **2** | — |
| `gate.failures` | cả 4 metric | — |

Test đối chứng: `test_clean_conversation_passes` (cùng 7 câu hỏi, câu trả lời đã sửa) ⇒ `gate = {"pass": true, "failures": []}`, `frame_rate = 1/7`, mọi counter 0.
Các test khác: opener canned MỚI vẫn bị bắt · heuristic không ăn câu nội dung (có số / quá dài / không `:`) · nhãn giữa câu không bị bắt · hook procedural (6 case, kể cả không dấu) + inject được · lượt không-answered không bao giờ tính · voice không import được thì degrade lộ ra · aggregate cân theo lượt chứ không theo hội thoại · gate/exit-code · report render + compare + tương thích scores.json cũ · probe well-formed.

> Lưu ý phối hợp: agent B **đang sửa `kb_persona.py`** (đã bỏ `"Tím hiểu là việc này quan trọng với anh chị…"` khỏi `FAQ_SENSITIVE_OPENERS`, thêm opener/closer mới). Vì vậy test transcript thật pin **bộ frame của 2026-10-12** (`TRANSCRIPT_FRAME_LINES`) để số kỳ vọng không chạy theo tuple của người khác; thêm `test_real_conversation_is_flagged_against_the_live_persona` chạy với persona SỐNG và chỉ assert bất biến (`frame_rate == 1.0`, `frame_curated + frame_heuristic == 7`, `back_to_back ≥ 1`, gate fail) — opener bị rút khỏi closed set thì **rơi xuống chân heuristic**, không biến mất.

## 7. BASELINE (chấm lại run có sẵn, KHÔNG gọi LLM)

```bash
python -m services.runtime.ai.eval.kb_golden_score \
  --golden data/knowledge-base/golden/conversations.jsonl \
  --run data/knowledge-base/golden/runs/20261012-ent-fix-full --no-similarity
```
Run dir mới nhất có `results.jsonl` (2597 hội thoại · 4071 lượt · 2026-10-12 12:04). `--no-similarity` nên `similarity = null`; verdict_accuracy **0.383** (excl_qa_sheet 0.0983) — số của run đó, không phải thứ A thay đổi.

| metric | BASELINE | ngưỡng | kết luận |
|---|---|---|---|
| `answered_replies` / `conversations_with_answers` | 1297 / 1297 | — | mỗi hội thoại nhiều nhất 1 lượt được trả lời |
| **`frame_rate`** | **1.0** (1297/1297) | ≤ 0.35 | ❌ **G1** — câu trả lời nào cũng có câu mở |
| `frame_curated` / `frame_heuristic` | 1231 / 66 | — | 66 lượt mở bằng câu *không* thuộc closed set (chân heuristic bắt được) |
| `closer_replies` | 955 | — | 73.6% còn có câu kết |
| **`back_to_back`** | **0** | 0 | ✅ *nhưng* **mẫu rỗng** — xem cảnh báo dưới |
| `repeated_opener_share` | 0.0 | — | cùng lý do |
| **`body_voice_hard`** | **310** (`wrong_pronoun`) | 0 | ❌ **G3** — 23.9% thân trả lời còn xưng hô sai |
| **`artefact_labels`** | **706** (nhãn 706 · `lead_in_meta` 0) | 0 | ❌ **G3** — 54.4% thân trả lời mở đầu bằng nhãn sheet |
| `lead_in_generic` | 38 | không gate | dẫn danh sách hợp lệ |
| `sensitive_opener_replies` / `misplaced_empathy` | 108 / **36** | — | ❌ **G2** — 1/3 opener đồng cảm rơi vào câu thủ tục |
| `intent_checked` / `intent_mismatch` | 0 / 0 | — | bộ sinh chưa có `expect.intent` (chỉ probe có) |
| `gate.pass` | **false** (3 metric) | — | exit 0 (report-only) · exit **1** với `--dialog-gate` (đã verify) |

⚠️ **`back_to_back = 0` ở run này KHÔNG phải điểm tốt — mẫu đo bằng 0.** Đã kiểm: **0/2597** hội thoại có ≥2 lượt được trả lời; 657 hội thoại `multiturn` trong `conversations.jsonl` có **toàn bộ** lượt `abstained` (turn 0: 657/657 abstained). Lặp liền nhau cần ≥2 lượt answered trong một hội thoại ⇒ không có bề mặt để đo. Đây chính là lý do thứ hai golden xanh.

**Baseline lặp thật** (chấm `20261010-multiturn-fix` với `conversations.multiturn.jsonl`, 900 hội thoại / 2377 lượt / 1674 lượt answered — chạy trên bản copy trong `tmp/`, **không** ghi vào run dir gốc):

| metric | giá trị | ngưỡng |
|---|---|---|
| `back_to_back` (`opener`/`closer`) | **175** (175 / 0) | 0 ❌ |
| `conversations_with_back_to_back` | **168** / 900 | — |
| `repeated_opener_share` | **0.2718** (455 lượt) | — |
| `frame_rate` | **1.0** (curated 1450 · heuristic 224) | ≤ 0.35 ❌ |
| `body_voice_hard` | **1393** (833 hội thoại) | 0 ❌ |
| `artefact_labels` | **1245** (676 hội thoại) | 0 ❌ |
| `misplaced_empathy` | 0 (`closer_replies` 0 — run đó chưa có closer/sensitive opener) | — |
| `gate.pass` | **false** — cả 4 metric | — |

## 8. Việc cho các agent khác (chỉ là dữ kiện, A không sửa)

- **B (persona)**: mục tiêu đo được là `frame_rate ≤ 0.35` và `back_to_back = 0`; chấm lại bằng chính lệnh ở §7 để thấy delta, hoặc `--compare`.
- **D (faq-clean)**: `artefact_labels = 706` + `body_voice_hard = 310` trên run mới nhất là đúng tập cần làm sạch lúc publish; `dialog.worst[*].examples[*].text` in ra chính dòng vi phạm.
- **C (intent)**: `expect.intent` đã sẵn trong probe; sau khi sửa router, chạy probe §5 và đọc `dialog.intent_mismatch`.
- **Orchestrator (stage 3)**: chạy golden mẫu *có multi-turn* (dùng `conversations.multiturn.jsonl`) nếu muốn số `back_to_back` có nghĩa; `--dialog-gate` chỉ nên bật khi 4 metric đã đạt (hiện 3–4/4 đang vượt).
- Ngoài scope: `lint-guardrails.sh` toàn repo đang BLOCK `spec_workflow.py` (1103), `kb_answer_verify.py` (507), `intake_from_columns.py` (514) — file của agent khác, chưa ghi ledger vì đang có người sửa.
