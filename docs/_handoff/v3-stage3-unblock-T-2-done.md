# v3-stage3-unblock — T-2 (O-1b) done

> Spec: `docs/specs/v3-stage3-unblock.html` §Design **O-1b** · §Tasks **T-2** (B duyệt, câu 1 = C)
> Harness component: **Validation** (rules §0) · Ngày: 2026-10-18 · KHÔNG commit/push/deploy (theo yêu cầu)

## 1. Làm gì

Sau `build_team` và sau **mỗi** tool sửa bản nháp trong chat, kết quả kiểm hợp đồng của **cổng kích hoạt** đi kèm `tool_result` **trong cùng lượt**, nên model biết ngay nó vừa dựng/sửa một đội mà cổng sẽ chặn — và tự sửa thay vì báo "đã sẵn sàng".

Dùng **ĐÚNG cặp hàm cổng kích hoạt**:
`services.api._teams_contract._contract_issues_for_session(sess, tenant_id, source_store=…)` → `_summarize_contract_issues(issues, definition)`
cùng cửa `source_store = services.api.app.get_store()` — y như `routes_teams_activate.py` (`/validate` dòng 63-67, `/activate` dòng 130-131, 187) và `routes_teams_trial.py:68`. **Không** gọi `contract_validate` trực tiếp (sẽ là đường thứ hai, verdict lệch được với cổng user thật gặp — §13.1.3).

## 2. Files changed

| File | ± | Vai trò |
|---|---|---|
| `services/runtime/ai/_chat_contract_feedback.py` | **mới**, 154 LOC | `contract_feedback()` (gọi cặp hàm cổng, fail-open) · `_shape()` (code + where + câu người đọc, cap 6 + `omitted`) · `_message_vi()` · `attach_contract_feedback()` (gắn + redact §4) |
| `services/runtime/ai/chat_worker_tools.py` | +3 (496 → **499**) | 1 dòng import + 2 dòng trong `execute_tool`: mutation **đã commit** ⇒ gắn verdict |
| `services/runtime/ai/_chat_worker_prompt.py` | +8 | 1 rule trong `_SYSTEM_PROMPT`: đọc `contract.blocking[]`, sửa đúng nguyên nhân trong lượt này, **không** nói "sẵn sàng" khi `contract.ok` false; thiếu khối `contract` ≠ đã đạt |
| `services/tests/test_chat_worker_contract_feedback.py` | **mới**, 339 LOC | 10 test (xem §5) |

`git diff --stat` 2 file sửa: **11 insertions, 0 deletions** — không reformat, không đụng `_synth_params`/`team_compose` (T-1).

## 3. Hợp đồng ở biên (đọc cả hai phía)

| Biên | Thay đổi | Bằng chứng |
|---|---|---|
| `tool_result` (BE) ↔ consumer là **model** (`_chat_worker_prompt`) | **Thêm** key `contract`, không đổi key cũ (`ok`/`applied`/`skill_count`/`version`/`mutation_receipt` nguyên trạng) | test `payload["ok"] is True and payload["mutation_receipt"]` vẫn xanh cùng lượt có `contract` |
| SSE `tool_call{name, summary_vi}` ↔ FE | **KHÔNG đổi** | `chat_worker.py` chỉ yield `delta·tool_call·draft_updated·ask_user·done·error`; `contract` chỉ nằm trong `tool_result.content` gửi model, không lên wire. `_DONE_CONTRACT_FIELDS` (`routes_teams_chat.py:61`) nguyên trạng |
| Cặp hàm cổng kích hoạt ↔ chat | Cùng hàm, cùng `source_store` | test `test_verdict_comes_from_the_activation_gate_pair_on_the_post_mutation_session` giả lập **cả hai** hàm và soi tham số (`tenant_id`, `source_store is not None`, `definition` đi từ hàm 1 sang hàm 2) |

## 4. Shape khối `contract` (gửi model)

```json
"contract": {
  "ok": false,
  "blocking": [{"code": "GRAPH_INVALID", "where": "definition", "message": "…dependency cycle…"}],
  "counts": {"total": 1, "blocking": 1},
  "message_vi": "Cổng kích hoạt sẽ chặn bản nháp hiện tại: 1 vấn đề chặn (GRAPH_INVALID)."
}
```
`omitted: <n>` xuất hiện khi > 6 vấn đề chặn (cắt cho token budget nhưng **báo** số bị cắt — không im lặng).

## 5. Test (10, xanh) + đỏ-khi-gỡ

| Test | Ghim điều gì |
|---|---|
| `…hands_the_real_gate_block_to_the_model` | cổng **thật**: đồ thị có chu trình + `edit_skill_operations` commit ⇒ model nhận `GRAPH_INVALID` + `where` + message thật |
| `…clean_draft_reports_the_gate_as_not_blocking` | cổng thật, bản nháp lành ⇒ `ok: true`, `blocking: []` |
| `…gate_pair_on_the_post_mutation_session` | verdict đến từ **cặp hàm cổng**, trên session **sau** mutation (đọc lại store), gọi **1 lần** |
| `…gate_is_not_consulted_when_the_mutation_did_not_commit` | `SPEC_NOT_FOUND` ⇒ không có `contract`, **không** chạy cổng |
| `…gate_text_is_redacted_with_the_turn_map…` | §4: id 12 số trong `message`/`where` ⇒ `«CCCD_…»`, không lọt raw |
| `…platform_authored_code_and_sentence_are_never_rewritten…` | `code` + `message_vi` **không** qua redactor (xem §6) |
| `…gate_outage_fails_open_to_no_block…` | cổng lỗi ⇒ không có `contract` (không bịa `ok`), lượt vẫn `done`, mutation vẫn giữ |
| `…cross_tenant_session_yields_no_verdict` | đọc lại store có tenant-gate |
| `…shape_caps_the_blocking_list_and_reports_the_drop` | cap 6 + `omitted: 3` + counts vẫn là số **thật** |
| `…names_the_non_blocking_warning_count…` | `ok` kèm cảnh báo ⇒ câu VI nêu số cảnh báo |

**Đỏ-khi-gỡ (đã chạy, có bằng chứng):**
- gỡ 2 dòng wiring trong `execute_tool` ⇒ **5 failed, 5 passed** (đúng 5 test đi qua vòng lặp chat).
- gỡ vòng `red.redact_text` trong `attach_contract_feedback` ⇒ **1 failed** (test redaction).
- Cả hai lần đều đã `diff` xác nhận restore nguyên trạng (`RESTORED OK`).

## 6. Lỗi tìm được trong lúc làm + sửa ở đúng tầng (§13.3)

**Lỗi:** bản đầu redact **cả** `message_vi`. Redactor `_RE_INVOICE` (`redactor.py:203`) khớp mọi cụm `INV…` ⇒ `GRAPH_INVALID` biến thành `GRAPH_«INV_1»` — mã lỗi model phải hành động theo bị **hỏng**.
**Gốc:** trộn hai loại chuỗi vào một đường redact. Chuỗi do **cổng** viết (`message`/`where`) có nội dung phiên ⇒ phải redact; giá trị do **nền tảng** viết (`ok`, `counts`, `code`, và câu `message_vi` ghép từ code + số đếm) không có nội dung người dùng ⇒ redact chỉ làm hỏng (và với policy `mask_sample_values=True` thì `ok` — `bool` là `int` trong Python — cũng thành sentinel).
**Sửa (generic, không case riêng):** chia theo **tác giả chuỗi**, không theo từng mã lỗi. Chỉ `blocking[].message` + `where` qua redactor. Ghim bằng `…never_rewritten_by_the_redactor` (đỏ khi `message_vi`/`code` bị đưa qua redactor).

## 7. Exit gate — kết quả thật

| Gate | Kết quả |
|---|---|
| `pytest test_chat_worker_contract_feedback.py test_chat_worker_grounding.py test_chat_worker.py -q -n 2 -p no:logging` | **39 passed** (10 mới + 29 cũ), lần cuối `39 passed in 12.21s` |
| `wc -l services/runtime/ai/chat_worker_tools.py` | **499** ≤ 500 (không có dòng baseline ⇒ phải đạt budget ngay) |
| test đỏ-khi-gỡ | ✅ (§5) |
| `ruff check` 4 file | **All checks passed!** |
| `lint-guardrails.sh --staged` (4 file, chạy qua `GIT_INDEX_FILE` tạm ⇒ **không** đụng index thật) | **ALL CLEAN** — 0 BLOCKED, 0 WARNING |
| `secret-scan.sh` 4 file | `BLOCK=0 WARN=0 INFO=0 CLEAN` |
| Regression lân cận: `test_routes_teams_chat · test_chat_confirm_toctou · test_chat_stream_frames · test_contract_validator · test_intake_activate_gate · test_activate_flow` | **133 passed** |

## 8. ⚠️ Flake hạ tầng test **có sẵn** (KHÔNG do T-2) — cần 1 dòng ledger

Chạy gate 14+ lượt: **2 lượt** đỏ. Cả hai lần **cùng một lỗi**, và **không** phải assertion về `contract`:

```
psycopg.OperationalError: … FATAL: database "agentos_flip_gw1_5cf01b2b22" does not exist
  services/runtime/ai/chat_worker_tools.py:78  in _get_session      ← code CÓ SẴN
  services/api/teams_session_store.py:80       in _conn
```
Vỡ ở `_get_session` (dòng 78) — **trước** chỗ gọi của T-2 (dòng 469), trong `_chat_contract_feedback` chưa hề chạy.

**Gốc (đã chứng minh tất định, không phải suy đoán):** `conftest.pytest_sessionfinish` sweep theo pattern `agentos_flip_<worker>\_%` (`services/tests/conftest.py:249`) — pattern **không** gắn với phiên pytest nào, trong khi mọi phiên đều có worker tên `gw0`/`gw1`. Một phiên pytest **song song** (các agent DAG khác đang chạy suite của họ trên **cùng** container `agentos-test-pg`) sẽ drop clone per-test **của phiên khác** đang dùng.

Thí nghiệm chứng minh:
```
CREATE DATABASE agentos_flip_gw0_proofdead01;        # DB "của phiên khác"
pytest services/tests/test_chat_worker_grounding.py -n 2   # phiên hoàn toàn không liên quan
→ SELECT datname … = (trống)                          # đã bị drop
```
Docstring của conftest (dòng 236-237) khẳng định *"a concurrently-running suite is never disturbed"* — **sai** khi có 2 phiên song song. Lúc chạy gate đã xác nhận có phiên pytest khác đang chạy (`ps aux | grep pytest` → `test_sessions_capture_owner.py`; có `/private/tmp/wt-t5b` của agent khác) và 17 DB `agentos_flip%` sống.

**Vì sao rơi đúng test mới:** T-2 thêm vài lần đọc DB **sau** commit (đọc lại session + chạy cổng — đúng hành vi production bắt buộc), nên cửa sổ "clone tồn tại nhưng không có connection" rộng hơn một chút ⇒ dễ trúng race có sẵn hơn. Hành vi production không sai; harness mới là chỗ sai.

**Không tự sửa** (ngoài scope + `services/tests/conftest.py` không nằm trong FILES TO WRITE của T-2, và sửa vào file dùng chung lúc các agent khác đang chạy là nguy cơ write-conflict §2). Đề nghị orchestrator ghi ledger:

```
| TD-xxxx | 2026-10-18 | P2 | test | T-2 v3-stage3-unblock | conftest.pytest_sessionfinish sweep `agentos_flip_<worker>\_%` không gắn phiên ⇒ phiên pytest song song drop clone per-test của phiên khác → OperationalError "database … does not exist" (lặp 2/14 lượt). Docstring dòng 236 khẳng định ngược. | Gắn PID/UUID phiên vào tên clone + pattern sweep (vd `agentos_flip_<worker>_<sessionid>_%`), hoặc chỉ sweep DB cũ hơn thời điểm phiên bắt đầu | Open |
```

## 9. Autonomous decisions (ghi để §Design chép lại)

1. **Chỉ gắn `contract` khi mutation ĐÃ commit** (`not is_error and mutation_receipt`). Tool lỗi giữ nguyên hợp đồng lỗi của nó (`error` + `message_vi`) — thêm verdict vào một lượt đã thất bại chỉ gây nhiễu và tốn một lượt chạy cổng. Có test ghim (`…not_consulted_when_the_mutation_did_not_commit`).
2. **Fail-open về KHÔNG có verdict**, không bao giờ về `ok` dễ dãi: cổng không dựng được verdict (store/import lỗi) ⇒ bỏ hẳn khối `contract`, giữ đúng hành vi cũ. Prompt dạy model: thiếu khối `contract` ≠ đã đạt.
3. **Không truyền `source_store=None` khi cửa `app.get_store()` lỗi** — một verdict thiếu `coverage_policy_issues`/`bind_recording_context` sẽ **dễ dãi hơn** cổng thật (đúng kiểu drift spec cấm) ⇒ thà không có verdict.
4. **Cap 6 vấn đề chặn + `omitted`** cho token budget; `counts` luôn là số thật.
5. **`message_vi` tả, không ra lệnh** (cổng nói *điều gì đang chặn*); phần "phải làm gì" nằm ở system prompt — `tool_result` là **dữ liệu**, không phải chỉ dẫn (§4 / G6 prompt-injection).
6. **Không thêm metric Prometheus** cho đường fail-open: `services/runtime/ai/metrics.py` không nằm trong FILES TO WRITE của T-2. Hiện dùng `logger.warning(..., exc_info=True)`. Nếu muốn series `agentos_chat_contract_feedback_unavailable_total` → task riêng.

## 10. Còn lại cho stage sau (không thuộc T-2)

- **E2E thật** (§1 bước 7): lane `teach` 5 lượt O-1 qua `https://agentos.test:8443` với model thật — chạy ở stage E2E sau khi `deploy-fast.sh`. T-2 chưa deploy (theo yêu cầu "KHÔNG deploy").
- Chưa chạy `services/ui-v2` test (không đụng FE).
- T-1 (O-1a) độc lập: ground điều kiện + ngưỡng có cấu trúc. T-2 không đụng `_synth_params.py`/`team_compose.py`.
