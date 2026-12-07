# Runbook: dựng `cowork-updates` (feed cập nhật RAI Cowork) cho CI, UAT, PROD

> **Đối tượng:** DevOps · **Nguồn:** spec `docs/specs/cowork-windows.html` (R-4, R-5, phụ thuộc D-1/D-2/D-3), manifest local `infra/k8s/local/cowork-updates.yaml`, script phát hành `scripts/cowork-release.sh`
> **Ước tính:** lần đầu khoảng 2–3 giờ cho mỗi môi trường; về sau không cần thao tác tay, pipeline phát hành tự ghi.

---

## 0. Hiểu nhanh

**Đây có phải service mới không?** Có, nhưng rất nhỏ, và **không build code**. `cowork-updates` là một nginx chỉ cho **đọc**, đứng trước một bucket object store. Ứng dụng desktop RAI Cowork (Windows, macOS) cứ vài giờ hỏi feed này xem có bản mới không. Có bản mới thì nó tải về, kiểm chữ ký rồi tự cập nhật.

```
RAI Cowork (máy user)
   │  GET https://<host-môi-trường>/cowork/updates/<target>-<arch>/latest.json
   ▼
ingress (path /cowork/updates)  ──►  cowork-updates (nginx, chỉ GET/HEAD)
                                          │  proxy_pass, bucket + prefix cố định
                                          ▼
                                  object store: bucket cowork-releases, prefix updates/
                                          ▲
                   pipeline phát hành ────┘  (credential ghi riêng, chỉ pipeline có)
```

**Đã chạy trên local kind.** Manifest `infra/k8s/local/cowork-updates.yaml` đã chạy thật, có cổng kiểm: GET trả 200 `application/json`, PUT trả 403. Việc của DevOps là **đưa đúng hình dạng này lên ci, uat, prod**. Hiện trên CI, `GET https://ci-agentos.frt.vn/cowork/updates/latest.json` trả về trang HTML của Portal, nghĩa là route này chưa trỏ tới service nào (đã kiểm ngày 2026-10-22).

**Ba nguyên tắc phải giữ:**

| # | Nguyên tắc | Lý do |
|---|---|---|
| 1 | **Hai lớp chặn ghi:** nginx `limit_except GET HEAD { deny all; }` **và** bucket policy ẩn danh chỉ cấp `s3:GetObject` trên `updates/*` | Một lớp cấu hình sai thì feed vẫn không bị ghi được. Feed này đi thẳng ra internet, ai sửa được `latest.json` là đẩy được bản cài giả xuống máy user. (Bản cài giả vẫn bị chặn ở bước kiểm chữ ký minisign, nhưng không được dựa vào mỗi lớp đó.) |
| 2 | **Chỉ pipeline phát hành được ghi** vào bucket, bằng credential S3 riêng (giá trị gốc ở Vault, job đọc bản sao trong Jenkins credentials `cowork-s3-release`) | Không ai upload tay. Người không giữ khoá ký. |
| 3 | **Mỗi môi trường một feed, một khoá ký** | App build cho kênh `ci` chỉ hỏi feed CI và chỉ tin pubkey của CI. Bản prod không bao giờ nhận bản build CI. |

---

## 1. Việc cần làm cho mỗi môi trường (ci → uat → prod)

| Môi trường | Host | Feed mẫu cần trả JSON |
|---|---|---|
| ci | `ci-agentos.frt.vn` | `https://ci-agentos.frt.vn/cowork/updates/windows-x86_64/latest.json` |
| uat | **chưa biết host** (spec OQ-9, nhờ DevOps cho biết) | `https://<uat-host>/cowork/updates/windows-x86_64/latest.json` |
| prod | **chưa biết host** (OQ-9) | `https://<prod-host>/cowork/updates/windows-x86_64/latest.json` |

Mỗi nền tảng có feed riêng `<target>-<arch>`: `windows-x86_64`, `darwin-aarch64`, `darwin-x86_64`. Nhờ vậy Windows và macOS phát hành độc lập. Ngoài ra vẫn giữ `updates/latest.json` cũ ở gốc cho các bản Cowork macOS ≤ 0.1.17 đang cài.

### 1.1 Bucket

1. Tạo bucket **`cowork-releases`** trên object store của môi trường. Nếu là MinIO trong cụm thì tạo bằng `mc mb`; nếu là S3 FPT Cloud thì tạo trên console.
2. Gắn policy **ẩn danh chỉ đọc, chỉ prefix `updates/`**, đúng như hàm `ensure_bucket` trong `scripts/cowork-release.sh`:
   ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Principal": {"AWS": ["*"]},
       "Action": ["s3:GetObject"],
       "Resource": ["arn:aws:s3:::cowork-releases/updates/*"]
     }]
   }
   ```
   Không cấp `s3:ListBucket`, `PutObject` hay `DeleteObject` cho ẩn danh.
3. Tạo **một access key chỉ ghi được `cowork-releases/updates/*`** cho pipeline phát hành, cất ở Vault theo đề xuất `kv/agentos/cowork/s3-release` (giá trị gốc); IT sao vào Jenkins credentials `cowork-s3-release` cho job phát hành. Key này **không** gắn vào pod nào; chỉ job phát hành đọc.

### 1.2 Deployment + Service + Ingress + NetworkPolicy

Lấy nguyên `infra/k8s/local/cowork-updates.yaml` đưa vào repo GitOps của môi trường (đề xuất `ci-configuration/bo/cowork-updates.git`), và **chỉ đổi những chỗ sau**:

| Chỗ | Local | ci / uat / prod |
|---|---|---|
| Image | `nginxinc/nginx-unprivileged:1.29-alpine@sha256:0c79d5…` (Docker Hub) | **Mirror sang harbor**, giữ nguyên tag và digest. Không kéo từ internet lúc deploy. |
| `proxy_pass` + header `Host` trong ConfigMap | `http://minio.agentos-infra.svc.cluster.local:9000/cowork-releases/updates/` | Nếu dùng MinIO trong cụm: đổi sang service MinIO của môi trường. Nếu dùng S3 FPT Cloud: `proxy_pass https://<s3-host>/cowork-releases/updates/;`, `proxy_set_header Host <s3-host>;`, thêm `proxy_ssl_server_name on;` và `resolver` (nginx cần phân giải DNS ngoài cụm). |
| Ingress `host` | `agentos.test` | host của môi trường, cùng host với Portal (ví dụ `ci-agentos.frt.vn`). Path `/cowork/updates`, `pathType: Prefix`. Giữ 2 annotation `proxy-body-size: "0"` và `proxy-read-timeout: "300"`, vì bản cài nặng hàng chục MB. |
| TLS ingress | cert local | cert thật của host đó. App kiểm TLS theo kho tin cậy của hệ điều hành, nên CA công ty phải hợp lệ trên máy user. |
| NetworkPolicy egress | MinIO trong ns `agentos-infra` cổng 9000 | MinIO của môi trường; nếu dùng S3 ngoài thì cho đúng IP/CIDR của S3 FPT Cloud cổng 443, không mở `0.0.0.0/0`. |

Phải **giữ nguyên**:
- `limit_except GET HEAD { deny all; }`;
- `client_max_body_size 1k`;
- xoá header `Authorization`;
- `Cache-Control: no-cache` cho mọi response;
- `readOnlyRootFilesystem: true`, `runAsNonRoot`, drop ALL capabilities;
- `location / { return 404; }`.

Tài nguyên rất nhỏ: request 10m CPU / 16Mi RAM, limit 64Mi, 1 replica là đủ.

Thứ tự ưu tiên của ingress: path `/cowork/updates` dài hơn `/` của Portal, nên ingress-nginx tự ưu tiên nó; không cần sửa chart `agentos-ui-v2`.

### 1.3 Cổng kiểm (chạy được không cần đăng nhập)

Thay `<host>` cho từng môi trường:

```bash
# 1) Feed trả JSON. Trước khi phát hành lần đầu thì 404 từ MinIO/S3 là bình thường,
#    nhưng KHÔNG được ra trang HTML Portal.
curl -s -o /dev/null -w '%{http_code} %{content_type}\n' https://<host>/cowork/updates/windows-x86_64/latest.json

# 2) Ghi bị chặn (phải 403)
curl -s -X PUT --data-binary x -o /dev/null -w '%{http_code}\n' https://<host>/cowork/updates/windows-x86_64/latest.json

# 3) Không liệt kê được bucket (phải 403 hoặc 404, không ra XML danh sách object)
curl -s -o /dev/null -w '%{http_code}\n' https://<host>/cowork/updates/

# 4) Policy đọc ẩn danh đúng: upload thử updates/healthcheck.txt bằng credential ghi, rồi (phải 200)
curl -s -o /dev/null -w '%{http_code}\n' https://<host>/cowork/updates/healthcheck.txt
#    (Lưu ý: đường dẫn ngoài /cowork/updates — ví dụ /cowork/other — do Portal phục vụ, ra 200 HTML là bình thường.
#     Object chưa tồn tại trên S3 có thể trả 403 thay vì 404 vì ẩn danh không có ListBucket.)
```

Sau khi pipeline phát hành bản đầu, lệnh (1) phải ra `200 application/json`.

---

## 2. Pipeline phát hành (D-2)

Chi tiết từng bước của pipeline nằm ở `docs/devops-deployment/cowork-release-pipeline.md`. Mục này chỉ tóm tắt những gì DevOps cần chuẩn bị.

> **Từ 2026-11-23 (B, spec R-15):** mặc định job `cowork-release-ci` phân phối bản macOS qua App Center (`.zip` của `.app` đã ký, `COWORK_RELEASE_TARGET=appcenter`), không ghi feed S3 này. Feed S3 (mục 1, 3, 4 và các đoạn dưới) chỉ được ghi khi bật target `s3-feed` (tùy chọn, mặc định tắt); khoá updater và credential S3 chỉ cần cho target đó. Chi tiết: `cowork-release-pipeline.md` mục A12.
>
> **macOS kênh `ci` chỉ được phát hành qua Jenkins**, job `cowork-release-ci` (kích hoạt bằng Build with Parameters như các job khác: người bấm, cổng OneClick hoặc tài khoản CI `rai`; không dùng webhook GitLab, không tự chạy khi merge; tất cả các stage chạy trên agent `MacStudio-iOS-Agent`; ký updater và upload chỉ khi version tăng qua MR bump riêng). **Không có lệnh phát hành macOS bằng tay.** Rút bản lỗi và xoay khoá cũng chạy bằng chính job đó (`COWORK_RELEASE_MODE=rollback` hoặc `COWORK_RELEASE_MODE=bridge`); xem `cowork-release-pipeline.md` phần A và `cowork-release-d2-d3-guide.md` mục 2. Đường tay bên dưới chỉ còn cho **Windows**.

| Thứ cần | Ghi chú |
|---|---|
| **Runner Windows** (GitLab runner trên Windows 11 hoặc Windows Server 2022) | Cài sẵn: Git, Node 24 LTS, Rust stable bản **`-msvc`** (đã build thành công với 1.99; script build chỉ kiểm toolchain là `-msvc`, không kiểm version), VS 2022 Build Tools (workload C++ "VCTools"), WebView2 runtime. Đây đúng là bộ công cụ đã dựng tay thành công trên máy thử ngày 2026-10-22. |
| **Agent macOS** | `MacStudio-iOS-Agent` (Mac Studio có sẵn, IT quản lý, dùng chung với nhóm mobile), chạy tất cả stage của job Jenkins `cowork-release-ci` (B 2026-11-20: không có agent Linux). Không phải runner GitLab. Ký bằng định danh Developer ID có sẵn trong keychain `build` của user agent (không nhập `.p12`); stage build mở khoá keychain bằng credential Jenkins `cowork-build-keychain` (cấp bởi nhóm mobile/IT); Rust, Node, `aws`, `minisign` nằm trong `~/cowork-tools` (không Homebrew, không sudo). Mã lỗi: `keychain_unlock_failed`, `keychain_sign_probe_failed`, `toolchain_missing` (chi tiết ở `cowork-release-pipeline.md` mục A4a). |
| Jenkins credentials | Cho job `cowork-release-ci` trên Mac (Jenkins không có plugin Vault, B 2026-11-20): `cowork-updater-key-ci`, `cowork-updater-key-password-ci`, `cowork-s3-release`, chỉ bind ở stage publish; giá trị hiện ở Vault, IT sao vào Jenkins. Mac phải tới được S3 (đã kiểm: job mobile upload cùng dịch vụ). Runner Windows: khoá của kênh đang build, credential S3 ghi (mục 1.1), và sau này chứng chỉ ký code. |
| Job theo kênh | `ci` chạy khi merge vào `ci`; `uat`/`prod` chạy tay, có người duyệt. Kênh `uat`/`prod` **từ chối bản Windows chưa ký Authenticode**. Chữ ký Apple cho macOS chưa có bước kiểm (OQ-39). Phần chữ ký tính tuần sau, nên trước mắt chỉ dựng job `ci`. |
| Build Windows | `scripts/cowork/build-windows.ps1 -Channel ci` (thêm `-Unsigned` khi chưa có chứng chỉ; chỉ `local`/`ci` chấp nhận). Kết quả: file `…-setup.exe` và `<setup.exe>.manifest.json` ghi `artifact, version, channel, target, sha256, authenticode{status, signer}`. Khi có chứng chỉ, đặt biến `COWORK_WINDOWS_SIGN_COMMAND` (lệnh ký, phải chứa `%1` là đường dẫn file); không đặt thì bản build không ký. |
| Phát hành | `scripts/cowork-release.sh --channel ci --windows-artifact <setup.exe> --out-dir <dir>`. Biến môi trường `TAURI_SIGNING_PRIVATE_KEY` chứa **nội dung** khoá ký updater của kênh (job macOS ci: từ Jenkins credentials; giá trị gốc ở Vault). Script ký, kiểm key id của chữ ký khớp pubkey của kênh (lệch thì báo `updater_key_mismatch`), rồi ghi các object vào `<dir>`; pipeline upload từ đó. Kênh chưa có pubkey trong `apps/cowork/release-channels/<kênh>.json` thì bị từ chối **ở bước phát hành** với `updater_not_configured` (kênh `ci` đã có pubkey nên không còn gặp lỗi này), còn build vẫn chạy được. |
| Đường dẫn object | Windows: `updates/windows-x86_64/latest.json` và file cài `updates/windows-x86_64/rai-cowork-<version>-x64-setup.exe` (Content-Type `application/octet-stream`). macOS: `updates/darwin-aarch64/latest.json`, còn file `rai-cowork-<version>-aarch64.app.tar.gz` nằm ở gốc `updates/`. Upload **file cài trước, `latest.json` sau**, để app không bao giờ thấy manifest trỏ tới file chưa có. File `updates/latest.json` ở gốc chỉ dùng cho kênh `local` (bản macOS cũ). |

**Khi chưa có runner Windows** (bên dev build trên máy thử Windows, không qua thư mục đồng bộ Mutagen):

```bash
# 1) Build trên máy Windows (cây code đẩy sang C:\build\agentos-cowork\wt; script từ chối chạy trong OneDrive*\Documents\workspaces)
COWORK_WIN_SSH=~/.config/agentos-win/ssh.sh scripts/cowork/win-remote.sh -- \
  '$env:CARGO_TARGET_DIR="C:\build\agentos-cowork\target"; powershell -ExecutionPolicy Bypass -File scripts\cowork\build-windows.ps1 -Channel <local|ci> -Unsigned'
# 2) Kéo bộ cài về Mac qua SSH, kiểm SHA-256 ba chiều (file đã kéo == manifest == Get-FileHash trên máy build);
#    lưu ở ${XDG_CACHE_HOME:-~/.cache}/agentos-cowork/artifacts/<kênh>/<version>/, dòng cuối in ra đường dẫn
ART="$(COWORK_WIN_SSH=~/.config/agentos-win/ssh.sh scripts/cowork/fetch-windows-artifact.sh --channel <kênh> | tail -n1)"
# 3) Ký + feed
scripts/cowork-release.sh --channel local --windows-artifact "$ART"                        # local: tự upload vào MinIO kind
scripts/cowork-release.sh --channel ci --windows-artifact "$ART" --dry-run --out-dir <dir>  # ci: tạo object để pipeline upload (file cài trước, latest.json sau)
```

## 3. Khoá ký (D-3) — B sinh, DevOps cất vào Vault (giá trị gốc)

Đường dẫn Vault đề xuất cho giá trị gốc (job macOS ci đọc bản sao trong Jenkins credentials); DevOps chốt lại theo quy ước hiện có (`kv/agentos/...`):

| Khoá | Vault path đề xuất | Ai đọc |
|---|---|---|
| Khoá ký updater (minisign) kênh `ci` | `kv/agentos/cowork/updater-ci` | job phát hành `ci` |
| … kênh `uat` | `kv/agentos/cowork/updater-uat` | job `uat` |
| … kênh `prod` | `kv/agentos/cowork/updater-prod` | job `prod` |
| Private key của extension (giữ ID extension cố định) | `kv/agentos/cowork/extension-key` | job đóng gói extension |
| Credential S3 ghi feed | `kv/agentos/cowork/s3-release` (mỗi môi trường một bản) | job phát hành của môi trường đó |

Pubkey của từng khoá updater được build vào app theo kênh. **Đổi khoá = phải phát hành lại app**, nên không xoay khoá bằng cách thay thẳng khoá trong Vault: máy đã cài sẽ không tin bản mới. Với kênh `ci` macOS, xoay khoá đi qua **bản cầu nối** (bridge): chạy tay job `cowork-release-ci` với `COWORK_RELEASE_MODE=bridge` và `COWORK_BRIDGE_FROM=<commit bản cuối feed cũ>`; giá trị gốc khoá mới ở Vault `kv/agentos/cowork/updater-ci-v2`, khoá cũ giữ ở `updater-ci` (Jenkins: `cowork-updater-key-prev`) tới khi có bằng chứng mọi máy `ci` đã ≥ 0.2.0. Quy trình đầy đủ: `cowork-release-pipeline.md` mục A7 và A9.

## 4. Rollback và vận hành

- Rút một bản lỗi: pipeline ghi lại `latest.json` trỏ về bản trước. App chỉ nâng version, không tự hạ; user đã lên bản lỗi thì cần bản sửa (N+1).
- Feed lỗi hoặc object store sập: app báo "Không kiểm tra được bản cập nhật" và **vẫn chạy bình thường**. Không có ảnh hưởng nghiệp vụ.
- Log: access log nginx ra stdout. Theo dõi tỉ lệ 5xx của path `/cowork/updates`.

## 5. Checklist bàn giao

- [ ] ci: bucket + policy, service lên, 4 cổng kiểm mục 1.3 đạt, báo host cho bên dev
- [ ] uat: như trên + báo host (OQ-9)
- [ ] prod: như trên + báo host (OQ-9)
- [ ] Runner Windows sẵn sàng, đọc được Vault
- [ ] Vault path cho khoá (mục 3) đã tạo; với macOS ci, credential Jenkins tương ứng đã tạo, phạm vi job
