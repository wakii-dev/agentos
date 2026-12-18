# Pipeline phát hành RAI Cowork (macOS, iOS, Android và Windows qua Jenkins · Windows tay)

> **Đối tượng:** DevOps · **Nguồn:** spec `docs/specs/cowork-release-pipeline.html` (R-1…R-14, §Design 3, 4, 5, 9, 12, 13, 18; #1960), ADR `docs/roadmap/decisions/0109-desktop-release-native-runners.md`, `infra/jenkins/cowork-release-ci.Jenkinsfile`, `scripts/cowork-release.sh`, `scripts/ci/cowork-*.sh`, `scripts/cowork/feed-upload.sh`
> Phần **A** là đường macOS kênh `ci` (Jenkins). Phần **C** là đường Windows kênh `ci` và `prod` qua Jenkins (build chéo trên Mac, đăng App Center; spec `docs/specs/cowork-app-builds.html` §Design 7, 7b, #2462). Phần **B** là đường Windows tay, giữ nguyên.
> Tài liệu chỉ ghi **tên** biến và credential, không bao giờ ghi giá trị. B 2026-11-20: Jenkins không có plugin HashiCorp Vault, nên stage publish đọc khoá updater và credential S3 từ **Jenkins credentials** (`withCredentials`). Giá trị hiện nằm ở Vault (`kv/agentos/cowork/updater-ci`, `kv/agentos/cowork/s3-release`) và IT sao vào Jenkins credentials; bản ở Vault vẫn là nguồn gốc khi xoay khoá.

# A. macOS, kênh `ci`: job Jenkins `cowork-release-ci`

> **Từ 2026-11-23 (B, spec R-15, §Design 20):** mặc định job phân phối bản macOS qua **App Center** của công ty (như job mobile của mRSA) bằng file `.dmg` của app đã ký (tham số `COWORK_RELEASE_TARGET=appcenter`, mục A12). Feed S3 (Tauri updater) là target thứ hai `s3-feed`, **mặc định tắt**. Các mục A2 (stage 2, 4 ký updater, 5), A5 (khoá updater, credential S3), A6 (feed), A7 (bridge), A8 (rollback), A9 chỉ áp dụng khi chọn `s3-feed`. Ở target `appcenter` không bind khoá updater, credential S3 hay credential App Center nào. ci và prod là hai job riêng; job prod ở mục A13.

## A1. Job làm gì, ai kích hoạt

Bản cài macOS (`.app`, `.app.tar.gz`, `.dmg`) của kênh `ci` **chỉ** được build và phát hành bởi job Jenkins **`cowork-release-ci`** (Pipeline from SCM, file `infra/jenkins/cowork-release-ci.Jenkinsfile`, **chỉ nhánh `ci`**; kích hoạt bằng Build with Parameters như các job khác (người bấm, cổng OneClick hoặc tài khoản CI `rai`); không dùng webhook GitLab; job không tự chạy khi merge; job do IT cấu hình, ticket ITBU-12603). Không có lệnh phát hành macOS tay. Ngoại lệ G13 (build native trên Mac) ghi ở ADR 0109.

| Cách kích hoạt | Điều kiện | Kết quả |
|---|---|---|
| Build with Parameters (người bấm, cổng OneClick hoặc tài khoản CI `rai`) | luôn chạy | Chạy stage 1 → 2 → 3, và 4 → 5 nếu version tăng; có thể kèm `COWORK_RELEASE_DRY_RUN=1`, `COWORK_RELEASE_MODE=bridge` hoặc `rollback` |
| Merge vào `ci` | không dùng webhook GitLab; job không tự chạy khi merge. Danh sách `COWORK_TRIGGER_PATHS` (comment đầu Jenkinsfile) chỉ có tác dụng nếu sau này thêm trigger | Không có build |

Pipeline **không bump version, không commit, không push** vào `ci`. Version chỉ tăng qua một MR bump riêng (`scripts/cowork-release.sh --bump-only <patch|minor|major|x.y.z>`); chỉ merge của MR bump mới làm stage 2 trả "publish". Hotfix = merge MR sửa lỗi rồi merge MR bump ngay sau. `disableConcurrentBuilds()` cho cả job: publish, bridge, rollback không bao giờ chạy cùng lúc; build mới xếp hàng, không huỷ build đang chạy (không `abortPrevious`, để không cắt ngang lúc upload). Artifact build giữ 30 ngày.

## A2. Stage

| Stage | Agent | Chạy khi | Làm gì (script) | Bí mật |
|---|---|---|---|---|
| 1 · checks | **`MacStudio-iOS-Agent`** | mọi build, trừ rollback | guard nhánh `release_branch_not_ci`; `scripts/ci/cowork-tauri-checks.sh` (fmt, clippy `-D warnings`, test theo ma trận đọc từ `apps/cowork/release-channels/*.json`, `--check-version`) | không |
| 2 · version gate | **`MacStudio-iOS-Agent`** | mọi build, trừ rollback | `scripts/ci/cowork-publish.sh --gate macos ci`: GET `latest.json` + HEAD `releases/<v>.json` qua host feed công khai. Exit 0 = publish; **exit 3 = `version_already_published` ⇒ `COWORK_PUBLISH=0`, stage 4–5 bỏ qua, build vẫn xanh** | không (script gỡ mọi biến bí mật; không bind credential nào) |
| 3 · build macOS | **`MacStudio-iOS-Agent`**, không dùng lock, timeout 60 phút | mọi build, trừ rollback | `scripts/ci/cowork-macos-build.sh` (kiểm toolchain, mở khoá keychain, thử ký: mục A4a) → `cowork-release.sh --build-only`: ký Developer ID, notarize + staple khi `COWORK_APPLE_NOTARIZE=1`; ra `out/*.app.tar.gz`, `*.dmg`, `*.manifest.json` (SHA-256 + commit); `stash` + `archiveArtifacts`. `post { always }`: `--cleanup` | credential `cowork-apple-notary-api` (khi notarize) và `cowork-build-keychain` (mở khoá keychain); **không bao giờ có khoá updater hay credential S3 ở stage này** |
| 4 · ký updater + publish | **`MacStudio-iOS-Agent`** | `COWORK_PUBLISH=1` và không dry-run (hoặc rollback) | `scripts/ci/cowork-publish.sh macos ci` trong `withCredentials`: manifest ↔ byte, ký updater bằng khoá kênh, so key id, `minisign -V` độc lập, rồi `scripts/cowork/feed-upload.sh` (artifact → `releases/<v>.json` → `latest.json`). `post { always }`: `--cleanup` | khoá updater + credential S3 (Jenkins credentials), chỉ ở đây, sau version gate (đi qua Mac dùng chung trong lúc stage này chạy; ADR 0109 sửa đổi 2026-11-20) |
| 4 · kiểm khô | **`MacStudio-iOS-Agent`** | `COWORK_RELEASE_DRY_RUN=1` | `cowork-publish.sh --dry-run`: `--verify-only` + `feed-upload.sh --plan`; không bind credential khoá/S3, không upload | không |
| 5 · smoke | **`MacStudio-iOS-Agent`** | sau stage 4 | `cowork-publish.sh --smoke macos ci`: GET `latest.json`, SHA-256 artifact, `minisign -V` với pubkey mà máy của feed đó tin, PUT phải 403 | không |

Chế độ `COWORK_RELEASE_MODE=rollback` bỏ qua stage 1–3; chế độ `bridge` chạy đủ stage nhưng stage 4 đọc thêm khoá cũ (mục A7).

## A3. Tham số của job

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `COWORK_RELEASE_DRY_RUN` | `1` (đặt `0` chủ ý để phát hành thật; mặc định `1` tới khi có bản phát hành đã kiểm) | `1` = stage 1–3 thật (có build ký trên Mac), stage 4 chỉ kiểm khô; không bind credential khoá/S3, không upload |
| `COWORK_FIRST_RELEASE` | `0` | `1` = feed rỗng (chưa có `latest.json`): phát hành bản đầu tiên của feed. Chạy thử (`COWORK_RELEASE_DRY_RUN=1`) tự coi feed thiếu là rỗng vì không ghi gì. Trước khi chạy thật phải chắc feed đúng là rỗng (feed có nhưng không đọc được sẽ bị ghi đè). Không đặt thì feed rỗng báo `feed_latest_missing` |
| `COWORK_RELEASE_MODE` | `publish` | `publish` · `bridge` (xoay khoá một lần, mục A7) · `rollback` (mục A8). `bridge`/`rollback`: chỉ chạy tay |
| `COWORK_BRIDGE_FROM` | rỗng | commit của bản cuối trên feed cũ (với 0.1.21 là `0fd12964`) |
| `COWORK_ROLLBACK_TO` | rỗng | version đã publish trên feed hiện hành (`releases/<v>.json` phải có) |
| `COWORK_APPLE_NOTARIZE` | `0` | `1` = notarize + staple bằng `cowork-apple-notary-api`. `0` = ký Developer ID, `--unnotarized` tường minh (`apple_signature.status=developer-id`) tới khi IT giao credential (OQ-16); khi đó đổi mặc định thành `1` |
| `COWORK_UNLOCK_KEYCHAIN` | `0` | `0` = không bind gì: job mobile đã mở khoá keychain mỗi lần chạy, nếu còn khoá thì thử ký của script dừng `keychain_sign_probe_failed`. `1` = bind credential `cowork-build-keychain` và mở khoá trước (bước 2 dưới đây). B, 2026-11-20. |

## A4. Agent và nhãn

| Việc | Nhãn | Ghi chú |
|---|---|---|
| Tất cả 5 stage | **`MacStudio-iOS-Agent`** | Mac Studio có sẵn, IT quản lý, dùng chung với nhóm mobile. B 2026-11-20: một agent duy nhất, không có agent Linux. Stage build (3) không có credential S3/khoá updater; job không dùng lock (plugin Lockable Resources chưa cài trên Jenkins; mobile cũng không dùng khoá đó nên nó không bảo vệ gì; `disableConcurrentBuilds()` của job đã đủ một lần chạy một lúc) |

**Quyết định A (B, 2026-11-20):** stage 3 ký bằng định danh Developer ID **đã có** trong keychain của nhóm mobile; job **không** nhập `.p12` riêng. Keychain đó đang khoá, pipeline của nhóm mobile tự mở khoá đầu mỗi lần chạy, nên stage 3 cũng phải mở (mục A4a).

**Sự thật đã kiểm trên Mac Studio (2026-11-20, chỉ đọc, từ Mac và từ Jenkins):**

- Chứng chỉ **Developer ID Application** của team `44KB27KZ38` nằm trong keychain tên **`build`** (không phải `login`) của user chạy agent (keychain của nhóm mobile). Không ghi vân tay ở đây.
- Agent `MacStudio-iOS-Agent` chạy bằng đúng user đó: thư mục làm việc của Jenkins trùng đường dẫn workspace thấy trong log một build mobile thật (**suy ra** từ việc khớp đường dẫn, chưa hỏi trực tiếp). Cùng Mac còn nhiều tiến trình agent Jenkins của node/user khác.
- Đã có: Xcode Command Line Tools, `notarytool`, `stapler`. Mac tới được host tải Rust và Node. Homebrew có trên máy nhưng **không dùng**.
- **Rust và Node chưa có sẵn**: được cài vào một thư mục duy nhất `~/cowork-tools` của user agent: `cargo/` + `rustup/` (rustup/cargo 1.99.1), `node/` (Node 24) và `bin/` (`aws`, `minisign`). Script đọc thư mục này qua `COWORK_TOOLS_DIR`; không Homebrew, không sửa `~/.zshrc`. Thiếu ⇒ `toolchain_missing`. `aws` và `minisign` (stage 4–5) cũng cài vào `~/cowork-tools/bin/`; không sudo (lệnh cài ở `docs/_handoff/cowork-release-pipeline-all-on-mac-code-done.md`).
- Máy dùng chung với nhóm mobile: job Cowork có thể chạy cùng lúc với build mobile trên cùng Mac (4 executor); job không dùng lock (plugin Lockable Resources chưa cài trên Jenkins; mobile cũng không dùng khoá đó nên nó không bảo vệ gì; `disableConcurrentBuilds()` của job đã đủ một lần chạy một lúc). Cách ly dựa vào việc stage 1-3 không có bí mật và bước dọn (rủi ro còn lại, ADR 0109). Không để khoá updater/S3 trên Mac.

## A4a. Mở khoá keychain ở stage 3 (quyết định A)

`scripts/ci/cowork-macos-build.sh`, theo thứ tự, mọi lỗi dừng trước `tauri build`:

1. Kiểm `COWORK_TOOLS_DIR` (mặc định `~/cowork-tools`) có rustc ≥ 1.90 và Node 24 ⇒ không thì `toolchain_missing`.
2. `security unlock-keychain` trên file `COWORK_BUILD_KEYCHAIN` bằng `COWORK_BUILD_KEYCHAIN_PASSWORD` ⇒ lỗi `keychain_unlock_failed`.
3. Bỏ `COWORK_BUILD_KEYCHAIN_PASSWORD` khỏi môi trường trước khi build.
4. `security find-identity -v -p codesigning` phải thấy định danh Developer ID ⇒ không thì `developer_id_identity_missing`.
5. Ký thử một binary tạm bằng định danh đó ⇒ không ký được thì `keychain_sign_probe_failed` (fail-loud, không để `tauri build` chạy rồi mới hỏng).

Script **không khoá lại** keychain (build mobile chạy cùng lúc có thể cần nó) và **không chạy** `set-key-partition-list` (không đổi ACL khoá của keychain dùng chung). **Rủi ro còn lại:** `security unlock-keychain -p` đặt mật khẩu lên argv trong vài mili giây; trên Mac dùng chung, user cục bộ khác thấy được bằng `ps` (pipeline mobile cũng làm vậy). Giảm: credential chỉ phạm vi job này và chỉ bind ở stage 3, keychain chỉ chứa định danh ký mã. Lối thoát nếu IT phản đối: keychain riêng cho Cowork. Ngoài ra log build của nhóm mobile in mật khẩu keychain ở dạng rõ (cần báo họ, OQ-22).

## A5. Credential Jenkins, biến môi trường

| Thứ | Loại | Stage | Ghi chú |
|---|---|---|---|
| `cowork-apple-notary-api` | credential Jenkins (Secret file `.p8`) → `APPLE_API_KEY_PATH` | 3 | IT tạo, phạm vi job `cowork-release-ci`; chưa cấp (OQ-16). `APPLE_API_KEY` (Key ID) và `APPLE_API_ISSUER` (Issuer ID) là định danh, không bí mật: biến môi trường của job do IT đặt |
| `cowork-updater-key-ci` | credential Jenkins (Secret text: khoá riêng updater) → `TAURI_SIGNING_PRIVATE_KEY` | 4 | khoá ci **mới** từ 2026-11-27, key id `8D6ED6376F001D0D` (spec R-17). B giữ file gốc; IT nạp vào Jenkins (ITBU-13017) |
| `cowork-updater-key-password-ci` | Secret text → `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | 4 | mật khẩu của khoá trên |
| `cowork-s3-release-nonprod` | Username with password (access key id / secret) → `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | 4 | key của bucket `agentos-cowork-releases-nonprod`, IT tạo (ITBU-12996, 2026-11-26). Cần ghi/đọc `updates/*` và `feeds/ci-v2/updates/*` (quyền thực tế chưa kiểm) |
| `cowork-updater-key-prev`, `cowork-updater-key-password-prev` | Secret text → `COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY`, `COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | 4, **chỉ chế độ bridge** (tạo khi tới lúc bridge) | khoá cũ để ký feed cũ |
| `cowork-build-keychain` | credential Jenkins dạng chuỗi (mật khẩu mở khoá keychain) → `COWORK_BUILD_KEYCHAIN_PASSWORD` | 3 | nhóm mobile/IT cấp, phạm vi chỉ job `cowork-release-ci`, chỉ bind ở stage 3; **chưa cấp** (OQ-21). Đường file keychain ở biến không bí mật `COWORK_BUILD_KEYCHAIN` (đặt ở môi trường job) |
| `cowork-android-keystore` | Secret file (keystore PKCS12 release của RAI Cowork, alias `raicowork`) → `COWORK_ANDROID_KEYSTORE` | 2 (job Android) | B giữ bản gốc; IT nạp (#2748). Chứng chỉ SHA-256 `9a30d835…c41c9` ghi trong hai Jenkinsfile Android |
| `cowork-android-keystore-password` | Secret text → `COWORK_ANDROID_KEYSTORE_PASSWORD` | 2 (job Android) | mật khẩu keystore trên; chỉ tới `apksigner` qua `--ks-pass env:` |
| Keychain `build` của user agent | định danh `Developer ID Application: … (44KB27KZ38)` + intermediate G2 | 3 | có sẵn (kiểm 2026-11-20); không nhập `.p12`, không đường dự phòng |

`withCredentials` của khoá updater và credential S3 chỉ bọc đúng lệnh ký + upload của stage 4 (cùng Mac, sau version gate); `withCredentials` ở stage 3 chỉ bọc `cowork-apple-notary-api` và `cowork-build-keychain`; stage 1-2 và dry-run không bind credential nào. Mọi credential có phạm vi job `cowork-release-ci`, được che trong log. **Rủi ro còn lại (ADR 0109):** khoá updater và credential S3 nằm trong kho credential Jenkins (quản trị viên Jenkins đọc được) thay vì Vault, và được đưa vào môi trường stage publish trên Mac dùng chung với nhóm mobile. Đường Vault không còn áp dụng; không cần Mac tới Vault.

Biến **không bí mật** của job (D-7): `COWORK_FEED_S3_ENDPOINT=https://s3-han02.fptcloud.com` và `COWORK_RELEASE_BUCKET=agentos-cowork-releases-nonprod` (Jenkinsfile đặt ở stage 4; mặc định của script là `cowork-releases`), `APPLE_TEAM_ID=44KB27KZ38`, `COWORK_BUILD_KEYCHAIN` (đường file keychain), `COWORK_TOOLS_DIR` (mặc định `~/cowork-tools`), `AWS_REQUEST_CHECKSUM_CALCULATION=when_required`, `AWS_RESPONSE_CHECKSUM_VALIDATION=when_required` (Jenkinsfile đặt ở stage 4). Thiếu khoá ⇒ `updater_key_missing` / `updater_prev_key_missing` trước khi ký; map nhầm credential ⇒ cổng key id bắt trước upload. Khoá chỉ đi qua biến môi trường, không argv; không `set -x`; `post { always }` của stage 3 và 4 xoá file bí mật rồi kiểm lại (`secret_file_left`, `keychain_not_cleaned`).

Đường đọc công khai của feed ci (từ 2026-12-01): `ci-agentos.frt.vn/cowork/updates/` → nginx `cowork-updates` → `s3-han02.fptcloud.com/agentos-cowork-releases-nonprod/updates/` (đọc ẩn danh `s3:GetObject`). `install-all.sh` bước 10b đặt mặc định này; `COWORK_FEED_HOST=` (rỗng) trả về MinIO trong cụm. NetworkPolicy của `cowork-updates` chưa có luật egress 443 (cụm hiện không cưỡng chế policy).

## A6. Feed

| Feed | URL máy nhận | Prefix bucket | Khoá ký | Trạng thái |
|---|---|---|---|---|
| Cũ | `https://ci-agentos.frt.vn/cowork/updates/{target}-{arch}/latest.json` | `updates/` | khoá cũ | đóng băng ở 0.2.0 sau bridge |
| Mới (đề xuất, OQ-11, D dựng: route ingress + policy đọc ẩn danh) | `https://ci-agentos.frt.vn/feeds/ci-v2/cowork/updates/{target}-{arch}/latest.json` | `feeds/ci-v2/updates/` | khoá mới | từ 0.2.0 gieo, 0.2.1 trở đi |

Prefix bucket = path của `updater_endpoint` trong file kênh, bỏ đuôi `/cowork/updates/{{target}}-{{arch}}/latest.json`, cộng `updates/` (lệnh `cowork-release.sh --channel ci --print-feed-prefix`). Object dưới prefix: `rai-cowork-<v>-aarch64.app.tar.gz` và `.dmg` (không ghi đè), `darwin-aarch64/releases/<v>.json` (bản ghi, không ghi đè), `darwin-aarch64/latest.json` (object duy nhất được ghi đè). Thứ tự upload: artifact → `releases/<v>.json` → `latest.json`, để client đọc giữa chừng chỉ thấy bản cũ. Retention: bản có version không tự xoá, giữ tối thiểu 5 bản gần nhất cho rollback; dọn bản cũ là việc tay của D (OQ-8). Thẻ "Tải RAI Cowork" của Portal vẫn đọc feed cũ (OQ-14), nên sau bridge luôn mời tải 0.2.0; máy cài mới tự lên bản mới nhất trong một chu kỳ 15 phút.

## A7. Bản cầu nối (bridge): xoay khoá ci một lần

> **2026-11-27 (spec R-17):** khoá ci đã được thay thẳng (`8D6ED6376F001D0D`), **không** qua bridge. Máy đang cài bản ký khoá cũ phải cài lại. Các mục A7, A9 không áp dụng cho lần đổi này.

Vì sao: app chỉ tin pubkey nhúng lúc build, nên đổi khoá phải qua một bản ký **khoá cũ** nhưng mang **pubkey mới** bên trong. Bản cầu = **0.2.0**. Từ 0.2.1 ký khoá mới, chỉ lên feed mới; feed cũ đóng băng ở 0.2.0 để máy cập nhật muộn vẫn qua được.

Điều kiện trước: MR bump 0.2.0 đã merge (kèm `ci.json` mới do spec `cowork-macos-signing`); feed mới đã route (OQ-11); Jenkins có cả `cowork-updater-key-ci` (khoá mới) và `cowork-updater-key-prev` (khoá cũ); job đọc được cả hai.

Chạy tay job `cowork-release-ci` trên `ci`:

```
COWORK_RELEASE_MODE=bridge
COWORK_BRIDGE_FROM=0fd12964
```

(Có thể chạy trước với `COWORK_RELEASE_DRY_RUN=1` cùng tham số: log phải in đúng thứ tự object cho **cả hai** feed và không bind credential khoá/S3.)

Stage 4 ký **cùng byte hai lần**: khoá cũ cho feed cũ (đích upload phải là prefix của endpoint cũ), khoá mới cho feed mới; upload **feed mới trước**, rồi feed cũ; smoke cả hai feed, mỗi feed với pubkey mà máy của feed đó tin; bằng chứng ghi cả hai key id. Pubkey cũ lấy từ `ci.json` tại commit `COWORK_BRIDGE_FROM` (không thêm trường vào schema file kênh).

Sau bridge, build tự động bình thường dùng khoá mới và feed mới. Nếu ai merge MR bump có pubkey mới mà chưa chạy bridge: stage 2 dừng với `feed_latest_missing` hoặc `bridge_required`, trước khi bind credential khoá.

## A8. Rollback

Chạy tay với `COWORK_RELEASE_MODE=rollback`, `COWORK_ROLLBACK_TO=<v>`. Script `feed-upload.sh --rollback` kiểm `releases/<v>.json` còn, SHA-256 artifact khớp, chữ ký hợp lệ với pubkey kênh hiện hành, rồi ghi lại `latest.json` (không ký lại), rồi smoke. App không tự hạ version: máy đã lên N+1 giữ N+1, máy còn ở N không nhận N+1 nữa; **bản sửa phải mới hơn bản lỗi** (N+2). Publish lại N+1 bị từ chối `version_already_published`. Rollback không áp cho feed cũ (đóng băng).

## A9. Điều kiện gỡ khoá ci cũ

Khoá cũ (credential `cowork-updater-key-prev`, nguồn gốc ở Vault) **chỉ** được gỡ khi có bằng chứng (lệnh + kết quả, ghi vào #1960) rằng **mọi máy `ci` đang hoạt động đã ở ≥ 0.2.0**. Hôm nay **chưa đo được**: `os_info.app_version` trên `edge_devices` chỉ ghi lúc bấm "Liên kết máy này", không đổi khi app tự cập nhật, nên truy vấn báo thấp hơn thật (N-1/OQ-13). Mặc định an toàn: giữ khoá cũ (ở Vault và credential Jenkins) cho tới khi spec `cowork-version-compat` làm app báo version mỗi lần kết nối, hoặc B xác nhận tay danh sách máy `ci`. D giữ cả hai khoá tới lúc đó. Phương án đóng cửa sổ cầu khác nếu D không route được feed mới: xem spec §Design 18 (máy ở 0.1.21 phải cài lại tay).

## A10. Mã lỗi: gặp thì làm gì

| Mã | Stage | Nghĩa | Làm gì |
|---|---|---|---|
| `release_branch_not_ci` | 1, 3, 4 | job chạy ngoài nhánh `ci` | cấu hình job sai (phải Pipeline from SCM, nhánh `ci`) |
| `version_mismatch:<tệp>` | 1 | 5 nơi version lệch | sửa bằng MR `--bump-only` hoặc sửa tệp được nêu |
| `version_already_published` (exit 3) | 2 | cây không cao hơn feed | **không phải lỗi**: stage 4–5 bỏ qua, build xanh. Muốn phát hành thì merge MR bump |
| `version_regression` | 2 | version cây nhỏ hơn feed | MR bump sai; bump lên cao hơn feed |
| `feed_latest_missing` | 2 | feed không có `latest.json` | feed mới chưa gieo ⇒ chạy bridge; hoặc host/route feed sai (D) |
| `bridge_required` | 2 | key id trên feed khác khoá kênh | chạy bridge (A7); đừng ký thẳng |
| `bridge_from_missing`, `bridge_from_invalid` | 2 | thiếu/không hợp lệ `COWORK_BRIDGE_FROM` | điền commit bản cuối feed cũ, phải là tổ tiên của HEAD |
| `bridge_key_unchanged` | 2 | pubkey cũ = mới, không có xoay khoá | dùng chế độ publish thường |
| `bridge_target_not_old_feed` | 2, 4 | feed cũ không phải đúng bản của commit, hoặc đích upload không phải feed cũ | kiểm `COWORK_BRIDGE_FROM`, route feed cũ |
| `bridge_already_done` | 2 | cầu đã chạy | không chạy lại; build thường tiếp tục |
| `bridge_previous_key_mismatch` | 4 | chữ ký "khoá cũ" không phải khoá cũ | map nhầm credential khoá cũ (`cowork-updater-key-prev`); không upload gì |
| `bridge_previous_key_missing`, `updater_prev_key_missing` | 4 | thiếu khoá cũ | tạo credential `cowork-updater-key-prev` / `cowork-updater-key-password-prev` (chỉ bridge), kiểm phạm vi job |
| `updater_key_missing`, `s3_credential_missing`, `feed_s3_endpoint_unset` | 4 | thiếu biến/credential | đặt biến job (D-7), kiểm credential `cowork-s3-release` |
| `keychain_unlock_failed` | 3 | `security unlock-keychain` lỗi | kiểm credential `cowork-build-keychain` còn đúng (nhóm mobile có thể đã đổi mật khẩu) và `COWORK_BUILD_KEYCHAIN` trỏ đúng file (A4a) |
| `developer_id_identity_missing` | 3 | không thấy định danh Developer ID sau khi mở khoá | kiểm keychain `build` của user agent (A4); cert hết hạn 2027-12-10 |
| `keychain_sign_probe_failed` | 3 | ký thử binary tạm không được | keychain khoá lại / ACL khoá / thiếu intermediate G2; không chạy lại `tauri build` trước khi sửa (A4a) |
| `toolchain_missing` | 3 | `COWORK_TOOLS_DIR` (`~/cowork-tools`) thiếu Rust ≥ 1.90 hoặc Node 24 | cài vào thư mục đó, không Homebrew, không `~/.zshrc` (A4) |
| `toolchain_xcode` | 3 | Mac thiếu Xcode CLT | IT cài (A4) |
| `notary_credential_missing` | 3 | `COWORK_APPLE_NOTARIZE=1` mà thiếu `.p8`/Key ID/Issuer | credential `cowork-apple-notary-api` + 2 biến (OQ-16) |
| `channel_key_in_build_job` | 3 | khoá updater/S3 lọt vào job build | **dừng và điều tra**: không bind khoá ở stage 3 |
| `tauri_build_failed`, `artifact_missing` | 3 | build lỗi / thiếu output | đọc log build |
| `keychain_not_cleaned`, `secret_file_left` | cleanup | dọn không sạch | kiểm tay agent, xoá file/keychain tạm trước khi chạy lại |
| `artifact_manifest_missing|invalid` | 4 | manifest hỏng | build lại stage 3 |
| `artifact_sha256_mismatch` | 4, rollback | byte khác manifest | không upload; build lại; ở rollback: bản đích hỏng, chọn bản khác |
| `artifact_channel_mismatch`, `artifact_version_mismatch`, `artifact_commit_mismatch` | 4 | artifact không thuộc kênh/cây/commit này | stash lẫn build; chạy lại cả job |
| `apple_signature_required` | 4 | `apple_signature.status` không phải `developer-id`/`notarized` | build không ký đúng; kiểm A4 |
| `updater_key_mismatch` | 4 | chữ ký không phải khoá kênh | map nhầm credential `cowork-updater-key-ci` |
| `signature_verify_failed` | 4, rollback | `minisign -V` không qua | không upload; điều tra chữ ký/artifact |
| `minisign_missing` | 4 | Mac thiếu `minisign` trong `~/cowork-tools/bin` và không cài được | cài lại bằng lệnh ở handoff code; không cần IT |
| `artifact_exists_different` | 4 | key có version đã tồn tại với byte khác | **không ghi đè**; bump version mới, điều tra vì sao version cũ có byte khác |
| `release_record_exists` | 4 | `releases/<v>.json` đã có | version đã phát hành; bump version |
| `release_record_missing` | rollback | không có bản ghi của `COWORK_ROLLBACK_TO` | chọn version đã publish |
| `feed_smoke_failed:<latest|artifact|installer|signature|readonly>` | 5 | feed sau upload sai | `latest`: route/policy; `readonly`: PUT không bị 403, chặn ghi bị hở (khẩn); còn lại: so SHA-256/chữ ký, cân nhắc rollback |

Mã `windows_*` / `authenticode_*` của đường Windows nằm ở phần B, không đổi.

## A11a. Tên app theo kênh

Bản ci của macOS, iOS và Android mang tên **RAI Cowork CI**; bản prod giữ **RAI Cowork** (B 2026-12-07, #2748). Tên lấy
từ khoá `product_name` của `apps/cowork/release-channels/<kênh>.json` (thiếu = `productName` trong `tauri.conf.json`)
qua `scripts/cowork-product-name.sh`; script build của từng nền tảng truyền nó cho tauri làm `productName`, nên `.app`,
`.dmg`, tên hiện trên màn hình iOS/Android đều đổi theo. `build.rs` cho phép khoá này, `cowork-product-name.sh` kiểm giá trị. Windows chưa áp dụng.

## A12. Target `appcenter` (mặc định): App Center

**Làm gì.** Stage 1 (kiểm crate) và stage 3 (build ký Developer ID, notarize khi có credential) chạy như cũ. Sau đó stage "4 · App Center" gọi `scripts/ci/cowork-appcenter.sh`: gửi chính file `out/rai-cowork-<version>-aarch64.dmg` (stage 3 ghi ra) lên App Center bằng `POST /api/v1/version` (form `File`) rồi đặt trạng thái — 2 lời gọi (#2748). App Center lưu file theo đuôi của file gửi lên (`apps/<slug>/<VersionName>/<VersionCode>.dmg`), nên người dùng tải về đúng `.dmg`; đường `distribute/link` đặt tên `.apk` cho mọi OS không phải iOS nên macOS/Windows không dùng. Stage 3 vẫn đóng thêm `out/rai-cowork-<version>-aarch64.zip` (ditto, kiểm `codesign`) làm artifact Jenkins. Stage 2 (version gate), kiểm khô S3, stage 4 (ký updater + publish) và stage 5 (smoke) **không chạy**; chế độ `bridge`/`rollback` chỉ có ở `s3-feed`. Dry-run (`COWORK_RELEASE_DRY_RUN=1`) chạy `--plan`: in chuỗi lời gọi, không gọi mạng.

**Các lời gọi** (không token; chỉ cần Mac tới được App Center qua mạng nội bộ, đã có vì các job mobile chạy trên cùng Mac). macOS và Windows (gửi file): chỉ 3 rồi 4. iOS và Android (link): 1 → 2 → 3' → 4.

| # | Lời gọi | Kết quả |
|---|---|---|
| 1 | (iOS, Android) `GET /api/v1/distribute/link` với `AppId`, `OsId`, `VersionName`, `VersionCode` | JSON `{link, path}` |
| 2 | (iOS, Android) `PUT <link>` file, `Content-Type: application/octet-stream` (`.apk`: `application/vnd.android.package-archive`) | HTTP 200 |
| 3' | (iOS, Android) `POST /api/v2/version` (form: `PathFileS3=<path>`, `ReleaseNotes`, `VersionName`, `VersionCode`, `OsId`, `AppId`, `IsForce`) | JSON `{id}` |
| 3 | (macOS, Windows) `POST /api/v1/version` (form: `File=<.dmg \| .exe>` kiểu `application/x-apple-diskimage` / `application/vnd.microsoft.portable-executable`, `ReleaseNotes`, `VersionName`, `VersionCode`, `OsId`, `AppId`, `IsForce`); không retry, timeout 1800 s | JSON `{id, …}` |
| 4 | `PUT /api/v1/version/status/<id>` `{isForce, isShowPopup, isShowHeader}` | HTTP 2xx |

VersionName = version của app (`x.y.z`); VersionCode = số build Jenkins (`BUILD_NUMBER`). Bằng chứng: `out/appcenter-evidence.json` (không chứa link tải lên), artifact của build Jenkins.

**Đăng thêm cho app ICT (#2828).** Sau khi lời gọi 4 của AppId Long Châu thành công, cùng file đã lưu được đăng thêm cho AppId ICT của kênh (env `COWORK_APPCENTER_EXTRA_APP_IDS`, cố định trong từng Jenkinsfile như `COWORK_APPCENTER_APP_ID`, không phải tham số; rỗng = như cũ): lời gọi 3' (`POST /api/v2/version`, cùng `PathFileS3`, `AppId=<ICT>`) rồi 4 với cùng cờ force. iOS/Android dùng lại `path` của lời gọi 1. macOS/Windows (gửi file, lời gọi 3 không trả path): gọi thêm `GET /api/v1/link/dowload/<id bản LC>` → `{url}` (link tải pre-signed, không bao giờ in ra log hay bằng chứng), `PathFileS3` = object key của url (bỏ `/` đầu; URL kiểu path-style — host `s3-*`/`s3.*` hoặc đoạn đầu trùng host — thì bỏ đoạn bucket), phải có đúng đuôi `.dmg`/`.exe`; nếu lời gọi 3 đã trả `pathFileS3` thì dùng luôn. Không retry 3'/4 của bản ICT. Bằng chứng có thêm `extra_registrations: [{app_id, version_id, status_set}]`. `--plan` in cả các bước này.

| Kênh | AppId ICT | Job |
|---|---|---|
| ci | `3a256610-acb1-5f3f-14d0-2a0551250b99` | 4 job ci (macOS, iOS, Android, Windows) |
| uat | `3a256611-5d41-445f-de43-a4a11c99925a` | chưa có job uat (chỉ ghi lại) |
| prod | `3a256611-d787-d4ba-27d0-0e38b1381363` | 4 job prod |

**Tham số của job** (mặc định; host App Center ghi sẵn theo spec OQ-28, ngoại lệ P7):

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `COWORK_RELEASE_TARGET` | `appcenter` | `appcenter` hoặc `s3-feed` (tùy chọn, mặc định tắt) |
| `COWORK_APPCENTER_URL` | `http://app-center-be.lc.frt.local` | host chung của hai job, đặt sẵn trong Jenkinsfile (spec OQ-28) |
| `COWORK_APPCENTER_OS_ID` | `3a2519ba-72a9-fc3e-a3b9-4afb5b4dc62f` | OsId macOS |
| `COWORK_RELEASE_NOTES` | "RAI Cowork <version> (<7 ký tự commit>)" | ghi chú phát hành |
| `COWORK_APPCENTER_FORCE` | `1` | cờ `IsForce`; mặc định `1` vì app nội bộ (#3373) |

**Mã lỗi `appcenter_*`, `zip_*`: gặp thì làm gì**

| Mã | Nghĩa | Làm gì |
|---|---|---|
| `appcenter_url_unset` / `appcenter_url_invalid` | thiếu / sai dạng `COWORK_APPCENTER_URL` | điền base URL đúng (http/https) ở tham số job |
| `appcenter_app_id_unset` / `appcenter_os_id_unset` | thiếu AppId / OsId | điền tham số; nếu chưa có, hỏi chủ App Center (OQ-23, OQ-24) |
| `appcenter_version_invalid` | version cây không phải `x.y.z` | sửa version qua MR bump (`--bump-only`) |
| `zip_source_missing` | không có `.app` đã ký để đóng zip | stage 3 chưa ra `.app`; xem log build |
| `zip_signature_invalid` | `.app` trong zip không qua `codesign --verify --deep --strict` | không đăng gì; điều tra ký/zip (đừng đăng bản hỏng) |
| `appcenter_zip_missing` | không có đúng một file cần đăng (`-aarch64.dmg`, `-x64-setup.exe`, `-ios.ipa`, `-android.apk`) | chạy lại cả job; kiểm stage build có ra file đó không |
| `appcenter_link_failed` | lời gọi 1 lỗi HTTP/mạng | kiểm Mac tới App Center (mạng nội bộ), URL, AppId/OsId |
| `appcenter_link_bad_response` | lời gọi 1 trả JSON không có `link`/`path` | AppId/OsId có thể sai hoặc API đổi; hỏi chủ App Center |
| `appcenter_upload_failed` | lời gọi 2 không trả 200 | link hết hạn hoặc App Center không nhận `.zip`; chạy lại, hỏi chủ App Center (OQ-24) |
| `appcenter_version_failed` / `appcenter_version_bad_response` | lời gọi 3 lỗi / không có `id` | VersionCode trùng, field sai; xem log, hỏi chủ App Center |
| `appcenter_status_failed` | lời gọi 4 lỗi | bản đã đăng nhưng chưa bật popup/force; đặt tay trên App Center hoặc chạy lại |
| `appcenter_extra_app_id_invalid` | `COWORK_APPCENTER_EXTRA_APP_IDS` có AppId sai dạng, trùng, hoặc trùng AppId chính | sửa Jenkinsfile; chưa gọi mạng |
| `appcenter_extra_path_unknown` | (macOS/Windows) không suy ra được path file đã lưu từ `link/dowload` | bản LC đã đăng; đăng tay bản ICT trên App Center (cùng file), hỏi chủ App Center dạng url |
| `appcenter_extra_version_failed` / `appcenter_extra_status_failed` | lời gọi 3' / 4 của AppId ICT lỗi (không retry) | bản LC đã đăng; kiểm App Center trước khi đăng tay bản ICT, đừng chạy lại cả job (sẽ đăng trùng bản LC) |

**IT/DevOps phải làm gì cho target này:** không gì thêm ngoài credential notary khi muốn notarize (`cowork-apple-notary-api`, OQ-16) và credential keychain build nếu lần chạy thật báo khoá (OQ-21). Credential khoá updater/S3 (ITBU-12920) chỉ cần khi bật `s3-feed`. Việc còn mở nằm ở chủ App Center: tạo app (AppId), cho biết có OsId macOS và có nhận `.zip` không. Tự cập nhật trong app chưa có đường qua App Center (OQ-26): app vẫn nhúng endpoint feed S3.

## A13. Job prod (spec R-16, §Design 21)

**IT cần làm:** tạo một job Pipeline from SCM, cùng repo và nhánh cấu hình (`ci`, nơi đọc Jenkinsfile) như job ci, script `infra/jenkins/cowork-release-prod.Jenkinsfile`. Không webhook, không trigger. Giới hạn quyền Build cho người được phát hành prod: bấm job là phát hành, không có bước duyệt thứ hai (ADR 0109). Credential dùng chung: `cowork-build-keychain`, `cowork-apple-notary-api`; không cần credential S3 hay khoá updater.

| Tham số | Mặc định | Ghi chú |
|---|---|---|
| `COWORK_RELEASE_DRY_RUN` | `1` | chỉ giá trị `0` mới đăng bản lên App Center |
| `COWORK_APPCENTER_URL` | `http://app-center-be.lc.frt.local` | host chung của hai job, đặt sẵn trong Jenkinsfile (spec OQ-28) |
| `COWORK_APPCENTER_OS_ID` | OsId macOS | |
| `COWORK_RELEASE_NOTES` | rỗng | |
| `COWORK_APPCENTER_FORCE` | `1` | ép cập nhật |
| `COWORK_UNLOCK_KEYCHAIN` | `1` | |
| `COWORK_APPLE_NOTARIZE` | `0` | bật khi Apple chấp nhận khoá notary |

**Từ 2026-11-27 (R-18)** bảng trên có thêm: `COWORK_RELEASE_TARGET` (`s3-feed` mặc định | `appcenter`), `COWORK_RELEASE_MODE` (`publish` | `rollback`), `COWORK_ROLLBACK_TO`, `COWORK_FIRST_RELEASE` (`0`). Target `s3-feed` cần thêm 3 credential phạm vi riêng job prod: `cowork-s3-release-prod` (Username with password), `cowork-updater-key-prod`, `cowork-updater-key-password-prod` (Secret text), và hai hằng `PROD_FEED_S3_ENDPOINT`, `PROD_FEED_BUCKET` trong Jenkinsfile (đang rỗng, chờ ITBU-13021; rỗng ⇒ `feed_s3_unset`). Đoạn "không cần credential S3 hay khoá updater" ở trên chỉ còn đúng cho target `appcenter`.

Kênh `prod` và AppId prod cố định trong file, không phải tham số; job ci cũng cố định AppId ci. `COWORK_APPCENTER_URL` đã có mặc định; xoá trống ⇒ đỏ ngay stage 1. Tham số chỉ hiện sau lần chạy đầu của job. Prod chưa có feed updater: người dùng lấy bản mới từ App Center.

## A14. Job iOS kênh ci và prod (spec R-19, R-20, §Design 23, 24; #2710)

Hai job riêng, không có uat:

| Job | File | Nhánh mặc định | Bundle | App Center AppId |
|---|---|---|---|---|
| **`cowork-release-ci-ios`** | `infra/jenkins/cowork-release-ci-ios.Jenkinsfile` | `ci` | `vn.frt.raicowork.ci` | ci, cố định trong file |
| **`cowork-release-prod-ios`** | `infra/jenkins/cowork-release-prod-ios.Jenkinsfile` | `main` | `vn.frt.raicowork` | prod, cố định trong file |

Tên job phải kết thúc đúng như cột Job: bốn file `cowork-release-{ci,prod}` và `cowork-release-{ci,prod}-ios` từ chối job không phải của mình (`release_job_mismatch`). Pipeline from SCM, cùng repo, Build with Parameters như job macOS, không webhook. Agent `MacStudio-iOS-Agent`. Chỉ App Center: không feed S3, không khoá updater, không notary.

Stage: `0 · source` → `1 · checks` (`cowork-tauri-checks.sh`) → `2 · build iOS` (`scripts/ci/cowork-ios-build.sh --channel ci|prod`, bind `MATCH_PASSWORD` + `COWORK_BUILD_KEYCHAIN_PASSWORD`, `post { always }` chạy `--cleanup`) → `3 · App Center` (`cowork-appcenter.sh` với `COWORK_APPCENTER_ARTIFACT=ios`, không credential; dry-run chỉ `--plan`). Artifact: `out/rai-cowork-<version>-ios.ipa`, `out/ios-build-evidence.json`, `out/appcenter-evidence.json`. Log của stage `3 · App Center` in request và response của từng lời gọi (method, URL, header, body; HTTP status, header, body), trừ pre-signed link (#2742).

| Tham số | Mặc định | Ghi chú |
|---|---|---|
| `COWORK_RELEASE_BRANCH` | `ci` (job ci) / `main` (job prod) | |
| `COWORK_RELEASE_DRY_RUN` | `1` | chỉ `0` mới đăng bản lên App Center; stage build vẫn chạy thật và archive `.ipa` |
| `COWORK_APPCENTER_URL` | `http://app-center-be.lc.frt.local` | như job macOS (OQ-28) |
| `COWORK_APPCENTER_OS_ID` | OsId iOS (giá trị job mobile dùng) | |
| `COWORK_RELEASE_NOTES` | rỗng | |
| `COWORK_APPCENTER_FORCE` | `1` | app nội bộ: mặc định bắt cập nhật (#3373); `0` = cập nhật tùy chọn |

VersionCode = `BUILD_NUMBER` của job = `CFBundleVersion` trong `.ipa` (đặt qua `bundle.iOS.bundleVersion`; `CFBundleShortVersionString` = version của app). Stage 3 đọc `build_number` trong `ios-build-evidence.json`, khác `BUILD_NUMBER` của lần chạy ⇒ `appcenter_build_mismatch` (đừng chạy lại riêng stage 3, build lại).

**Ký bằng fastlane match (R-20, như job mobile trên agent này).** Script chạy `fastlane match enterprise --readonly` trên repo certificates của nhóm mobile (`mobile-team/devops/fastlane/certificates`, nhánh `enterprise`, team `44KB27KZ38`, đúng một app identifier của kênh). Readonly: không tạo, không thu hồi cert hay profile. Match nhập cert In-House vào keychain login của user agent và đặt profile `match InHouse <bundle>` vào thư mục profile của Xcode (`~/Library/Developer/Xcode/UserData/Provisioning Profiles` với Xcode 16+, `~/Library/MobileDevice/Provisioning Profiles` với Xcode cũ hơn; script đọc cả hai) (như job mobile). Script sửa `gen/apple/project.yml` sang ký tay bằng profile đó và identity `iPhone Distribution`, chạy lại `xcodegen`, ghi `ExportOptions.plist` (`enterprise`, `manual`, `provisioningProfiles`, `signingCertificate`), không dùng keychain tạm của tauri.

**Credential (IT, phạm vi hai job này):**

| ID | Loại | Biến | Nội dung |
|---|---|---|---|
| `cowork-ios-match-password` | Secret text | `MATCH_PASSWORD` | mật khẩu giải mã repo match — **chính secret job mobile đang dùng** (B 2026-12-03). IT bind secret đó dưới id này, hoặc báo id có sẵn để sửa hằng `MATCH_CREDENTIAL_ID` ở đầu hai Jenkinsfile (OQ-37) |
| `cowork-build-keychain` | Secret text | `COWORK_BUILD_KEYCHAIN_PASSWORD` | mật khẩu `~/Library/Keychains/build.keychain-db` của user agent (credential job macOS đã dùng). Script mở khoá keychain này mỗi lần chạy, match cài cert vào đây, codesign chỉ đọc keychain này (`--keychain`). Không dùng login keychain: nó khoá theo phiên đăng nhập và codesign trả `errSecInternalComponent` (iOS prod #4, #2745). |

Quyền đọc git repo certificates: job mobile clone repo này bằng quyền git có sẵn trên agent (không qua credential Jenkins); job Cowork chạy cùng user nên dùng chung (OQ-37 xác nhận). Không còn 3 credential `cowork-ios-dist-p12`, `cowork-ios-dist-p12-password`, `cowork-ios-profile-ci` của bản trước.

**Nhóm mobile (một lần, OQ-36):** bật iOS cho App ID `vn.frt.raicowork.ci` và `vn.frt.raicowork` (team `44KB27KZ38`), chạy `fastlane match enterprise` (không readonly) cho hai bundle đó để repo có profile `match InHouse vn.frt.raicowork.ci` và `match InHouse vn.frt.raicowork`.

**Rủi ro còn lại (spec §Design 24):** (1) cert In-House nằm lâu dài trong keychain login của agent (đã như vậy cho các app mobile); (2) ai có quyền Build hai job này gián tiếp dùng được cert của các app mobile, cùng mức với job mobile; (3) hai job chạy match cùng lúc trên một keychain: chưa kiểm; (4) keychain login bị khoá khi Jenkins vào agent qua SSH thì Xcode không ký được (`ios_build_failed`) — job mobile mở khoá thế nào thì job Cowork cần giống vậy (OQ-37).

**Công cụ trên Mac (một lần, người làm):** `bash scripts/ci/cowork-tools.sh --install` cài thêm xcodegen 2.48.0 vào `~/cowork-tools` (sha256 ghim). `fastlane`, `pod` (CocoaPods) và `idevicesyslog` (libimobiledevice) là của nhóm mobile, phải có sẵn trên PATH của agent; job **không** chạy `brew`/`gem`, thiếu thì dừng `tool_missing`. Rust target `aarch64-apple-ios` cũng do `--install` thêm vào rustup của `~/cowork-tools`; job không tải gì, thiếu thì `tool_missing`. Bước Xcode "Build Rust Code" không nhận `RUSTUP_HOME`, nên script đặt thư mục `bin` của toolchain lên đầu `PATH`.

**Mã lỗi của `cowork-ios-build.sh`:**

| Mã | Nghĩa | Làm gì |
|---|---|---|
| `match_password_missing` | `MATCH_PASSWORD` chưa bind hoặc rỗng | kiểm credential trên |
| `keychain_password_missing` / `keychain_missing` / `keychain_unlock_failed` | chưa bind `cowork-build-keychain`, không có `build.keychain-db`, hoặc sai mật khẩu | kiểm credential `cowork-build-keychain` và keychain của user agent |
| `keychain_sign_probe_failed` | identity `iPhone Distribution` không ký được từ `build.keychain` (thiếu cert, key ACL) | chạy lại sau khi match cài cert; báo nhóm mobile nếu vẫn lỗi |
| `match_failed` | `fastlane match --readonly` lỗi | thường do repo chưa có profile của bundle (OQ-36) hoặc agent không đọc được repo; đọc log match |
| `match_profile_missing` | sau match không có profile `match InHouse <bundle>` hợp lệ (đúng team, bundle, In-House, còn hạn) | nhóm mobile chạy lại match cho bundle đó |
| `tauri_signing_env_set` | job có `IOS_CERTIFICATE` / `IOS_MOBILE_PROVISION` / `IOS_CERTIFICATE_PASSWORD` | gỡ biến đó: iOS chỉ ký bằng match |
| `signing_config_missing` | dự án Xcode sinh ra không ký tay bằng profile match | template tauri đổi; xem `gen/apple/project.yml` |
| `channel_key_in_build_job` | job có biến khoá updater/S3/notary | gỡ credential đó khỏi job |
| `tool_missing` | thiếu công cụ | xem đoạn công cụ ở trên |
| `build_number_invalid` / `build_channel_invalid` | đầu vào sai | — |
| `frontend_build_failed` | `npm run build` của app hoặc extension lỗi | đọc log phía trên |
| `ios_init_failed` / `ios_build_failed` | `tauri ios init`, `xcodegen` hoặc `tauri ios build` lỗi | đọc log Xcode phía trên |
| `secret_file_left` | `--cleanup` thấy file bí mật trong `out/` | xoá tay, báo người giữ chứng chỉ |
| `appcenter_build_mismatch` (stage 3) | `.ipa` build ở lần chạy khác | chạy lại cả job |
| `ipa_missing` / `ipa_ambiguous` / `ipa_invalid` / `ipa_signature_invalid` / `ipa_profile_missing` / `ipa_mismatch` | `.ipa` không đúng sau khi giải nén | không đăng; đọc lý do |

**Chưa có:** đăng nhập trên iOS (redirect loopback không chạy trên iOS; spec OQ-35, #2713). Bản đầu cài và mở được, chưa đăng nhập được (B 2026-12-03).

## A11. Chưa chốt (không đoán)

OQ-15 đã chốt (không dùng agent Linux, B 2026-11-20; đường Vault không còn áp dụng) · OQ-16 đóng gói credential notary · OQ-17 đã chốt (keychain `build`) · OQ-18 một phần (cùng user với job mobile; lock không còn cần; còn mở: cùng user macOS với job mobile) · OQ-21 ai cấp credential `cowork-build-keychain` · OQ-22 mật khẩu keychain mobile lộ trong log của họ · OQ-19 Jenkinsfile trong repo hay shared library · OQ-11 route feed mới, OQ-12 tên credential khoá mới · OQ-13 bằng chứng gỡ khoá cũ · OQ-23 AppId App Center · OQ-24 OsId macOS và `.zip` có được nhận không · OQ-25 App Center không-prod hay prod cho ci · OQ-26 tự cập nhật trong app · OQ-34 iOS trên App Center · OQ-35 đăng nhập iOS · OQ-36 profile match của hai bundle Cowork · OQ-37 credential id `MATCH_PASSWORD` và quyền đọc repo certificates · OQ-38 tên job prod iOS. Cấu hình phía IT: ITBU-12603.

---

# C. Windows, kênh `ci` và `prod`: job Jenkins `Windows-cowork-release-ci` / `Windows-cowork-release-prod` (build chéo trên Mac, App Center)

Spec `docs/specs/cowork-app-builds.html` R-6, T-5, T-9, §Design 7, 7b · #2462 · `scripts/ci/cowork-windows-build.sh` · `scripts/ci/cowork-appcenter.sh`.
Hai job riêng. Job **ci** có hai target như job macOS ci (mục A12): `appcenter` (mặc định) và `s3-feed` tùy chọn để publish feed cập nhật `windows-x86_64` mà app đã cài kiểm khi mở (B 2026-12-07: thiếu feed thì app báo đỏ "Không kiểm tra được bản cập nhật"). Job **prod** chỉ App Center, như job iOS (mục A14). Không có agent Windows: mọi stage chạy trên `MacStudio-iOS-Agent`. Job macOS không đổi, trừ việc hai file macOS từ chối chạy dưới tên job Windows.

| Job (thư mục `AgentOS`) | File | Nhánh mặc định | Kênh build | App Center AppId | PIN credential |
|---|---|---|---|---|---|
| **`Windows-cowork-release-ci`** | `infra/jenkins/cowork-release-ci-windows.Jenkinsfile` | `ci` | ci | ci, cố định trong file | `cowork-windows-token-pin-ci` (ITBU-13154) |
| **`Windows-cowork-release-prod`** | `infra/jenkins/cowork-release-prod-windows.Jenkinsfile` | `main` | prod (`oshin.frt.vn`, realm `ain-prod`) | prod, cố định trong file | `cowork-windows-token-pin-prod` (ITBU-13214) |

Tên job phải kết thúc đúng như cột Job: mỗi file từ chối job của file khác (`release_job_mismatch`), kể cả cặp macOS/Windows có đuôi giống nhau (`MacOS-cowork-release-ci` / `Windows-cowork-release-ci`). Pipeline from SCM, Build with Parameters, không webhook. Một token, một PIN, nhưng **mỗi kênh một credential** như macOS: job ci đọc `cowork-windows-token-pin-ci`, job prod đọc `cowork-windows-token-pin-prod`; hai credential cùng giá trị PIN (B 2026-12-08).

## C1. Stage

| # | Stage | Gọi | Credential |
|---|---|---|---|
| 0 | source | checkout `COWORK_RELEASE_BRANCH`, kiểm tên job | — |
| 1 | checks | `scripts/ci/cowork-tauri-checks.sh` (như job macOS) | — |
| 2 | version gate (chỉ ci, `s3-feed`) | `cowork-publish.sh --gate windows ci`; exit 3 = version đã có trên feed ⇒ publish và smoke bỏ qua | — |
| 3 (ci) / 2 (prod) | build Windows | `cowork-windows-build.sh --channel ci\|prod`: `tauri build --runner cargo-xwin --target x86_64-pc-windows-msvc --bundles nsis`; Tauri gọi `--sign-file` cho 8 file PE (`cowork.exe`, 5 DLL plugin NSIS, uninstaller, setup) → jsign qua PKCS#11 của token; kiểm bằng `osslsigncode verify` bộ cài + `cowork.exe`/`uninstall.exe` giải nén từ bộ cài bằng `7zz` — chuỗi GlobalSign tải lúc chạy từ URL AIA và ghim SHA-256 trong script, phải có timestamp RFC 3161; ghi `out/rai-cowork-<v>-x64-setup.exe` + manifest (`channel`, `commit`, `sha256`, `authenticode.status`, `build_number` = `BUILD_NUMBER`). `COWORK_WINDOWS_SIGN=0` ⇒ `--unsigned` (build kiểm, không PIN) | `cowork-windows-token-pin-ci` / `cowork-windows-token-pin-prod` (Secret text, theo kênh, cùng PIN) — **chỉ stage này** |
| 4 (ci) / 3 (prod) | App Center (target `appcenter`) | `cowork-appcenter.sh` với `COWORK_APPCENTER_ARTIFACT=windows`: sau khi kiểm manifest, gửi chính `out/rai-cowork-<v>-x64-setup.exe` đã ký bằng `POST /api/v1/version` (form `File`) rồi đặt trạng thái, như mục A12 (#2748); App Center lưu và phát file `.exe`, không còn đóng `.zip`. Dry-run chỉ `--plan`. Bỏ qua khi `COWORK_WINDOWS_SIGN=0` | — |
| 4 (ci) | kiểm khô / ký updater + publish (target `s3-feed`) | `cowork-publish.sh [--dry-run] windows ci` → `cowork-release.sh --windows-release-artifact` (manifest = bytes, commit = HEAD, Authenticode Valid, ký minisign khoá ci) → `feed-upload.sh --platform windows-x86_64`: setup.exe → `windows-x86_64/releases/<v>.json` → `windows-x86_64/latest.json` | `cowork-s3-release-nonprod`, `cowork-updater-key-ci`, `cowork-updater-key-password-ci` (chung với job macOS ci), **chỉ stage publish** |
| 5 (ci) | smoke (target `s3-feed`) | `cowork-publish.sh --smoke windows ci` | — |

Artifact của build: `out/rai-cowork-<v>-x64-setup.exe`, `<same>.manifest.json`, `out/appcenter-evidence.json`. Người dùng tải bản cài từ App Center như app mobile/macOS; cũng lấy được ở mục Build Artifacts của build Jenkins.

| Tham số | Mặc định | Ghi chú |
|---|---|---|
| `COWORK_RELEASE_BRANCH` | `ci` (job ci) / `main` (job prod) | |
| `COWORK_RELEASE_DRY_RUN` | `1` | chỉ `0` mới đăng lên App Center; stage build vẫn chạy thật và archive bộ cài |
| `COWORK_WINDOWS_SIGN` | `1` | `0` = build kiểm chưa ký, không bao giờ tới App Center |
| `COWORK_RELEASE_TARGET` (chỉ ci) | `appcenter` | `s3-feed` = publish feed cập nhật trong app |
| `COWORK_FIRST_RELEASE` (chỉ ci) | `0` | `1` cho lần publish feed thật đầu tiên (feed `windows-x86_64` đang rỗng) |
| `COWORK_RELEASE_MODE` / `COWORK_ROLLBACK_TO` (chỉ ci) | `publish` / rỗng | `rollback` trỏ `latest.json` về bản cũ; chỉ với `s3-feed` |
| `COWORK_APPCENTER_URL` | `http://app-center-be.lc.frt.local` | như job macOS/iOS (OQ-28) |
| `COWORK_APPCENTER_OS_ID` | `3a0c6032-11d0-91ac-5649-a15ea6c61b05` | OsId Windows (B 2026-12-07) |
| `COWORK_RELEASE_NOTES` | rỗng | |
| `COWORK_APPCENTER_FORCE` | `1` | app nội bộ: mặc định bắt cập nhật (#3373); `0` = cập nhật tùy chọn |

Biến môi trường job: `COWORK_WINDOWS_CERT_LABEL` (nhãn PKCS#11 của chứng thư trên token, công khai; đổi khi gia hạn).

**Cổng trước khi đăng (`cowork-appcenter.sh`, artifact `windows`):** `build_number` trong manifest phải bằng `BUILD_NUMBER` của lần chạy (`appcenter_build_mismatch`: đừng chạy lại riêng stage 3, build lại). Upload thật chỉ khi manifest ghi `authenticode.status = Valid`, `sha256` khớp file, `channel` = kênh của job, `commit` = HEAD; không thì `appcenter_windows_unverified` (dry-run chỉ in cảnh báo).

**Một máy chỉ cài một kênh:** ci và prod cùng định danh `vn.frt.raicowork` như bản macOS.

## C2. Cài một lần trên Mac Studio (IT)

1. Cắm cố định USB token SafeNet (nhãn `FRT`) vào Mac Studio; cài **SafeNet Authentication Client for macOS** (có `/usr/local/lib/libeTPkcs11.dylib`, bản universal arm64).
2. Cho user chạy Jenkins: `brew install nsis llvm lld jsign osslsigncode opensc sevenzip`, `rustup target add x86_64-pc-windows-msvc`, `cargo install --locked cargo-xwin` (Rust/cargo của `~/cowork-tools`). Lần build đầu `cargo-xwin` tải bộ CRT + Windows SDK của Microsoft về cache (cần internet).
3. Credential PIN theo kênh, cùng giá trị: `cowork-windows-token-pin-ci` (ITBU-13154) cho job ci, `cowork-windows-token-pin-prod` (ITBU-13214) cho job prod. Target `s3-feed` của job ci dùng thêm `cowork-s3-release-nonprod`, `cowork-updater-key-ci`, `cowork-updater-key-password-ci` (đã có, job macOS ci đang dùng): cho job Windows ci dùng được.
4. Kiểm: `pkcs11-tool --module /usr/local/lib/libeTPkcs11.dylib -L` thấy token; chạy job với `COWORK_WINDOWS_SIGN=0` (build kiểm) rồi `1` + `COWORK_RELEASE_DRY_RUN=1` (ký thật, App Center chỉ `--plan`).

## C3. Mã lỗi

| Mã | Nghĩa · làm gì |
|---|---|
| `windows_toolchain_missing:<tool…>` | Thiếu công cụ build chéo/ký; lỗi in kèm lệnh cài (C2.2). |
| `build_channel_invalid` · `build_channel_mismatch` | `--channel` không phải `ci`/`prod`, hoặc khác `COWORK_RELEASE_CHANNEL` của job. |
| `safenet_client_missing` · `safenet_token_absent` | Chưa cài SafeNet Client / token không cắm vào Mac này. |
| `safenet_cert_missing` · `authenticode_chain_invalid` · `authenticode_cert_expired` | Nhãn chứng thư sai (`COWORK_WINDOWS_CERT_LABEL`), chứng thư không lên chuỗi GlobalSign R45 (gia hạn sang CA khác ⇒ cập nhật pin `CA_*` trong script); `authenticode_chain_fetch_failed` / `authenticode_chain_pin_mismatch` = không tải được / tải về khác file đã ghim, hoặc hết hạn (18/11/2027). Báo trước 30 ngày trong log. |
| `Could not find credentials entry with ID 'cowork-windows-token-pin-<kênh>'` | Jenkins chưa có credential đó cho job (C2.3). Không chạm token. |
| `windows_token_pin_missing` · `signing_mode_ambiguous` | Thiếu PIN khi ký / PIN được bind khi `COWORK_WINDOWS_SIGN=0`. |
| `authenticode_sign_failed` | jsign lỗi. **Nếu là lỗi PIN: dừng, kiểm credential trước khi chạy lại** — sai vài lần là khoá token. Mỗi lần chạy chỉ thử PIN một lần. |
| `authenticode_verify_failed` | Ký xong nhưng không kiểm được (sai người ký, thiếu timestamp, chuỗi hỏng). |
| `channel_key_in_build_job` | Khoá updater / credential S3 lọt vào stage build. |
| `appcenter_build_mismatch` · `appcenter_windows_unverified` | Xem "Cổng trước khi đăng" ở C1. Các mã `appcenter_*` khác: mục A12. |

## C4. Giới hạn đã biết

- Build chéo là tính năng **thử nghiệm** của Tauri: bản đầu tiên của mỗi thay đổi lớn phải được cài thử trên một máy Windows thật (cài, mở, SSO, extension, gỡ) trước khi đăng thật.
- App Center có nhận `.exe` không (link pre-signed theo loại file): biết ở lần đăng thật đầu tiên; lỗi 403 ở lời gọi 2 ⇒ hỏi chủ App Center loại `Content-Type` họ ký.
- Feed S3 Windows chỉ được publish khi chạy job ci với `COWORK_RELEASE_TARGET=s3-feed`. Như macOS, feed không tự đi theo App Center: bản trên feed là bản của lần `s3-feed` gần nhất (OQ-26 của spec `cowork-release-pipeline`).
- Thử nghiệm 2026-12-02/03 trên MacBook: build chưa ký cài chạy được trên Windows (B); ký thật bằng token: 8 PE ký, bộ cài + `cowork.exe` + `uninstall.exe` kiểm `Signature verification: ok`, timestamp GlobalSign + CRL ok. Job thật: build #1 (2026-12-07) checks + gate xanh, đỏ ở bind credential (tên `-ci`, MR !1112).

---

# B. Windows (đường tay, không đổi)

## 1. Pipeline chạy gì

Hai bước, gọi nguyên văn hai script trong repo, cùng một commit:

| # | Máy | Lệnh | Ra |
|---|---|---|---|
| 1 | Runner **Windows** (PowerShell 5.1) | `powershell -ExecutionPolicy Bypass -File scripts/cowork/build-windows.ps1 -Channel <kênh>` (thêm `-Unsigned` chỉ cho `local`/`ci` khi chưa có chứng chỉ) | `<target>\release\bundle\nsis\RAI Cowork_<v>_x64-setup.exe` + `…-setup.exe.manifest.json` (artifact, version, channel, sha256, trạng thái Authenticode) |
| 1b | Máy phát hành (chỉ khi build ở máy Windows riêng, không phải artifact của pipeline) | `COWORK_WIN_SSH=<wrapper> scripts/cowork/fetch-windows-artifact.sh --channel <kênh>` | `setup.exe` + manifest về thư mục stage, kiểm SHA-256 ba chiều; in đường dẫn cho bước 2 (mục 1.1) |
| 2 | Máy phát hành (macOS hoặc Linux, có `python3`, `curl`, Node + `npm ci` ở `apps/cowork`) | `scripts/cowork-release.sh --channel <kênh> --windows-artifact <setup.exe> --dry-run --out-dir <dir>` | Kiểm manifest, ký minisign, in `windows-x86_64/latest.json` (kèm `sha256` + `download_url`, mục 1.2), ghi cây object vào `<dir>/updates/` |
| 3 | Job (credential S3 ghi) | upload `<dir>/updates/windows-x86_64/rai-cowork-<v>-x64-setup.exe` **trước**, rồi `<dir>/updates/windows-x86_64/latest.json` | Feed mới |

`<target>` = `CARGO_TARGET_DIR` nếu đặt (nên đặt để giữ cache), không thì `apps\cowork\src-tauri\target`. Máy build Windows dùng chung (không phải runner pipeline): cây ở `C:\build\agentos-cowork\wt` (mặc định của `scripts/cowork/win-remote.sh`, bị xoá + đẩy lại mỗi lần push), `CARGO_TARGET_DIR=C:\build\agentos-cowork\target` (thư mục anh em, giữ cache qua mỗi lần push) — không bao giờ trong cây đồng bộ Mutagen (mục 1.1). Bước 1 tự chạy `npm ci` ở `services/ui-v2`, `apps/cowork`, `apps/cowork-extension` rồi `npx tauri build --bundles nsis` (release). Hai lần build cùng commit cho cùng tên file + version; SHA-256 thì khác giữa hai lần (đã đo 2026-10-22; nguyên nhân nhiều khả năng là dấu thời gian link của PE và thời gian file NSIS ghi vào gói — chưa chứng minh). Không sao: feed ký đúng byte được phát hành, và manifest ghi SHA-256 của chính bản đó.

### 1.1 Cửa lấy artifact từ máy build Windows (R-14)

Thư mục `C:\Users\<u>\OneDrive*\Documents\workspaces` trên máy Windows được Mutagen đồng bộ hai chiều với `~/Documents/workspaces` của Mac. Build hay để artifact ở đó sẽ kéo `node_modules`/`target`/`.exe` về Mac và ngược lại, nên:

- `build-windows.ps1` từ chối `mutagen_tree_refused` (exit 1) khi cây script, thư mục làm việc hoặc `CARGO_TARGET_DIR` nằm trong cây đó; `win-verify.ps1` từ chối (exit 2) khi script, `-LaneDir` hoặc `-SourceDir` nằm trong đó; `win-remote.sh` / `win-verify.sh` từ chối `COWORK_WIN_DIR` / `COWORK_WIN_LANE` trong đó — tất cả **trước** khi ghi gì. `-MutagenRoot <dir>` (hai script `.ps1`) thay gốc mặc định, chỉ để test.
- Artifact đi Windows → Mac bằng `scripts/cowork/fetch-windows-artifact.sh`: dùng `win-remote.sh --no-push --pull` (base64 qua kênh SSH, đúng từng byte; máy build không bật sftp nên `scp` không dùng được). Mặc định đọc `C:\build\agentos-cowork\target\release\bundle\nsis` (`--remote-dir` để đổi), ghi vào `${XDG_CACHE_HOME:-~/.cache}/agentos-cowork/artifacts/<kênh>/<version>/` (`--stage-dir` để đổi; thư mục dưới `~/Documents/workspaces` bị từ chối `stage_dir_in_workspace`).
- Kiểm: SHA-256 file đã stage == `manifest.sha256` == `Get-FileHash` chạy trên máy build (`artifact_sha256_mismatch`), `manifest.channel` == `--channel` (`artifact_channel_mismatch`), tên file + version khớp cây (`artifact_manifest_invalid`), thiếu file (`artifact_missing`). Bị từ chối ⇒ file vừa kéo bị xoá khỏi thư mục stage. Dòng cuối stdout = đường dẫn đưa cho `--windows-artifact`.
- `cowork-release.sh` **không** đòi dấu "đã fetch": cổng toàn vẹn là manifest-so-với-byte (`windows_sha256_mismatch` khi sửa dù 1 byte); một file đánh dấu chỉ là thêm một lời khai không ký cùng mức tin, và pipeline CI giao artifact theo cách riêng.

### 1.2 Trường cho thẻ "Tải RAI Cowork" (R-13)

Mỗi mục `platforms.<OS-ARCH>` trong `latest.json` có thêm, ngoài `url` + `signature` của updater:

| Trường | Windows (`windows-x86_64`) | macOS (`darwin-aarch64`) |
|---|---|---|
| `download_url` | chính `url` (file NSIS `-setup.exe` vừa là gói cập nhật vừa là bộ cài) | `<feed>/rai-cowork-<v>-aarch64.dmg`, upload cạnh `.app.tar.gz` |
| `sha256` | hex SHA-256 của file ở `download_url` | như bên trái |

Không có `.dmg` của chính lần build này (thiếu, hoặc cũ hơn `.app`) ⇒ **bỏ cả hai trường**, không trỏ sang `.app.tar.gz`. Updater bỏ qua hai trường này: tauri-plugin-updater 2.14.0 (`src/updater.rs`) khai `ReleaseManifestPlatform` và struct release bằng `Deserialize` không có `deny_unknown_fields`. Thứ tự upload giữ nguyên: mọi artifact (`.app.tar.gz`, `.dmg` / `-setup.exe`) **trước**, `latest.json` sau cùng.

Với kênh khác `local`, `cowork-release.sh` **không tự upload** (chỉ pipeline ghi feed, OQ-3); nó dừng ở `--dry-run` và để cây object trong `--out-dir`. Kênh `local` (Mac của B, kind) thì bỏ `--dry-run` là script tự upload vào MinIO local.

## 2. Thứ tự ký (bắt buộc)

1. **Authenticode** trong lúc build (bước 1) — ký sửa byte của `.exe`, nên phải trước.
2. **minisign** (khoá updater của kênh) ở bước 2 — phủ byte cuối cùng. Bản Windows build với `createUpdaterArtifacts=false`; chính `-setup.exe` là gói cập nhật (tauri-plugin-updater 2.x cài thẳng file NSIS `.exe`).

Wiring Authenticode (OQ-39, hiện **tắt**): `tauri.windows.conf.json` **không** chứa `bundle.windows.signCommand`. Khi biến `COWORK_WINDOWS_SIGN_COMMAND` có giá trị (một dòng lệnh chứa `%1` = file cần ký, ví dụ `artifact-signing-cli … %1`, `relic sign --file %1 …`), `build-windows.ps1` truyền nó vào `tauri build --config` thành `bundle.windows.signCommand`; Tauri ký exe app và installer. Sau build, script đòi `Get-AuthenticodeSignature` = `Valid`, sai ⇒ `authenticode_invalid`. Lý do không để sẵn trong file JSON: schema Tauri không có cách "tắt" một signCommand đã khai, và một signCommand không có chứng chỉ sẽ làm hỏng mọi bản build `-Unsigned`.

## 3. Luật kênh

| Kênh | Authenticode | Khoá updater | Feed |
|---|---|---|---|
| `local` | `-Unsigned` được phép | file trên Mac của B (`~/.tauri/…`, không vào repo) | MinIO kind, script tự upload |
| `ci` | `-Unsigned` được phép tới khi có D-4 | khoá sinh vào Vault rồi sao vào Jenkins credentials (D-3); pubkey đã có trong `ci.json` | `https://ci-agentos.frt.vn/cowork/updates/…` (D-1) |
| `uat`, `prod` | **bắt buộc** — `build-windows.ps1 -Unsigned` ⇒ `authenticode_required` trước khi build; `cowork-release.sh` từ chối manifest khác `Valid` (và kiểm chéo bảng chứng chỉ PE) | khoá ở Vault (D-3, chưa có job Windows) | host chưa có (OQ-9) ⇒ từ chối `release_channel_placeholder` |

Lỗi có tên của `fetch-windows-artifact.sh`: `artifact_missing`, `artifact_sha256_mismatch`, `artifact_channel_mismatch`, `artifact_manifest_invalid`, `stage_dir_in_workspace`, `mutagen_tree_refused` (qua `win-remote.sh`). Lỗi có tên khác của `cowork-release.sh --windows-artifact`: `windows_manifest_missing|invalid`, `windows_channel_mismatch` (build kênh A, phát hành kênh B), `windows_version_mismatch` (artifact khác version của cây), `windows_sha256_mismatch` (file bị đổi sau build), `authenticode_manifest_mismatch`, `updater_key_mismatch` (chữ ký không làm bằng khoá của kênh). Của `build-windows.ps1`: `toolchain_node|npm|rust_msvc|vswhere|vc_tools|webview2`, `authenticode_signer_missing`, `signing_mode_ambiguous`, `sign_command_invalid`, `sandbox_ingress_local_only`, `npm_ci_failed:<dir>`, `tauri_build_failed`, `artifact_missing`, `mutagen_tree_refused`.

## 4. Biến môi trường (chỉ tên)

| Biến | Bước | Nguồn |
|---|---|---|
| `CARGO_TARGET_DIR` | 1 | runner (cache); máy build dùng chung: `C:\build\agentos-cowork\target` |
| `COWORK_WIN_SSH`, `COWORK_WIN_DIR` | 1, 1b | wrapper SSH tới máy build (ngoài repo); `COWORK_WIN_DIR` mặc định `C:\build\agentos-cowork\wt` |
| `COWORK_WINDOWS_SIGN_COMMAND` | 1 | cấu hình job + bí mật của công cụ ký (D-4, chưa có) |
| `TAURI_SIGNING_PRIVATE_KEY` (nội dung khoá) | 2 | giá trị ở Vault `kv/agentos/cowork/updater-<kênh>` (chưa có job Windows) |
| `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | 2 | giá trị ở Vault, cùng path (nếu khoá có mật khẩu) |
| credential S3 ghi feed | 3 | giá trị ở Vault `kv/agentos/cowork/s3-release` (mỗi môi trường một bản; macOS ci đã sao vào Jenkins credentials `cowork-s3-release`) |

Vault path đề xuất cho nơi giữ giá trị gốc (DevOps chốt theo quy ước; macOS ci sao sang Jenkins credentials): `kv/agentos/cowork/updater-ci`, `…/updater-uat`, `…/updater-prod`, `kv/agentos/cowork/extension-key` (khoá đóng gói tiện ích, giữ ID cố định), `kv/agentos/cowork/s3-release`. Không bao giờ in khoá ra log; script không đưa khoá lên argv.

Runner Windows cần sẵn: Git, Node 24.x, Rust stable `*-msvc`, VS 2022 Build Tools (C++ VCTools, tìm bằng `vswhere`), WebView2 runtime. Thiếu ⇒ script dừng với lỗi `toolchain_*`.

## 5. Kiểm feed sau khi upload

```bash
curl -s -o /dev/null -w '%{http_code} %{content_type}\n' https://<host>/cowork/updates/windows-x86_64/latest.json   # 200 application/json
curl -s -o /dev/null -w '%{http_code}\n' https://<host>/cowork/updates/windows-x86_64/rai-cowork-<v>-x64-setup.exe  # 200
curl -s https://<host>/cowork/updates/windows-x86_64/rai-cowork-<v>-x64-setup.exe | shasum -a 256   # == platforms.windows-x86_64.sha256
curl -s -X PUT --data-binary x -o /dev/null -w '%{http_code}\n' https://<host>/cowork/updates/windows-x86_64/latest.json  # 403
```

Kênh `local`: `cowork-release.sh` tự chạy ba kiểm này qua ingress kind sau khi upload.

## 6. Phụ thuộc

- **D-1** DevOps đưa `cowork-updates` lên ci/uat/prod (runbook mục 1). Cổng: lệnh curl đầu ở mục 5 ra `application/json`.
- **D-2** job pipeline + runner Windows đọc được Vault (OQ-10: Jenkins hay GitLab CI — chờ B).
- **D-3** B sinh khoá updater `ci`/`uat`/`prod` + khoá tiện ích vào Vault, rồi điền `updater_pubkey` vào `apps/cowork/release-channels/<kênh>.json` (bỏ `updater_pending`).
- **D-4** chứng chỉ Authenticode (OQ-39, hoãn) ⇒ đặt `COWORK_WINDOWS_SIGN_COMMAND`; tới lúc đó `uat`/`prod` không phát hành được, `ci` chỉ build `-Unsigned`.

## Prod: đường đọc `oshin.frt.vn/cowork/updates/` (spec R-18, T-15)

Chart `agentos-cowork-updates` chạy **image Portal `agentos-ui-v2`** (nginx 1.30, uid 101, có CA bundle) với `nginx.conf` riêng của feed: không cần image hay repo ECR riêng, digest ghim theo `PROD_IMAGE_DIGESTS` như các image app. Egress tới S3 theo nhóm `PROD_EGRESS_S3` của api (prod: `none` ⇒ đi đường mesh egress DevOps giữ, như api). Chart nằm trong `PROD_CD_CHARTS` trước `agentos-public-route`; route `/cowork/updates` chỉ bật khi lượt chạy có chart này.

Đã thử trên dev (2026-12-03, pod tạm image ui-v2 + cấu hình feed, đọc bucket prod qua HTTPS): GET 200, HEAD 200, Range 206, PUT 403, `Cache-Control: no-cache`.

Nghiệm thu sau `prod-deploy`: `GET https://oshin.frt.vn/cowork/updates/darwin-aarch64/latest.json` trả JSON, `PUT` trả 403; chạy job prod chế độ `rollback` về bản đã phát hành để smoke xanh.

## Android (job `cowork-release-ci-android` / `cowork-release-prod-android`, #2748)

Agent `MacStudio-Android-Agent`. Stage 0 checkout nhánh `COWORK_RELEASE_BRANCH`; mỗi stage sau kiểm lại nhánh + tên job (`release_job_mismatch`), 1 `cowork-tauri-checks.sh`, 2 `scripts/ci/cowork-android-build.sh --channel ci|prod` (in phiên bản mọi công cụ; thiếu ⇒ `tool_missing:<tên>`; `tauri android init --ci` (thêm `android.builder.sdkDownload=false` vào `gen/android/gradle.properties`: Gradle không tải gói SDK vào SDK dùng chung, thiếu thì dừng nêu tên gói) + `tauri android build --ci --apk --target aarch64 --target armv7` ra apk chưa ký → `zipalign` → `apksigner sign` bằng keystore chép vào thư mục tạm 0700 → kiểm SHA-256 chứng chỉ (`android_cert_mismatch`), package, versionName, versionCode = `BUILD_NUMBER` → `out/rai-cowork-<v>-android.apk` + `out/android-build-evidence.json`), 3 App Center (`COWORK_APPCENTER_ARTIFACT=android`, OsId Android `3a0c36d0-9413-c9a4-1937-7d3ae77cf7c6`, AppId cố định theo file). `post always`: `--cleanup` (`keystore_not_cleaned` nếu còn sót). `COWORK_RELEASE_DRY_RUN=1` mặc định.
