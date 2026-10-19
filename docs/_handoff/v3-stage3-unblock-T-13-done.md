# v3-stage3-unblock · T-13 (O-8) — done

> Spec: `docs/specs/v3-stage3-unblock.html` §Requirements **O-8**, §Tasks **T-13** (B duyệt 2026-10-18, câu 8 = B ⇒ làm **cả hai** việc).
> Nguồn đọc trước khi code: `docs/_handoff/v3-stage2-review-cowork.md` **F-6** (ledger TD-0515) · `v3-stage2-review-device.md` (**P2-4** presence fail-closed + câu hỏi mở 1) · ADR-0066 §4–§5 (`docs/roadmap/decisions/0066-device-link-edge-gateway-pairing-clean-room.md`).
> **KHÔNG commit, KHÔNG push, KHÔNG deploy.** E2E chưa chạy trên cụm — Stage 4 (T-9) chạy.

---

## 1. Nghĩa `ack` MỚI (hợp đồng đã đổi mô tả, không đổi shape)

`contracts/schemas/edge-frame.schema.json` → `EdgeFrameAck.description` (**chỉ description**; `required`/`properties`/`additionalProperties` không đổi ⇒ không phải breaking change cho bất kỳ phía nào).

Trước: *“Either side confirming it durably took a sequence.”* — đúng chữ, sai thực tế: host ack một frame chỉ nằm trong RAM.

Nay nói rõ **ack là lời hứa về ĐĨA, không phải về bộ nhớ**:

1. Bên gửi chỉ được `ack` khi frame **sống qua được việc tiến trình của chính nó chết** — job + mốc seq đã ghi và `fsync` vào nhật ký (`apps/cowork/src-tauri/src/journal.rs`, thứ tự do `supervisor::take_durably_then_ack` giữ).
2. Ack một frame chỉ-trong-RAM = **trao đi bản sao duy nhất của phía kia**: server retire outbox entry, không ai báo kết quả, run treo tới `timeout_at`.
3. Máy **không ghi được** job ⇒ **KHÔNG ack**; báo job `failed` kèm lý do để run kết thúc có nguyên nhân.
4. Mở lại app ⇒ gửi **báo cáo cuối** cho mọi job nhật ký còn nợ (`error = "host_restarted"`); mốc seq bền vững là thứ chặn xử lại frame đã xử.

**Phía gateway: KHÔNG phải sửa.** Đã đọc `services/edge-gateway/src/channel.rs::handle_frame` — `EdgeFrame::Ack(_) => Ok(None)`: gateway **không** retire gì khi nhận ack; outbox entry được retire ở **core** lúc `lease` (`services/runtime/devices/jobs.py::lease_next` → `status='leased'`). Nên F-6 mô tả hệ quả đúng (job treo tới `timeout_at`) nhưng cơ chế là *lease*, không phải *ack*. ⇒ `services/edge-gateway/src/**` **không đổi một dòng nào** (`git diff services/edge-gateway/src/` rỗng); chỉ thêm test vào `tests/`.

---

## 2. Định dạng nhật ký (journal)

```text
<app data dir>/edge-journal/<device_id>/
  ├── seq.json            {"last_in": 42}
  └── jobs/
      └── ej_9f1c2d3e4a5b.json   {seq, job_id, run_id, step_id, kind, timeout_at}
```

| Quyết định | Lý do (ghi tại chỗ trong module doc) |
|---|---|
| **KHÔNG ghi `payload`** | `payload.upload.url` là **presigned URL = capability**; nhật ký là tệp thường trên laptop. Chỉ giữ đúng những field một **báo cáo terminal** cần (`job_id/run_id/step_id` server match, `kind` + `timeout_at` là required của `EdgeJob`). Test ghim: `the_journal_never_holds_the_presigned_url_or_anything_else_from_the_payload` (assert file không chứa `X-Amz-Signature`, `hoadondientu`, `navigate`, `upload`). → thoả yêu cầu “không ghi secret/credential vào nhật ký job”. |
| **Một thư mục / `device_id`** | Máy unlink rồi enrol lại có `device_id` mới ⇒ nhật ký mới, rỗng. Không có luật này thì mốc seq của lần đăng ký **cũ** (vd 42) làm mọi frame của lần mới (gateway đếm lại từ 1) trông như duplicate ⇒ laptop im lặng không làm gì. Test: `two_registrations_of_one_machine_do_not_share_a_journal`. |
| **`device_id` được sanitize trước khi thành path segment** | Giá trị đến từ server. `journal::safe_segment` chỉ nhận `[A-Za-z0-9_-]`, 1..=64 — **chặt hơn** `http::safe_id` (cái đó cho `.`/`:` vì gác URL; ở đây `:` là alternate data stream trên Windows, `.` đầu tên là file ẩn). Test: `an_id_that_would_escape_the_journal_directory_is_refused` (`../../etc`, `dev/7c4ab9e1`, `C:dev`, `.hidden`, rỗng, quá dài). |
| **Xoá entry, không gắn cờ `reported`** | Entry tồn tại **đúng khoảng thời gian máy còn nợ server một báo cáo** ⇒ thư mục không phình, `unfinished()` không cần lọc. |
| **KHÔNG persist `last_out`** | Server quyết điểm resume chiều ra qua `hello.resume_from` (gateway gửi `0`), nên nhớ `last_out` là nhớ một giá trị không ai đọc. |
| **Ghi atomic** | temp cùng thư mục → `write_all` → **`sync_all` (fsync dữ liệu) → `rename`** → fsync thư mục (chỉ unix; Windows không mở được dir như file, rename đã được FS journal). `fs::rename` ghi đè đích trên cả Windows. Crash ⇒ hoặc file cũ hoặc file mới, **không bao giờ** nửa vời. Test: `an_atomic_write_replaces_the_previous_contents_and_leaves_no_temp_file`, `a_half_written_entry_is_never_read_as_a_job`. |
| **Thư mục 0700 (unix)** | Entry nêu run/step máy này đang làm — không phải việc của account khác trên máy dùng chung. Theo đúng khuôn `native::prepare_socket_dir`. Mode được áp lại ở **mọi lần ghi** (`prepare()` gọi từ `open` **và** `take_job`/`take_seq`), không chỉ lúc `open`: `forget()` (revoke) xoá cả thư mục, và `write_atomic` sẽ tạo lại nó với quyền mặc định. Test: `the_journal_directory_is_owner_only_even_after_it_has_been_wiped` (gỡ `prepare()` khỏi đường ghi ⇒ **FAILED**, `left: 493 (0o755)` vs `right: 448 (0o700)`). |

**Thứ tự ghi trong `take_job` là chịu lực:** job **trước**, mốc seq **sau**. Crash ở giữa ⇒ job có trên đĩa, mốc chưa nhích ⇒ gateway replay, host nhận ra entry theo `job_id` và ghi đè idempotent. Thứ tự ngược lại để lại mốc “đã xử” cho một job **chưa bao giờ** được ghi ⇒ frame bị drop như duplicate và không ai báo kết quả.

---

## 3. Hành vi khôi phục (mở lại app)

`supervisor::attach_once` → sau `hello` + apply pack, **trước khi nhận việc mới**:

```
journal.unfinished()  →  jobs::aborted(job, HOST_RESTARTED)  →  edge::job_frame  →  journal.job_reported()
```

- **`failed` + `error="host_restarted"`, KHÔNG phải `degraded`.** Lý do ghi tại `jobs::HOST_RESTARTED`: `degraded` nghĩa là “người xử được rồi bấm retry”, và server chỉ requeue các lý do nó liệt kê (`devices/jobs.py::RESOLVABLE_DEGRADE_REASONS` = `login_required`, `device_revoked`, `grant_miss`, `approval_timeout`). `host_restarted` **không** nằm trong đó ⇒ báo `degraded("host_restarted")` sẽ đậu run ở trạng thái **không ai resolve được**. `failed` kết thúc run có lý do trong vài giây sau khi mở app thay vì ở `timeout_at`; người dùng chạy lại shift. *(Không chọn “chạy lại nếu idempotent”: đã grep `contracts/schemas/edge-job.schema.json` — hợp đồng **không có** marker idempotency; và tự replay một job trình duyệt trong phiên đăng nhập của người ta khi họ không ngồi đó là side effect không ai yêu cầu.)*
- **Xoá entry SAU khi frame đã đi**, không trước: crash ở giữa ⇒ lặp lại báo cáo ở lần attach kế, server bỏ qua báo cáo cho job đã terminal (`jobs.py::report`: `if job["status"] in TERMINAL_STATUSES: return job`). Thứ tự ngược lại thì **mất** báo cáo — đúng cái lỗi module này sinh ra để xoá.
- **Entry không đọc được** (file không phải entry / `kind` lạ): `observe("journal_entry_unusable")` + xoá, vì giữ lại sẽ làm **mọi** lần attach sau đó thử báo một thứ nó không diễn tả được.
- **Máy bị revoke** ⇒ `journal.forget()` (xoá cả thư mục). Core từ chối báo cáo từ máy không còn `active` (P1-2) ⇒ entry không bao giờ settle được, và máy đã thu hồi không nên giữ bản ghi việc nó đang làm (ADR-0066 §5).
- **Không mở được nhật ký** (app data dir không ghi được) ⇒ **không attach**, set `last_error`, publish, log `journal_unavailable`. Fail loud thay vì âm thầm quay về hành vi cũ (§0 bất biến 4). *(Autonomous Decision — ghi ở đây vì spec không nói rõ.)*
- **Mốc seq được seed vào `SeqTracker` lúc khởi động** (`supervise`: `device().accept_in(durable.last_in)`), nên frame gateway replay sau khi app restart vẫn bị nhận ra là duplicate.

**Nếu journal từ chối ghi khi đang chạy:** `Taken::NotDurable` ⇒ **không ack** + báo job `failed` kèm `error="journal_unwritable"`. (Hạn chế đã biết: `runtime::classify` đã nhích `accept_in` trong RAM **trước** khi ghi, nên frame redeliver sau đó bị coi là duplicate — vì vậy nhánh này **phải** báo cáo terminal ngay, và nó làm đúng thế. Sửa triệt để cần đảo thứ tự trong `runtime.rs` = ngoài FILES TO WRITE của T-13 ⇒ ghi nợ, xem §7.)

---

## 4. File đã đổi

| File | Việc |
|---|---|
| `apps/cowork/src-tauri/src/journal.rs` | **MỚI** (714 LOC: 390 production / 324 test). `Journal`, `JournalEntry`, `JournalError`, `prepare`, `write_atomic`, `safe_segment`. |
| `apps/cowork/src-tauri/src/supervisor.rs` | `open_journal` · seed mốc seq · `take_durably_then_ack` + `Taken` · `report_unfinished` · `handle(…, journal, …)` (ack sau khi ghi; `job_reported` sau khi gửi report; `journal.forget()` khi revoke). 876 LOC (467 production / 409 test). |
| `apps/cowork/src-tauri/src/edge.rs` | `send_frame_on<S>` generic theo sink (để test quan sát được thứ tự; cùng khuôn `channel.rs::send` của gateway) — `send_frame` giờ chỉ delegate. Doc `ack_frame` + module doc nói đúng nghĩa ack & vì sao jitter là chuyện của client. Thêm test fleet-spread. |
| `apps/cowork/src-tauri/src/jobs.rs` | `HOST_RESTARTED`, `JOURNAL_UNWRITABLE`, `aborted()` (một builder duy nhất cho hai ca “không phải một lần thử”) + test. |
| `apps/cowork/src-tauri/src/lib.rs` | `pub mod journal;` + 1 gạch đầu dòng trong module doc. |
| `contracts/schemas/edge-frame.schema.json` | `EdgeFrameAck.description` (chỉ mô tả). |
| `contracts/generated/**` (5 file) | `make contracts-gen`. **Gộp luôn delta của lát khác** — xem §6. |
| `services/edge-gateway/tests/edge_connect.rs` | `presence_failures`/`presence_reads` trong stub core, `presence` trả 500 được, helper `attach`, **2 test mới**. `src/` **không đổi**. |
| `scripts/e2e/device_e2e_lib.py` | `backoff_window()` (đọc hằng số từ `edge.rs`, không chép), `jittered_wait()`, `restart_core_api()`. |
| `scripts/e2e/device_e2e.py` | 2 scenario mới `O-8s`, `O-8k` + đăng ký vào `SCENARIOS` + bảng trong docstring. |

**KHÔNG sửa** `enforcer.rs`, `runtime.rs` (T-3 vừa sửa — `git diff` hai file đó có **0** dòng chứa `journal`/`take_durably`/`host_restarted`), `services/edge-gateway/src/**`, `services/api/**`, `services/runtime/**`.

---

## 5. Test & cổng (số thật, lệnh thật)

```
apps/cowork/src-tauri:   cargo fmt --check  → OK
                         cargo clippy --all-targets -- -D warnings → 0 finding
                         cargo test  → 280 passed / 0 failed   (nền 257 ⇒ +23)
services/edge-gateway:   cargo fmt --check  → OK
                         cargo clippy --all-targets -- -D warnings → 0 finding
                         cargo test  → 74 passed / 0 failed     (nền 72 ⇒ +2; chạy 3 lần đều 74/0)
make contracts-gen       → byte-identical qua 3 lần chạy liên tiếp (bỏ .pyc)
make contracts-check     → OK sau khi `git add contracts/generated/ contracts/schemas/edge-frame.schema.json`
                           (check.sh dùng `git diff --exit-code` ⇒ cần staged; KHÔNG commit)
py_compile + ruff        → scripts/e2e/device_e2e.py, device_e2e_lib.py: All checks passed
secret-scan.sh <9 file>  → BLOCK=0 WARN=0 INFO=1 (INFO = `INTERNAL_TOKEN` fixture của test gateway) CLEAN
lint-guardrails.sh       → 0 finding trên file của T-13
```

### Test bắt buộc **đỏ-khi-gỡ** — đã chứng minh bằng lệnh (gỡ bản sửa → chạy đúng test → RED → khôi phục)

| Yêu cầu | Test (đường dẫn module đầy đủ) | Gỡ cái gì | Kết quả khi gỡ |
|---|---|---|---|
| ack chỉ gửi sau khi job đã ghi đĩa | `supervisor::tests::an_ack_is_only_sent_after_the_job_is_on_disk` | đảo lại thứ tự ack-trước trong `take_durably_then_ack` | **FAILED** — `the job was NOT on disk when the ack was written: {"job_id":"ej_9f1c2d3e4a5b","seq":7,"t":"ack","v":1}` |
| (nửa còn lại) | `supervisor::tests::nothing_is_acked_when_the_job_could_not_be_written_down` | cùng thay đổi trên | **FAILED** — `no frame may be sent at all: [ack …]` |
| mở lại sau crash ⇒ job có báo cáo cuối | `supervisor::tests::reopening_after_a_crash_sends_a_final_report_for_the_job_it_was_holding` | `report_unfinished` trả 0 ngay | **FAILED** — `assertion left == right failed; left: 0, right: 1` |
| seq đã xử không xử lại | `journal::tests::a_sequence_already_handled_is_not_handled_again_after_a_restart` | `take_seq` không persist | **FAILED** — `left: 0, right: 12` |
| reconnect của N máy giãn không cùng 1 giây | `edge::tests::a_fleet_reconnecting_after_one_restart_does_not_come_back_in_the_same_second` | bỏ jitter trong `backoff_delay` | **FAILED** — `reconnects spread over only 0ms — a fleet would arrive together (1 distinct values)` |
| presence **không** được nới (gateway) | `edge_connect::a_presence_read_that_fails_closes_the_socket_instead_of_being_waited_out` | cho presence cùng “tolerance” như lease (đúng bản vá hấp dẫn nhất) | **FAILED** — `a machine whose presence could not be confirmed must not stay attached` |
| nhật ký không bị world-readable sau khi bị wipe | `journal::tests::the_journal_directory_is_owner_only_even_after_it_has_been_wiped` | bỏ `prepare()` khỏi `take_job`/`take_seq` (chỉ giữ ở `open`) | **FAILED** — `left: 493 (0o755), right: 448 (0o700)` |

> Mỗi tên trên đã kiểm `cargo test --lib <full::path> -- --exact` ⇒ **`1 passed; 254 filtered out`** (đúng 1 test khớp — bài học harness ở §Verification của spec).

### Test mới (23 cowork + 2 gateway)

`journal::tests` (13): `a_job_is_on_disk_before_anything_else_happens` · `reopening_after_a_crash_finds_the_job_that_was_never_reported` · `a_sequence_already_handled_is_not_handled_again_after_a_restart` · `the_journal_never_holds_the_presigned_url_or_anything_else_from_the_payload` · `a_reported_job_is_forgotten_so_it_is_not_reported_twice` · `two_registrations_of_one_machine_do_not_share_a_journal` · `an_id_that_would_escape_the_journal_directory_is_refused` · `a_write_the_disk_refuses_is_an_error_and_not_a_silent_success` · `a_half_written_entry_is_never_read_as_a_job` · `unfinished_jobs_come_back_in_the_order_they_arrived` · `a_revoked_machine_keeps_no_record_of_the_work_it_was_doing` · `the_journal_directory_is_owner_only_even_after_it_has_been_wiped` · `an_atomic_write_replaces_the_previous_contents_and_leaves_no_temp_file`

`supervisor::tests` (+8): `an_ack_is_only_sent_after_the_job_is_on_disk` · `nothing_is_acked_when_the_job_could_not_be_written_down` · `a_sequenced_frame_with_no_job_still_moves_the_durable_mark` · `reopening_after_a_crash_sends_a_final_report_for_the_job_it_was_holding` · `a_job_already_reported_is_not_reported_again_after_a_restart` · `the_whole_crash_cycle_reports_each_job_exactly_once` · `an_entry_this_build_cannot_describe_is_dropped_instead_of_blocking_every_attach` · `the_journal_lives_under_the_app_data_directory_per_device`

`edge::tests` (+1): fleet spread. `jobs::tests` (+1): `a_job_the_host_cannot_finish_is_failed_with_a_reason_rather_than_parked`.

`services/edge-gateway/tests/edge_connect.rs` (+2): `a_presence_read_that_fails_closes_the_socket_instead_of_being_waited_out` · `revocation_still_lands_within_five_seconds_while_the_outbox_is_failing` (test thứ hai chờ xác nhận outbox **đã** lỗi ít nhất 1 lần trước khi revoke ⇒ tiền đề tất định, không phụ thuộc thứ tự chạy; bản đầu flaky đúng chỗ này và đã sửa).

**Cách test quan sát được thứ tự (không mock hai phía rời nhau):** `supervisor::tests::Recorder` hiện thực `futures_util::Sink<Message>` và trong `start_send` **đọc thư mục nhật ký ngay tại thời điểm frame được ghi**, lưu cờ `journal_had_it`. Nên “ack sau khi ghi đĩa” là một **quan sát**, không phải một comment.

### Boundary trace (§8.5) — `host_restarted`, đọc cả hai phía

| Chặng | Phía | Field |
|---|---|---|
| 1 | `jobs::aborted` (host) | `EdgeJob{status:"failed", error:"host_restarted", degrade_reason:null, policy_version:null, decision_hash:null}` |
| 2 | `edge::job_frame` | `{"v":1,"t":"job","seq":N,"job":{…}}` — parse lại bằng `edge::parse_frame` trong test ⇒ frame hợp hợp đồng |
| 3 | gateway `channel.rs::handle_frame` | `JobReport{device_id, status:"failed", seq, error:Some("host_restarted"), …}` (serde name `error`) |
| 4 | core `_devices_internal.ReportBody` | `status` khớp `^(running\|succeeded\|failed\|degraded)$` ✅ · `error` ≤ 2048 ✅ · `policy_version` `ge=1` nên **phải** là `null` ✅ · `decision_hash` pattern 64-hex nên **phải** là `null` ✅ |
| 5 | `devices/jobs.py::report` | `failed` **buộc** có `error` ✅ · job đang `leased` nên không bị chặn bởi `TERMINAL_STATUSES` ✅ · máy phải còn `active` (⇒ lý do wipe journal khi revoke) · `UPDATE … status='failed', error=COALESCE(…), finished_at=NOW()` |

Chặng 1–3 đã trace bằng test Rust; chặng 4–5 là **đọc code hai phía** (đã grep/đọc 2026-10-18) + scenario **O-8k** chứng minh đầu-cuối trên cụm ở Stage 4.

---

## 6. ⚠️ Codegen: lát này đã sinh lại cho **cả ba** delta đang treo

T-13 là agent duy nhất chạy codegen trong Stage 3. `make contracts-gen` lấy **toàn bộ** `contracts/schemas` + `contracts/openapi` đang có trong working tree, nên 5 file `contracts/generated/**` hiện mang **ba** thay đổi:

| Delta | Chủ | Thấy ở generated |
|---|---|---|
| `EdgeFrameAck.description` (nghĩa ack) | **T-13** | doc comment trong `rust/schemas.rs`, `ts/schemas.ts`, `python/schemas.py` (`host_restarted` xuất hiện 1 lần/file) |
| `PolicyPackApproval.write_effects` thêm `"grant"` + doc `PolicyPackGrantMode` | **T-3** (`policy-pack.schema.json`, đã có sẵn trong tree) | `write_effects: "ask" \| "deny" \| "grant"`, `PolicyPackApprovalWriteEffects::Grant` (Rust) |
| `WorkflowUpdate.worker_id` | **T-5/T-6** (`openapi/agentos-core.yaml`, đã có sẵn) | `worker_id?: components["schemas"]["WorkerId"] \| null` (TS), `worker_id: WorkerId \| None` (Py) |

⇒ **Chủ của hai delta kia không cần chạy lại codegen.** Sau regen: cowork 280/0 và gateway 74/0 vẫn xanh với enum `PolicyPackGrantMode`/`write_effects` mới (nghĩa là nhánh `grant` của T-3 trong `enforcer.rs` biên dịch và match đủ variant).

**Trạng thái index:** `contracts/generated/**` + `contracts/schemas/edge-frame.schema.json` đang **staged** (để `make contracts-check` xanh — `check.sh` so working tree với index). `policy-pack.schema.json` và `agentos-core.yaml` **cố ý để unstaged** (chủ khác). Không commit gì.

---

## 7. Nợ kỹ thuật phát sinh (đề nghị ghi `docs/techdebt/TECHDEBT.md` — chưa tự ghi, file đang bị lát khác sửa)

| Sev | Area | Mô tả | Fix đề nghị |
|---|---|---|---|
| P2 | cowork | `runtime::classify` nhích `accept_in` (RAM) **trước** khi journal ghi. Journal lỗi ⇒ frame redeliver bị coi là duplicate. Hiện đã bù bằng báo cáo terminal `journal_unwritable` ngay tại chỗ nên không silent-wrong, nhưng thứ tự đúng là classify **sau** khi ghi. | Chuyển `accept_in` ra khỏi `classify` (chạm `runtime.rs` — ngoài FILES TO WRITE của T-13). |
| P3 | cowork | `device_unlink` (`ipc_device.rs`) không wipe nhật ký — còn lại (job_id, run_id, step_id) của device cũ trên đĩa. Không có secret (payload không được ghi), nhưng là metadata dư. | Gọi `Journal::for_device(...).forget()` trong `device_unlink` (ngoài file list). |
| P3 | cowork | `supervisor.rs` 876 LOC (467 production / 409 test), `journal.rs` 714 (390/324) — vượt tinh thần budget 500 của §6.2, cùng lớp với **TD-0518** (`lint-guardrails.sh` không gate `.rs`). | Tách test ra `apps/cowork/src-tauri/tests/` khi xử batch TD-0518. |
| — | test | `scripts/e2e/comprehensive_reconciliation_e2e.py:227` ruff **F401** (`pandas` unused) — **đỏ sẵn**, `git diff --exit-code` file đó rỗng ⇒ không phải của T-13. | Dọn khi batch ruff. |

**TD-0515 (F-6) đóng được** — bằng chứng: `supervisor::tests::an_ack_is_only_sent_after_the_job_is_on_disk` (+ chứng minh RED ở §5) và `…reopening_after_a_crash_sends_a_final_report…`. Đề nghị để orchestrator/T-11 đánh `Done` kèm hai tên test này.
**Câu hỏi mở 1 của `v3-stage2-review-device.md` đã trả lời bằng code:** chọn (a) — presence **giữ** fail-closed, giãn reconnect là việc của client, và giờ **cả hai nửa đều có test** (gateway: presence lỗi ⇒ đóng socket; cowork: fleet 50 máy trải > 1 s).

---

## 8. Kịch bản E2E để **Stage 4 (T-9)** chạy — CHƯA chạy trên cụm

Phải `./scripts/deploy-fast.sh` **trước** (code mới không tự vào pod; gateway `src/` không đổi nhưng `contracts/generated` thì đổi).

```bash
# O-8 (2) — kill giữa job (không cần GUI)
python3 scripts/e2e/device_e2e.py --only O-1 --only O-6g --only O-8k

# O-8 (1) — reconnect storm + revoke ≤5 s (restart deployment/agentos-api)
python3 scripts/e2e/device_e2e.py --only O-8s
```

| id | Chứng minh gì | Kỳ vọng (mỗi dòng là một `report.record`) |
|---|---|---|
| **O-8k** | **nửa server** của T-13: core thật, qua ingress thật, **nhận** báo cáo khôi phục cho một job nó đang giữ `leased`, và run thoát `running` trước `timeout_at`. Máy nhận job → `ack` → **đóng socket không báo cáo** (đúng cái app bị kill trông như từ phía server) → nối lại → gửi đúng frame mà journal recovery gửi (`failed` + `error=host_restarted`). | `job tới máy` · `trước khi mở lại: job vẫn do máy giữ (leased/running)` · `job có báo cáo cuối (failed)` · `lý do là host_restarted` · `run không treo tới timeout_at` |
| **O-8s** | 3 máy gắn kênh → `kubectl rollout restart deployment/agentos-api` (+ `rollout status`) → mỗi máy chờ **đúng luật của client** (`L.jittered_wait`, hằng số **đọc từ `edge.rs`** bằng regex, không chép số) rồi dial lại → đo khoảng trải. Rồi revoke **một** máy và đo thời gian đóng. | `ba máy đều gắn kênh trước restart` · `cả ba nối lại được` · `thời điểm nối lại KHÔNG cùng 1 giây (trải > 1 s)` · `không máy nào muộn hơn trần backoff` · `thu hồi một máy vẫn đóng ≤5 s` · `hai máy còn lại không bị ảnh hưởng` |

**Giới hạn trung thực của O-8s:** script **không chạy binary Cowork** (đó là E2E 2), nên nó mô phỏng *client* để đo **hành vi đội máy + sức chịu của server**; bản thân **luật** backoff do test Rust `a_fleet_reconnecting_…` giữ, và script **parse hằng số từ `edge.rs`** nên không có bản sao số thứ hai để lệch. Nếu `edge.rs` bỏ `BACKOFF_BASE`/`BACKOFF_MAX`, `backoff_window()` **dừng script** kèm lý do thay vì đo nhầm.

**Giới hạn của O-8k:** nửa *host* (job thật nằm trên đĩa trước ack; mở app thật gửi report) **không** kiểm được bằng script này — cần Cowork binary. Đó là lý do nửa đó được ghim bằng 23 test Rust ở §5, trong đó 5 cái đã chứng minh RED.

Dọn dẹp: O-8s tự revoke 3 máy nó tạo (prefix `e2e-dev-storm-`); O-8k dùng lại máy của O-1.

---

## 9. Scope O-8 — tự đánh dấu

| Vế của O-8 | TT | Bằng chứng |
|---|---|---|
| (1) reconnect giãn ra theo thời gian, pin bằng test | ✅ | `edge::tests::a_fleet_reconnecting_…` (RED khi gỡ jitter) + E2E `O-8s` **chờ Stage 4** |
| (1) thu hồi vẫn ≤5 s, **KHÔNG nới** presence fail-closed | ✅ | 2 test gateway mới (một cái RED khi nới) + `config.rs` ceiling 1..=5 đã có + E2E `O-8s` dòng revoke **chờ Stage 4** |
| (2) máy chỉ `ack` sau khi job đã ghi đĩa (atomic: temp+fsync+rename) | ✅ | `journal::write_atomic` + `supervisor::take_durably_then_ack`; 2 test RED-khi-gỡ |
| (2) nhật ký job + SeqTracker bền vững trong app data dir | ✅ | `Journal::for_device(app.path().app_data_dir(), device_id)`; `seq.json` + `jobs/*.json` |
| (2) mở lại ⇒ job chưa xong có báo cáo cuối (`host_restarted`), không treo tới `timeout_at` | ✅ | `report_unfinished` + `jobs::aborted`; 3 test; E2E `O-8k` **chờ Stage 4** |
| (2) seq đã xử không xử lại | ✅ | `seq.json` + seed `accept_in` lúc khởi động; test RED-khi-gỡ |
| Mô tả nghĩa `ack` trong `edge-frame.schema.json` + `make contracts-gen` | ✅ | §1, §6; gen byte-identical 3 lần |
| E2E chạy thật trên cụm | ⬜ | **Stage 4 / T-9** — §8 ở trên là lệnh + kỳ vọng |

Context7 (§2): lát này **không thêm/nâng dependency nào** (`Cargo.toml` không đổi). API ngoài duy nhất dùng mới là `tauri::Manager::path()` → `PathResolver::app_data_dir() -> Result<PathBuf>`, verify qua Context7 `/websites/rs_tauri_2_9_3` (`fn path(&self) -> &PathResolver<R>`, `PathResolver` desktop API) — khớp `tauri 2.12.4` đang pin. Phần atomic-write dùng `std::fs` (`File::sync_all` + `fs::rename`), không dep ngoài.
