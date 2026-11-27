# Hướng dẫn DevOps: D-2 (job phát hành) và D-3 (khoá ký) cho RAI Cowork

> **Đối tượng:** DevOps · **Trạng thái môi trường CI (2026-10-22):** D-1 đã xong (service `cowork-updates` và bucket đã deploy, access key S3 đã nằm trong Vault).
> **Tài liệu liên quan:** `cowork-updates-runbook.md` (feed), `cowork-release-pipeline.md` (chi tiết script, mã lỗi).
> Không bao giờ ghi giá trị khoá hay mật khẩu vào tài liệu, ticket, log hay chat. Chỉ ghi **tên** (credential, Vault path).
> **Cập nhật 2026-11-20:** Jenkins không có plugin HashiCorp Vault (không có lệnh `withVault`). Job `cowork-release-ci` đọc khoá updater và credential S3 từ **Jenkins credentials** (`withCredentials`). Vault vẫn là nơi giữ **giá trị gốc** (nguồn khi xoay khoá); IT sao các giá trị đó vào Jenkins credentials ở mục 2.2.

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

Đưa vào Vault, làm nơi giữ giá trị gốc (đường dẫn theo quy ước của anh/chị; bên dev đề xuất `kv/agentos/cowork/updater-ci`):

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
| `kv/agentos/cowork/updater-ci` (giá trị gốc; bản sao ở Jenkins credentials `cowork-updater-key-ci`) | chỉ job phát hành kênh `ci` |
| `kv/agentos/cowork/updater-uat`, `…-prod` | chỉ job `uat` / `prod` (chạy tay, có người duyệt) |
| `kv/agentos/cowork/extension-key` | job đóng gói extension (sau này) |
| credential S3 ghi feed (D-1, anh/chị đã tạo) | job phát hành của đúng môi trường |

---

## 2. D-2 — Job phát hành macOS kênh `ci`: Jenkins `cowork-release-ci`

Job đã có Jenkinsfile thật trong repo: `infra/jenkins/cowork-release-ci.Jenkinsfile` (Pipeline from SCM, **chỉ nhánh `ci`**). Mô tả đầy đủ stage, tham số, mã lỗi: `cowork-release-pipeline.md` phần A. Mục này chỉ nêu việc DevOps/IT phải dựng (ticket ITBU-12603). **macOS ci chỉ phát hành qua job này, không có lệnh tay.** Windows vẫn đi đường tay (`cowork-release-pipeline.md` phần B).

> **Từ 2026-11-23 (B, spec R-15):** target mặc định của job là `appcenter` (phân phối qua App Center bằng `.zip`, như job mobile của mRSA). Với target này **IT không phải làm gì** ngoài credential notary khi muốn notarize (mục "Làm sau" bên dưới): không cần khoá updater, credential S3, route feed hay credential App Center. Các mục 1.1, 2.2 bước 2, 3 và credential S3/khoá updater (ITBU-12920) chỉ áp dụng khi bật target `s3-feed` (tùy chọn, mặc định tắt). Chi tiết, tham số, mã lỗi: `cowork-release-pipeline.md` mục A12. ci và prod là hai job riêng; hiện chỉ ci.

### 2.1 Máy cần có

| Máy | Cần | Trạng thái đã kiểm (2026-11-20, chỉ đọc) |
|---|---|---|
| **`MacStudio-iOS-Agent`** (Mac Studio, IT quản lý, dùng chung với nhóm mobile). **Tất cả 5 stage chạy trên máy này** (B 2026-11-20); không có agent Linux | Node 24.x, Rust ≥ 1.90 (aarch64-apple-darwin), `aws`, `minisign` trong một thư mục `~/cowork-tools` của user agent (`cargo/`, `rustup/`, `node/`, `bin/`; biến `COWORK_TOOLS_DIR`; không Homebrew, không sudo, không `~/.zshrc`; lệnh cài ở `docs/_handoff/cowork-release-pipeline-all-on-mac-code-done.md`), Xcode CLT, `notarytool`/`stapler`, python3, định danh Developer ID trong keychain `build` của user agent | Chứng chỉ **Developer ID Application, team `44KB27KZ38`, đã có** trong keychain tên `build` (không phải `login`) của user chạy agent, là keychain của nhóm mobile. Agent chạy bằng đúng user đó (suy ra từ việc workspace khớp đường dẫn trong log build mobile). Xcode CLT, `notarytool`, `stapler` đã có; Mac tới được host tải Rust/Node. Công cụ trong `~/cowork-tools` do script cài, IT không phải làm. Mac đã upload lên cùng dịch vụ S3 trong các job mobile (đã kiểm); đường tới Vault không còn áp dụng (Jenkins không có plugin Vault). Máy còn nhiều tiến trình agent Jenkins của node/user khác. |

Stage build (stage 3) **không** nhận khoá updater hay credential S3 và không bind khoá updater hay credential S3 nào. Khoá updater ci và credential S3 chỉ được bind ở stage 4 (publish), sau version gate, trên cùng Mac (rủi ro ghi ở ADR 0109, sửa đổi 2026-11-20). Stage build chỉ dùng định danh Developer ID có sẵn trong keychain `build` (quyết định A của B, 2026-11-20: không nhập `.p12`), credential `cowork-build-keychain` để mở khoá keychain đó (keychain đang khoá; xem `cowork-release-pipeline.md` mục A4a) và (khi notarize) credential `cowork-apple-notary-api`. Plugin Jenkins cần: Pipeline, Credentials Binding (không cần HashiCorp Vault). Job không dùng lock (plugin Lockable Resources chưa cài trên Jenkins; mobile cũng không dùng khoá đó nên nó không bảo vệ gì; `disableConcurrentBuilds()` của job đã đủ một lần chạy một lúc).

### 2.2 Việc IT/DevOps làm

Máy Mac (`MacStudio-iOS-Agent`) đã có định danh Developer ID và đã build/ký thử đạt; công cụ do script cài vào `~/cowork-tools`: IT không phải cài gì.

**Cần để chạy dry-run đầu tiên** (khớp ticket ITBU-12603):

1. Tạo job `cowork-release-ci` (Pipeline from SCM, repo agentos, nhánh `ci`, đường dẫn Jenkinsfile như trên), không bật webhook GitLab: kích hoạt bằng Build with Parameters như các job khác (người bấm, cổng OneClick hoặc tài khoản CI `rai`); job không tự chạy khi merge.
2. **(Chỉ khi bật target `s3-feed`; target `appcenter` mặc định không cần.)** Tạo các Jenkins credentials, phạm vi chỉ job `cowork-release-ci`, từ giá trị hiện ở Vault (`kv/agentos/cowork/updater-ci`, `kv/agentos/cowork/s3-release`): `cowork-updater-key-ci` (Secret text, khoá riêng updater), `cowork-updater-key-password-ci` (Secret text), `cowork-s3-release` (Username with password: access key id / secret). Job chỉ bind chúng ở stage 4, sau version gate. Biến môi trường job không bí mật: `COWORK_FEED_S3_ENDPOINT_CI`, `APPLE_TEAM_ID`. Hai biến path Vault cũ (`COWORK_UPDATER_…_PATH_CI`) không còn tồn tại.
3. (Chỉ `s3-feed`.) Bảo đảm Mac `MacStudio-iOS-Agent` tới được S3 (đã kiểm: job mobile đã upload lên cùng dịch vụ từ Mac này). Không cần agent Linux: tất cả chạy trên MacStudio-iOS-Agent.

**Làm sau, không chặn dry-run:**

- Notarize: credential `cowork-apple-notary-api` (Secret file `.p8`, phạm vi job này) và biến `APPLE_API_KEY`, `APPLE_API_ISSUER`. Key do admin Apple Developer cấp, không phải IT. Chưa có thì giữ `COWORK_APPLE_NOTARIZE=0`.
- Credential `cowork-build-keychain` (mật khẩu keychain `build`): chỉ khi lần chạy thật báo `keychain_sign_probe_failed`, rồi đặt `COWORK_UNLOCK_KEYCHAIN=1` (OQ-21).
- Bridge khi xoay khoá (mục 3): Jenkins credentials `cowork-updater-key-prev` và `cowork-updater-key-password-prev` (khoá cũ; khi đó `cowork-updater-key-ci` đổi sang khoá mới; giá trị gốc ở Vault), route ingress `https://ci-agentos.frt.vn/feeds/ci-v2` với policy đọc ẩn danh (OQ-11).
- Ghi chú S3 FPT Cloud: Jenkinsfile đã đặt `AWS_REQUEST_CHECKSUM_CALCULATION=when_required` (xem lỗi `XAmzContentSHA256Mismatch`, 2026-10-22); không cần IT làm gì.

### 2.3 Nghiệm thu

1. **Dry-run:** chạy tay trên `ci` với `COWORK_RELEASE_DRY_RUN=1`: stage 1–3 thật, stage 4 chỉ `--verify-only` + `feed-upload.sh --plan`; log không bind credential khoá/S3, stage 3 không bind credential nào ngoài `cowork-apple-notary-api`.
2. `GET <feed>/darwin-aarch64/latest.json` ra `200 application/json`, version = bản vừa phát hành, SHA-256 artifact khớp bản ghi; PUT qua feed ra 403.
3. Mac đã cài bản N (≥ 0.2.0) tự lên N+1 từ feed (bên dev kiểm).
4. Rollback drill: N+1 → `COWORK_RELEASE_MODE=rollback`, `COWORK_ROLLBACK_TO=N` ⇒ `latest.json` = N, smoke xanh; publish lại N+1 ⇒ `version_already_published`.

Khi job lỗi, tra bảng mã lỗi ở `cowork-release-pipeline.md` mục A10.

---

## 3. Xoay khoá updater kênh `ci` (bridge)

Dùng khi đổi khoá ci (lần đầu: khoá cũ → khoá mới; giá trị gốc ở Vault `kv/agentos/cowork/updater-ci` và `kv/agentos/cowork/updater-ci-v2`, sao vào Jenkins credentials). Máy chỉ tin pubkey nhúng trong app, nên phải có **một bản cầu nối (0.2.0)**: ký bằng khoá cũ cho feed cũ, nhưng nhúng pubkey và endpoint mới.

1. D sinh khoá mới (mục 1.1), cất vào Vault `updater-ci-v2` (giá trị gốc), gửi pubkey cho dev. Dev merge MR đổi `ci.json` (pubkey + endpoint mới) cùng MR bump 0.2.0.
2. D dựng route + policy cho feed mới và tạo credential Jenkins `cowork-updater-key-prev` / `cowork-updater-key-password-prev` từ khoá cũ và đổi `cowork-updater-key-ci` / `cowork-updater-key-password-ci` sang khoá mới.
3. Chạy tay job `cowork-release-ci` trên `ci` với `COWORK_RELEASE_MODE=bridge`, `COWORK_BRIDGE_FROM=<commit của bản cuối trên feed cũ>` (với 0.1.21 là `0fd12964`). Nên chạy dry-run cùng tham số trước.
4. Job ký cùng byte hai lần, upload feed mới trước rồi feed cũ, smoke cả hai. Từ 0.2.1 build thường ký khoá mới, chỉ lên feed mới; feed cũ đóng băng ở 0.2.0.
5. **Chỉ gỡ khoá cũ** khi có bằng chứng mọi máy `ci` đang hoạt động đã ≥ 0.2.0. Hôm nay chưa đo được (app chỉ báo version lúc liên kết máy, OQ-13) nên **giữ cả hai khoá** tới khi có cách đo hoặc B xác nhận tay.

Lỗi thường gặp của bridge (`bridge_required`, `bridge_previous_key_mismatch`, `bridge_already_done`…) và cách xử lý: `cowork-release-pipeline.md` mục A7, A10.
