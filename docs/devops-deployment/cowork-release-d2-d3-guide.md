# Hướng dẫn DevOps: D-2 (job phát hành) và D-3 (khoá ký) cho RAI Cowork

> **Đối tượng:** DevOps · **Trạng thái môi trường CI (2026-10-22):** D-1 đã xong (service `cowork-updates` và bucket đã deploy, access key S3 đã nằm trong Vault).
> **Tài liệu liên quan:** `cowork-updates-runbook.md` (feed), `cowork-release-pipeline.md` (chi tiết script, mã lỗi).
> Không bao giờ ghi giá trị khoá hay mật khẩu vào tài liệu, ticket, log hay chat. Chỉ ghi **tên** và **Vault path**.

---

## 0. Kiểm nhanh D-1 trước khi làm tiếp

Bên dev đã kiểm từ ngoài vào `https://ci-agentos.frt.vn` (2026-10-22):

| Lệnh | Kết quả | Đánh giá |
|---|---|---|
| `GET /cowork/updates/windows-x86_64/latest.json` | 403 `application/xml` | Đi đúng tới object store (không còn ra trang Portal). Hiện bucket **chưa có object nào**; S3 trả 403 thay vì 404 cho object chưa tồn tại khi ẩn danh không có quyền `ListBucket`. Đây là bình thường. |
| `PUT …/latest.json` | 403 | Đúng: không ghi được qua cửa công khai. |
| `GET /cowork/updates/` | 403 | Đúng: không liệt kê được bucket. |

Để chắc **policy đọc ẩn danh đã đúng**, anh/chị upload thử một object bằng credential ghi của pipeline rồi đọc lại qua cửa công khai:

```bash
echo ok > /tmp/healthcheck.txt
# upload bằng công cụ S3 anh/chị dùng (aws cli / mc), key: updates/healthcheck.txt, Content-Type text/plain
curl -s -o /dev/null -w '%{http_code}\n' https://ci-agentos.frt.vn/cowork/updates/healthcheck.txt   # phải 200
```

Ra 200 là xong D-1. Ra 403 nghĩa là policy ẩn danh `s3:GetObject` trên `cowork-releases/updates/*` chưa đúng (xem runbook mục 1.1).

---

## 1. D-3 — Khoá ký (làm trước D-2)

Có 2 loại khoá. **Khoá riêng (private) sinh ra ở đâu thì đưa thẳng vào Vault từ chính chỗ đó, rồi xoá file tạm.** Bên dev chỉ cần nhận **khoá công khai (public)**, để đưa vào code qua MR. Khoá công khai không phải bí mật.

### 1.1 Khoá ký bản cập nhật (minisign) — mỗi kênh một khoá: `ci`, `uat`, `prod`

Làm trên một máy tin cậy có Node 24 (máy DevOps hoặc runner), trong repo AgentOS:

```bash
cd apps/cowork && npm ci
# Sinh khoá cho kênh ci. Lệnh sẽ hỏi mật khẩu; đặt mật khẩu mạnh, sinh ngẫu nhiên.
npx tauri signer generate -w /tmp/cowork-updater-ci.key
# Kết quả: /tmp/cowork-updater-ci.key (RIÊNG) và /tmp/cowork-updater-ci.key.pub (CÔNG KHAI)
```

Đưa vào Vault (đường dẫn theo quy ước của anh/chị; bên dev đề xuất `kv/agentos/cowork/updater-ci`):

| Khoá trong Vault | Giá trị |
|---|---|
| `TAURI_SIGNING_PRIVATE_KEY` | **nội dung** file `/tmp/cowork-updater-ci.key` |
| `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | mật khẩu vừa đặt |

```bash
# ví dụ với vault CLI (đọc từ file, không gõ giá trị lên dòng lệnh)
vault kv put kv/agentos/cowork/updater-ci \
  TAURI_SIGNING_PRIVATE_KEY=@/tmp/cowork-updater-ci.key \
  TAURI_SIGNING_PRIVATE_KEY_PASSWORD=@/tmp/cowork-updater-ci.pass
```

- Gửi bên dev **nội dung file `.key.pub`**. Dev mở MR điền vào `apps/cowork/release-channels/ci.json` (`updater_pubkey`). `ci.json` đã có pubkey từ trước (kênh `ci` không còn gặp `updater_not_configured`); bước này còn áp cho `uat`/`prod`.
- Xoá file tạm: `rm -P /tmp/cowork-updater-ci.key /tmp/cowork-updater-ci.pass` (Linux: `shred -u`).
- Lặp lại cho `uat` và `prod`, mỗi kênh một khoá và một mật khẩu **khác nhau**.
- **Không làm mất khoá.** Mất khoá riêng của một kênh thì app đã cài ở kênh đó không tin bản cập nhật mới nữa: user phải cài lại tay. Vault phải có backup. **Không thay khoá trực tiếp trong Vault**: máy đã cài chỉ tin pubkey nhúng trong app. Xoay khoá đi qua bản cầu nối (bridge), xem mục 3.

### 1.2 Khoá đóng gói extension (giữ ID extension cố định) — một khoá dùng chung mọi kênh

```bash
openssl genrsa -out /tmp/cowork-extension.pem 2048
# khoá công khai dạng manifest "key" (base64 của DER) — gửi bên dev:
openssl rsa -in /tmp/cowork-extension.pem -pubout -outform DER | base64 | tr -d '\n' > /tmp/cowork-extension.pub.b64
```

- Vault `kv/agentos/cowork/extension-key`: `EXTENSION_PRIVATE_KEY_PEM` = nội dung `/tmp/cowork-extension.pem`.
- Gửi bên dev nội dung `/tmp/cowork-extension.pub.b64`. Dev đưa nó vào `apps/cowork-extension/manifest.json` (`key`), và test sẽ tính ra ID extension.
- Xoá file tạm như trên.

### 1.3 Quyền đọc

| Path | Ai đọc |
|---|---|
| `kv/agentos/cowork/updater-ci` | chỉ job phát hành kênh `ci` |
| `kv/agentos/cowork/updater-uat`, `…-prod` | chỉ job `uat` / `prod` (chạy tay, có người duyệt) |
| `kv/agentos/cowork/extension-key` | job đóng gói extension (sau này) |
| credential S3 ghi feed (D-1, anh/chị đã tạo) | job phát hành của đúng môi trường |

---

## 2. D-2 — Job phát hành macOS kênh `ci`: Jenkins `cowork-release-ci`

Job đã có Jenkinsfile thật trong repo: `infra/jenkins/cowork-release-ci.Jenkinsfile` (Pipeline from SCM, **chỉ nhánh `ci`**). Mô tả đầy đủ stage, tham số, mã lỗi: `cowork-release-pipeline.md` phần A. Mục này chỉ nêu việc DevOps/IT phải dựng (ticket ITBU-12603). **macOS ci chỉ phát hành qua job này, không có lệnh tay.** Windows vẫn đi đường tay (`cowork-release-pipeline.md` phần B).

### 2.1 Máy cần có

| Máy | Cần | Trạng thái đã kiểm (2026-11-20, chỉ đọc) |
|---|---|---|
| **`MacStudio-iOS-Agent`** (Mac Studio, IT quản lý, dùng chung với nhóm mobile) | Node 24.x, Rust ≥ 1.90 (aarch64-apple-darwin) trong một thư mục `~/cowork-tools` của user agent (biến `COWORK_TOOLS_DIR`; không Homebrew, không `~/.zshrc`), Xcode CLT, `notarytool`/`stapler`, python3, định danh Developer ID trong keychain `build` của user agent | Chứng chỉ **Developer ID Application, team `44KB27KZ38`, đã có** trong keychain tên `build` (không phải `login`) của user chạy agent, là keychain của nhóm mobile. Agent chạy bằng đúng user đó (suy ra từ việc workspace khớp đường dẫn trong log build mobile). Xcode CLT, `notarytool`, `stapler` đã có; Mac tới được host tải Rust/Node. Rust và Node đang được cài vào `~/cowork-tools` (`minisign` không cần trên Mac). Máy còn nhiều tiến trình agent Jenkins của node/user khác. |
| **Agent Linux** | `python3`, `curl`, Node 24, AWS CLI v2 (script tự cài bản ghim vào thư mục tạm), `minisign`, Docker nếu dùng image `rust:1.99.1-trixie`; đọc được Vault; tới được S3 feed | **Nhãn thật chưa biết (OQ-15).** Jenkinsfile đang dùng nhãn `linux` theo hướng dẫn cũ; IT xác nhận nhãn, Docker, đường tới Vault và S3. |

Agent Mac **không** nhận khoá updater hay credential S3: chỉ dùng định danh Developer ID có sẵn trong keychain `build` (quyết định A của B, 2026-11-20: không nhập `.p12`), credential `cowork-build-keychain` để mở khoá keychain đó (keychain đang khoá; xem `cowork-release-pipeline.md` mục A4a) và (khi notarize) credential `cowork-apple-notary-api`. Plugin Jenkins cần: Pipeline, Credentials Binding, HashiCorp Vault, Lockable Resources (lock `mac-studio-signing`; pipeline mobile không lấy lock này nên nó không tuần tự hoá được với job mobile).

### 2.2 Việc IT/DevOps làm

1. Tạo job `cowork-release-ci` (Pipeline from SCM, repo agentos, nhánh `ci`, đường dẫn Jenkinsfile như trên), bật webhook GitLab khi push/merge vào `ci`.
2a. Credential `cowork-build-keychain` (chuỗi: mật khẩu mở khoá keychain `build`), do nhóm mobile/IT cấp, phạm vi chỉ job này và chỉ bind ở stage 3 (OQ-21); biến không bí mật `COWORK_BUILD_KEYCHAIN` (đường file keychain) ở môi trường job. Nếu IT phản đối việc dùng chung keychain thì lối thoát là một keychain riêng cho Cowork. Log build của nhóm mobile đang in mật khẩu keychain ở dạng rõ: cần báo họ (OQ-22).
2. Credential `cowork-apple-notary-api` (Secret file `.p8`), phạm vi job này; biến `APPLE_API_KEY`, `APPLE_API_ISSUER` ở môi trường job. Chưa có thì giữ `COWORK_APPLE_NOTARIZE=0` (ký Developer ID, chưa notarize).
3. Quyền Vault cho job: `kv/agentos/cowork/updater-ci`, `kv/agentos/cowork/updater-ci-v2`, `kv/agentos/cowork/s3-release` (chỉ đọc, chỉ stage 4).
4. Biến môi trường job (không bí mật): `COWORK_UPDATER_KEY_PATH_CI`, `COWORK_UPDATER_PREV_KEY_PATH_CI`, `COWORK_FEED_S3_ENDPOINT_CI`, `APPLE_TEAM_ID`.
5. S3 FPT Cloud và SDK mới: boto3 ≥ 1.36 / AWS CLI v2 mới mặc định gửi checksum CRC kiểu mới, S3 FPT Cloud từ chối với `XAmzContentSHA256Mismatch` (đã gặp 2026-10-22). Jenkinsfile đã đặt `AWS_REQUEST_CHECKSUM_CALCULATION=when_required` và `AWS_RESPONSE_CHECKSUM_VALIDATION=when_required` ở stage 4; dùng path-style và endpoint S3 FPT Cloud qua `COWORK_FEED_S3_ENDPOINT_CI`.
6. Route ingress và policy đọc ẩn danh cho feed mới (đề xuất `https://ci-agentos.frt.vn/feeds/ci-v2`, prefix bucket `feeds/ci-v2/updates/`, OQ-11).

### 2.3 Nghiệm thu

1. **Dry-run:** chạy tay trên `ci` với `COWORK_RELEASE_DRY_RUN=1`: stage 1–3 thật, stage 4 chỉ `--verify-only` + `feed-upload.sh --plan`; log không có `withVault`, stage 3 không bind credential nào ngoài `cowork-apple-notary-api`.
2. `GET <feed>/darwin-aarch64/latest.json` ra `200 application/json`, version = bản vừa phát hành, SHA-256 artifact khớp bản ghi; PUT qua feed ra 403.
3. Mac đã cài bản N (≥ 0.2.0) tự lên N+1 từ feed (bên dev kiểm).
4. Rollback drill: N+1 → `COWORK_RELEASE_MODE=rollback`, `COWORK_ROLLBACK_TO=N` ⇒ `latest.json` = N, smoke xanh; publish lại N+1 ⇒ `version_already_published`.

Khi job lỗi, tra bảng mã lỗi ở `cowork-release-pipeline.md` mục A10.

---

## 3. Xoay khoá updater kênh `ci` (bridge)

Dùng khi đổi khoá ci (lần đầu: khoá cũ `kv/agentos/cowork/updater-ci` → khoá mới `kv/agentos/cowork/updater-ci-v2`). Máy chỉ tin pubkey nhúng trong app, nên phải có **một bản cầu nối (0.2.0)**: ký bằng khoá cũ cho feed cũ, nhưng nhúng pubkey và endpoint mới.

1. D sinh khoá mới (mục 1.1), cất vào `updater-ci-v2`, gửi pubkey cho dev. Dev merge MR đổi `ci.json` (pubkey + endpoint mới) cùng MR bump 0.2.0.
2. D dựng route + policy cho feed mới và cấp quyền Vault cho cả hai path.
3. Chạy tay job `cowork-release-ci` trên `ci` với `COWORK_RELEASE_MODE=bridge`, `COWORK_BRIDGE_FROM=<commit của bản cuối trên feed cũ>` (với 0.1.21 là `0fd12964`). Nên chạy dry-run cùng tham số trước.
4. Job ký cùng byte hai lần, upload feed mới trước rồi feed cũ, smoke cả hai. Từ 0.2.1 build thường ký khoá mới, chỉ lên feed mới; feed cũ đóng băng ở 0.2.0.
5. **Chỉ gỡ khoá cũ** khi có bằng chứng mọi máy `ci` đang hoạt động đã ≥ 0.2.0. Hôm nay chưa đo được (app chỉ báo version lúc liên kết máy, OQ-13) nên **giữ cả hai khoá** tới khi có cách đo hoặc B xác nhận tay.

Lỗi thường gặp của bridge (`bridge_required`, `bridge_previous_key_mismatch`, `bridge_already_done`…) và cách xử lý: `cowork-release-pipeline.md` mục A7, A10.
