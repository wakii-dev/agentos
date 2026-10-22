# teach-recorded-workflow-e2e — DONE (tổng kết cho B)

> Spec: `docs/specs/teach-recorded-workflow-e2e.html` (B duyệt 2026-10-21) · Owner KhoiPD@fpt.com · 2026-10-22
> Nhánh `feat/v3-teach-recorded-workflow` → MR vào `ci`: **https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos/-/merge_requests/22** (mở, KHÔNG merge — AD-2)
> Commit trên `origin/ci..HEAD`: 19 (stage 0–3 · golden vòng 1–6 · review Pass 1–3 · held-out · F*/G* · 3 merge: MCP `2d04f15`, `origin/ci` `d339ccd` + `cfab45b`).
> Lần đo cuối sau Pass 3: `teach-recorded-workflow-e2e-final-measure-5.md` (agent khác ghi; điền số vào bảng §3 khi có).

## 1. Scope R-1…R-20 (nguồn: review.md Pass 3 §4 + handoff stage; code là nguồn sự thật)

| R | Nội dung | Trạng thái | Bằng chứng (code · test · lane) |
|---|---|---|---|
| R-1 | Hai cửa, một phiên dạy | ✅ | `routes_teach_events.py` seq + Last-Event-ID + owner 404; `useTeachEvents` → `teachReducer` (INV-1, `teachInv1.test.ts`); Cowork mở theo id/deep link; lane teach_recorded. Gap P3 REV3-11 (câu hỏi ở Cowork) |
| R-2 | Composer dạy trọn DAG, golden ≥ 0.9 | ❌ | Golden strict 0.70 / held-out 0.64 (MEAS4) < 0.9; guard surface `run_summary` + `test_guard_surfaces.py` ✅. TD-1424, OQ-11 |
| R-3 | Danh sách bước ghi | ✅ | Một `StepEditorTable` hai host; `devices/step_noise.py`; `recording_invalid` khi xoá điểm gửi |
| R-4 | Đọc/ghi + điểm gửi | ✅ | `StepTeachCells.tsx`, `write_commit_point`, `mcp_gate.py` |
| R-5 | Tham số có kiểu | ✅ | `recording_params` facade + `recording_param_checks`; đồng hồ tham số đóng băng (AD-PB-1); form chạy có kiểu |
| R-6 | Chạy thử trên máy | ✅ (unit + host giả) | `edge_test_replays` không tạo run; diff + ảnh; host `test_replay.rs`. Chrome thật + extension chưa E2E (TD-0973) |
| R-7 | Map fan-out generic | ✅ | `map_step.py`, `PartsMissing`, fixture kho generic; lane generic 55/55. REV3-8 (P2, TD-1429) |
| R-8 | Người tự đăng nhập, không lưu mật khẩu | ✅ | `account_checks` → `account_mismatch`; lane Z-scan secret = 0 |
| R-9 | Quy tắc bằng chat | ✅ | `teach_rule_check.py`/`teach_rule_tool.py`, compile-or-ask (AD-PI-2/REV2-1), câu hỏi tới người dùng (REV3-3). REV3-7 (P2) |
| R-10 | Chạy khô + cổng | ✅ | `trial_device_evidence.py` wired `trial_runner.py`; `teachDeviceGate.test.ts` |
| R-11 | Skill + workflow có phiên bản | ✅ | Lưu bước = phiên bản mới; fork bản ghi đóng băng (AD-PB-2); cổng pin |
| R-12 | Lịch là dữ liệu | ✅ có gap | `_schedule_preview.py` + `SchedulePicker`; audit sửa lịch; gap MAP-17, REV2-3 (ledger) |
| R-13 | Kiểm phiên trước giờ bắn | ✅ | `session_probe.create_probes`, `devices_gc` sweep, `login_timeout` (`test_teach_rec_probe.py`); DEV-9 = AD-PE-1 (OQ-12) |
| R-14 | Kết quả lượt chạy | ✅ | Số tất định + verifier + `check_output` fail-closed (`chk_run_summaries_narrative_held`) |
| R-15 | FPT Chat gửi thật | ✅ (stub trên kind) | `notify_send` (TD-0662 đóng), owner mặc định, extras L3, chính sách miền (OQ-14); token CI thật = T-15 |
| R-16 | Lượt chạy sống ở hai cửa | ✅ | `run_frames.py`, `run_stream_events` bền (AD-PC-2/4); MEAS4 lane 6/6 |
| R-17 | Không per-case | ✅ | grep không `tax|hoadon|reconciliation` trong tên production; lane generic (miền kho) 55/55 |
| R-18 | Quan sát được | ✅ | `agentos_notify_send_total`, `agentos_fptchat_*`, `agentos_run_summary_total`, `agentos_teach_events_subscribers`, counter probe/test-replay/map |
| R-19 | Outcome (T-real) | ❌ | Chờ B — T-15 |
| R-20 | Hồ sơ trình duyệt | ✅ có gap | `profile_key` sha256 theo lineage (AD-PI-1), `profile_missing`, thư mục 0700, `profile_unavailable` không fallback; xoá hồ sơ tự động chưa có (TD-0907, TD-0982) |

Tasks: T-0 🟡 · T-1…T-11 ✅ · T-12 ❌ · T-13 ✅ · T-14 ✅ · T-15 ❌ chờ B · T-16 🔄 MR mở.

## 2. Lane trên kind (qua ingress `https://agentos.test:8443`) — lần đo MEAS4

| Lane | Kết quả |
|---|---|
| teach_recorded | 55/55 PASS |
| teach_recorded_generic | 55/55 PASS |
| mcp_onboarding | 50/50 PASS |
| device_recon | 26/26 PASS |
| device2 | 60/60 PASS |
| device1 | 48/48 PASS |

Sau Pass 3: xem `final-measure-5`.

## 3. Golden / held-out (strict / lenient, ngưỡng strict ≥ 0.9)

| Lượt (commit) | Golden 23 ca | Held-out 22 ca |
|---|---|---|
| S3-L (trước sửa) | 0.0435 / 0.5726 | — |
| Vòng 1 S3-M (`6e985f6`) | 0.6957 / 0.9225 | — |
| Vòng 2 (`0cf9f65`) | 0.5652 / 0.8907 | — |
| Vòng 3 (`3b9f2d4`) | 0.6522 / 0.9142 | — |
| Vòng 5 g1 / g2 (`08c1376`) | 0.6087 / 0.8709 · 0.7826 / 0.9253 | — |
| Vòng 6 final (`896a3c3`) | mean 0.674 / 0.902 | — |
| MEAS2 sau Pass 1–2 (`b51d655`) | 0.3478 / 0.7452 | 0.2273 / 0.7177 |
| MEAS3 F* (`a7beeea`) | 0.5217 / 0.8630 | 0.5909 / 0.8779 |
| MEAS4 G* (`f23b398`) | **0.6957 / 0.9078** | **0.6364 / 0.9026** |
| MEAS5 Pass 3 + REV3-7 | 0.6957 | 0.6818 |

Nhóm lỗi lớn nhất còn lại: bước `clean` không được compose (11 ca, TD-1424).

## 4. Review
3 pass (`teach-recorded-workflow-e2e-review.md`): Pass 1 0 P0 · 16 P1 · 34 P2 · 37 P3 → vá PA–PE + PI; Pass 2 REV2-1/2 (P1) sửa; Pass 3 REV3-1…6 sửa.
**Hiện 0 P0, 0 P1 mở.** Pass 3: PG 1205 passed / 0 failed, ui-v2 vitest 1208, guardrails 0 BLOCK, secret-scan BLOCK 0.

## 5. Nợ kỹ thuật (`docs/techdebt/TECHDEBT.md`)
Dòng của spec này: TD-0662 (đóng trong code) + **TD-0900…TD-1432** (~134 dòng). Mở: P1 ×2 Open + 2 In-progress, P2 ×33, P3 ×82.
- P1 Open: **TD-1424** golden 0.70 / held-out 0.64 < 0.9 · **TD-1407** template PG `:5434` dùng chung giữa worktree (đỏ chéo).
- P1 In-progress: TD-1409 (A2 hỏi tới khi model điền slot schema), TD-1418 (lane generic T-1).
- P2 đáng chú ý: TD-0907/TD-0982 (xoá hồ sơ cách ly), TD-0908 (reaper 4 h đánh fail run đang chờ đăng nhập), TD-0918 (purge teach-events chưa có lịch),
  TD-0921 (Windows chưa có hồ sơ cách ly), TD-0950 (activation lỗi để lại workflow `draft` + lịch Temporal), TD-0962 (lịch ghi thiếu `tenant_id`),
  TD-0975 (compiler quy tắc thiếu normalize/sort/flag…), TD-0977 (golden không còn held out — đã thêm held-out), TD-0981 (overlap SKIP vô hiệu), TD-1426 (CHECK tenant_id bảng mới), TD-1429.

## 6. B cần làm
1. **T-0:** gửi file mẫu đã khử (3 file e-invoice + 1 BI) + buổi lấy quy tắc ⇒ thay fixture tổng hợp `services/tests/fixtures/teach_recorded/**`.
2. **T-15 (T-real trên CI):** dạy bằng chat ở Portal + Cowork trên `https://ci-agentos.frt.vn`, kích hoạt lịch, ≥ 1 lần phiên hết hạn ⇒ báo ⇒ đăng nhập ⇒ chạy tiếp ⇒ kết quả + FPT Chat thật (kiểm token bot, OQ-9); ghi biên bản.
3. **Trả lời OQ:** OQ-8 (policy force-install / Chrome for Testing — cần IT), OQ-9, OQ-10, **OQ-11** (chấp nhận golden < 0.9 là gap hay làm tiếp), **OQ-12** (probe đa máy), **OQ-13** (CMP-9 / AD-PA-1 mô tả trường schema), **OQ-14** (miền người nhận mặc định).
4. **Ký các AD:** AD-PA-1, AD-PA-2, AD-PI-1 (lineage = phiên dạy), AD-PI-2 + AD-REV2-1 (filter phải nêu chiều), AD-PE-1.
5. Review + merge MR https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos/-/merge_requests/22 khi hài lòng (CI opt-in `RUN_CI=true` nếu cần).
