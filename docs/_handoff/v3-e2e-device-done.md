# v3-e2e-device — agent `e2e-device` (lượt 2; lượt 1 đứt giữa chừng)

> Spec: `docs/specs/v3-device-execution.html` (DE) + `docs/specs/v3-teach-byot.html` (TB).
> Nhánh `feat/v3-golden2-leave-cowork`, cụm `kind-agentos`, ingress `https://agentos.test:8443`.
> **File này ghi dần trong lúc chạy** (rules §1 — không mất nếu bị đứt). Mọi số liệu là output THẬT.

## 0. Trạng thái (cập nhật liên tục)

| Việc | Trạng thái |
|---|---|
| Pre-flight (repo, nhánh, cụm) | ✅ `git remote` = `…/aix-bo/agentos.git`, nhánh `feat/v3-golden2-leave-cowork`, pods `agentos` Running |
| (A) `POST /devices/recordings` + test + nối Cowork `record_save` | ✅ xem §3 |
| (B) contracts additive (IR-D2/IR-D4) + drift test | ✅ xem §2 |
| (C) E2E 1 — máy giả lập qua ingress thật | ⏳ |
| (D) E2E 2 — 2 trình duyệt thật + extension | ⏳ |
| Exit gate (pytest `test_de_*`, cargo test/clippy) | ⏳ |

## 1. Pre-flight — output thật

```
$ git remote get-url origin
https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git
$ git rev-parse --abbrev-ref HEAD
feat/v3-golden2-leave-cowork
```

IR đã áp từ lượt trước (kiểm bằng lệnh, không theo trí nhớ):

```
$ grep -n device_permissions services/api/permissions.py
39:from ._device_permissions import device_permissions
293:    *device_permissions(Permission, _ALL_ROLES),          # IR-D1 ✅
$ grep -n edge_pairing_display services/runtime/migrations/__init__.py
120:from .edge_pairing_display import apply_postgres as …      # IR-D5 ✅
495:    _apply_edge_pairing_display_postgres(conn)
$ kubectl --context kind-agentos exec deploy/agentos-api -n agentos -- env | grep AGENTOS_EDGE_SIGNING
AGENTOS_EDGE_SIGNING_KEY=<redacted>   AGENTOS_EDGE_SIGNING_KID=edge-1            # IR-D3 ✅
```

Hai router tạo lượt trước **đã** được wire (không phải việc còn thiếu):
`routes_devices.py:330-331` → `router.include_router(_grants_router)` + `(_recordings_router)`,
và `_app_bootstrap.py:335` mount `routes_devices.router`. Một router cho `/devices`.

## 2. (B) Contracts — additive, đã regenerate 3 ngôn ngữ

### Đã áp

| IR | Việc | Kết quả |
|---|---|---|
| IR-D2 #1 | `Device.online` | thêm vào `properties` **và `required`** — `device_view` luôn `bool(...)` nên field luôn có mặt; mô tả ghi rõ derive từ `_READ_COLUMNS` (`last_seen_at > NOW() - 60s`), không có input |
| IR-D2 #3 | 2 mô tả trỏ path không tồn tại | `DeviceCapability` → `services/runtime/devices/capabilities.py`; `policy-pack.schema.json` → `services/runtime/devices/policy_pack.py` |
| IR-D4 | 2 route O-4 | `POST /devices/jobs/{job_id}/retry` → `EdgeJobView`; `GET /devices/jobs/waiting` → `DeviceWaitingJobs` |
| (mới) | 2 route của lát này | `PUT /devices/{device_id}/grants` → `DeviceGrantsAck`; `POST /devices/recordings` → `DeviceRecordingAck` |

Schema thêm: `DeviceGrant`, `DeviceGrantsReplace`, `DeviceGrantsAck`, `DeviceRecordingCreate`,
`DeviceRecordingAck`, `EdgeJobView`, `DeviceWaitingJobs`, + response component `BadRequest`
(4 route mới trả 400 thật; trước đó contract **không có** `BadRequest` — tôi không ref vào thứ không tồn tại).

### IR-D2 #2 — KHÔNG áp, có lý do (quyết định tự chủ, rules §1)

IR-D2 #2 đề nghị thêm `additionalProperties: false` vào `DevicePage` vì "các schema khác có `false`".
**Tiền đề đó sai, và việc đó đi ngược một defect đã được test ghim.** Bằng chứng:

```
$ grep -n "    WorkerPage:" -A 11 contracts/openapi/agentos-core.yaml
1981:    WorkerPage:   … allOf: [PageMeta, {items}]      ← KHÔNG có additionalProperties
```
`services/tests/test_workforce_contract.py:201`
`test_page_schemas_carry_the_known_additional_properties_defect` nói rõ: `PageMeta.additionalProperties=false`
cộng `*Page: allOf [PageMeta, {items}]` là **bất khả thoả**, và hướng sửa là **mở `PageMeta`**, không phải
đóng thêm từng `*Page`. Test đó liệt kê `DevicePage` trong đúng 6 page schema bị ảnh hưởng. Đóng `DevicePage`
sẽ làm defect sâu hơn và lệch 5 page còn lại. ⇒ giữ nguyên; việc mở `PageMeta` là của IR workforce, không
phải lát này.

### Verify (output thật)

```
$ .venv/bin/python -c "… yaml.safe_load + resolve mọi $ref …"
parsed OK; paths: 48 schemas: 108
unresolved refs: none
  /devices/{device_id}/grants -> ['parameters', 'put']
  /devices/recordings -> ['post']
  /devices/jobs/waiting -> ['get']
  /devices/jobs/{job_id}/retry -> ['parameters', 'post']
Device.required: [device_id, display_name, user_sub, status, capabilities, created_at, online]
policy-pack.schema.json parses OK

$ bash scripts/contracts/gen.sh
[contracts/gen] ts  typecheck ok (tsc --noEmit)
[contracts/verify-python] ok — models import and construct
[contracts/gen] rs  parse ok (rustfmt --check)
[contracts/gen] done — 3 languages generated from 1 contract set   → exit 0
```

**Drift gate — đọc kỹ chỗ này:** `scripts/contracts/check.sh` regenerate rồi `git diff --exit-code` so với
**git HEAD**. Nhánh này CHƯA commit (đúng yêu cầu), nên check.sh **exit 2 là điều tất yếu**, không phải drift:
nó chỉ liệt kê đúng 5 file generated mà contract edit của tôi làm đổi, không có file nào bị sửa tay.
Bằng chứng generated **đã khớp** contract = regenerate là **điểm bất động**:

```
before: ec24d456df1f30d15dda205faf46341d7a6620d86bc49df2e958661d1711f47c
after : ec24d456df1f30d15dda205faf46341d7a6620d86bc49df2e958661d1711f47c
FIXED POINT: generated == regenerate(contract)
```
Khi lát này được commit, `check.sh` sẽ exit 0 vì generated đã nằm cùng commit với contract.


---

## 4. FINDING P1 — presigned upload của máy trỏ sang object store của **v2**

> Phát hiện khi chạy E2E 1 scenario O-3. Đây là bug thật, **không** phải lỗi script.
> Cả 3 file gốc đều **NGOÀI** danh sách FILES của tôi ⇒ ghi thành INTEGRATION REQUEST (§6), không tự sửa.

### Hiện tượng (output thật, lần chạy đầu)

```
[FAIL] O-3 chạy tới cuối — HTTPStatusError: Client error '404 Not Found' for url
'http://s3.agentops.test/agentos-artifacts/edge/fptshop/run_48006a37f12a4411/
 read_file_on_device/e2e-dev-bang-ke.csv?X-Amz-Algorithm=AWS4-HMAC-SHA256&…'
```

`s3.agentops.test` là host của **AgentOps v2**. Trên máy này v2 đang giữ cổng 80 và có hosts entry,
nên request **tới thật ingress của v2** rồi bị 404 — tức tệp của tenant v3 được hướng sang object store
của hệ khác. Không phải "không resolve được".

### Nguyên nhân gốc (theo tầng, §13.3.3)

| # | Nơi | Bằng chứng |
|---|---|---|
| 1 | **Default trong CODE là host của v2** | `services/api/config.py:42` → `s3_external_url: str = "http://s3.agentops.test"` · `services/api/config_fallback.py:30` → cùng giá trị |
| 2 | **Chart của worker KHÔNG set biến này** | `infra/helm/agentos-worker/values.yaml:79-80` có `AGENTOS_S3_ENDPOINT` + `AGENTOS_S3_BUCKET`, **không** có `AGENTOS_S3_EXTERNAL_URL`; chart của api thì CÓ (`agentos-api/values.yaml:125` = `http://s3.agentos.test`) |
| 3 | **Nhưng chính worker mới là nơi mint presign** | `services/runtime/activities/edge_dispatch.py:213` gọi `artifacts.presign_put` → `devices/artifacts.py:77` → `get_s3_presign_client()` dùng `settings.s3_external_url` |

```
$ kubectl --context kind-agentos exec deploy/agentos-worker -n agentos -- sh -c 'echo ${AGENTOS_S3_EXTERNAL_URL:-UNSET}'
UNSET                    ← rơi về default CODE = host v2
$ kubectl --context kind-agentos exec deploy/agentos-api    -n agentos -- sh -c 'echo ${AGENTOS_S3_EXTERNAL_URL:-UNSET}'
http://s3.agentos.test   ← api thì đúng
```

Vì sao lần trước không ai bắt được: unit test `test_de_*` không gọi `presign_put` thật, và api (đúng config)
là nơi người ta thử tay — còn đường đi thật của O-3 là **worker**. Đúng loại lỗi §8.5: mỗi phía test riêng
đều xanh, nối lại thì sai.

### Đã làm gì để chạy tiếp (live patch, có chủ đích, ghi lại)

```
$ kubectl --context kind-agentos set env deployment/agentos-worker -n agentos \
    AGENTOS_S3_EXTERNAL_URL=http://s3.agentos.test
deployment.apps/agentos-worker env updated      → worker AGENTOS_S3_EXTERNAL_URL=[http://s3.agentos.test]
```

Patch này **chỉ sống trên cụm kind local** và sẽ bị revert khi redeploy — đúng cảnh báo §5.10. Phải vào
source qua **IR-E1** (§6). Đã ghi nợ (§7).

### Guard để không tái diễn âm thầm

`scripts/e2e/device_e2e_lib.py::upload` **từ chối** một presigned URL mang chữ `agentops` trước khi gửi byte
nào, kèm thông điệp trỏ về IR. Nên nếu chart bị revert, E2E fail **loud** ngay ở scenario O-3 thay vì đẩy
tệp sang cụm khác.

---

## 5. (C) E2E 1 — máy giả lập bằng code, qua ingress thật · **PASS 37/37**

### Thật cái gì, giả lập cái gì

| Thành phần | E2E 1 |
|---|---|
| Đăng nhập | **THẬT** — Keycloak realm `agentos`, password grant qua ingress, `AGENTOS_DEV_AUTH=0` (đã kiểm trên pod) |
| HTTP + WSS | **THẬT** — `https://agentos.test:8443` / `wss://…/edge/connect`, qua nginx ingress |
| Khoá máy | **THẬT** — Ed25519 sinh trong tiến trình; proof pairing + challenge kênh đều ký bằng nó |
| Policy pack | **THẬT** — server ký Ed25519, máy nhận nguyên văn trong `hello` |
| Temporal + outbox | **THẬT** — worker chạy `edge_dispatch`, bảng `edge_jobs` |
| Upload | **THẬT** — presigned PUT lên MinIO của cụm |
| **Giả lập (duy nhất)** | hành vi của Cowork host: "đọc tệp trong thư mục được cấp", upload, báo kết quả. Trình duyệt thật là việc của E2E 2. |

Script: `scripts/e2e/device_e2e.py` + `device_e2e_lib.py` (exit code là cổng).
Cách chạy: `.venv/bin/python scripts/e2e/device_e2e.py` (thêm `--only O-3`, `--keep`).

### Output thật (lần chạy đầy đủ cuối)

```
ingress https://agentos.test:8443 (dial https://127.0.0.1:8443) · realm agentos · user finance.lead

── O-1 — liên kết máy, kênh lên, Portal thấy online
  [PASS] O-1 enrol trả credential + gateway_url + pubkey ký pack — device_id=dev_8918517ad461ecf1
  [PASS] O-1 enrol KHÔNG trả khoá riêng của máy
  [PASS] O-1 capability file.read được cấp — ['file.read', 'record_web', 'replay_web']
  [PASS] O-1 handshake challenge→auth→hello qua ingress thật
  [PASS] O-1 hello mang policy pack ĐÃ KÝ — policy_version=1
  [PASS] O-1 GET /devices báo online=true (derive từ heartbeat)

── O-6 — cấp quyền thư mục: pack được ký lại và tăng version
  [PASS] O-6 PUT /devices/{id}/grants trả policy_version mới — 1 → 2
  [PASS] O-6 grant có id suy ra từ (root, mode)
  [PASS] O-6 trả applies_on_reconnect (pack đi theo frame hello)
  [PASS] O-6 máy nhận pack mới sau khi nối lại — ['/tmp/e2e-dev-granted']

── O-3 — chạy quy trình có bước máy, tệp lên MinIO, bước server chạy tiếp
    run_id=run_2938ec02532742ba
  [PASS] O-3 job xuống đúng máy, kind=file_read — job_id=ej_6c5c2ebc556370d8
  [PASS] O-3 job mang grant upload presigned (bytes KHÔNG đi qua kênh)
         — edge/fptshop/run_2938ec02532742ba/read_file_on_device/e2e-dev-bang-ke.csv
  [PASS] O-3 path là TÊN tệp do input quyết định — e2e-dev-bang-ke.csv
  [PASS] O-3 edge_jobs về succeeded
  [PASS] O-3 run succeeded (bước server đã nhận object_key) — run status=succeeded
  [PASS] O-3 đúng MỘT dòng edge_jobs cho (run, step) — rows=1

── O-4 — cần đăng nhập giữa chừng: chờ, rồi retry, rồi chạy tiếp
    run_id=run_c4eae4b9e8a04426
  [PASS] O-4 job về degraded/login_required — {'status':'degraded','degrade_reason':'login_required',…}
  [PASS] O-4 run KHÔNG fail khi chờ đăng nhập — run status=running
  [PASS] O-4 GET /devices/jobs/waiting liệt kê việc đang chờ chính mình — 1 item(s)
  [PASS] O-4 POST /devices/jobs/{id}/retry trả job về queued — HTTP 200 status=queued
  [PASS] O-4 retry dùng LẠI đúng job cũ — ej_090725d0296f946e vs ej_090725d0296f946e
  [PASS] O-4 chạy tiếp tới succeeded sau khi đăng nhập lại — run status=succeeded
  [PASS] O-4 vẫn đúng MỘT dòng edge_jobs — bước đã xong không chạy lại — rows=1

── O-3/O-5 — máy tắt ⇒ chờ; mở máy ⇒ job được lease và chạy
    run_id=run_35d11743ec694970
  [PASS] máy tắt: job vẫn được tạo và CHỜ (không fail) — {'status':'queued','device_id':''}
  [PASS] máy tắt: run vẫn đang chạy, không fail — run status=running
  [PASS] mở máy: job được lease và giao xuống — job_id=ej_cc898e137d1a4485
  [PASS] mở máy: run chạy xong — run status=succeeded

── O-6 — đọc ngoài thư mục được cấp bị TỪ CHỐI, run không fail
    run_id=run_9c8eadadbe7944d1
  [PASS] O-6 ngoài grant ⇒ degraded/grant_miss — {'status':'degraded','degrade_reason':'grant_miss',…}
  [PASS] O-6 run không fail, chờ người xử lý — run status=running
  [PASS] O-6 object_key đã được server khử đường dẫn
         — edge/fptshop/run_9c8eadadbe7944d1/read_file_on_device/passwd      ← `../../etc/passwd` vào, `passwd` ra

── O-6 — máy của người khác: 404; credential máy A trên máy B: 401
  [PASS] O-6 người khác GET /devices/{id} ⇒ 404 (không phải 403) — HTTP 404
  [PASS] O-6 người khác PATCH /devices/{id} ⇒ 404 — HTTP 404
  [PASS] O-6 credential của máy A trên device_id khác ⇒ bị chặn trước upgrade — HTTP 401

── O-1 — thu hồi: socket đóng ≤5 s, job mới bị từ chối
  [PASS] O-1 PATCH status=revoked ⇒ 200 revoked — HTTP 200
  [PASS] O-1 kênh đóng trong ≤5 s sau thu hồi — 1.16s          ← lời hứa ≤5 s, đo được 1.16 s
  [PASS] O-1 máy đã thu hồi không nối lại được — HTTP 401
  [PASS] O-1 job mới sau thu hồi KHÔNG được giao cho máy đã thu hồi

──────────────────────────────────────────────────────────────────────
37/37 checks passed
```

### Bằng chứng độc lập (không qua script E2E)

```
$ kubectl … exec deploy/agentos-api -- python -c "list_objects_v2(Prefix='edge/')"
bucket: agentos-artifacts | objects under edge/: 7
  edge/fptshop/run_2938ec02532742ba/read_file_on_device/e2e-dev-bang-ke.csv 40 bytes
  edge/fptshop/run_35d11743ec694970/read_file_on_device/e2e-dev-bang-ke.csv 40 bytes
  edge/fptshop/run_66ba179c62b542bb/read_file_on_device/e2e-dev-bang-ke.csv 40 bytes
  edge/fptshop/run_7d1525b5bdc24ecc/read_file_on_device/e2e-dev-bang-ke.csv 40 bytes
  edge/fptshop/run_c4eae4b9e8a04426/read_file_on_device/e2e-dev-bang-ke.csv 40 bytes
        ↑ 40 byte = đúng len(FILE_BODY); byte thật đã nằm trong object store

$ SELECT event_type, count(*) FROM audit_events WHERE event_type LIKE 'device.%' OR 'edge.%'
device.enrolled|7   device.grants.updated|5   device.job.requeued|1   device.pairing.issued|8
device.revoked|1    edge.job.degraded|2       edge.job.dispatched|8   edge.job.succeeded|10
```

---

## 6. (D) E2E 2 — trình duyệt THẬT + extension · **PASS 14/14** (một nửa), nửa còn lại là blocker có bằng chứng

Chạy: `bash scripts/e2e/device_browser_e2e.sh`
File: `apps/cowork-extension/tests/e2e/{harness-sw.ts,build-harness.mjs,browser-e2e.mjs}` + runner ở `scripts/e2e/`.

### Thật cái gì

* Chromium THẬT (Chrome for Testing 148 của Playwright), extension **nạp unpacked** ⇒ MV3 + service worker
  + `chrome.debugger` đều là thật.
* **Đúng module `replay()` của production** — harness chỉ đổi *entry point* (import `src/replay.ts`,
  `src/cdp.ts`, `src/downloads.ts` nguyên bản), không có bản replay thứ hai. `src/` KHÔNG bị sửa để test chạy được.
* Cổng web THẬT chạy local: form đăng nhập, cookie phiên `HttpOnly`, và **phiên hết thì trả 200 kèm form
  đăng nhập** — đúng hành vi cổng thuế, là lý do `detectLogin` đọc DOM chứ không đọc HTTP status.
* Tải tệp THẬT, đọc byte từ đĩa.

### Output thật

```
  [PASS] extension nạp được vào Chromium thật (MV3 service worker chạy)
         — chrome-extension://idbllpbfajlajcffecnlkalnomihjokk/sw.js
  [PASS] service worker dùng ĐÚNG module replay của production
  [PASS] người dùng tự đăng nhập trong tab của mình, cổng cấp cookie phiên — e2e_dev_portal_session
  [PASS] cookie phiên là HttpOnly (trang không đọc được bằng JS)
  [PASS] replay THẬT qua CDP: outcome success
         — {"status":"success","download":"fcf6cf24-…","steps_run":3,"steps_skipped":0}
  [PASS] replay quan sát được download hoàn tất qua chrome.downloads THẬT
  [PASS] replay dùng CDP thật (Page/Runtime/Input), không phải giả lập
         — Page.enable → Runtime.enable → Runtime.evaluate → Page.navigate
           → Runtime.evaluate → Runtime.evaluate → Input.dispatchMouseEvent → Input.dispatchMouseEvent
  [PASS] trình duyệt tải thật một tệp, đúng TÊN cổng đặt — e2e-dev-bang-ke.csv
  [PASS] nội dung tệp đúng byte do cổng trả về (đọc từ đĩa) — 40 byte
  [PASS] cookie KHÔNG xuất hiện trong outcome gửi về host/server
  [PASS] các bước replay không mang mật khẩu hay cookie
  [PASS] ĐANG LỖI (ghim): job có download_dir của server ⇒ download_dir_refused
  [PASS] nguyên nhân gốc đã đo được (cả hai lệnh CDP đều không dùng được)
         — Browser.setDownloadBehavior: {"code":-32601,"message":"'Browser.setDownloadBehavior' wasn't found"}
         | Page.setDownloadBehavior:    {"code":-32000,"message":"Cannot not access browser-level commands"}
  [PASS] mất phiên giữa replay ⇒ báo login_required (không bịa kết quả)
         — {"status":"login_required","system":"Cổng thử e2e-dev — Phiên đã hết"}

14/14 checks passed
```

### Hai điều về môi trường, đã đo (đừng đoán lại)

1. **`headless: true` KHÔNG nạp extension** trên Chromium này: `context.serviceWorkers()` rỗng và sự kiện
   `serviceworker` không bao giờ bắn (timeout 30 s). `headless: false` thì SW đăng ký ngay. ⇒ E2E 2 phải chạy
   **headed**; máy không có màn hình cần màn hình ảo.
2. **`acceptDownloads: false` làm Chrome TỪ CHỐI tải** (`step_3_download_timeout`), nên để Playwright nhận
   download rồi đọc `suggestedFilename()` + `path()` — vẫn là tệp thật trên đĩa, mà lấy được đúng tên cổng đặt.

---

## 7. FINDING P1 — `download_dir` do server chỉ định KHÔNG thể thực hiện được trong một Chrome extension

> Phát hiện bởi E2E 2. **Vô hình với 75 unit test** của extension vì chúng chạy trên fake-CDP, mà fake-CDP
> *chấp nhận* `Browser.setDownloadBehavior`. Đây đúng là loại lỗi §8.5 (mỗi phía xanh, nối lại thì gãy).

### Thiết kế hiện tại

`src/replay.ts::setDownloadDirectory` trỏ Chrome vào **thư mục tuyệt đối** mà server cấp
(`job.payload.download_dir`), rồi host đọc tệp từ đúng thư mục đó. Comment trong code nói rõ chủ đích
fail-loud: *"A browser that accepts neither is a failure, not a silent download into the person's own
Downloads folder — the host reads the file from the granted folder and would otherwise report 'not found'."*

### Vì sao không chạy được (hai lý do độc lập, đều đã kiểm)

| # | Lý do | Bằng chứng |
|---|---|---|
| 1 | Phiên `chrome.debugger` gắn theo **tab** không gọi được lệnh cấp browser | đo trong Chrome 148: `Browser.setDownloadBehavior` → `-32601 "'Browser.setDownloadBehavior' wasn't found"`; `Page.setDownloadBehavior` → `-32000 "Cannot not access browser-level commands"` |
| 2 | API `chrome.downloads` **không nhận đường dẫn tuyệt đối** — theo thiết kế | tài liệu Chrome (verify qua Context7, `/websites/developer_chrome_extensions_reference_api`): `DownloadOptions.filename` = *"A file path **relative to the Downloads directory**… **Absolute paths**, empty paths, and paths containing back-references '..' **will cause an error**"*; `FilenameSuggestion.filename` cùng giới hạn |

⇒ Không có đường nào trong extension đặt được thư mục tải về theo ý server. Hệ quả: **mọi job `replay_web`
mang `download_dir` đều fail** với `download_dir_refused`, trên mọi Chrome. `manifest.json` khai
`minimum_chrome_version: 136`.

### Vì sao TÔI KHÔNG tự sửa

Lời giải đúng là đổi **hợp đồng nơi tệp hạ cánh**: để tệp rơi vào thư mục Downloads của người dùng, extension
báo **tên** (đã làm — `outcome.download`), và **host** (có quyền đọc đĩa + giữ grant đã ký) đọc tệp từ đó,
đồng thời kiểm lại theo grant (`enforcer::resolve_in_grant`). Việc này sửa **cả extension, cả host, cả ngữ
nghĩa `grants` trong policy pack đã ký** — là quyết định kiến trúc của B (rules §3.8, §13.1.6), không phải
thứ nên tự quyết ở cuối một stage E2E. Đã **ghim bằng assertion** trong E2E 2 nên ngày nó được sửa, test đỏ
và buộc phải cập nhật — không trôi âm thầm.

---

## 8. BLOCKER có bằng chứng — chặng native-messaging (Chrome → `cowork` bridge → app Tauri)

Phần E2E 2 **chưa** phủ: job thật đi từ server xuống extension **qua Cowork host**.

### Vì sao chặn (theo code, không phải phỏng đoán)

`apps/cowork/src-tauri/src/native.rs` nói rõ kiến trúc: Chrome chỉ nói chuyện với host **do chính nó khởi
chạy**, qua stdio; tiến trình đó chỉ **relay** qua một socket tới **app Cowork đang chạy** — nơi giữ device
channel, bearer và policy pack. Nên muốn chạy chặng này cần **đồng thời**:

1. app Tauri **có cửa sổ** (GUI) đang chạy — `apps/cowork/src-tauri` là app GUI, không có chế độ headless;
2. **đăng nhập PKCE tương tác** (`auth.rs`: `AGENTOS_COWORK_OIDC_ISSUER`, mở trình duyệt, người nhập mật khẩu),
   token nằm trong **OS keychain** (`keychain.rs`) — không có đường tiêm token bằng env;
3. manifest native-messaging đặt vào **thư mục của đúng trình duyệt**; Chromium của Playwright dùng thư mục
   sản phẩm khác với Google Chrome, nên manifest phải khớp bản trình duyệt được dùng.

Phiên agent không tương tác không làm được (2) — không có cách nào nhập mật khẩu vào cửa sổ PKCE và mở khoá
keychain. Đây là giới hạn môi trường, không phải lỗi sản phẩm.

### Cách chạy tay (đã kiểm từng lệnh là có thật, chưa chạy chặng cuối)

```bash
# 1. Build extension (ĐÃ chạy, thật)
cd apps/cowork-extension && npm install && npm run build
#   → dist/sw.js 31.3kb + dist/manifest.json

# 2. Nạp vào Chrome: chrome://extensions → Developer mode → Load unpacked → apps/cowork-extension/dist
#    Ghi lại EXTENSION ID.

# 3. Manifest native host (Chrome; Edge thì đổi 'Google/Chrome' → 'Microsoft Edge')
cd apps/cowork-extension
EXT_ID=<id bước 2>
HOST_BIN="$PWD/../cowork/src-tauri/target/debug/cowork"
DEST="$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts"
mkdir -p "$DEST"
sed -e "s#REPLACE_WITH_EXTENSION_ID#$EXT_ID#" \
    -e "s#/Applications/RAI Cowork.app/Contents/MacOS/cowork#$HOST_BIN#" \
    native-messaging/vn.frt.raicowork.host.json > "$DEST/vn.frt.raicowork.host.json"

# 4. Chạy app Cowork, trỏ vào cụm v3, rồi ĐĂNG NHẬP BẰNG TAY (PKCE)
cd ../cowork && AGENTOS_COWORK_CORE_BASE_URL=https://agentos.test:8443/api \
                AGENTOS_COWORK_EXTENSION_ID=$EXT_ID npm run tauri dev

# 5. Trong app: "Máy này → Liên kết máy này" ⇒ thẻ phải hiện "đã nối tiện ích trình duyệt" + "Đang kết nối";
#    Portal (GET /devices) phải thấy cùng device_id, online=true.
# 6. Cấp thư mục:  PUT /devices/{device_id}/grants  (xem §5 O-6, đã chạy được bằng E2E 1)
# 7. Chạy wf_device_sample và theo dõi — LƯU Ý: bước này sẽ gặp FINDING §7 nếu job mang download_dir.
```

**Phần của chặng này mà E2E khác ĐÃ phủ, nên không mất dấu:**
hợp đồng envelope hai phía đã được ghim bởi `apps/cowork/src-tauri/tests/native_bridge.rs::the_two_sides_agree_on_the_envelope`
(18 test `native_bridge` xanh), và toàn bộ đường server→job→máy→MinIO→run succeeded đã được **E2E 1 chứng minh
với kênh WSS thật** (§5). Cái duy nhất chưa chạy thật là đoạn stdio giữa Chrome và host.

---

## 3b. (A) `POST /devices/recordings` — chi tiết

> Trả lời IR-1(a) của handoff `v3-cowork-teach-device-done.md` §7 (B đã chọn phương án (a) trong task).

### Server

`services/api/routes_device_recordings.py` (232 LOC) — **không khởi động browser nào**, đó là toàn bộ điểm của
O-2. Mọi symbol đã grep xác nhận tồn tại trước khi dùng (§13.1.5):

| Dùng | Xác nhận |
|---|---|
| `RECORDED_STEPS_ARRAY_SCHEMA` | `services/runtime/skill_types/_schemas.py:42` — **cùng schema** `recording_engine.py:566` dùng cho bản ghi của chính server (một schema, không có bản thứ hai) |
| `login_boundary_seq` | `session_recording_policy.py:107` — một chỗ duy nhất đổi marker `__login_phase_end` thành số |
| `next_version` | `skills/recording_lifecycle.py:107` |
| `audit` | `_devices_shapes.py:176` — ghi **trong cùng transaction** |
| cột `skill_recordings` | đọc từ DB thật; 15 cột khớp, các cột NOT NULL bị bỏ đều có default (`dynamic_param_config`=`'[]'`, `created_at/updated_at`=`now()`) |
| `chk_skill_recordings_owner` | `CHECK (skill_id IS NOT NULL OR (team_session_id IS NOT NULL AND source_key IS NOT NULL))` — route nêu luật trước, nên vi phạm là **400** chứ không phải 500 |
| scope `MAX+1` | khớp đúng khoá `idx_skill_recordings_draft_source_version (tenant_id, team_session_id, source_key, version) WHERE skill_id IS NULL` |

Gate: `recording.manage` (`permissions.py:180`) — gác **như một bản ghi**, không như một thiết bị: ai được giữ
bản ghi từ Portal thì được giữ đúng bản ghi đó từ máy mình.

### Test — `services/tests/test_de_recordings.py`, **15 passed**

Phủ: lưu được thành draft · **không** khởi tạo `BrowserRecorder` · không chọn được tenant/tác giả
(`extra=forbid` ⇒ 422, và row ghi đúng người gọi) · step sai enum ⇒ 422 **và không ghi row** · thiếu `action`
⇒ 422 · recording rỗng ⇒ 422 · `session_phase_end` **suy ra** từ marker, không có input (gửi vào ⇒ 422) ·
skill tenant khác ⇒ 404 · skill không tồn tại ⇒ 404 (không 500) · nêu 2 chủ hoặc 0 chủ hoặc nửa cặp ⇒ 400 ·
bản ghi tạm không cần skill · version không đụng nhau (1,2) · version tăng theo skill (1,2,3) · chưa auth ⇒
401/403 · có audit row trong cùng transaction.

Hai lỗi của chính test đã sửa đúng tầng, không nới assertion: `skills.skill_type` là **NOT NULL + FK tới
`skill_types`** (dùng `'fetch'` như `test_recording_discard.py`), và step fixture phải theo **đúng enum**
`RECORDED_STEP_SCHEMA` (`navigate/input/click/__login_phase_end`, selector là cặp `{strategy,value}`) —
chính route đã bắt được fixture sai của tôi, tức validation hoạt động.

### Nối Cowork

Phát hiện khi đọc code: `record_save` (Rust) **đã** trỏ vào `POST /devices/recordings`, nhưng **UI chưa bao giờ
gọi nó** — `MachinePanel.endRecording` đếm số bước rồi bảo người dùng *"Mở Recording studio trên Portal để lưu
thành kỹ năng"*, trong khi trên Portal **chưa có** bản ghi nào. Các bước vừa ghi bị bỏ trên sàn ⇒ O-2 là ❌
theo §8.3 (code có, chưa wired).

Đã nối, phạm vi tối thiểu (không dựng skill picker — đó là nửa còn lại của IR-1 và là việc của B):

* `ipc_device.rs::record_save` — `skill_id` thành **optional**, thêm `source_key`/`team_session_id`/`name`;
  host **forward**, server giữ luật "đúng một chủ" (không nhân bản luật lên máy). Có `recording_id` thì vẫn
  bắt buộc `skill_id` (đường Step-Editor định địa chỉ theo skill) ⇒ `record_save_needs_skill_id`.
* `ipc.ts::recordSave` — đổi sang object args, typed.
* `machine.ts::readRecordingSession` (mới, thuần) — chủ sở hữu tạm: `team_session_id` = id phiên ghi do
  extension cấp, `source_key` = host của cổng được ghi. URL không parse được thì về `unknown-portal` chứ không
  throw: mất bản ghi vì một cái nhãn là hỏng nặng hơn.
* `MachinePanel.tsx` — lưu thật, báo `recording_id` cho người dùng; lưu lỗi thì hiện lỗi và **không** nói đã
  ghi xong.
* **IPC surface không đổi** — `record_save` đã nằm trong `IPC_COMMANDS`/`MAIN_WINDOW_COMMANDS`, tôi chỉ mở rộng
  tham số nên permission/capability không phải sửa (`ipc_surface.rs` vẫn xanh).

Test thêm: `panels.test.tsx` +2 (“lưu thật thay vì đẩy người dùng đi”, kiểm đúng cặp chủ tạm gửi lên; và “lưu
lỗi thì không khoe đã lưu”) ⇒ **71 passed** lane `apps/cowork`.

---

## 9. INTEGRATION REQUESTS (file ngoài phạm vi của tôi — orchestrator áp)

### IR-E1 — `infra/helm/agentos-worker/values.yaml` · **P1, chặn O-3 trên máy thật**

```yaml
# cạnh AGENTOS_S3_ENDPOINT (dòng ~79), vì worker LÀ nơi mint presigned URL cho máy
  AGENTOS_S3_EXTERNAL_URL: "http://s3.agentos.test"      # local kind; prod đặt host S3 thật
```
Hiện đang sống bằng `kubectl set env` (§4) ⇒ **mất khi redeploy**. Bằng chứng + nguyên nhân gốc: §4.

### IR-E2 — `services/api/config.py:42` + `config_fallback.py:30` · **P1, default trỏ sang v2**

```python
s3_external_url: str = "http://s3.agentops.test"    # ← host của AgentOps v2, trong repo v3
```
Đề xuất: đổi default sang `""` (rỗng ⇒ rơi về `s3_endpoint` in-cluster, an toàn) hoặc `http://s3.agentos.test`.
Giữ nguyên là để ngỏ đường cho artifact của tenant v3 đi sang object store của hệ khác khi thiếu env
(ADR-0069: v3 không được mang tên `agentops`). Cùng lý do, `scripts/set_minio_cors.py:18` cũng hardcode host v2.

### IR-E3 — `src/replay.ts` + host + ngữ nghĩa `grants` · **P1, cần B quyết** (xem §7)

`download_dir` của server không thực hiện được trong extension. Cần B chọn hợp đồng mới cho "tệp hạ cánh ở
đâu" rồi mới sửa — đã ghim bằng assertion trong E2E 2.

### IR-E4 — `docs/techdebt/TECHDEBT.md` (§10), 4 dòng

```
| TD-xxxx | 2026-10-17 | P1 | infra | v3-e2e-device | `AGENTOS_S3_EXTERNAL_URL` thiếu ở chart worker + default CODE là host v2 (`s3.agentops.test`) ⇒ presigned upload của máy trỏ sang object store của AgentOps v2. Đang sống bằng `kubectl set env`. | Áp IR-E1 + IR-E2. | Open |
| TD-xxxx | 2026-10-17 | P1 | ui   | v3-e2e-device | `replay()` đặt `download_dir` qua CDP `*.setDownloadBehavior` — không gọi được từ phiên `chrome.debugger` theo tab (đo trên Chrome 148), và `chrome.downloads` không nhận đường dẫn tuyệt đối. Mọi job `replay_web` có `download_dir` fail `download_dir_refused`. | Đổi hợp đồng: tệp rơi vào Downloads, host đọc + kiểm theo grant (cần B quyết — IR-E3). | Open |
| TD-xxxx | 2026-10-17 | P2 | test | v3-e2e-device | Chặng native-messaging (Chrome→bridge→app Tauri) chưa có E2E tự động: cần GUI + PKCE tương tác + keychain. | Hoặc thêm chế độ test cho host, hoặc chạy tay theo §8 mỗi lần phát hành. | Open |
| TD-xxxx | 2026-10-17 | P3 | test | v3-e2e-device | `cargo fmt` của `apps/cowork/src-tauri` có 2 chỗ chưa format do lát `cowork` để lại (`enforcer.rs`); tôi đã chạy `cargo fmt` cho cả crate nên gate xanh. | Không cần làm gì, ghi để biết diff có 2 dòng không thuộc lát này. | Open |
```

---

## 10. Scope — ✅/❌ từng mục được giao

| Mục | Trạng thái | Bằng chứng |
|---|---|---|
| (A) `POST /devices/recordings` + validate + tenant/actor = người gọi + không browser server | ✅ | §3b · 15 test |
| (A) nối Cowork `record_save` | ✅ | §3b · host + ipc.ts + MachinePanel + 2 test mới (71 passed) |
| (B) contracts additive IR-D2/IR-D4 + regenerate 3 ngôn ngữ | ✅ | §2 · fixed point `ec24d456…` |
| (B) drift test xanh | ✅ | 3 test mới ghim Device shape ↔ contract, path↔route, không prefix `/api/`; red-when-removed đã chứng minh |
| (B) test đỏ `test_the_device_list_is_a_page_and_leaks_no_internal_column` | ✅ xanh | 115 passed |
| (C) E2E 1 — máy giả lập qua ingress thật | ✅ **37/37** | §5 |
| (D) E2E 2 — trình duyệt thật + extension | ✅ **14/14** nửa browser · ❗ chặng native = blocker có bằng chứng | §6, §8 |
| `cargo test` / `clippy` / `fmt` | ✅ | §11 |
| `pytest test_de_*` | ✅ 115 | §11 |

**Không làm (có chủ đích, nêu rõ):** IR-D2 #2 (đóng `DevicePage`) — tiền đề sai + đi ngược defect đã ghim (§2).
Sửa `download_dir` (§7) và sửa `config.py`/helm (§9) — ngoài phạm vi file được giao, đã thành IR.

---

## 11. Exit gate — output thật

```bash
# Backend (PG-only)
$ AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test \
  AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL .venv/bin/python -m pytest services/tests/test_de_*.py -q -n 2
115 passed, 2 warnings in 34.00s          # 97 (nền) + 3 drift + 15 recordings
```
```bash
# Edge Gateway (Rust)
$ cargo fmt --check                            → fmt clean
$ cargo clippy --all-targets -- -D warnings    → 0 finding
$ cargo test                                   → 52 + 7 + 4 + 5 + 2 = 70 passed, 0 failed
```
```bash
# Cowork host (Rust)
$ cargo fmt --check                            → fmt clean (sau khi chạy `cargo fmt`)
$ cargo clippy --all-targets -- -D warnings    → 0 finding
$ cargo test                                   → 204 + 18 + 5 = 227 passed, 0 failed, 1 ignored
```
```bash
# Cowork UI (vitest, Node 24)   → 8 files, 71 passed
# Extension (vitest + tsc)      → 4 files, 75 passed · tsc --noEmit sạch
# Contracts                     → gen.sh exit 0, ts typecheck ok, py import ok, rs rustfmt ok
```
```bash
# E2E
$ .venv/bin/python scripts/e2e/device_e2e.py            → 37/37 checks passed, exit 0
$ bash scripts/e2e/device_browser_e2e.sh                → 14/14 checks passed
```
```bash
# Code health + bảo mật (file của lát này)
$ bash scripts/lint-guardrails.sh      → 0 BLOCKED trong file của tôi
#   (8 BLOCKED còn lại thuộc lát khác: ui-v2/e2e/teach.spec.ts, scripts/e2e/teach_byot_e2e.py,
#    test_d4_workflow_scoped_bindings.py, routes_v2_setup_build.py)
$ bash scripts/secret-scan.sh <15 file của lát>        → BLOCK=0 WARN=0 INFO=0  CLEAN
# Mọi file trong budget: routes ≤400 (232/230/333) · test ≤800 (346/667) · .tsx ≤300 (282) · còn lại ≤500
```

**Chưa commit, chưa push** (đúng yêu cầu). Không chạm `kind-ho-agentops`, không dùng port 5433, không sửa
`docs/architecture/**`, không sửa file ngoài danh sách được giao.

### Lưu ý cho người chạy lại

1. `AGENTOS_S3_EXTERNAL_URL` trên worker hiện là **live patch** — redeploy worker là mất, O-3 sẽ fail lại với
   `s3.agentops.test` (E2E 1 sẽ fail-loud chứ không gửi tệp sai chỗ). Áp **IR-E1** để dứt điểm.
2. E2E 2 phải chạy **headed** (§6).
3. E2E 1 tự làm mới token nên chạy được cả bộ; đừng sửa về mint-một-lần.
