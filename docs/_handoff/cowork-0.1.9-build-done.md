# cowork 0.1.9 — build & chuẩn bị máy thật (DONE)

> Repo `/Users/koi/Documents/workspaces/agentos` (origin verified → `aix-bo/agentos.git`) · nhánh `feat/local-e2e-demo-cowork`
> 2026-10-19 · Việc 1 (B duyệt 2026-10-19) · **KHÔNG commit, KHÔNG push** — mọi thay đổi còn trên working tree
> Luật áp dụng: §0 (fail-loud ở biên), §6 (code health), §9 (secret scan), §12 (verify trước khi khẳng định), §13 (kỷ luật thay đổi — đặc biệt §13.3)
> Checklist cho B: **`docs/_handoff/cowork-real-machine-checklist.md`**

## 1. Kết quả

| # | Việc B giao | Trạng thái |
|---|---|---|
| 1 | Bump 0.1.8 → 0.1.9 ở mọi nơi | ✅ 4 file (`tauri.conf.json`, `package.json`, `Cargo.toml`, `Cargo.lock`) — grep toàn repo, §4 giải thích 3 chỗ còn chữ `0.1.8` **không** phải version |
| 2 | Build theo đúng đường `cowork-release.sh` (+ publish feed local) | ✅ `0.1.9` đã build, ký, phát lên feed trong cụm kind (`https://agentos.test:8443/cowork/updates/latest.json`), không ra ngoài |
| 3 | Cài vào `/Applications`, kiểm 2 chuỗi trong binary | ✅ `CFBundleShortVersionString = 0.1.9`; **2 chuỗi có mặt** — nhưng chỉ sau khi sửa một lỗi thật, xem §2 |
| 4 | Build extension ra `dist/` mới | ✅ `sw.js` 31.3 kB + `manifest.json`; typecheck sạch; vitest **89/89** |
| 5 | `scripts/cowork/install-native-host.sh <extension_id>` | ✅ 166 dòng, `bash -n` + `shellcheck` sạch, đã test bằng id giả qua `DEST` rồi xoá |
| 6 | `docs/_handoff/cowork-real-machine-checklist.md` | ✅ 6 kịch bản (liên kết · ghi · lưu · chạy quy trình · tắt app giữa chừng · thu hồi) + chỗ xem log + bảng triệu chứng |

**Việc B phải tự làm (Chrome không cho làm bằng lệnh):** nạp unpacked extension → copy ID → chạy script §5. Chi tiết trong checklist §1.

---

## 2. Lỗi tìm được khi chạy exit gate — cầu nối native messaging **chưa bao giờ được nối vào `main`**

Đây là phần quan trọng nhất của việc này. Exit gate của B ("binary có 2 chuỗi") **bắt đúng một lỗi thật**, không phải phép đo lỗi.

### 2.1 Tái hiện (bước 1 của §13.3)

Trên bản 0.1.9 build từ code nguyên trạng:

```
vn.frt.raicowork.host      strings=0 rawgrep=0     ← thiếu
host_restarted             strings=1 rawgrep=1     ← có
```

Đo bằng **hai cách độc lập** (`strings -a` và `LC_ALL=C grep -a -o -F`) để loại khả năng công cụ sai; hai cách khớp nhau. Bản **0.1.8 đang cài** cũng thiếu cả hai chuỗi (và thiếu cả `enroll_response_invalid`, `login_required`) ⇒ bản đó còn cũ hơn phần device/bridge.

### 2.2 Toàn bộ mẫu, không chỉ mẫu đầu (bước 2)

| Chuỗi | Trong binary 0.1.9 (trước sửa) | Nơi dùng trong code |
|---|---|---|
| `host_restarted` | **1** | `jobs::aborted` — chạy thật |
| `native_origin_rejected`, `native_app_not_running`, `native.sock`, `replay.start` | có | `native.rs`/`bridge.rs` — chạy thật |
| `vn.frt.raicowork.host` (`NATIVE_HOST_NAME`) | **0** | **chỉ** `tests/native_bridge.rs` |
| `chrome-extension://` | **0** | **chỉ** `native::native_host_invocation` + unit test của nó |
| `AGENTOS_COWORK_EXTENSION_ID` | **0** | **chỉ** `native::pinned_origin` |

### 2.3 Gốc, theo tầng (bước 3)

Cầu nối **mới nối một nửa**:

* Phía app: `lib.rs:439 supervisor::spawn_bridge` → `bridge::listen` → bind socket per-user. **Đã có.**
* Phía Chrome khởi chạy: `bridge::run_bridge` viết đủ, có test, **không ai gọi** — `grep -rn 'run_bridge' src/ tests/` chỉ ra chính nó + một dòng doc. Và `grep -rn 'env::args' src/` → **rỗng**: cả crate không đọc argv.

Hệ quả thật (không phải suy đoán): Chrome chạy `/Applications/RAI Cowork.app/Contents/MacOS/cowork chrome-extension://<id>/ --parent-window=0` ⇒ tiến trình đó **khởi động cả app Tauri** (thêm một cửa sổ, `HostState::from_env()`), **không relay một frame nào**, extension chờ trên một cổng không ai giữ. Linker vì thế loại luôn 3 literal ở §2.2 — đúng dấu vết của code chết.

Vì sao lần trước không bắt được: chặng này **chưa có E2E tự động** (TD-0484 đã ghi: "cần GUI + PKCE tương tác + keychain… chạy tay theo §8 mỗi lần phát hành"), và chưa ai chạy tay chặng Chrome → cầu nối → app.

### 2.4 Sửa một lần, ở đúng tầng (bước 4)

Tầng sinh lỗi là **điểm vào của binary**, nên sửa ở đó — không thêm ngoại lệ, không nới gate:

| File | Thay đổi |
|---|---|
| `src/main.rs` (+25) | Chrome đưa origin vào argv ⇒ `native_host_invocation` → `bridge::serve_native_host(&origin)` → `return` (không chạm Tauri). Lỗi ⇒ stderr `agentos_cowork_bridge host=<tên host> exit=<code>` + `exit(1)`, vì Chrome gộp stderr của native host vào log của nó và coi exit≠0 là host chết |
| `src/bridge.rs` (+19) | `serve_native_host()` — wrapper đồng bộ dựng runtime `new_current_thread().enable_all()` rồi `block_on(run_bridge)`. Đặt cạnh `run_bridge` (module sở hữu nó). `Cargo.toml` **đã** mang feature `io-std`/`io-util`/`net` "for the native-messaging bridge" từ trước — đúng thiết kế, chỉ thiếu dây |
| `tests/native_bridge.rs` (+70) | Test hợp đồng thứ tư: **bản thân cú khởi chạy**. Spawn chính binary với argv của Chrome + pin lệch ⇒ phải thoát ≠0, stderr nêu `native_origin_rejected` **và** tên host, stdout **rỗng** (stdout là kênh đóng frame của Chrome). Có deadline 20 s nên ca đỏ không treo suite |

**Không** sửa `native.rs` (B yêu cầu không tự sửa code an toàn): `check_origin` + `pinned_origin` giữ nguyên từng dòng — bản sửa chỉ **làm chúng được chạy**. Chuỗi `NATIVE_HOST_NAME` vào được binary vì nó nằm trong câu chẩn đoán khi cầu nối chết (một máy có thể cài nhiều native host, log phải nói rõ host nào) — chứ không phải vì thêm một lần dùng giả để qua gate.

### 2.5 Đo lại toàn bộ (bước 5) + đỏ-khi-gỡ

```
# đỏ khi gỡ bản sửa (main.rs quay về `fn main() { cowork::run(); }`)
test chrome_launching_the_binary_relays_instead_of_starting_the_app ... FAILED
  panicked: a native-host invocation did not exit: it is running the app, not relaying
  test result: FAILED. 0 passed; 1 failed;  (20.04s — đúng là treo, đúng triệu chứng thật)

# xanh khi có bản sửa
test chrome_launching_the_binary_relays_instead_of_starting_the_app ... ok   (0.73s)
```

Sau khi build lại 0.1.9 **có** bản sửa, trên **binary đã cài**:

```
vn.frt.raicowork.host    strings=1 rawgrep=1      ← gate của B đạt, thật
host_restarted           strings=1 rawgrep=1
chrome-extension://           1
AGENTOS_COWORK_EXTENSION_ID   1
agentos_cowork_bridge         2
```

### 2.6 E2E thật của cầu nối (không chờ Chrome)

`tmp/native-host-stdio-check.py` (ngoài repo — `tmp/` gitignored) nói **đúng protocol native messaging của Chrome** với bundle đã cài, và đồng thời **đóng vai app** bằng cách bind socket per-user:

```
ok  app closed: non-zero exit — rc=1
ok  app closed: stderr names host + reason — agentos_cowork_bridge host=vn.frt.raicowork.host exit=native_app_not_running
ok  app closed: stdout stayed empty
ok  pinned origin accepted: bridge connected to the app socket
ok  extension → app relayed intact — {"id":"nm_1","status":"success","type":"record.done","v":1}
ok  invalid frame dropped, not forwarded
ok  app → extension relayed intact — {"id":"nm_2","job_id":"ej_9f1c2d3e","type":"replay.start","v":1}
ok  clean EOF exits 0
ok  relay logged the dropped frame — agentos_cowork_bridge dropped=native_frame_invalid
ALL PASS
```

Chạy lại: `python3 tmp/native-host-stdio-check.py` (app phải **đóng** để script giữ socket).
Phần **chỉ Chrome mới chứng minh được** (`connectNative` từ service worker, `allowed_origins`, thanh "đang gỡ lỗi trình duyệt") vẫn là việc tay của B — ghi thành **TD-0577**.

---

## 3. Exit gate — bằng chứng

```
defaults read '/Applications/RAI Cowork.app/Contents/Info.plist' CFBundleShortVersionString
  → 0.1.9
strings -a <binary> | grep -c 'vn.frt.raicowork.host'   → 1      (rawgrep cũng 1)
strings -a <binary> | grep -c 'host_restarted'          → 1      (rawgrep cũng 1)
codesign --verify --deep --strict '/Applications/RAI Cowork.app'  → OK (Identifier=vn.frt.raicowork)

cd apps/cowork/src-tauri
  cargo fmt --check                       → clean
  cargo clippy --all-targets -- -D warnings → clean
  cargo test                              → 257 + 18 + 7 pass · 1 ignored (golden2_host_e2e) · 0 failed

cd apps/cowork-extension
  npm run typecheck                       → clean
  npm run build                           → dist/sw.js 31.3kb + manifest.json
  npx vitest run                           → Test Files 5 passed · Tests 89 passed

bash -n   scripts/cowork/install-native-host.sh   → OK
shellcheck scripts/cowork/install-native-host.sh  → CLEAN (rc=0)

bash scripts/secret-scan.sh <6 file đã sửa/thêm>
  → BLOCK=0  WARN=0  INFO=1  · CLEAN
    (INFO duy nhất là dòng TD-0434 **có sẵn** trong TECHDEBT.md — creds dev local đã biết, không phải của tôi)

feed: curl -sk --resolve agentos.test:8443:127.0.0.1 …/cowork/updates/latest.json
  → version 0.1.9 · artifact HTTP 200 · PUT → 403 (feed vẫn chỉ-đọc)
```

Script `install-native-host.sh` đã chạy thật với **id giả** vào thư mục tạm (`DEST`), gồm cả ca xấu:

```
chrome-extension://abcdefghijklmnopabcdefghijklmnop/  → ✗ paste only the id, not the origin
abc                                                   → ✗ expected 32 characters a–p, got 3
abcdefghijklmnopabcdefghijklmnoz                      → ✗ (z ngoài a–p)
ABCDEFGHIJKLMNOPABCDEFGHIJKLMNOP                      → ✗ (chữ hoa)
<id hợp lệ>            → ✓ registered + đọc lại xác nhận name/type/path/allowed_origins
<chạy lại y nguyên>    → ✓ already registered, unchanged      (idempotent)
<đổi id>               → ==> replacing the existing manifest  (ghi lại, không nhân bản)
COWORK_HOST_BIN=/bin/echo → ! does not carry the native-host name (cảnh báo bản 0.1.8 cũ)
COWORK_HOST_BIN=/nope     → ✗ host binary not found + chỉ cách build
```
Thư mục tạm đã xoá; **không** chạm profile Chrome thật.

---

## 4. File đã sửa / thêm (đúng những file này)

```
 M apps/cowork/package.json                     0.1.8 → 0.1.9
 M apps/cowork/src-tauri/tauri.conf.json        0.1.8 → 0.1.9
 M apps/cowork/src-tauri/Cargo.toml             0.1.8 → 0.1.9
 M apps/cowork/src-tauri/Cargo.lock             0.1.8 → 0.1.9  (chỉ package `cowork`, do cargo tự ghi)
 M apps/cowork/src-tauri/src/main.rs            +25  (dispatch bridge mode)
 M apps/cowork/src-tauri/src/bridge.rs          +19  (serve_native_host)
 M apps/cowork/src-tauri/tests/native_bridge.rs +70  (test cú khởi chạy)
 M docs/techdebt/TECHDEBT.md                    +2   (TD-0576, TD-0577)
?? scripts/cowork/install-native-host.sh        mới, 166 dòng, +x
?? docs/_handoff/cowork-real-machine-checklist.md  mới
?? docs/_handoff/cowork-0.1.9-build-done.md     file này
   apps/cowork-extension/dist/**                build lại (gitignored)
   tmp/cowork-release-019.log, 019b.log, tmp/native-host-stdio-check.py   (tmp/, gitignored)
```

**Còn chữ `0.1.8` ở 3 chỗ — cố ý không đổi:**
1. `apps/cowork/src-tauri/Cargo.lock` + `services/edge-gateway/Cargo.lock`: đó là crate **`zerofrom` / `zerofrom-derive` 0.1.8** của crates.io, không liên quan.
2. `apps/cowork/src-tauri/src/device.rs:541-546`: literal **fixture** của test `os_info_reports_this_machine_without_inventing_a_version` — nó kiểm "truyền gì vào thì báo lại đúng cái đó"; version thật đến từ `env!("CARGO_PKG_VERSION")` ở `ipc_device.rs`/`lib.rs`/`http.rs`. Đổi thành `0.1.9` không thêm thông tin và sẽ cũ lại ở bản sau.
3. `docs/project/tracker.{md,html}`, `docs/devops-deployment/agentos-v3-environment.{md,html}`: câu **mô tả trạng thái** ("bản 0.1.8 trên feed + cài /Applications"). Nay đã sai sự thật, nhưng §1.10 nói tracker cập nhật **trong cùng commit** đổi trạng thái — mà việc này **không commit**. Đề nghị: cập nhật khi B commit (một dòng trạng thái + một dòng Nhật ký).

**`Makefile`, `README.md`, `docs/demo/`, `scripts/demo/`, `scripts/e2e-local.sh` trong `git status` KHÔNG phải của tôi** — chúng xuất hiện giữa phiên (agent khác chạy song song); `git status` lúc tôi bắt đầu chỉ có `docs/architecture/**`. Tôi không mở, không ghi file nào trong số đó, đúng như B cấm.

---

## 5. Quyết định tự chọn (Autonomous Decisions)

* **AD-1 — sửa dây cầu nối thay vì chỉ báo cáo.** Gate của B không thể đạt mà không có nó, và cả việc 1 là để test tay chặng này; giao cho B một checklist biết trước là sẽ hỏng thì vi phạm §0 (silent-wrong) và §12. Phạm vi giữ nhỏ nhất: dispatch + wrapper + test, **không** đụng logic an toàn. Nếu B muốn xem riêng, bản sửa nằm gọn trong 3 file ở §4 và revert được độc lập (chưa commit).
* **AD-2 — giữ số 0.1.9, build lại và phát lại cùng version.** B gọi tên 0.1.9 và gate kiểm 0.1.9; nếu bump thành 0.1.10 thì gate lệch. Phát lại là **bắt buộc**, không phải tuỳ chọn: nếu không, feed sẽ quảng cáo 0.1.9 bằng gói cũ (chưa có cầu nối) trong khi `/Applications` chạy gói mới — đúng kiểu silent-wrong. Hai thứ giờ cùng một artifact + signature.
* **AD-3 — tên host đọc từ template, không hardcode lần hai.** Script lấy `name` từ `native-messaging/vn.frt.raicowork.host.json` (đã được `tests/native_bridge.rs` ghim với hằng Rust) nên không sinh bản thứ ba của chuỗi đó (§6.4 DRY).
* **AD-4 — script chỉ *in* lệnh đặt pin + lệnh gỡ, không tự chạy.** `launchctl setenv` ảnh hưởng cả phiên đăng nhập, và `rm` sai đường dẫn thì mất manifest khác; B bấm, không phải script.
* **AD-5 — ghi manifest write-then-`mv`, rồi đọc lại.** Chrome không bao giờ được đọc file nửa vời; và "đã ghi" phải chứng minh bằng chính thứ Chrome sẽ đọc.
* **AD-6 — script kiểm binary có chuỗi `vn.frt.raicowork.host`** và cảnh báo nếu không. Đây chính là cái bẫy mà bản 0.1.8 rơi vào; để script tự bắt thì lần sau không ai mất một buổi.

## 6. Nợ / ghi chú cho ledger

* **TD-0576 (P2, mới)** — service worker của extension chỉ mở cổng native ở `onStartup`/`onInstalled`, không có đường nối lại sau khi Chrome tắt SW ⇒ app báo "chưa nối tiện ích" dù cài đúng. Có cách tránh trong checklist §4; sửa thật thì phải nối lại theo nhu cầu (không nằm trong phạm vi việc này, và là quyết định thiết kế).
* **TD-0577 (P3, mới)** — phần host của cầu nối giờ có test tự động; chặng **Chrome thật** vẫn tay (bổ sung cho TD-0484, vẫn Open).
* **`bridge.rs` 599 LOC** (từ 580) — trên ngưỡng 500 của §6.2, nhưng `.rs` **không** nằm trong gate size (`lint-guardrails.sh` chỉ quét `.py|.ts|.tsx`; Rust đi qua `cargo fmt` + `clippy`), và file đã vượt trước khi tôi chạm. Tách `bridge.rs` là refactor ngoài phạm vi — không tự làm.
* **Test đỏ có sẵn:** không gặp. Tôi chỉ chạy suite Rust của `apps/cowork` + vitest của `apps/cowork-extension`; không chạy pytest backend (không chạm `services/**`).

## 7. B làm gì tiếp

1. Đọc `docs/_handoff/cowork-real-machine-checklist.md` §1 (5 bước, ~3 phút) rồi chạy 6 kịch bản §2.
2. Nếu đồng ý với AD-1, commit cả bản sửa cầu nối cùng bản bump (và cập nhật `docs/project/tracker.md` theo §4.3). Nếu **không** đồng ý: `git checkout -- apps/cowork/src-tauri/src/main.rs apps/cowork/src-tauri/src/bridge.rs apps/cowork/src-tauri/tests/native_bridge.rs` rồi build lại — nhưng khi đó chặng native messaging **sẽ không chạy** trên máy thật.
