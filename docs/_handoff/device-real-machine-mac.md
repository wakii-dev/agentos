# Đợt test máy thật — Mac (Cowork + Chrome thật) — backlog

> Bắt đầu 2026-10-20 · B cho phép đụng Chrome thật (bỏ OQ-D9 của spec đêm) · nhánh `feat/v3-overnight-fe-device` · **chưa commit**
> Checklist kịch bản: `docs/_handoff/cowork-real-machine-checklist.md` (KB-1…KB-6) · Máy: `dev_21dede0f7d737481` (finance.lead)
> Một nguồn cho đợt này: trạng thái + ai làm + bằng chứng. Cập nhật mỗi bước.

## 1. Kịch bản

| KB | Việc | Trạng thái | Bằng chứng / chặn |
|---|---|---|---|
| KB-1 | Liên kết máy + nối extension | ✅ | API `status=active, online=true`; app "đã nối tiện ích trình duyệt"; native host `cowork chrome-extension://fhelficappedojciglgdampmonnfiifi/` chạy |
| KB-2 | Ghi thao tác trên cổng thật | ✅ | `rec_ec45ff999e0f` 37 bước: captcha `#cvalue` ×6 + mật khẩu đều `sensitive/NULL`; `__login_phase_end` @20 sau lần bấm Đăng nhập cuối (gồm lần sai captcha); 16 bước sau đăng nhập tới tải file; không notice. Spec `cowork-recording-reliability` (F-1 gốc: 2 ô trùng `id="cvalue"` ⇒ `label for=` gắn ô đầu) |
| KB-3 | Lưu bản ghi | ✅ | `rec_fb771c51e606` (`hoadondientu.gdt.gov.vn`, 7 bước, v1) + `rec_953bbd0e67b7`; `#password` `sensitive:true value:NULL` (R-6) |
| KB-4 | Chạy quy trình có bước máy (`wf_device_sample`, file_read) | ✅ | `run_06ae28babc0b423c` succeeded · job `dispatch_seq=1`, acked · `result_ref` 32 B, sha256 `eba51632…` = file gốc (đã đối chiếu `shasum`) · máy `dev_f37c55de91f5052a` (liên kết lại sau D-4) |
| KB-5 | Tắt app giữa chừng (`host_restarted`) | ✅ | `run_65641ef3ce6f4550`: kill -9 0,34 s sau khi job vào journal (job `leased`) → mở lại: `journal_recovered` → job `failed host_restarted`, report acked, run `failed` sau **1 s** |
| KB-6 | Thu hồi máy ≤ 5 s | ✅ | PATCH revoked → host `revoked`/`wiped`/`channel_abandoned device_revoked` sau **0,97 s**; 20 s không redial; app hiện "Máy này đã bị thu hồi"; run mới: job `queued`, không giao cho máy đã thu hồi |

## 2. Lỗi tìm được (E2E bằng script không bắt được — script tự dựng request riêng)

| ID | Lỗi | Tầng / file | Sửa | TT |
|---|---|---|---|---|
| D-1 | `provision-rai-cowork.py --apply` báo "update" nhưng Keycloak bỏ qua `defaultClientScopes` khi PUT client ⇒ `rai-cowork` thiếu scope `basic` ⇒ token không có `sub` | infra `infra/keycloak/provision-rai-cowork.py` | gắn scope qua sub-resource + verify đọc lại (`_client_scopes.py`); template realm thêm `basic`; `verify-pkce-login.py` bước `4-sub` | ✅ đã áp cụm |
| D-2 | App ký proof enroll bằng `sub` (UUID), server kiểm bằng `preferred_username` ⇒ mọi enroll máy thật 403 | app `auth.rs` | `owner_identity()` = `preferred_username` → `sub` (khớp `auth.py:368`) + test | ✅ 0.1.10 |
| D-3 | App mở `/edge/connect` thiếu `?device_id=` (bắt buộc ở `ConnectParams`) ⇒ 400 | app `device.rs`, `edge.rs`, `supervisor.rs` | `channel_url()` + test | ✅ 0.1.11 |
| D-4 | Race khởi động: kênh attach bằng credential máy trước khi phiên khôi phục ⇒ pack scope `user_sub` so với `None` ⇒ `policy_rejected` | app `runtime.rs`, `device.rs`, `ipc_device.rs` | lưu `owner` trong link, ưu tiên khi kiểm pack + test | ✅ 0.1.12 — **máy liên kết trước 0.1.12 cần liên kết lại** |
| D-5 | Job xuống máy không có `payload.level`; host (đúng) đọc thiếu = 5 > `max_level 2` ⇒ `level_exceeded` | server `edge_dispatch.py`, contract `edge-job.schema.json` | B chọn: `inputs.level` → mặc định theo kind (file_read 1, replay_web 2, record_web 1, file_write 2, desktop_action 3) → thiếu thì từ chối ở server; `$defs/EdgeJobLevel`; `test_edge_job_level.py` (đỏ-khi-gỡ) | ✅ worker đã deploy |
| D-6 | Gateway đánh `seq` server→máy **theo kết nối, từ 0**, `hello.resume_from` cứng `0` (`channel.rs:346,573`); contract nói **theo máy** ⇒ sau khi kênh nối lại, job mới bị host bỏ `duplicate_job`; job `leased` không được gửi lại | gateway `services/edge-gateway/src/channel.rs` | ⏳ rà hợp đồng (§3) rồi sửa | ❌ |
| D-7 | Gateway gửi lại cùng version pack khi nối lại ⇒ host báo `policy_rejected` (Rollback held==offered) — gây nhiễu log, pack cũ vẫn hiệu lực | app `policy.rs` hoặc gateway | ⏳ | ❌ |
| D-8 | Test `bridge::tests::the_bridge_relays_over_a_real_socket` dùng socket thật của app ⇒ treo `cargo test` khi app đang mở | app `bridge.rs` test | ⏳ ledger | ❌ |
| D-9 | Thẻ "Máy này" không tự cập nhật khi extension nối (phải đổi thẻ) | app UI | ⏳ ledger | ❌ |
| D-10 | 3 mục Keychain riêng ⇒ mỗi bản build mới hỏi mật khẩu 3 lần | app `keychain.rs` / ký số OQ-39 | ⏳ ledger | ❌ |
| D-12 | "Huỷ liên kết" trên app chỉ xoá cục bộ: kênh cũ vẫn mở và vẫn nhận job (job rơi vào máy cũ → `policy_invalid`); máy mới chỉ attach sau khi khởi động lại app | app `ipc_device.rs` `device_unlink` / supervisor | ⏳ ledger | ❌ |
| D-13 | Sau migration `seq_out` về 0 trong khi host còn mốc cũ ⇒ job mới bị bỏ `duplicate_job` | server `channel_seq.resume` | `seq_out = GREATEST(seq_out, last_seq_in)` khi resume + test đỏ-khi-gỡ | ✅ api đã deploy |
| D-11 | `edge_jobs` của run đã terminate vẫn hiện "Ca làm đang chờ" (hàng chục mục) | server | ⏳ ledger (liên quan TD-0596) | ❌ |

## 3. Rà hợp đồng app ↔ gateway ↔ server (xong 2026-10-20, 3 sub-agent chỉ đọc)

| ID | Lỗi (máy thật) | Bên sai | Lát |
|---|---|---|---|
| A1/M2 | Job chạy **trong** vòng đọc khung ⇒ không heartbeat, không đọc khung; job > 60 s bị gateway đóng 4408, kết quả thật mất, lần sau báo nhầm `host_restarted`; revoke giữa job không thấy | APP `supervisor.rs:216-228,427-438` | F-APP |
| A2/M7 | Job `leased` trên socket đã chết không bao giờ được gửi lại / xếp lại | GW+SRV | F-GW+F-SRV (D-6) |
| A3/B-1/B-5 | Gateway không bao giờ đẩy khung `policy_pack` ⇒ quyền mới / pack sắp hết hạn chỉ tới khi kênh rớt | GW `channel.rs` | F-GW |
| A4 | `hello.policy_pack = null` bị host bỏ qua ⇒ vẫn dùng pack cũ (fail-open) | APP `supervisor.rs:198` | F-APP |
| A5/M1 | Thu hồi: host không đánh dấu revoked, giữ credential, gọi lại mãi; gateway trả 401 chung cho mọi từ chối trước upgrade | APP + GW `app.rs:178-187` | F-APP+F-GW |
| A6 | Gateway bỏ `last_seq_in/out` host gửi | GW `channel.rs:527` | F-GW (D-6) |
| B-2/M3 | URL upload ký sẵn (TTL 900 s) ghi 1 lần, dùng lại khi retry/requeue ⇒ 403 | SRV `jobs.py`, `artifacts.py` | F-SRV |
| B-4 | `policy_invalid`/`level_exceeded`/`write_denied`/`allowlist_miss` rơi về `awaiting_device` ⇒ run chờ vô hạn sai lý do | SRV `edge_dispatch.py` | F-SRV |
| B-6 | Contract ghi `scope.user_sub` là Keycloak `sub`; thực tế là username | contract | F-SRV |
| B-7 | Host serialize lại pack trước khi kiểm chữ ký; pack scope null có thể sai chữ ký (nghi) | APP | F-APP |
| M4/M8 | Báo cáo job không được ack; host xoá journal ngay; core lỗi ⇒ gateway đóng socket ⇒ mất kết quả | GW+APP | F-GW+F-APP |
| M5 | Contract nói drop `seq ≤ seq_last`, server không làm | SRV | F-SRV |
| M6 | Server không kiểm object đã upload có thật / đúng size | SRV `artifacts.py` | F-SRV |
| B-8 | `max_bytes` kiểm bằng stat rồi đọc cả file | APP | ledger (P3) |

## 4. Hợp đồng gateway ↔ core mới (chốt trước khi sửa song song — 2 bên PHẢI theo đúng)

Seq server→máy là **theo máy, lưu ở core** (contract `EdgeFrameSeq`). Mọi khung server→máy có `seq` đều lấy số từ core.

| Endpoint (nội bộ, `verify_internal_token`) | Thay đổi |
|---|---|
| `GET /internal/edge/devices/{id}` | thêm `seq_out` (mốc cao nhất server→máy đã cấp) và `seq_in` (mốc cao nhất máy→server đã nhận) |
| `POST /internal/edge/devices/{id}/lease` | trả `{"job": <EdgeJob wire>|null, "seq": <int>|null}` — `seq` cấp nguyên tử (`UPDATE edge_devices SET seq_out=seq_out+1 RETURNING`) và lưu vào `edge_jobs.dispatch_seq`; `payload.upload` **ký lại mới** lúc lease (B-2) |
| `POST /internal/edge/devices/{id}/resume` **mới** body `{lease_id, lease_pod, last_seq_in, last_seq_out}` | trả `{"jobs":[{"job":<wire>,"seq":<dispatch_seq>}…], "resume_from": <seq_in>}` — các job `leased` của máy này, `acked_at IS NULL`, theo `dispatch_seq`; trỏ `lease_id` về lease mới; ký lại `upload` |
| `POST /internal/edge/devices/{id}/ack` **mới** body `{seq}` | đặt `edge_jobs.acked_at` cho job có `dispatch_seq = seq` của máy này; idempotent |
| `POST /internal/edge/devices/{id}/seq` **mới** | cấp 1 `seq` cho khung không phải job (`policy_pack`, `approval_result`) |
| `POST /internal/edge/devices/{id}/presence` | thêm `policy_version` (version pack đang hiệu lực, null nếu không có) |
| `POST /internal/edge/jobs/{id}/report` | body có `seq` (máy→server); cập nhật `edge_devices.seq_in = GREATEST(seq_in, seq)`; bỏ khung có `seq ≤ seq_last` (M5) và trả `{"accepted": false, "duplicate": true}` |

Gateway: dùng `seq` core cấp (bỏ `let mut seq` cục bộ); khi auth xong gọi `resume` rồi gửi lại job theo seq gốc; `hello.resume_from` = `resume_from` của core; chuyển `ack{seq}` của host sang `/ack`; sau khi core nhận report thì gửi `ack{seq}` cho host; core lỗi khi report ⇒ log + đếm, **giữ socket**; mỗi nhịp presence nếu `policy_version` khác version đã gửi ⇒ lấy pack mới, xin `seq`, đẩy khung `policy_pack`; từ chối trước upgrade vì máy không active / không phải chủ ⇒ **403** + header `X-Edge-Refusal: revoked|not_owner|unknown` (401 giữ cho token sai).
Migration (idempotent): `edge_devices.seq_out BIGINT NOT NULL DEFAULT 0`, `edge_devices.seq_in BIGINT NOT NULL DEFAULT 0`, `edge_jobs.dispatch_seq BIGINT`, `edge_jobs.acked_at TIMESTAMPTZ`.

Host: job chạy trong task riêng (heartbeat + đọc khung vẫn chạy); `hello.policy_pack = null` ⇒ `forget()` policy; khung `revoke` hoặc 403 `X-Edge-Refusal` ⇒ đánh dấu revoked, `forget()` link + key, dừng vòng; pack cùng version + cùng chữ ký ⇒ no-op `policy_unchanged`, cùng version khác nội dung ⇒ từ chối `equivocation`; kiểm chữ ký trên JSON gốc của khung; giữ journal tới khi nhận `ack{seq}` của report; test cầu nối dùng socket tạm (D-8).

## 5. Sửa (song song theo vùng file — không trùng file)

| Lát | Files | Agent | TT |
|---|---|---|---|
| F-SRV | `services/runtime/**`, `services/api/**`, `services/tests/**`, `contracts/**` | sub-agent | ✅ 214 test; resume/ack/seq; re-presign; hard-deny fail-fast; HEAD verify |
| F-GW | `services/edge-gateway/**` | sub-agent | ✅ 55 unit + 13 connect; 9 phép thử gỡ đỏ |
| F-APP | `apps/cowork/src-tauri/**` | sub-agent | ✅ 274+18+7 test; 12 phép thử gỡ đỏ · Cowork **0.1.13** |

Sau F-*: build app **một lần** + `deploy-fast.sh edge-gateway worker api` → liên kết lại máy → KB-4 → KB-5 → KB-6 → KB-2/3 (B).

## 6. Đã đổi (working tree, chưa commit)

`apps/cowork/src-tauri/src/{auth,device,edge,ipc_device,runtime,supervisor}.rs` · version 0.1.12 (`package.json`, `Cargo.toml/lock`, `tauri.conf.json`) · `contracts/schemas/edge-job.schema.json` + `contracts/generated/*` · `infra/keycloak/{provision-rai-cowork.py,_client_scopes.py,verify-pkce-login.py,agentos-realm.template.json}` · `services/runtime/activities/edge_dispatch.py` · `services/tests/test_edge_job_level.py`
