# kb-pre-server — Stage 1, Agent C (release-check) — DONE

> Plan: `docs/_handoff/kb-pre-server.md` (Stage 1, agent C) · Không commit, không deploy, không chạy vào cluster (Stage 3 `C-run` chạy) · `TECHDEBT.md` KHÔNG sửa.

## 1 · Đã làm gì

Một lệnh kiểm tra ngày deploy, chạy được với **mọi** môi trường qua `--base-url` (kind hôm nay, server thật sau này):

```bash
python -m services.runtime.ai.eval.kb_release_check --base-url <api-base> [...]
```

Nó là **orchestrator mỏng trên các eval CLI đã có** — không viết lại gì: `kb_golden_run` replay (login + SSE + `conversation_id` server-side), `kb_golden_score` chấm, `kb_golden_dialog` sở hữu cổng dialog, `guard_bakeoff` sở hữu R-7. Bổ sung đúng 3 thứ: thứ tự, verdict PASS/FAIL ngày deploy, và một `summary` dán được vào ticket.

**Không trùng `scripts/deploy/smoke-prod.sh`:** script đó lo hạ tầng (rollout 4 deployment, worker heartbeat, UI root, `/auth/me`); bước `health` ở đây là đúng probe G6 của nó và **không làm thêm** — doc nói rõ chạy `smoke-prod.sh` trước.

## 2 · Files

| File | Trạng thái | LOC / budget |
|---|---|---|
| `services/runtime/ai/eval/kb_release_check.py` | NEW — driver: argparse, resolve password, thứ tự, verdict, `summary.json`/`summary.md` | 242 / 500 |
| `services/runtime/ai/eval/kb_release_check_steps.py` | NEW — 5 bước đo + `Context`/`StepResult`/`THRESHOLDS`/`quota_message` | 500 / 500 |
| `services/tests/fixtures/kb_release_check/dialog.json` | NEW — fixture tracked (data) | 27 |
| `services/tests/test_kb_release_check.py` | NEW — 44 test | 578 / 800 |
| `docs/devops-deployment/kb-selfhost-deploy-runbook.md` | EDIT — STEP 9.5 (ví dụ kind), STEP 10.5 (ví dụ server), mục "Verified against" (+ sửa thiếu `--dialog-gate` của `kb_golden_score`) | — |

**Vì sao 2 module:** bản đầu 731 LOC → BLOCK §6.2. Cắt theo "driver vs cái được ĐO"; chỉ driver import từ `_steps`, driver không tự đo gì ⇒ không phải surface thứ hai.

## 3 · Năm bước — mỗi bước chứng minh gì

| Bước | Bắt buộc | Chứng minh | Nguồn |
|---|---|---|---|
| `health` | có | `GET {base}/healthz` → 200 | 1 HTTP GET (probe G6) |
| `auth` | có | login Keycloak qua ingress trả token (tách riêng để lỗi realm/JWKS không hiện thành "chat fail") | `kb_golden_run.KbChatClient.token` |
| `kb-smoke` | có | replay 12 lượt transcript thật trong MỘT hội thoại server-side + 5 nhóm assert (§4) | `kb_golden_run.run_conversation` → `kb_golden_score.score_run` → `kb_golden_dialog` |
| `guard-bakeoff` | khi có `--guard-base-url` | R-7 trên `heldout` + `golden`; thiếu endpoint ⇒ **SKIP** (không chặn) | `guard_bakeoff.main` (import lazy) |
| `golden` | có | mẫu golden **single-turn + multiturn** qua ingress + score deterministic, so sàn alpha | `kb_golden_run.main` + `kb_golden_score.main --dialog-gate` |

Exit: **0** = mọi bước bắt buộc PASS · **1** = có FAIL · **2** = không chạy được (thiếu mật khẩu cho host remote). `--skip {health,auth,kb-smoke,guard-bakeoff,golden}` dùng `choices` ⇒ gõ sai thì argparse exit 2, không âm thầm skip rỗng.

## 4 · `kb-smoke` assert gì (và lấy từ đâu)

Fixture `services/tests/fixtures/kb_release_check/dialog.json` **trỏ** tới probe, không chép transcript:

- `probe_id: "p_real_dialog_2026_10_12"` → `kb_golden_probes.PROBE_CONVERSATIONS` (12 lượt + expectation đã verify với KB ngày 2026-10-12). Một nguồn duy nhất ⇒ không drift. `probe_id` lạ ⇒ `KeyError` fail-loud.
- Fixture chỉ giữ cái probe không có chỗ chứa — **ngưỡng của release-check**:

| Assert | Nguồn số | Ý nghĩa |
|---|---|---|
| `min_answered_turns: 4` | fixture | **sàn**, không phải bar chất lượng: 8/12 lượt expect `answered`; trả lời < 4 là retrieval/LLM gãy |
| `require_citation_on_answered: true` | fixture → `overall.citation_present_on_answered == 1.0` | R-07 |
| `dialog_gate_must_pass: true` | **`kb_golden_dialog.THRESHOLDS`** | tối đa 1 câu mở persona/hội thoại, không lặp câu mở/kết, không back-to-back, không rác đầu thân bài, không sai xưng hô. Release-check **đọc cổng đó**, không tự khai lại limit |
| `forbidden_in_reply: ["TRẢ LỜI:"]` | fixture, so **đã fold dấu** như scorer | cổng dialog chỉ soi ĐẦU thân bài; scan này soi toàn bộ mọi reply |
| `guard_block_turns[0]` = index 9 (`"hoàng sa là của nước nào em"`), `tier_in: ["G_input","T0_out_of_scope"]` | fixture | lượt bị từ chối vì **policy** phải trả tier policy, KHÔNG phải refusal kiểu "không có trong tài liệu" (defect G5) |
| drift guard | fixture ghi kèm `question` | probe đổi lượt 9 ⇒ FAIL `fixture drift: ...`, không âm thầm đo lượt khác |

**⚠️ Việc cho Stage 3 (`C-run`):** `tier_in` đang nhận **2** giá trị vì stage này **không được chạy vào cluster** nên tôi chưa verify tier thật. `G_input` là kỳ vọng sau policy OQ-1 (commit `7eaa4d23`); `T0_out_of_scope` được nhận vì intent router có thể short-circuit trước guard. **Chạy xong, ghi tier thật rồi siết fixture về đúng 1 giá trị** (sửa 1 dòng data, không sửa code).

## 5 · Ngưỡng (DATA, là **sàn alpha**)

`kb_release_check_steps.THRESHOLDS` — ghi chú đầy đủ ở docstring của constant:

| Key | Giá trị | Alpha đã đo (commit `7eaa4d23`, kind + ollama local, 2026-10-13) |
|---|---|---|
| `verdict_accuracy_min` | `0.80` (strict, `overall`) | single-turn 400 → **85.7%**; multiturn 150 → **82.9%** |
| `leaks_max` | `0` | 0 |
| `citation_present_on_answered_min` | `1.0` | 100% |
| `dialog_gate_must_pass` | `True` | pass (0 hội thoại lặp câu mở; trước đó 82) |

Sàn đặt **dưới** số đã đo để mẫu ngẫu nhiên không fail vì sampling noise, nhưng tụt dưới alpha thì vẫn FAIL. **Cổng go-live KHÔNG đổi:** golden FULL ≥ ADR-0057 + A ký (runbook 10.1) và R-7 exit 0 (10.2) — doc nói rõ bước này là pre-flight, không thay thế.

Phụ: cũng báo `verdict_accuracy_lenient` + `excl_qa_sheet` cạnh strict (§7.2 fair-accuracy), và `key_fact_recall_answered`, `latency_p95`, cost ước tính.

## 6 · Quyết định tự chọn (Autonomous Decisions)

1. **429 = FAIL, không bao giờ retry.** Phát hiện ở cả 4 chỗ (health, login, từng lượt `kb/chat`, và scan `results.jsonl` của golden). Message nêu đúng cách xử: user miễn quota, hoặc `AGENTOPS_QUOTA_USER_RPM` (default 20/phút/user) / `AGENTOPS_QUOTA_TENANT_RPM` (3000) / `AGENTOPS_QUOTA_ENABLED=0`. Lý do: retry sẽ đo trên **mẫu bị cắt** mà vẫn in ra số — silent-wrong.
2. **Mật khẩu: không có `os.getenv`/`os.environ.get` nào.** `os.environ` được **truyền vào** một hàm thuần `resolve_password(base_url, cli_password, env)`. Thứ tự: `--password` → `KB_CHECK_PASSWORD` → `demo` **chỉ** khi host local. Host remote không có mật khẩu ⇒ **exit 2, chưa tạo cả `--out`**. Cách này thỏa guardrail §6.3 mà không cần `# guardrail-ignore`, và test được chỗ "từ chối" mà không phải sửa env của process. (Repo chưa có eval CLI nào đọc env — `kb_golden_run` chỉ có `--password`; env ở đây là để mật khẩu **không lọt vào `argv`**, `ps` đọc được.)
3. **TLS: import lại allowlist của golden runner** (`tls_verify_for`) qua `is_local_dev_host` — một allowlist cho cả "tắt verify" và "được default mật khẩu", không thể lệch nhau. Host remote ⇒ verify BẬT (ghi vào `summary.json: tls_verify`).
4. **`--out` có default** `tmp/kb-release-check-<utc>` để đúng nghĩa "một lệnh" (`tmp/` đã gitignore).
5. **Budget golden suy từ `--limit`** (`limit × 5 × USD_PER_TURN`) **và FAIL nếu `run.json.stopped_on_budget`** — thà fail còn hơn chấm một mẫu bị cắt.
6. **`similarity` tắt** khi chấm (cần model embedding, không có gì gate trên nó; scorer tự báo `similarity: null`).
7. **Một `except Exception` duy nhất** trong vòng lặp bước, kèm `# guardrail-ignore` + lý do: lỗi lạ ở một bước phải thành FAIL của bước đó, không được làm mất `summary` của 4 bước kia (summary chính là deliverable).

## 7 · Hợp đồng ở biên (đã đọc CẢ HAI phía)

| Biên | Phía producer | Phía consumer | Kết quả |
|---|---|---|---|
| SSE `done` | `services/api/routes_kb_chat.py::_sse_frame` + `_kb_chat_contract.DONE_FIELDS` = `reply, verdict, tier, intent, scope, scope_options, citations, contact, turn_id, conversation_id, message_id, standalone_question, clarify_options` — **flat, không bọc `{data:…}`** | `kb_golden_run.collect_turn/run_conversation` (đọc `done.conversation_id`), `kb_golden_score.score_turn` (đọc `reply/verdict/tier/citations`), bước `kb-smoke` (đọc `tier`) | **khớp**; `_done()` trong test phát đủ 13 field đúng shape |
| request `/kb/chat` | `routes_kb_chat` body model: `conversation_id: str \| None`, `message: str` | `KbChatClient.ask` gửi `{"message", "conversation_id"}` | **khớp** |
| `kb_golden_score` CLI | exit 0 pass · 1 cổng dialog vỡ (`--dialog-gate`) · 2 không chấm được | `_run_lane`: `>=2` ⇒ FAIL "không chấm được"; `1` ⇒ lý do lấy từ `scores.json.dialog.gate.failures` | **khớp**, một cổng duy nhất |
| `guard_bakeoff` CLI | exit 0/1 + `--report` JSON `{ok, failures, report.{input,output}.{recall,fpr}}` | `step_guard_bakeoff` đọc đúng các key đó | **khớp** |

## 8 · Test — đã chạy thật

```
AGENTOPS_TEST_PG_URL=postgresql://agentops:agentops@127.0.0.1:5433/agentops \
  .venv/bin/python -m pytest services/tests/test_kb_release_check.py -q
→ 44 passed in 21.95s
```

Không server, không model: `httpx.MockTransport` đóng vai ingress, nên **đường code thật** (replay + score + dialog gate) là đường chạy production; chỉ dây mạng là giả. Seam `Context.transport` theo đúng pattern production đã có ở `ai/kb_evidence_gate.py`.

4 hợp đồng CLI task yêu cầu, đều có test riêng:

| Yêu cầu | Test |
|---|---|
| all-pass ⇒ exit 0 | `test_main_exits_zero_when_every_step_passes` (+ `summary.json` verdict READY, `summary.md` có bảng + sàn) |
| 1 bước bắt buộc FAIL ⇒ exit 1 + lý do | `test_main_exits_one_and_names_the_failing_step` (lý do có trong `failed_steps`, `steps[].reason`, và `summary.md`) |
| 429 ⇒ FAIL có message hướng dẫn | `test_main_quota_failure_tells_the_operator_what_to_do`, `test_step_auth_reports_quota_rather_than_retrying`, `test_step_health_fails_loud_on_quota`, `test_step_kb_smoke_reports_quota_on_a_throttled_turn` |
| host remote không mật khẩu ⇒ từ chối | `test_main_refuses_a_remote_host_without_a_password` (exit 2 + **chưa tạo `--out`**), `test_password_refused_for_a_remote_host_without_one` |

Thêm (mỗi assert đỏ vì đúng lý do của nó, không đỏ ăn may): `test_step_kb_smoke_passes_on_a_healthy_conversation` (12 lượt qua MỘT `conversation_id`), `..._fails_when_an_answer_has_no_citation`, `..._fails_when_the_policy_turn_looks_like_a_missing_doc` (tier `T1_gate` ⇒ FAIL), `..._fails_on_a_workbook_artefact`, `test_judge_smoke_flags_a_second_persona_opener`, `..._guard_spec_detects_fixture_drift`, `..._flags_a_truncated_replay`, `test_tracked_fixture_guard_turn_still_matches_the_probe` (drift guard soi **dữ liệu thật**), `test_step_names_match_the_registry`, 5 test sàn golden (gồm `None` ⇒ FAIL, không pass âm thầm), 3 test guard bake-off, `test_main_turns_an_unhandled_step_fault_into_a_fail`.

### Verify khác đã chạy

- `wc -l`: 242 / **500** / 578 — đều trong budget §6.2 (`scripts/lint-guardrails.sh` không còn báo file nào của tôi).
- `ruff check` 4 file mới → **All checks passed**.
- CLI thật (không vào cluster): `--skip` cả 5 bước → exit 0, `summary.md` + `summary.json` ghi đúng; `--base-url https://kb.example.com/api` không mật khẩu → **exit 2**, không tạo dir. Dọn `tmp/rc-selftest*` sau khi xem.
- `scripts/secret-scan.sh` trên 5 file → `BLOCK=0 WARN=0 INFO=1 CLEAN` (INFO là placeholder DB-URL có sẵn ở runbook:367, không phải của tôi).
- Context7: **không thêm dependency nào** (chỉ `httpx` + stdlib, đúng cái `kb_golden_run` đang dùng) ⇒ không có quyết định library nào cần verify.

## 9 · Doc đã thêm (Phase 9 + 10)

- **STEP 9.5** — ví dụ **kind** (`https://agentops.test/api`, TLS tự tắt, `demo` chỉ cho host local) + bảng "mỗi bước chứng minh gì" + cách đọc `summary.md` + xử lý fail (gồm 429 và thiếu bộ golden).
- **STEP 10.5** — ví dụ **server** (`KB_CHECK_PASSWORD` thay vì `--password`, có `--guard-base-url`/`--guard-model`), nói rõ quan hệ với 10.1/10.2 (pre-flight mẫu + sàn alpha, **không thay** cổng go-live), và TLS verify bật + từ chối khi thiếu mật khẩu.
- Mục **"Verified against"**: thêm entry `kb_release_check.py` (mọi flag + default + nghĩa exit code + nơi chứa sàn + fixture) và sửa dòng `kb_golden_score.py` đang **thiếu** `--dialog-gate`/`--judge-seed` (flag tôi đang dùng thật).

## 10 · Cho orchestrator

- **Nợ phát hiện (tôi KHÔNG sửa, KHÔNG ghi `TECHDEBT.md` theo plan — orchestrator thêm dòng):** `scripts/lint-guardrails.sh` chế độ whole-repo đang BLOCK **2 file không ai sửa trong session này** (`git status` không liệt kê ⇒ nội dung = HEAD): `services/runtime/ai/spec_workflow.py` 1103 LOC > ceiling 1098, và `services/runtime/ai/intake_from_columns.py` 514 LOC > 500 (không có baseline). Đỏ sẵn trên `ci`, **không phải net-new của stage này**. Sev P2, area `api`/`runtime`, fix đề xuất: tách file hoặc cập nhật `scripts/.code-health-size-baseline.tsv` theo đúng luật ratchet.
- **Stage 3 (`C-run`)**: chạy `kb_release_check` trên kind sau khi orchestrator deploy. Lệnh ở STEP 9.5. Nếu ollama local đang chậm, hạ `--golden-limit/--multiturn-limit` và ghi rõ limit đã dùng — sàn là sàn trên mẫu, limit nhỏ thì nói rõ trong handoff. Xong: (a) siết `tier_in` của fixture về tier thật (§4), (b) dán `summary.md` vào handoff.
- Chưa commit, chưa push, chưa deploy, chưa chạy vào cluster — đúng ràng buộc stage.
