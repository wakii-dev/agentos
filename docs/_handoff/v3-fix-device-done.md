# v3-fix-device — agent `fix-device`

> Spec: `docs/specs/v3-device-execution.html` (DE). Nhánh `feat/v3-golden2-leave-cowork`, cụm `kind-agentos`.
> Đóng 2 lỗi P1 của E2E device (`docs/_handoff/v3-e2e-device-done.md` §4, §7 — IR-E1/E2/E3) theo **quyết định B đã chốt**
> (AD-1, AD-2). **File ghi dần trong lúc chạy** (rules §1). Mọi số liệu là output THẬT.

## 0. Trạng thái (cập nhật liên tục)

| Việc | Trạng thái |
|---|---|
| Pre-flight (repo, nhánh) | ✅ xem §1 |
| AD-2 (IR-E1/E2) — presigned URL trỏ đúng MinIO của v3 | ✅ xem §3 |
| AD-1 (IR-E3) — tệp rơi vào Downloads, host kiểm + move vào grant | ✅ xem §4 |
| Xoá live-patch bằng `deploy-fast.sh --helm api worker` | ✅ §3.3 |
| E2E 1 (`device_e2e.py`, qua ingress thật) | ✅ **37/37**, exit 0 — §5 |
| E2E 2 (`device_browser_e2e.sh`, headed) | ✅ **17/17**, exit 0 — §6 |
| Spec §Design "Autonomous Decisions" AD-1/AD-2 | ✅ `docs/specs/v3-device-execution.html` (h3 trong §Design) |
| Exit gate (cargo ×2 · extension vitest/tsc/build · cowork UI · pytest · guardrails · scan) | ✅ xem §7 |
| Red test không do lát này (`test_config_sot_p5_clean`) | ✅ đã chứng minh + IR-F1 — §8 |
| Scope ✅/❌ từng mục được giao | ✅ 14/14 — §10 |

## 1. Pre-flight — output thật

```
$ git remote get-url origin
https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git      ← kết thúc aix-bo/agentos.git ✅
$ git branch --show-current
feat/v3-golden2-leave-cowork
```

## 2. Đọc trước khi viết (rules §13.1)

| # | Việc | Bằng chứng |
|---|---|---|
| 1 | Cổng ingress HTTP của cụm v3 | `infra/kind/cluster.yaml`: `containerPort: 80 → hostPort: 8080`; 443→8443. Port 80 là của v2 ⇒ external URL phải mang **`:8080`** |
| 2 | Host MinIO của v3 | `infra/helm/agentos-api/templates/minio-ingress.yaml` → `host: {{ .Values.minio.ingress.host }}`; `values.yaml:317` = `s3.agentos.test`; comment nói rõ **KHÔNG** rewrite Host (SigV4 ký `host`) |
| 3 | Mọi nơi dùng `s3_external_url` | `services/infra/s3_client.py:110` = `settings.s3_external_url or settings.s3_endpoint` ⇒ **rỗng là fallback an toàn sẵn có**, không phải hành vi mới |
| 4 | `/etc/hosts` KHÔNG có `s3.agentos.test` | `grep agentos /etc/hosts` → chỉ có dòng v2 (`agentops.test keycloak.test s3.agentops.test`) ⇒ cần DNS pin loopback ở Cowork + `--resolve` ở E2E |
| 5 | `.rs` KHÔNG bị size-gate | `scripts/lint-guardrails.sh:148` chỉ lấy `\.py$` / ts/tsx; budget áp cho py/ts/tsx |

---

## 3. AD-2 (IR-E1 + IR-E2) — presigned URL của máy phải tới được MinIO của v3

### 3.1 Đã sửa gì

| # | File | Thay đổi |
|---|---|---|
| 1 | `services/api/config.py` | `s3_external_url: str = ""` (trước: `"http://s3.agentops.test"` — host của **v2**) |
| 2 | `services/api/config_fallback.py` | cùng default rỗng (class hand-copied, sửa một bên là drift) |
| 3 | `infra/helm/agentos-worker/values.yaml` | **thêm** `AGENTOS_S3_EXTERNAL_URL: "http://s3.agentos.test"` cạnh `AGENTOS_S3_ENDPOINT` — cùng giá trị với chart api |
| 4 | `infra/helm/agentos-worker/values-local.yaml` | `http://s3.agentos.test:8080` |
| 5 | `infra/helm/agentos-api/values-local.yaml` | `http://s3.agentos.test:8080` (byte-identical với worker) |
| 6 | `scripts/set_minio_cors.py` | endpoint + origin về v3 (`s3.agentos.test:8080` / `https://agentos.test:8443`) |
| 7 | `apps/cowork/src-tauri/src/http.rs` | **đã có sẵn** `s3.agentos.test` trong `SELF_SIGNED_HOSTS` + 2 test (`accepts_self_signed`, `sandbox_address`) — kiểm bằng `git diff`, không sửa lại |

**Rỗng là an toàn, không phải để trống:** `services/infra/s3_client.py:110` = `settings.s3_external_url or settings.s3_endpoint` ⇒ thiếu env thì rơi về endpoint **nội bộ** (fail loud từ ngoài cụm), không bao giờ sang cụm khác.

**`:8080` là bắt buộc, không phải trang trí:** `infra/kind/cluster.yaml` map `containerPort 80 → hostPort 8080` (v2 giữ 80), và `minio-ingress.yaml` **cố ý không** rewrite Host vì SigV4 ký header `host`.

### 3.2 Hệ quả ở biên mà E2E bắt được (§8.5)

Thêm `:8080` làm **authority được ký** đổi từ `s3.agentos.test` thành `s3.agentos.test:8080`.
`scripts/e2e/device_e2e_lib.py::upload` gửi `Host: parsed.hostname` — **bỏ port** ⇒ chữ ký lệch ⇒ 403 SignatureDoesNotMatch.
Sửa: `Host: parsed.netloc` (giữ cả port). Comment ghi rõ vì sao.

### 3.3 Xoá live-patch — deploy bằng chart (output thật)

```
$ kubectl --context kind-agentos set env deployment/agentos-worker -n agentos AGENTOS_S3_EXTERNAL_URL-
deployment.apps/agentos-worker env updated
$ ./scripts/deploy-fast.sh --helm api worker
 ✓ [worker] helm upgrade in 131s
 ✓ [api] helm upgrade in 173s
 ✓ all done in 227s          → EXIT=0, pod api/worker/worker-browser Running 0 restart
```

Kiểm **3 tầng** (rules §5.10):
```
(a) pod env:    worker=http://s3.agentos.test:8080   api=http://s3.agentos.test:8080
(b) direct-env: none (comes from ConfigMap)          ← live-patch đã biến mất
(c) ConfigMap:  agentos-api-config = http://s3.agentos.test:8080
                agentos-worker-config = http://s3.agentos.test:8080
$ curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/api/healthz
{"status":"ok"}
```

Bằng chứng độc lập (không qua script E2E) — presign thật sinh trong pod api:
```
bucket: agentos-artifacts | objects under edge/: 18
  edge/fptshop/run_c1d25b5198a742c8/read_file_on_device/e2e-dev-bang-ke.csv 40 bytes 2026-10-17T16:57:39+00:00
s3_external_url resolved in-pod: 'http://s3.agentos.test:8080'
a freshly minted presigned URL host: s3.agentos.test:8080
names agentops? False
```

### 3.4 Test đỏ-khi-gỡ — `services/tests/test_de_s3_external_url.py` (9 test, MỚI)

Gate đặt **ở biên**: default trong code + cả hai chart + fallback ở giữa.
```
$ pytest services/tests/test_de_s3_external_url.py -q        → 9 passed in 8.68s
```
Gỡ bản sửa (3 chỗ: default về host v2 · bỏ key ở chart worker · bỏ `:8080`):
```
FAILED … ::test_no_v2_object_store_host_is_left_in_the_config_modules
FAILED … ::test_the_code_default_for_the_presigned_host_is_empty
FAILED … ::test_the_two_local_overlays_do_not_disagree
FAILED … ::test_both_charts_set_the_presigned_host[agentos-worker]
FAILED … ::test_the_local_overlays_carry_the_kind_ingress_port[agentos-worker]
5 failed, 4 passed          ← mỗi mảnh của bản sửa có đúng một test canh
--- restored --- 9 passed
```

---

## 4. AD-1 (IR-E3) — tệp rơi vào Downloads, **host** kiểm rồi move vào grant

### 4.1 Hợp đồng mới (cả hai phía đổi trong cùng một việc — rules §13.1.4)

| Phía | Trước | Sau |
|---|---|---|
| Server→host | `payload.download_dir` | **giữ nguyên** (đích để host move tới, vẫn qua grant) |
| Host→extension | forward `download_dir` | **KHÔNG forward** (bỏ khỏi `EXTENSION_PAYLOAD_KEYS`) |
| Extension | `*.setDownloadBehavior` (bất khả thi) | **không gọi lệnh nào**; tệp rơi vào Downloads của người dùng |
| Extension→host | `download: "<tên>"` | `download: { id, path (tuyệt đối), bytes }` của **chính** download lần replay đó |
| Host | đọc `download_dir/<tên>` | kiểm trong Downloads (canonicalize) + khớp size → **move** vào `download_dir` (grant ReadWrite) → đọc qua `read_granted` → PUT |

### 4.2 File đã sửa

| File | Việc |
|---|---|
| `apps/cowork-extension/src/downloads.ts` | `CompletedDownload {id,path,bytes}` + `describeDownload()`; `onCreated` giới hạn **chỉ download do replay này khởi phát**; bỏ `basename` (host tự lấy) |
| `apps/cowork-extension/src/replay.ts` | **xoá** `setDownloadDirectory` + option `downloadDir`; outcome mang report |
| `apps/cowork-extension/src/sw.ts` | không đọc/forward `download_dir` nữa |
| `apps/cowork/src-tauri/src/downloads.rs` | **MỚI** — `downloads_root()`, `accept_downloaded()`, `move_into()` + 10 test |
| `apps/cowork/src-tauri/src/jobs.rs` | `DownloadReport` + `read_download_report()` (fail-loud); bỏ `DOWNLOAD_DIR` khỏi `EXTENSION_PAYLOAD_KEYS` |
| `apps/cowork/src-tauri/src/runtime.rs` | `upload_download()` theo 3 bước kiểm; thêm `resolve_write()` (mirror `resolve_read` với `ReadWrite`) |
| `apps/cowork/src-tauri/src/lib.rs` | `pub mod downloads;` |
| `apps/cowork/src-tauri/src/bridge.rs` | fixture relay dùng shape mới |
| `apps/cowork/src-tauri/tests/native_bridge.rs` | pin hai phía (xem 4.4) + helper `code_only()` |
| `apps/cowork-extension/tests/{replay,downloads}.test.ts` | test theo hợp đồng mới (`downloads.test.ts` MỚI) |
| `apps/cowork-extension/tests/e2e/{harness-sw.ts,browser-e2e.mjs}` | E2E 2 theo luồng mới |

### 4.3 Vì sao an toàn (đây là nơi an ninh nằm)

Extension là thành phần phơi nhiễm rộng nhất ⇒ `path` nó báo là **lời khai**, không phải lệnh:

* `accept_downloaded` dùng **chính** `enforcer::resolve_for_comparison` + `is_within` (canonical path, rules §13.1.3) ⇒ symlink trong Downloads trỏ ra ngoài **được resolve TRƯỚC** khi so bao hàm ⇒ miss.
* Không có check này thì host thành primitive đọc tệp bất kỳ (`~/.ssh/id_rsa`).
* Size phải khớp; đích move vẫn qua **write grant**; đọc lại qua `read_granted` nên trần `max_bytes` của grant vẫn áp.
* `path` **không** đi lên server: server nhận `object_key` + sha256 + bytes.

### 4.4 Test đỏ-khi-gỡ (output thật)

```
$ cargo test                 → 214 + 18 + 6 = 238 passed, 0 failed (trước lát này: 227)
$ cargo fmt --check          → 0 dòng diff
$ cargo clippy --all-targets -- -D warnings → 0 finding
```
Gỡ bản sửa (forward lại `download_dir` · đổi tên member `bytes`→`size` chỉ ở phía extension):
```
test the_extension_reads_the_payload_keys_the_host_forwards ... FAILED
test the_download_report_members_are_the_same_on_both_sides ... FAILED
test result: FAILED. 4 passed; 2 failed
--- restored --- test result: ok. 6 passed
```
```
$ cd apps/cowork-extension && npm run test   → 5 files, 81 passed (trước: 75)
$ npm run typecheck                          → sạch
$ npm run build                              → dist/sw.js 31.0kb
```

**Một lưu ý về chất lượng pin:** pin kiểu đọc source (`replay.contains("setDownloadBehavior")`) ban đầu **đỏ sai** — nó khớp đúng cái *comment* giải thích vì sao không gọi lệnh đó. Đã thêm `code_only()` (bỏ dòng comment) và áp cho cả 3 assertion phủ định, nên pin nói về **code**, không về văn xuôi.

---

## 5. E2E 1 — `scripts/e2e/device_e2e.py` · **37/37, exit 0**

Chạy sau khi deploy bằng chart (không còn live-patch). Trích O-3 — chặng mà bug cũ chặn:

```
── O-3 — chạy quy trình có bước máy, tệp lên MinIO, bước server chạy tiếp
    run_id=run_e19dbfa1ac964a42
  [PASS] O-3 job xuống đúng máy, kind=file_read — job_id=ej_ed7453d8aab79333
  [PASS] O-3 job mang grant upload presigned (bytes KHÔNG đi qua kênh)
         — edge/fptshop/run_e19dbfa1ac964a42/read_file_on_device/e2e-dev-bang-ke.csv
  [PASS] O-3 edge_jobs về succeeded
  [PASS] O-3 run succeeded (bước server đã nhận object_key) — run status=succeeded
…
37/37 checks passed      EXIT=0
```

**Một lần fail giữa đường, KHÔNG phải do lát này — đã chứng minh:** lần chạy đầu dừng ở scenario cuối với
`Keycloak refused admin.platform: 504 Gateway Time-out`. Đo trực tiếp: 3 lần gọi
`/auth/realms/agentos/.well-known/openid-configuration` → `504 15.0s`, `504 15.0s`, `200 5.0s`.
Đúng lỗi CNI/DNS mà brief đã cảnh báo. Sau `kubectl delete pod -n kube-system -l app=kindnet`:
```
attempt 1: 200 0.007731s   attempt 2: 200 0.005473s
attempt 3: 200 0.006514s   attempt 4: 200 0.005947s
```
5–15 s → 6 ms. Lát này không chạm Keycloak; chạy lại full → 37/37.

---

## 6. E2E 2 — `scripts/e2e/device_browser_e2e.sh` (headed) · **17/17, exit 0**

Assertion ghim lỗi cũ (`download_dir_refused`) đã **đổi thành luồng mới PASS**:

```
  [PASS] replay THẬT qua CDP: outcome success
         — {"status":"success","download":{"id":1,"path":"/var/folders/…/2105dfab-…","bytes":40},
            "steps_run":3,"steps_skipped":0}
  [PASS] đường dẫn báo về là TUYỆT ĐỐI và mở ra ĐÚNG tệp vừa tải (host đọc lại được)
         — path=/var/folders/…/2105dfab-… · đọc lại 40 byte
  [PASS] báo về host số byte khớp nội dung cổng trả về (host sẽ đối chiếu) — bytes=40 vs 40
  [PASS] job có download_dir của server ⇒ replay vẫn CHẠY XONG (không còn download_dir_refused)
         — {"status":"success","download":{"id":2,…,"bytes":40},"steps_run":3}
  [PASS] replay KHÔNG còn gọi *.setDownloadBehavior lần nào
         — Page.enable → Page.navigate → Page.enable → Page.navigate
  [PASS] lý do của AD-1 vẫn đúng: cả hai lệnh CDP đều không dùng được
         — Browser.setDownloadBehavior: {"code":-32601,…} | Page.setDownloadBehavior: {"code":-32000,…}
17/17 checks passed      EXIT=0
```

`id:1` rồi `id:2` ở hai lần replay = scoping `onCreated` hoạt động: mỗi lần chỉ báo download của chính nó.

**Một assertion của TÔI sai tiền đề, đã sửa đúng tầng — không nới test.** Lần đầu tôi assert
`basename(path) === "e2e-dev-bang-ke.csv"` → FAIL: Playwright chặn download và đặt tệp vào thư mục
artifacts của nó với tên GUID (chính file E2E đã ghi điều này ở chỗ khác). Đó là tính chất của **harness**,
không phải sản phẩm: `object_key` do **server** mint (E2E 1 cho thấy đúng tên cổng), và host lấy tên từ
tệp đã resolve. Thay vì hạ assertion, tôi đổi sang assertion **mạnh hơn**: đọc lại `report.path` từ đĩa và
so byte — đúng việc host làm.

---

## 7. Exit gate — output THẬT

```bash
# Cowork host (Rust) — apps/cowork/src-tauri
$ cargo fmt --check                            → 0 dòng diff
$ cargo clippy --all-targets -- -D warnings    → 0 finding
$ cargo test                                   → 214 + 18 + 6 = 238 passed, 0 failed, 1 ignored
                                                 (trước lát này 227 ⇒ +11: 10 test downloads.rs + 1 pin mới)
# Edge Gateway (Rust) — services/edge-gateway (không sửa gì, kiểm không regress)
$ cargo fmt --check                            → 0 dòng diff
$ cargo clippy --all-targets -- -D warnings    → 0 finding
$ cargo test                                   → 52 + 7 + 4 + 5 + 2 = 70 passed, 0 failed
# Extension — apps/cowork-extension (Node 20.20.2)
$ npm run test                                 → 5 files, 81 passed (trước 75 ⇒ +6 downloads.test.ts)
$ npm run typecheck                            → sạch
$ npm run build                                → dist/sw.js 31.0kb
# Cowork UI (Node 24.15.0)
$ npx vitest run                               → 8 files, 71 passed
# Backend (PG-only, port 5434 của cụm v3)
$ pytest services/tests/test_de_*.py -q -n 2   → 124 passed in 42.83s  (trước 115 ⇒ +9 AD-2)
$ pytest <config SoT + s3 + artifact: 6 file>  → 339 passed, 1 failed  ← lỗi KHÔNG do lát này, xem §8
# E2E qua kind
$ .venv/bin/python scripts/e2e/device_e2e.py   → 37/37 checks passed, EXIT=0
$ bash scripts/e2e/device_browser_e2e.sh       → 17/17 checks passed, EXIT=0
```

### Code health + bảo mật

```bash
$ python3 scripts/legacy_name_gate.py          → exit 0, không finding
$ bash scripts/lint-guardrails.sh              → 1 BLOCKED duy nhất, KHÔNG thuộc file của tôi:
    BLOCKED: services/runtime/ai/chat_worker.py (530 LOC > 500) ← xem IR-F2
$ bash scripts/secret-scan.sh <23 file của lát> → BLOCK=0 WARN=0 INFO=6   CLEAN
```

Budget file (rules §6.2): `config.py` **1178 = đúng trần legacy 1178** (giữ, không phình) · `config_fallback.py` 161 ·
`test_de_s3_external_url.py` 150 (test ≤800) · `downloads.ts` 126 · `replay.ts` 423 · `sw.ts` 226 ·
`downloads.rs` 277 · `set_minio_cors.py` 60 · `device_e2e_lib.py` 476 (≤500). `.rs` không bị size-gate
(`lint-guardrails.sh` chỉ lấy py/ts/tsx) nhưng vẫn để dưới 500.

**Ba lần tôi tự sửa sau khi gate bắt — ghi lại vì đều là bài học, không phải thủ tục:**

1. **`config.py` vượt trần ratchet.** Comment 13 dòng của tôi đẩy file từ 1178 (đúng trần) lên 1191 ⇒ BLOCKED.
   File là nợ legacy, luật là *giữ-hoặc-giảm*. Không nới baseline: dồn phần giải thích sang
   `config_fallback.py` (161 LOC, thừa chỗ) + chart + spec AD-2, để lại 1 comment cuối dòng ⇒ về đúng **1178**.
2. **Legacy-name gate.** Comment của tôi viết thẳng tên nền tảng cũ ⇒ 6 finding. Đã viết lại prose theo
   lối "nền tảng trước đó"; chỉ hằng số **phải** mang literal mới dùng escape `naming-ignore` kèm lý do
   (tiền lệ: `services/runtime/metrics/product_funnel.py:19` — "names the forbidden v2 prefix to forbid it").
3. **secret-scan BLOCK=2 — do tôi.** Fixture test trong `downloads.rs` dùng nguyên văn dòng mở đầu của một khoá PEM riêng (chuỗi giả)
   cho ca "symlink trỏ ra ngoài Downloads". Khớp pattern `private-key` ⇒ BLOCK. Luật §9.5 cấm miễn trừ
   "chỉ là test". Fixture không cần hình dạng PEM (test nói về **đường dẫn**, không về nội dung) ⇒ đổi
   sang bytes trung tính. Rescan **CLEAN**.

---

## 8. Red test KHÔNG do lát này — đã chứng minh, không sửa lệch scope (rules §10, §13.3.7)

```
FAILED services/tests/test_config_sot_p5_clean.py::test_no_raw_os_environ_outside_config_home
AssertionError: Raw os.environ/os.getenv read found outside the config home:
    services/runtime/devices/config.py:79: value = os.environ.get(var)
```

Bằng chứng không phải suy đoán:

| # | Điều cần chứng minh | Lệnh + kết quả |
|---|---|---|
| 1 | Tôi không sửa file gây lỗi | `git diff --stat HEAD -- services/runtime/devices/config.py` → **rỗng** |
| 2 | Tôi không sửa chính test đó | `git diff --stat HEAD -- services/tests/test_config_sot_p5_clean.py` → **rỗng** |
| 3 | File gây lỗi là file MỚI của nhánh (lát device trước), không có ở HEAD | `git status --porcelain` → `?? services/runtime/devices/config.py` |
| 4 | Đúng **một** nguồn duy nhất | danh sách offender của assertion có **1 phần tử** |

**Nguyên nhân gốc (vì sao lát trước không thấy): hai cổng không đồng ý với nhau.**
`scripts/lint-guardrails.sh::is_config_file` khớp glob `*config.py` ⇒ **hook pre-commit CHO QUA**;
còn cổng pytest dùng allowlist theo **substring đường dẫn** liệt kê từng file ⇒ **chặn**. Nên file đi qua
hook rồi đỏ ở pytest.

Không tự sửa vì `services/tests/test_config_sot_p5_clean.py` **không nằm trong FILES được giao** ⇒ **IR-F1**.
Verdict: **lát này KHÔNG thêm net-new failure**.

---

## 9. INTEGRATION REQUESTS (file ngoài FILES của tôi — orchestrator áp)

### IR-F1 — `services/tests/test_config_sot_p5_clean.py` · **P2, đang làm đỏ 1 test**

`services/runtime/devices/config.py` **là** config home của tầng device (sở hữu các env read
`AGENTOS_EDGE_*` kèm luật "đặt-mà-rỗng là mis-deploy"), đúng cùng loại với
`/services/runtime/etl_v2/config.py` đã được allowlist sẵn. Thêm **một dòng** vào `_ALLOWLIST_SUBSTRINGS`
(cạnh dòng `etl_v2/config.py`, kèm lý do theo đúng lối các entry khác):

```python
    # Device layer (v3-device-execution) config home: owns the AGENTOS_EDGE_* reads
    # with the "set-but-empty is a mis-deploy" rule. Same class as etl_v2/config.py.
    # Already allowed by scripts/lint-guardrails.sh (is_config_file glob `*config.py`);
    # the omission HERE is why the two gates disagreed.
    "/services/runtime/devices/config.py",
```

Nếu B muốn hướng ngược lại (không coi nó là config home) thì phải chuyển các env read về
Settings/carve-out — nhưng `services/api/config.py` đang **đúng trần 1178 LOC** nên sẽ cần một
carve-out mới, và carve-out đó lại phải vào chính allowlist này ⇒ một dòng ở trên là đường ngắn và đúng.

### IR-F2 — `services/runtime/ai/chat_worker.py` · **P2, BLOCKED ở guardrails**

`530 LOC > 500 budget; no legacy baseline` — file đã sửa trong nhánh này (43 dòng thêm) bởi lát khác
(`services/runtime/ai/**` bị loại khỏi FILES của tôi). Cần tách hoặc ghi baseline. Không phải của lát này.

### IR-F3 — `docs/techdebt/TECHDEBT.md` (§10), 2 dòng

```
| TD-xxxx | 2026-10-17 | P2 | test | v3-fix-device | `services/runtime/devices/config.py` là config home nhưng thiếu trong allowlist của `test_config_sot_p5_clean.py` ⇒ test đỏ; hook pre-commit lại cho qua (glob `*config.py`) nên hai cổng không đồng ý. | Áp IR-F1 (1 dòng allowlist). Dài hạn: cho 2 cổng dùng CÙNG một nguồn allowlist. | Open |
| TD-xxxx | 2026-10-17 | P2 | api  | v3-fix-device | `services/api/config.py` đang ở ĐÚNG trần ratchet 1178 LOC ⇒ không thêm nổi một dòng comment nào; lát này phải dồn phần giải thích sang `config_fallback.py`. | Tách config.py theo lối `config_llm.py`/`config_infra.py` rồi hạ trần baseline. | Open |
```

### Việc còn chặn (không đổi so với lượt E2E trước)

Chặng **native-messaging** (Chrome → `cowork` bridge → app Tauri) vẫn chưa có E2E tự động: cần GUI +
PKCE tương tác + keychain (`v3-e2e-device-done.md` §8). AD-1 **không** đổi điều đó, nhưng hai phía của
chặng ấy đã được pin bằng lệnh: `tests/native_bridge.rs` giờ ghim cả shape `DownloadReport` lẫn luật
"không forward `download_dir`", nên nếu hợp đồng lệch thì đỏ ở `cargo test`, không trôi tới lúc chạy tay.

---

## 10. Scope — ✅/❌ từng mục được giao

| Mục được giao | TT | Bằng chứng |
|---|---|---|
| AD-1: tệp rơi vào Downloads mặc định của Chrome | ✅ | extension không gọi `*.setDownloadBehavior` (E2E 2 PASS: chỉ `Page.enable`/`Page.navigate`) |
| AD-1: extension báo `DownloadItem.id` + `filename` tuyệt đối + `bytes` của CHÍNH download lần đó | ✅ | `downloads.ts` + 6 test; E2E 2 `{"id":1,"path":"/var/…","bytes":40}` rồi `{"id":2,…}` |
| AD-1: host chỉ nhận nếu trong Downloads (canonicalize, chống symlink/traversal) + size khớp | ✅ | `downloads.rs::accept_downloaded` + 10 test (có ca symlink, ca `Downloads-public`, ca relative/`..`) |
| AD-1: rồi **move** vào `download_dir` (grant kiểm như cũ) rồi PUT presigned | ✅ | `runtime.rs::upload_download` 3 bước + `resolve_write` (ReadWrite) + `move_into` (EXDEV fallback) |
| AD-1: cập nhật `native_bridge.rs` pin + test hai phía | ✅ | 6 test (trước 5); đỏ-khi-gỡ đã chứng minh |
| AD-1: assertion ghim lỗi cũ trong E2E 2 → luồng mới PASS | ✅ | 17/17; dòng `download_dir_refused` đã thay bằng "replay vẫn CHẠY XONG" |
| AD-2: default code `AGENTOS_S3_EXTERNAL_URL = ''` ở `config.py` + `config_fallback.py` | ✅ | 9 test; grep mọi nơi dùng `s3_external_url` (chỉ `s3_client.py:110`, hành vi `or` giữ nguyên) |
| AD-2: chart worker + api `values-local.yaml` = `http://s3.agentos.test:8080` | ✅ | pod env + ConfigMap + direct-env đều khớp |
| AD-2: `values.yaml` chart worker thêm key cùng api | ✅ | `test_both_charts_set_the_presigned_host[agentos-worker]` |
| AD-2: `http.rs` thêm `s3.agentos.test` vào host sandbox + test | ✅ | **đã có sẵn** trong working tree (kiểm bằng `git diff`) + 2 test; không sửa lại |
| AD-2: `scripts/set_minio_cors.py` bỏ host v2 | ✅ | endpoint `s3.agentos.test:8080`, origin `https://agentos.test:8443` |
| AD-2: xoá live-patch bằng `deploy --helm` | ✅ | §3.3, direct-env = `none (comes from ConfigMap)` |
| Spec: thêm h3 `Autonomous Decisions` (AD-1/AD-2) trong §Design | ✅ | thứ tự section đúng: … Design → Autonomous Decisions → Tasks … ; HTML parse sạch |
| Chạy lại: E2E 1 · E2E 2 · cargo ×2 · extension vitest/tsc/build · cowork UI · pytest | ✅ | §7 |

**Không làm (có chủ đích):** không sửa `services/runtime/devices/**` và
`services/runtime/activities/edge_dispatch.py` dù được giao — AD-2 là lỗi **config/chart**, điểm gọi
`presign_put` đã đúng; sửa thêm sẽ là drift (§13.1.6). Không sửa IR-F1/IR-F2 (ngoài FILES).

**Chưa commit, chưa push** (đúng yêu cầu). Không chạm `kind-ho-agentops`, port 5433, port 80, `frt-aix-bo`,
`docs/architecture/**`, `services/runtime/ai/**`, `services/ui-v2/**`, `routes_teams*`, `_teams_trial_fixtures`.

### Lưu ý cho người chạy lại

1. `AGENTOS_S3_EXTERNAL_URL` giờ **có `:8080`** ⇒ authority được ký mang cả port. Client nào dial loopback
   mà vẫn giữ Host phải gửi **`netloc`**, không phải `hostname` (đã sửa trong `device_e2e_lib.py`).
2. E2E 2 phải chạy **headed** (không đổi).
3. Nếu Keycloak trả 504/chậm 5–15 s: `kubectl --context kind-agentos delete pod -n kube-system -l app=kindnet`
   (đo được: 5–15 s → 6 ms). Không phải lỗi sản phẩm.
