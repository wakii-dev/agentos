# ADR-0109 — Ngoại lệ G13: build native macOS của RAI Cowork trên agent Jenkins dùng chung

**Status:** Accepted — B ký 2026-11-20 ("Ký ADR 0109", chat với M)
**Sửa đổi 2026-11-20:** B chọn chạy toàn bộ trên MacStudio-iOS-Agent (không agent Linux; lý do: đơn giản, không phải tìm, cài hay bảo trì agent Linux). Giới hạn 4, 5, 6 và các mục Consequences / Alternatives bên dưới đã sửa theo đó: khoá updater và credential S3 NAY đi qua Mac dùng chung, chỉ trong stage publish.
**Sửa đổi 2026-11-20 (lần 2):** Jenkins không có plugin HashiCorp Vault (danh sách lệnh của Jenkins không có `withVault`). B chọn đơn giản: stage publish đọc khoá updater và credential S3 từ Jenkins credentials bằng `withCredentials`, không từ Vault. Giá trị hiện nằm ở Vault (`kv/agentos/cowork/updater-ci`, `kv/agentos/cowork/s3-release`) và được IT sao vào Jenkins credentials; bản ở Vault vẫn là nguồn gốc khi xoay khoá. Giới hạn 4, 6 và mục Negative đã sửa theo đó.
**Sửa đổi 2026-11-23:** B chọn phân phối bản macOS ci qua App Center của công ty (như job mobile của mRSA) bằng `.zip` của `.app` đã ký: target mặc định `appcenter` của job `cowork-release-ci`. Đường phát hành mặc định này **không cần bí mật nào**: không khoá updater, không credential S3, không credential App Center (App Center chỉ đòi mạng nội bộ); chỉ còn credential notary (khi notarize) và credential keychain build ở stage build. Vì vậy đoạn rủi ro còn lại về khoá updater và credential S3 đi qua Mac dùng chung (giới hạn 6, mục Negative, A5, A8, A9) **chỉ áp dụng khi chọn target `s3-feed`** (feed S3 cho Tauri updater, tùy chọn, mặc định tắt). Ngoại lệ G13 (build native macOS trên agent này) không đổi. ci và prod là hai job riêng; chỉ ci ở đợt này. Spec: R-15, §Design 20.
**Date:** 2026-11-20
**Decider:** B (Builder). Spec `docs/specs/cowork-release-pipeline.html` (R-1, §Design 2, T-4) đã được B duyệt ngày 2026-11-20; ADR này ghi lại ngoại lệ G13 mà spec cần. B ký, không phải M.
**Affected pillars / streams:** Security (khoá và chứng chỉ ký, nơi bí mật được phép tồn tại) · Governance (chỉ pipeline được phát hành, delegation L3) · Orchestration (DAG job Jenkins `cowork-release-ci`)
**Related plan(s):** `docs/specs/cowork-release-pipeline.html`, GitLab #1960, yêu cầu IT ITBU-12603, `docs/specs/cowork-macos-signing.html` (cách ký và notarize), `docs/specs/cowork-dev-channel-eks.html` (kênh dev), `.kiro/steering/rules.md` G13

---

## Context

G13 quy định mọi hạ tầng dev / test / E2E và mọi việc build chạy trên cụm AWS EKS, không build lẻ tẻ ngoài đường build của cụm. Bản cài macOS của RAI Cowork (`.app`, `.app.tar.gz`, `.dmg`) không đi qua đường đó được:

- Ký Developer ID và notarize phải chạy trên thiết bị Apple (tài liệu ký macOS của Tauri); EKS không chạy macOS.
- Job build dùng chung của công ty (`oneclickv4-build-ci`) chỉ ra image Docker, không build được app desktop.

Spec chọn Jenkins để điều phối phát hành kênh ci (B, 2026-11-11) và dùng agent macOS có sẵn của công ty. Đã kiểm bằng truy vấn chỉ-đọc ngày 2026-11-20:

- Agent là node Jenkins `MacStudio-iOS-Agent` (Mac OS X aarch64, 4 executor), dùng chung với các build iOS của nhóm mobile; thư mục làm việc thuộc về thư mục home macOS của user chạy agent.
- Chứng chỉ là Developer ID Application của FPT Digital Retail JSC, team `44KB27KZ38`, hết hạn 2027-12-10. Đã kiểm lại 2026-11-20 (chỉ đọc, từ Mac và từ Jenkins): chứng chỉ nằm trong keychain tên `build` (không phải `login`) của user chạy agent, tức keychain của nhóm mobile; agent chạy bằng đúng user đó (suy ra từ việc thư mục làm việc trùng đường dẫn workspace trong log một build mobile thật); cùng Mac còn nhiều tiến trình agent Jenkins của node/user khác; Xcode command line tools, `notarytool`, `stapler` đã có; Rust, Node, `aws`, `minisign` chưa có, được cài vào một thư mục `~/cowork-tools` (`cargo/`, `rustup/`, `node/`, `bin/`; không Homebrew, không sudo, không `~/.zshrc`).
- **Quyết định A (B, 2026-11-20):** ký bằng đúng định danh có sẵn đó; job không nhập `.p12` riêng. Hệ quả: keychain đang khoá, pipeline của nhóm mobile tự mở khoá đầu mỗi lần chạy, nên stage macOS cũng phải mở khoá bằng credential Jenkins `cowork-build-keychain`.

Chưa kiểm được và còn mở (yêu cầu IT ITBU-12603): ai cấp credential `cowork-build-keychain` (OQ-21), user macOS dùng chung với job mobile (OQ-18, lock không còn cần; user riêng không còn là hướng, vì quyết định A dùng keychain của user hiện tại), executor VM theo build (OQ-6), đường Vault không còn áp dụng (Jenkins không có plugin Vault, bí mật stage publish đi qua Jenkins credentials); tới S3 đã kiểm vì job mobile upload cùng dịch vụ S3 từ Mac này; OQ-15 chốt: không dùng agent Linux, credential notarize `cowork-apple-notary-api` chưa cấp (OQ-16).

Không có ngoại lệ thì chỉ còn hai đường: build tay trên máy cá nhân (đúng điều G13 cấm, không có dấu vết) hoặc không phát hành macOS qua pipeline.

## Decision

Cho phép **một** ngoại lệ G13: build native macOS aarch64 của RAI Cowork kênh ci trên agent Jenkins `MacStudio-iOS-Agent`, trong job `cowork-release-ci`, nơi cả 5 stage đều chạy trên agent này (sửa đổi 2026-11-20). Ngoại lệ chỉ hợp lệ khi giữ đủ **sáu giới hạn** sau (MUST):

1. **Một loại artifact.** Chỉ bản cài macOS aarch64 kênh ci. Stage macOS không build image, không dựng hạ tầng, không chạy test cần hạ tầng, không deploy.
2. **Một máy, không phải laptop dev.** Chỉ Mac Studio của công ty, nhãn Jenkins `MacStudio-iOS-Agent`, do IT quản lý và vá, dùng chung với nhóm mobile. Phía Cowork chỉ job `cowork-release-ci` (nhánh `ci`) chạy trên đó.
3. **Một lệnh, không lock.** Stage macOS chỉ chạy `scripts/ci/cowork-macos-build.sh` (gọi `cowork-release.sh --build-only`), có `post { always }` dọn; không dùng lock (plugin Lockable Resources chưa cài trên Jenkins; mobile cũng không dùng khoá đó nên nó không bảo vệ gì; `disableConcurrentBuilds()` của job đã đủ một lần chạy một lúc; B 2026-11-20). Test Jenkinsfile (`scripts/ci/tests/test_cowork_release_jenkinsfile.py`) đỏ nếu stage này gọi lệnh khác, gọi docker/kubectl/helm, có `lock(` hoặc thiếu bước dọn.
4. **Bí mật trên Mac tối thiểu.** Chỉ định danh Developer ID có sẵn trong keychain `build` của user agent (không nhập `.p12`), credential mở khoá keychain `cowork-build-keychain` và credential notarize `cowork-apple-notary-api`, chỉ bind trong stage 3. Script mở khoá keychain, bỏ biến mật khẩu khỏi môi trường trước khi build, thử ký bằng định danh Developer ID (fail-loud `keychain_unlock_failed` / `keychain_sign_probe_failed`), không bao giờ khoá lại keychain và không chạy `set-key-partition-list`. Stage build (stage 3) không bao giờ có khoá updater hay credential S3; build dùng khoá build tạm sinh trong job và chữ ký tạm bị bỏ. (Khoá và credential S3 chỉ xuất hiện ở stage 4, xem giới hạn 6.)
5. **Artifact đi giữa các stage chỉ qua Jenkins.** Chỉ `stash` / `archiveArtifacts` kèm manifest SHA-256 và commit; stage 4 kiểm lại từng byte. Không SSH, không chép tay.
6. **Phần còn lại cũng trên Mac, tách theo stage.** Kiểm crate, version gate, ký updater, upload, smoke, rollback, bridge chạy trên cùng `MacStudio-iOS-Agent`, trong job `cowork-release-ci`, chỉ nhánh `ci`, không agent Linux. Khoá updater và credential S3 chỉ bind bằng `withCredentials` (Jenkins credentials `cowork-updater-key-ci`, `cowork-updater-key-password-ci`, `cowork-s3-release`; chế độ bridge thêm `cowork-updater-key-prev`, `cowork-updater-key-password-prev`) trong stage 4, sau version gate; không bao giờ trong stage 3, không qua argv, xoá ở `post { always }`. Các credential chỉ có phạm vi job `cowork-release-ci`. Giá trị hiện nằm ở Vault (`kv/agentos/cowork/updater-ci`, `kv/agentos/cowork/s3-release`) và được IT sao vào Jenkins credentials.

**Điều kiện xem lại** (ngoại lệ hết hiệu lực nếu không được B gia hạn): (a) khi cụm có đường build macOS được duyệt; (b) khi thêm Windows (có ADR riêng, ADR này không phủ Windows); (c) khi thêm kênh ngoài ci (uat, prod) hoặc loại artifact khác; (d) sau 6 tháng kể từ ngày ký; (d2) khi nhóm mobile hoặc IT phản đối việc khoá updater / credential S3 đi qua Mac dùng chung, hoặc khi có agent Linux sẵn và dễ dùng cho stage publish thì xem lại việc chuyển stage 1, 2, 4, 5 sang Linux; (e) khi IT đổi cách quản lý agent, hoặc khi OQ-18 chốt user riêng / executor VM thì cập nhật các giới hạn tương ứng.

**Ranh giới với kênh sandbox / dev (AD-14):** kênh dev thay kênh local được build theo spec `cowork-dev-channel-eks`; pipeline này không có job cho kênh dev (spec §Requirements, ghi chú kênh dev). Ngoại lệ này chỉ phủ build macOS của **kênh ci** trên agent Jenkins; nó không mở thêm đường build native nào cho kênh dev / sandbox, và không thay đổi việc ma trận `cowork-tauri-checks` đọc khối sandbox từ file kênh (không ghi tên kênh trong CI).

## Consequences

### Positive
- Bản macOS ci được ký Developer ID và phát hành qua một pipeline có cổng fail-loud và dấu vết, thay cho build tay.
- Một agent duy nhất, không phải tìm, cài hay bảo trì agent Linux; ranh giới bí mật vẫn tách theo stage (stage build không có credential S3/khoá updater; `withCredentials` của chúng chỉ ở stage publish sau version gate).
- Bị cưỡng chế bằng test Jenkinsfile (văn bản), không chỉ bằng lời.

### Negative
- Rủi ro còn lại của Mac dùng chung: agent không cách ly build Cowork với build của nhóm mobile. Job có thể chạy cùng lúc với build mobile trên cùng Mac (4 executor), không có lock; cách ly dựa vào việc stage 1-3 không có bí mật và bước dọn. Giảm bằng không đặt khoá updater/S3 trên Mac, chỉ dùng định danh có sẵn, không khoá lại keychain, không đổi ACL khoá; chưa loại bỏ được. Định danh Developer ID nằm trong keychain của user agent mà workspace thuộc home của user đó (nếu tài khoản đổi, nghỉ, hoặc đổi quyền thì job ảnh hưởng). Đóng khi OQ-6 (executor VM theo build) hoặc keychain riêng cho Cowork có kết quả.
- **Rủi ro còn lại của quyết định A (ghi trung thực):** (1) `security unlock-keychain -p` đặt mật khẩu lên argv của tiến trình trong vài mili giây; trên Mac dùng chung, user cục bộ khác thấy được bằng `ps`. Pipeline mobile cũng làm vậy. Giảm: credential `cowork-build-keychain` chỉ phạm vi job này và chỉ bind ở stage 3; keychain chỉ chứa định danh ký mã; biến bị bỏ khỏi môi trường trước build. Lối thoát nếu IT phản đối: một keychain riêng cho Cowork. (2) Không có lock (plugin Lockable Resources chưa cài; mobile cũng không lấy khoá nào): một build mobile và một build Cowork có thể chạy cùng lúc trên keychain đó. (3) Mật khẩu keychain của nhóm mobile đang lộ ở dạng rõ trong log build của họ (không ghi giá trị ở đây); B báo nhóm mobile/IT để đổi và che log (OQ-22).
- **Rủi ro còn lại của sửa đổi 2026-11-20 (ghi trung thực):** khoá updater kênh ci và credential S3 ghi feed NAY đi qua Mac dùng chung với nhóm mobile. (1) Chúng nằm trong bộ nhớ và môi trường tiến trình của stage publish trong thời gian stage đó chạy; user cục bộ khác trên Mac về nguyên tắc có thể đọc môi trường/argv của tiến trình cùng user hoặc có quyền cao hơn. (2) Giảm: credential chỉ bind ở stage publish, sau version gate (merge không bump version thì không bind); không bao giờ ở stage build; khoá chỉ qua biến môi trường, không argv; file bắt buộc nằm trong thư mục 0700 dưới workspace và `post { always }` xoá rồi kiểm lại; không `set -x`; credential Jenkins chỉ có phạm vi job này, được che trong log; khoá này là khoá của kênh ci, không phải khoá production. (3) **Vì Jenkins không có plugin Vault, khoá updater và credential S3 ghi feed nằm trong kho credential Jenkins (quản trị viên Jenkins đọc được), được đưa vào môi trường của stage publish trên Mac dùng chung với nhóm mobile, thay vì nằm ở Vault.** Bản ở Vault vẫn là nguồn gốc khi xoay khoá. B chấp nhận rủi ro này để đổi lấy sự đơn giản.
- Phụ thuộc IT (ITBU-12603): job, executor, credential. Chưa có credential notarize thì dùng `--unnotarized` tường minh (`apple_signature.status = developer-id`), không có đường ad-hoc.
- Chứng chỉ hết hạn 2027-12-10; hết hạn thì stage 3 đỏ ở bước kiểm ký (không ra bản ký sai). Nhắc gia hạn từ 2027-11-10 (D-14).

### Neutral
- Job GitLab `cowork-tauri-checks` (cổng MR, #423, chạy trên runner GitLab, không phải trên Mac) không thuộc ngoại lệ này.
- Gỡ bỏ: xoá stage 3 khỏi Jenkinsfile và gỡ nhãn khỏi job; macOS ci quay về không có đường phát hành tự động.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Build và phát hành tay trên laptop dev | Vi phạm G13, không dấu vết, khoá ký nằm trên máy cá nhân. |
| A2 | Build macOS trên EKS | EKS không chạy macOS; ký Apple cần thiết bị Apple. |
| A3 | Job `oneclickv4-build-ci` | Chỉ ra image Docker, không build được app desktop. |
| A4 | Runner macOS riêng của D (GitLab) | Phương án của bản spec 2026-11-10; B chọn Jenkins và Mac Studio có sẵn (2026-11-11). |
| A5 | Đặt ký updater và upload trên Mac trong cùng stage với build | Khoá updater và credential S3 sẽ có mặt trong stage build. Bản hiện tại vẫn đặt chúng trên Mac nhưng ở stage riêng sau version gate (sửa đổi 2026-11-20, xem A8). |
| A6 | Nhập `.p12` riêng từ credential Jenkins (Tauri tạo keychain tạm) | Đường dự phòng của bản spec trước; ghi lại danh sách keychain của user, có thể giẫm job mobile chạy cùng lúc. B chọn dùng định danh có sẵn (quyết định A, 2026-11-20). |
| A8 | Agent Linux riêng cho kiểm crate, version gate, ký updater, publish, smoke (bản gốc 2026-11-20) | Giữ khoá updater và credential S3 ngoài Mac dùng chung, nhưng cần tìm nhãn Linux, Docker, đường S3, rồi cài và bảo trì agent đó. B chọn đơn giản: một agent, chấp nhận rủi ro ở mục Negative. Xem lại nếu nhóm mobile/IT phản đối, hoặc khi có agent Linux sẵn và dễ dùng. |
| A9 | Đọc khoá updater và credential S3 từ Vault bằng plugin Vault (bản gốc) | Jenkins không có plugin HashiCorp Vault (2026-11-20). B chọn Jenkins credentials, chấp nhận rủi ro ở mục Negative; Vault giữ giá trị gốc. |
| A7 | Keychain riêng cho Cowork | Lối thoát nếu IT phản đối việc mở khoá keychain dùng chung (OQ-21); chưa chọn vì cần IT cài chứng chỉ lại. |

## Bổ sung 2026-11-25: job prod và miễn bước duyệt thứ hai (spec R-16, §Design 21)

- **Quyết định của B.** Job `infra/jenkins/cowork-release-prod.Jenkinsfile` phân phối bản macOS prod qua App Center; "chạy job là lên", không có bước duyệt thứ hai; `IsForce` mặc định bật.
- **Phạm vi miễn (G11).** Chỉ thao tác phát hành của job này. MR vào `ci` vẫn review như thường.
- **Còn lại để chặn.** `COWORK_RELEASE_DRY_RUN` mặc định `1`; kênh và AppId cố định trong file; job không bind khoá updater hay credential S3; job ci từ chối AppId của kênh khác.
- **Rủi ro còn lại.** Ai bấm được job thì phát hành được và ép mọi người dùng cập nhật. Bản chưa notarize (Apple đang trả 401) làm macOS cảnh báo. Không có rollback tự động: gỡ bản lỗi bằng cách xử lý version trên App Center.

## Bổ sung 2026-11-27: job prod publish feed S3 (spec R-18, §Design 22)

- **Thay đổi so với mục 2026-11-25.** Job prod nay bind khoá ký bản cập nhật prod và credential ghi feed prod (`cowork-s3-release-prod`, `cowork-updater-key-prod`, `cowork-updater-key-password-prod`), chỉ ở stage publish, sau version gate. Target mặc định là `s3-feed`.
- **Rủi ro còn lại, B chấp nhận khi duyệt R-18.** Khoá ký prod nằm trong kho credential Jenkins và vào môi trường một Mac dùng chung với nhóm mobile; ai bấm được job (với `DRY_RUN=0`) đẩy bản tự cập nhật tới mọi máy prod, không bước duyệt thứ hai; bản chưa notarize. Lộ khoá này cho phép ký bản cập nhật giả mà app prod chấp nhận, và đổi khoá đòi người dùng cài lại.
- **Chặn.** Credential phạm vi riêng job prod (IT); kênh, bucket, credential cố định trong file; `DRY_RUN` mặc định `1`; không chế độ `bridge`.

## Bổ sung 2026-12-01: nhánh phát hành là tham số

- B quyết cả hai job có tham số `COWORK_RELEASE_BRANCH` (mặc định `ci` cho job ci, `main` cho job prod), sửa được khi chạy. Chốt "chỉ nhánh `ci`" ở giới hạn 2 và 6 không còn; thay bằng: checkout đúng nhánh đã chọn trước khi build, tên nhánh được kiểm, mô tả build ghi nhánh và commit.
- **Rủi ro còn lại, B chấp nhận:** script của nhánh bất kỳ chạy cùng khoá ký và key S3 của job; hàng rào còn lại là quyền Build.

## Implementation Tasks

### Infra (CI)
- `infra/jenkins/cowork-release-ci.Jenkinsfile`: stage 3 trên `MacStudio-iOS-Agent`, không dùng lock, có `post { always }` dọn.
- `scripts/ci/cowork-macos-build.sh`: lệnh duy nhất của stage 3 (spec T-1…T-3); biến `COWORK_BUILD_KEYCHAIN`, `COWORK_BUILD_KEYCHAIN_PASSWORD` (credential `cowork-build-keychain`), `COWORK_TOOLS_DIR`; lỗi `keychain_unlock_failed`, `keychain_sign_probe_failed`, `toolchain_missing`.

### Tests
- `scripts/ci/tests/test_cowork_release_jenkinsfile.py`: chốt các giới hạn 2, 3, 4, 6 (mọi stage dùng `MacStudio-iOS-Agent`, không `withVault`; credential khoá updater/S3 chỉ ở stage 4) bằng đọc văn bản Jenkinsfile (spec T-5).

### Docs
- `docs/specs/cowork-updates-runbook.md` mục 2: macOS ci chỉ phát hành qua Jenkins, không có lệnh phát hành macOS tay (spec T-6).

## References
- Spec `docs/specs/cowork-release-pipeline.html` (R-1, §Design 2, §Design 9, T-4), GitLab #1960, ITBU-12603.
- `.kiro/steering/rules.md` G13; `docs/specs/cowork-macos-signing.html`.
