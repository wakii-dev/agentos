# RAI Cowork trên máy thật — việc B làm & kịch bản test tay

> Máy: Mac Apple Silicon này · App **0.1.9** đã cài `/Applications/RAI Cowork.app` · cụm `kind-agentos`
> Đi kèm: `docs/_handoff/cowork-0.1.9-build-done.md` (bản build + bằng chứng) · `apps/cowork-extension/README.md` §3
> Mọi dòng dưới đây **đã kiểm bằng lệnh** trừ chỗ ghi rõ *(chưa kiểm — cần người bấm)*.

## 0. Đã chuẩn bị sẵn (không phải làm lại)

| Thứ | Trạng thái |
|---|---|
| App `/Applications/RAI Cowork.app` | **0.1.9**, ký bằng chứng chỉ local cố định, `codesign --verify --deep --strict` sạch |
| Cầu nối native messaging trong app | **đã nối vào `main`** ở bản này (0.1.8 **chưa** — xem handoff §2); đã kiểm relay hai chiều bằng stdio thật |
| Feed cập nhật | `https://agentos.test:8443/cowork/updates/latest.json` phát 0.1.9 |
| Extension | `apps/cowork-extension/dist/` vừa build (`sw.js` + `manifest.json`), vitest 89/89 xanh |
| Script đăng ký host | `scripts/cowork/install-native-host.sh` (đã test bằng id giả vào thư mục tạm) |
| Hạ tầng | pod `agentos` + `agentos-infra` Running · `finance.lead`/`demo` lấy được token (HTTP 200) |
| Chrome | **cần ≥ 136** (`manifest.json: minimum_chrome_version`) |

**Cần dòng `/etc/hosts`** (từ 2026-10-23, spec cowork-windows R-8): issuer realm local là `https://agentos.test:8443/auth/realms/agentos`, nên trình duyệt hệ thống phải phân giải `agentos.test` → `127.0.0.1`: `sudo sh -c 'echo "127.0.0.1 agentos.test s3.agentos.test" >> /etc/hosts'`. Máy Windows thử (M7) dùng IP Mac + CA local (`docs/_handoff/cowork-windows-stage-4-done.md`, snippet HUMAN).
Cert tự ký ⇒ lần đầu browser sẽ cảnh báo, bấm chấp nhận.

---

## 1. Các bước B làm (theo thứ tự — thứ tự này bắt buộc)

Thứ tự bị ép bởi Chrome: id extension chỉ tồn tại **sau** khi nạp, mà manifest native host lại cần id đó.

1. **Nạp extension**
   `chrome://extensions` → bật **Developer mode** → **Load unpacked** → chọn
   `/Users/koi/Documents/workspaces/agentos/apps/cowork-extension/dist`
   → thẻ "RAI Cowork" hiện ra. **Copy ID** (32 ký tự a–p).
2. **Đăng ký native host** (dán id vừa copy):
   ```bash
   cd /Users/koi/Documents/workspaces/agentos
   bash scripts/cowork/install-native-host.sh <extension_id>
   ```
   Script kiểm id (32 ký tự a–p), kiểm binary tồn tại + có chuỗi `vn.frt.raicowork.host`, ghi
   `~/Library/Application Support/Google/Chrome/NativeMessagingHosts/vn.frt.raicowork.host.json`,
   đọc lại để xác nhận, rồi in sẵn lệnh gỡ. Chạy lại nhiều lần vô hại.
   *Ghim chặt hơn (không bắt buộc):* `launchctl setenv AGENTOS_COWORK_EXTENSION_ID <id>` **rồi thoát và mở lại Chrome** — biến này được đọc bởi tiến trình **Chrome khởi chạy**, nên phải nằm trong môi trường của Chrome, không phải của app.
3. **Reload extension**: về `chrome://extensions` bấm **↻** trên thẻ RAI Cowork.
   Service worker chỉ mở cổng native ở `onInstalled`/`onStartup` (`src/sw.ts`), nên lần nạp đầu — khi manifest chưa có — nó đã thử và thất bại. Nếu sau đó app vẫn báo "chưa nối tiện ích": **thoát hẳn Chrome rồi mở lại**.
4. **Mở app**: `open -a '/Applications/RAI Cowork.app'` → **Đăng nhập** (mở trình duyệt hệ thống, PKCE) bằng `finance.lead` / `demo`.
5. **Thẻ "Máy này"** → **Liên kết máy này**.

> Muốn xem log app ngay trong terminal thì mở bằng:
> `'/Applications/RAI Cowork.app/Contents/MacOS/cowork'` (chạy trực tiếp binary, stderr in ra terminal).

---

## 2. Kịch bản test tay

Dòng "Xem ở đâu" là nơi đối chiếu khi kết quả không như mong đợi. `$TOKEN` lấy bằng:

```bash
TOKEN=$(curl -sk --resolve agentos.test:8443:127.0.0.1 -X POST \
  "https://agentos.test:8443/auth/realms/agentos/protocol/openid-connect/token" \
  -d 'grant_type=password&client_id=agentos-web&username=finance.lead&password=demo&scope=openid' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
api() { curl -sk --resolve agentos.test:8443:127.0.0.1 -H "Authorization: Bearer $TOKEN" "$@"; }
```

### KB-1 · Liên kết máy

| | |
|---|---|
| Làm | Thẻ **Máy này** → **Liên kết máy này** |
| Mong đợi | Tiêu đề đổi thành **"Đã liên kết · đang kết nối"**, badge **"Đang kết nối"**; dòng dưới có `Mã máy dev_…` và **"đã nối tiện ích trình duyệt"** (nếu bước 1–3 ở trên xong) |
| Xem ở đâu | `api https://agentos.test:8443/api/devices` → máy mới `status:"active"`, `online:true`. Log gateway: `kubectl --context kind-agentos logs -n agentos deploy/agentos-edge-gateway --tail=50` |
| Lưu ý | Máy của chính chủ vào thẳng `active` (không cần ai duyệt) — đã đọc `services/runtime/devices/registry.py`. Nếu `capabilities` thiếu `record_web`/`replay_web` thì ghi recording/replay sẽ bị enforcer từ chối; mở rộng bằng `api -X PATCH .../api/devices/<id> -H 'content-type: application/json' -d '{"capabilities":["replay_web","record_web","file.read"]}'` |

### KB-2 · Ghi thao tác trên cổng thật

| | |
|---|---|
| Làm | Card **"Ghi thao tác trên máy"** → điền *Trang bắt đầu* (vd `https://hoadondientu.gdt.gov.vn/`) hoặc để trống để ghi tab đang mở → **Bắt đầu ghi** → tự đăng nhập + làm một lượt thật (gõ cả OTP) → **Dừng ghi** |
| Mong đợi | Chrome hiện thanh vàng *"… đang gỡ lỗi trình duyệt này"* (**có chủ đích**, user phải thấy). Dừng ghi → dòng chú thích `Đã ghi N bước và lưu thành bản ghi rec_…` |
| Xem ở đâu | Console service worker: `chrome://extensions` → thẻ RAI Cowork → **service worker** (frame `record.*`). Log app ở terminal nếu mở theo cách ở §1 |
| Mong đợi (an toàn) | Mật khẩu/OTP/captcha **không** vào bản ghi: ô nhạy cảm lưu `value: null`, `sensitive: true` |
| Chưa làm được | `new_page` / `close_page` / `wait_manual` ⇒ `status:"failed"`, `reason:"unsupported_action:…"` — không tự ứng biến (ghi trong `apps/cowork-extension/README.md`) |

### KB-3 · Lưu bản ghi

| | |
|---|---|
| Làm | (tiếp KB-2) app tự lưu ngay khi **Dừng ghi** — không phải làm lại trên Portal |
| Mong đợi | Chú thích có `recording_id`; bản ghi là bản *tạm* (chưa gắn kỹ năng), khoá theo `source_key` = host cổng vừa ghi + `team_session_id` = phiên ghi |
| Xem ở đâu | `kubectl --context kind-agentos exec -n agentos-infra postgres-postgresql-0 -- env PGPASSWORD=agentos psql -U agentos -d agentos -tAc "select id, source_key, version, jsonb_array_length(recorded_steps) from skill_recordings order by created_at desc limit 3"` (cột là `id` + `recorded_steps`; `recording_id` là tên **field API**, không phải tên cột) |
| Lưu ý | Lưu hai lần cùng một phiên ⇒ **tăng version**, không đụng nhau (`idx_skill_recordings_draft_source_version`) |

### KB-4 · Chạy quy trình có bước máy

| | |
|---|---|
| Chuẩn bị | Thư mục + tệp để đọc, rồi **cấp quyền thư mục** (chưa có UI cho việc này — phải gọi API): <br>`mkdir -p /tmp/cowork-thu && printf 'ma_hoa_don,so_tien\nHD-1,1500000\n' > /tmp/cowork-thu/bang-ke.csv` <br>`api -X PUT https://agentos.test:8443/api/devices/<device_id>/grants -H 'content-type: application/json' -d '{"grants":[{"root":"/tmp/cowork-thu","mode":"read"}],"reason":"test tay 0.1.9"}'` |
| Làm | `api -X POST https://agentos.test:8443/api/runs -H 'content-type: application/json' -d '{"workflow_id":"wf_device_sample","inputs":{"file_name":"bang-ke.csv","period_label":"test-0.1.9"}}'` |
| Mong đợi | Job `kind=file_read` xuống **đúng máy này**; app đọc tệp trong thư mục đã cấp, PUT lên MinIO bằng URL presigned (**byte không đi qua kênh WSS**), bước server chạy tiếp, run về `succeeded`; đúng **một** dòng `edge_jobs` cho (run, step) |
| Xem ở đâu | `api https://agentos.test:8443/api/runs/<run_id>` · SQL: `select status, degrade_reason, device_id from edge_jobs where run_id='<run_id>' order by created_at desc limit 3` |
| Nếu lệch | `grant_miss` = đường dẫn ngoài thư mục đã cấp · `write_denied`/`payload:download_dir_missing` = ca có **tải tệp** (xem TD-0499) · `awaiting_device` = app đang đóng |
| Ghi chú | `wf_device_sample` ("Lấy tệp trên máy rồi xử lý trên server") **đã có** trong cụm — đã kiểm bằng SQL. Bước máy của nó là `file_read`; ca `replay_web` (chạy lại bản ghi) **chưa kiểm tay trên máy thật** |

### KB-5 · Tắt app giữa chừng (`host_restarted`)

| | |
|---|---|
| Làm | Bắt đầu KB-4, **ngay khi** app nhận job thì giết nó: `pkill -f 'RAI Cowork.app/Contents/MacOS'` → mở lại app |
| Mong đợi | Mở lại app ⇒ app tự gửi **báo cáo cuối** cho job còn nợ: `status:"failed"`, `error:"host_restarted"` (cố ý **không** phải `degraded`: `host_restarted` không nằm trong `RESOLVABLE_DEGRADE_REASONS` nên `degraded` sẽ đậu run ở trạng thái không ai resolve được). Run kết thúc trong vài giây, **không treo tới timeout** |
| Xem ở đâu | Nhật ký job trên đĩa: `ls -R ~/Library/Application\ Support/vn.frt.raicowork/edge-journal/` (chỉ xuất hiện sau job đầu tiên — hiện **chưa có**, máy này chưa từng liên kết). SQL: `select status, error from edge_jobs where run_id='<run_id>'` |

### KB-6 · Thu hồi máy

| | |
|---|---|
| Làm | `api -X PATCH https://agentos.test:8443/api/devices/<device_id> -H 'content-type: application/json' -d '{"status":"revoked","reason":"test tay 0.1.9"}'` |
| Mong đợi | HTTP 200; **socket đóng trong ≤ 5 s**; app đổi tiêu đề thành **"Máy này đã bị thu hồi"**; job mới bị từ chối; việc đang xếp hàng bị dừng trong cùng một transaction |
| Xem ở đâu | Log gateway (`deploy/agentos-edge-gateway`) · `api https://agentos.test:8443/api/devices?include_revoked=true` |
| Quay lại | Bấm **Liên kết máy này** lần nữa ⇒ máy **mới** (`device_id` mới, journal mới rỗng) |

---

## 3. Chỗ xem log

| Nơi | Lệnh / cách mở |
|---|---|
| App (host) | Mở bằng `'/Applications/RAI Cowork.app/Contents/MacOS/cowork'` → stderr ra terminal. Tiền tố: `agentos_cowork_native`, `agentos_cowork_bridge`, `agentos_cowork_device` |
| Tiến trình cầu nối (Chrome khởi chạy) | `chrome://extensions` → thẻ RAI Cowork → **service worker** → Console. stderr của host vào log của Chrome |
| API | `kubectl --context kind-agentos logs -n agentos deploy/agentos-api --tail=100` |
| Edge Gateway | `kubectl --context kind-agentos logs -n agentos deploy/agentos-edge-gateway --tail=100` |
| Worker (Temporal) | `kubectl --context kind-agentos logs -n agentos deploy/agentos-worker --tail=100` |
| DB | `kubectl --context kind-agentos exec -n agentos-infra postgres-postgresql-0 -- env PGPASSWORD=agentos psql -U agentos -d agentos -c '<sql>'` (bảng: `edge_devices`, `edge_jobs`, `edge_policy_packs`, `skill_recordings`) |
| Nhật ký job trên máy | `~/Library/Application Support/vn.frt.raicowork/edge-journal/<device_id>/` |

## 4. Khi không chạy — đọc theo triệu chứng

| Triệu chứng | Nghĩa là gì | Làm gì |
|---|---|---|
| App luôn báo **"chưa nối tiện ích trình duyệt"** | Cổng native chưa mở: SW chỉ nối ở `onInstalled`/`onStartup` | Bấm **↻** trên `chrome://extensions`; vẫn không thì thoát hẳn Chrome rồi mở lại. Chrome tắt service worker khi rảnh ⇒ mở sẵn cửa sổ **service worker** trong lúc test |
| Chrome log `native host has exited` | Chrome chạy được binary nhưng nó thoát | Xem stderr trong console SW: `exit=native_app_not_running` ⇒ **app chưa mở**; `exit=native_origin_rejected` ⇒ id trong `allowed_origins` hoặc trong `AGENTOS_COWORK_EXTENSION_ID` không khớp |
| Chrome log `Specified native messaging host not found` | Chrome không thấy manifest | Chạy lại script §1.2; kiểm đúng profile/browser (Edge/Brave/Chromium là thư mục khác) |
| Script cảnh báo *"does not carry the native-host name"* | Binary là bản **0.1.8 hoặc cũ hơn** (chưa có cầu nối) | `./scripts/cowork-release.sh --install` rồi chạy lại script |
| Đăng nhập app xoay vòng / báo `add_hosts_entry` | Trình duyệt hệ thống không tới được issuer | Issuer local là `agentos.test` (R-8) ⇒ thêm dòng `127.0.0.1 agentos.test s3.agentos.test` vào `/etc/hosts`; thiếu dòng hosts |
| Run đứng ở `awaiting_device` | Không có máy nào online của user đó | Mở app, kiểm `api .../api/devices` xem `online:true` |
| Job về `grant_miss` | Đọc ngoài thư mục đã cấp | Cấp lại grant đúng thư mục (KB-4) |

## 5. Dọn sau khi test

```bash
rm -f "$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts/vn.frt.raicowork.host.json"
launchctl unsetenv AGENTOS_COWORK_EXTENSION_ID        # nếu có đặt
# gỡ extension: chrome://extensions → Remove
# thu hồi máy: KB-6 (giữ lại dấu vết audit, không xoá dòng)
```

Giữ nguyên app trong `/Applications` — updater sẽ tự thấy bản sau trên feed.
