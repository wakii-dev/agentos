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

- Gửi bên dev **nội dung file `.key.pub`**. Dev mở MR điền vào `apps/cowork/release-channels/ci.json` (`updater_pubkey`). Sau khi MR merge, kênh `ci` hết lỗi `updater_not_configured`.
- Xoá file tạm: `rm -P /tmp/cowork-updater-ci.key /tmp/cowork-updater-ci.pass` (Linux: `shred -u`).
- Lặp lại cho `uat` và `prod`, mỗi kênh một khoá và một mật khẩu **khác nhau**.
- **Không làm mất khoá.** Mất khoá riêng của một kênh thì app đã cài ở kênh đó không tin bản cập nhật mới nữa: user phải cài lại tay. Vault phải có backup. **Không xoay khoá tuỳ tiện**: đổi khoá cũng phải phát hành lại app.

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

## 2. D-2 — Job phát hành (Jenkins, giống các job deploy hiện có)

### 2.1 Máy cần có

| Máy | Cài sẵn | Ghi chú |
|---|---|---|
| **Jenkins agent Windows** (Windows 11 hoặc Server 2022, nhãn ví dụ `windows-cowork`) | Git, Node 24 LTS, Rust stable **`x86_64-pc-windows-msvc`** (`rustup default stable-msvc`), VS 2022 Build Tools với workload C++ (VCTools), WebView2 runtime, PowerShell 5.1 | Bộ công cụ này đã build thành công trên máy thử. Script tự kiểm và báo `toolchain_*` nếu thiếu. Để nguyên thư mục cache `CARGO_TARGET_DIR` giữa các lần build cho nhanh (build lạnh khoảng 10–15 phút). |
| **Jenkins agent Linux** (có sẵn) | `python3`, `curl`, Node 24, công cụ upload S3 (aws cli hoặc mc), đọc được Vault | Ký bản cập nhật và upload. |

Agent Windows **không cần** quyền Vault hay S3: nó chỉ build.

### 2.2 Các bước của job `cowork-release-ci`

Kích hoạt: chạy tay, hoặc khi merge vào `ci` có đổi dưới `apps/cowork/**` hoặc `apps/cowork-extension/**`.

```groovy
// Phác thảo — DevOps chỉnh theo thư viện Jenkins của mình
pipeline {
  agent none
  stages {
    stage('Build Windows') {
      agent { label 'windows-cowork' }
      steps {
        checkout scm   // nhánh ci, đúng commit
        powershell '''
          $env:CARGO_TARGET_DIR = "C:\\jenkins\\cache\\cowork-target"
          powershell -ExecutionPolicy Bypass -File scripts\\cowork\\build-windows.ps1 -Channel ci -Unsigned
        '''
        // gom setup.exe + manifest.json để chuyển sang agent Linux
        powershell 'Copy-Item "$env:CARGO_TARGET_DIR\\release\\bundle\\nsis\\*-setup.exe*" -Destination out\\ -Force'
        stash name: 'win', includes: 'out/*-setup.exe, out/*-setup.exe.manifest.json'
      }
    }
    stage('Sign + publish') {
      agent { label 'linux' }
      steps {
        checkout scm
        unstash 'win'
        withVault([vaultSecrets: [[path: 'kv/agentos/cowork/updater-ci', secretValues: [
            [envVar: 'TAURI_SIGNING_PRIVATE_KEY', vaultKey: 'TAURI_SIGNING_PRIVATE_KEY'],
            [envVar: 'TAURI_SIGNING_PRIVATE_KEY_PASSWORD', vaultKey: 'TAURI_SIGNING_PRIVATE_KEY_PASSWORD']]]]]) {
          sh '''
            (cd apps/cowork && npm ci)
            # tên file có dấu cách ("RAI Cowork_<v>_x64-setup.exe"): bắt buộc đúng 1 file, luôn để trong ngoặc kép
            set -- out/*-setup.exe; [ $# -eq 1 ] || { echo "expected exactly one setup.exe" >&2; exit 1; }; EXE="$1"
            scripts/cowork-release.sh --channel ci --windows-artifact "$EXE" --dry-run --out-dir feed
          '''
        }
        // Upload: FILE CÀI TRƯỚC, latest.json SAU (để app không thấy manifest trỏ tới file chưa có)
        withVault(/* credential S3 ghi feed của CI */) {
          sh '''
            V=$(python3 -c "import json;print(json.load(open('apps/cowork/src-tauri/tauri.conf.json'))['version'])")
            # thay bằng aws s3 cp / mc cp theo công cụ của anh/chị:
            upload feed/updates/windows-x86_64/rai-cowork-$V-x64-setup.exe  cowork-releases/updates/windows-x86_64/  application/octet-stream
            upload feed/updates/windows-x86_64/latest.json                    cowork-releases/updates/windows-x86_64/  application/json
          '''
        }
        sh '''
          curl -fsS -o /dev/null -w '%{http_code} %{content_type}\n' https://ci-agentos.frt.vn/cowork/updates/windows-x86_64/latest.json
        '''
      }
    }
  }
}
```

Điểm quan trọng:
- **S3 FPT Cloud và SDK mới:** boto3 ≥ 1.36 / AWS CLI v2 bản mới mặc định gửi checksum CRC kiểu mới, S3 FPT Cloud từ chối với `XAmzContentSHA256Mismatch` (đã gặp 2026-10-22). Đặt `AWS_REQUEST_CHECKSUM_CALCULATION=when_required` và `AWS_RESPONSE_CHECKSUM_VALIDATION=when_required` (hoặc `request_checksum_calculation="when_required"` trong `botocore.config.Config`), dùng path-style, endpoint `https://s3-sgn10.fptcloud.com`.
- Bước ký + phát hành mới chạy thử trên macOS; chạy trên agent Linux sẽ được bên dev kiểm trước khi job chạy thật.
- `cowork-release.sh` **tự kiểm**: SHA-256 của bộ cài khớp manifest, kênh khớp, chữ ký khớp đúng khoá của kênh. Sai là dừng với lỗi có tên (`windows_sha256_mismatch`, `updater_key_mismatch`…). Job chỉ cần dừng khi script báo lỗi, không cần tự kiểm thêm.
- `-Unsigned` chỉ dùng cho `ci`, cho tới khi có chứng chỉ Authenticode (bên B sẽ xử lý tuần sau). Job `uat`/`prod` sẽ bị script từ chối nếu chưa ký; điều này là cố ý.
- Không in biến khoá ra log (`set +x`). Script không đưa khoá lên dòng lệnh.
- Hiện kênh `ci` sẽ dừng ở `updater_not_configured` cho tới khi D-3 xong (pubkey đã merge vào `release-channels/ci.json`). **Dựng job trước được**, sau D-3 là chạy thông.

### 2.3 Nghiệm thu

1. `GET https://ci-agentos.frt.vn/cowork/updates/windows-x86_64/latest.json` ra `200 application/json`.
2. File cài tải về có SHA-256 trùng trường `platforms.windows-x86_64.sha256` trong `latest.json`.
3. Trang **Thiết bị** trên Portal CI hiện nút **"Tải RAI Cowork"** kèm số phiên bản.
4. Máy Windows đã cài bản cũ tự nhận bản mới (bên dev kiểm trên máy thử).

Báo bên dev khi xong bước 1.1 (gửi 3 pubkey + pubkey extension) và khi job chạy được lần đầu.
