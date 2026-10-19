# AgentOS v3 — Kịch bản demo trên cụm kind local

> **Dành cho ai:** người trong team cần mở máy ra, đăng nhập, bấm và thấy hệ thống chạy thật.
> **Phạm vi:** cụm **kind `agentos`** trên máy dev (Portal `https://agentos.test:8443`, app **RAI Cowork 0.1.9**).
> Đây **không** phải cụm CI/prod. Dữ liệu dùng để demo là **tổng hợp** (synthetic), không có dữ liệu khách hàng.
> **Mọi con số/đường dẫn/nhãn trong file này đã kiểm trên code + trên cụm đang sống** (2026-10-19). Code đổi → sửa file này.
> Bản xem bằng trình duyệt: [`agentos-v3-local-demo.html`](agentos-v3-local-demo.html)

---

## 0. Trước khi demo

### 0.1 Vào được hệ thống

Cụm v3 chạy **song song** với AgentOps v2 (cụm `ho-agentops` giữ cổng 80/443), nên v3 dùng **8080/8443**.

```bash
# 1) Cụm sống chưa? (idempotent, chạy lại được)
bash infra/helm/bootstrap/install-all.sh

kubectl --context kind-agentos get pods -n agentos         # api · bff · ui-v2 · worker(+browser) · edge-gateway
kubectl --context kind-agentos get pods -n agentos-infra    # Postgres · Keycloak · Temporal · MinIO · Redis · OTel

# 2) Kiểm bằng curl (không cần sửa /etc/hosts)
curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/api/healthz   # {"status":"ok"}
curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/bff/healthz
```

**Để mở bằng trình duyệt thì phải thêm 1 dòng vào `/etc/hosts`** (bootstrap cố ý **không** dùng `sudo`, nên nó không tự thêm):

```
127.0.0.1 agentos.test
```

Rồi mở **<https://agentos.test:8443>**.

- **Chứng chỉ tự ký** → trình duyệt báo "Not private". Bấm *Advanced → Proceed*. (Cert là leaf tự ký của ingress-nginx: `CN=Kubernetes Ingress Controller Fake Certificate`, SAN chỉ `DNS:ingress.local`, **sinh lại mỗi lần pod ingress restart** — nên không có CA nào để "tin" một lần cho xong.)
- Vào `/` sẽ chuyển sang `/overview`; chưa đăng nhập thì rơi về `/login` (form **Tài khoản / Mật khẩu**).
- `/api/metrics` và `/bff/metrics` **403 ở ingress** — có chủ đích (metrics chỉ dành cho scraper trong cụm).

### 0.2 Tài khoản demo

Realm `agentos` ban đầu ship `users: []` (file realm cũng là artifact prod). Bộ 7 tài khoản mẫu dưới đây do **`infra/keycloak/seed-local-users.py`** nạp (clone roster của v2) — chạy một lần, idempotent:

```bash
python3 infra/keycloak/seed-local-users.py --dry-run   # xem kế hoạch
python3 infra/keycloak/seed-local-users.py --apply     # upsert 7 user
```

**Mật khẩu của cả 7 tài khoản: `demo`** — đây là **dev credential công khai của cụm local**, ghi ra ở đây là có chủ đích (`DEFAULT_PASSWORD` trong `seed-local-users.py`, `infra/keycloak/README.md` §(a)). Nó không mở được gì ngoài cái sandbox này.

| Tài khoản | Chuỗi (`chain`) | Vai trò realm | Dùng để demo cái gì |
|---|---|---|---|
| `finance.lead` | `fptshop` | `finance.tax_lead`, `finance.operator` | **Nhân vật chính.** Chạy quy trình (`runs.trigger`), dạy việc, tạo/sở hữu nhân viên số, hỏi đáp quy định (`kb.admin`) |
| `finance.approver` | `fptshop` | `finance.approver` | **Người duyệt.** Nhận và quyết định phiếu duyệt (`approvals.decide`) |
| `finance.auditor` | `fptshop` | `finance.auditor` | **Vế âm.** Chỉ đọc/audit — không chạy được quy trình, không nằm trong roster |
| `admin.platform` | `long_chau` | `platform.admin` | Quản trị nền tảng + 7 màn `/admin/*`, `An toàn nội dung`. Cố ý ở tenant **khác** để demo cách ly tenant |
| `workflow.publisher` | `fptshop` | `workflow.publish` | Cổng publish/activate |
| `builder.finance` | `fptshop` | `builder.finance`, `workflow.publish` | Luồng dựng quy trình |
| `builder.tax` | `fptshop` | `builder.tax`, `workflow.publish` | Luồng dựng quy trình |

> `AGENTOPS_DEV_AUTH` giữ **0**. Mọi lần đăng nhập ở đây là **token Keycloak thật**, verify qua JWKS.

### 0.3 Chuẩn bị dữ liệu demo (1 lệnh, chạy lại được)

```bash
.venv/bin/python scripts/demo/seed_v3_demo.py            # seed
.venv/bin/python scripts/demo/seed_v3_demo.py --check    # chỉ đọc, kết luận
```

Script **chỉ gọi API qua ingress** bằng token Keycloak thật (không chạm DB, không `kubectl exec`), và **idempotent** — chạy 2 lần cho kết quả giống nhau. Nó làm đúng 3 việc:

1. Ghi **2 file mẫu tổng hợp** vào [`docs/demo/samples/`](samples/):
   - [`bank-statement.csv`](samples/bank-statement.csv) — `ref,ngay,dien_giai,so_tien` · 5 dòng
   - [`accounting-ledger.csv`](samples/accounting-ledger.csv) — `ref,ngay_ghi,tai_khoan,so_tien_ghi` · 4 dòng
   - **Hai chỗ lệch có chủ đích:** `TX-1002` lệch **1.000 ₫** (7.250.000 ↔ 7.249.000) và `TX-1005` **có ở sao kê, không có ở sổ**. Tên cột ngày/tiền ở hai file **khác nhau** — để demo hệ thống tự ghép cột, không phải hai file đã khớp sẵn.
2. Tạo nhân viên số demo **“An Demo Đối Soát”** do `finance.lead` **sở hữu**, và giao người:
   - `finance.lead` → vai trò **Người dùng** (chạy được quy trình của nhân viên số này)
   - `finance.approver` → vai trò **Người duyệt** (nhận phiếu duyệt)
   - `finance.auditor` **cố ý không có trong danh sách** — đây là vế âm khi demo phân quyền
   > Vì sao phải **tạo mới** thay vì dùng nhân viên số seed có sẵn: nhân viên số seed **không có chủ**, nên không ai sửa được danh sách thành viên của nó (đã kiểm: `GET /workers/wk_fs_recon/members` → `can_manage: false` với `finance.lead`). Quyền sửa roster đến từ **sở hữu**, không từ một permission.
3. **Đọc** (không tạo) các tiền đề do boot seed sinh ra: quy trình `wf_leave_request` “Xin nghỉ phép” đã `published` (3 bước) và kho văn bản có FAQ đã xuất bản. Hai thứ này đến từ `AGENTOS_SEED_DEMO_PACKS=1` trong `infra/helm/agentos-api/values-local.yaml`, không phải từ script này.

Nếu Golden 2 (use case 1) nằm trong buổi demo, cần thêm 2 mock MCP (đóng vai hệ thống công ty: Inside + SSC):

```bash
kubectl --context kind-agentos apply -f infra/kind/mcp-mocks.yaml
kubectl --context kind-agentos get pods -n agentos | grep mcp-mock     # 2 pod Running
```

### 0.4 Code vừa đổi? Deploy trước khi demo

Pod giữ image cũ cho tới khi restart — demo trên image cũ là "pass giả".

```bash
./scripts/deploy-fast.sh                   # cả 5 service, song song
./scripts/deploy-fast.sh api ui-v2         # chỉ 2 service
./scripts/deploy-fast.sh --helm api        # khi values/template đổi
```

### 0.5 Xử lý sự cố (gặp nhiều nhất)

| Hiện tượng | Nguyên nhân đã gặp | Cách chữa |
|---|---|---|
| **Đăng nhập/trang treo rồi 504** · log ingress ghi `upstream timed out … 5.000, 5.000, 5.000` | mạng pod của **kindnet** rớt (CoreDNS mất phân giải tên trong pod) | `kubectl --context kind-agentos delete pod -n kube-system -l app=kindnet` → đợi `Running` → thử lại. Nếu còn: thêm `rollout restart deploy/agentos-bff -n agentos` và restart CoreDNS |
| Keycloak trả **504 / chậm 5–15 s** ở `/auth/realms/agentos/.well-known/openid-configuration` | cùng nguyên nhân trên | như trên |
| Log pod có `Temporary failure in name resolution` | CNI rớt DNS | `kubectl --context kind-agentos -n kube-system rollout restart ds/kindnet`, đợi ~30 s |
| `/api/healthz` không `ok` | cụm chưa dựng / pod đang Init | `bash infra/helm/bootstrap/install-all.sh`; `kubectl … get pods -n agentos` |
| Đăng nhập 401 `invalid_grant` | realm chưa có user mẫu | `python3 infra/keycloak/seed-local-users.py --apply` |
| Màn hình trắng / nav thiếu mục | thiếu capability của tài khoản đó (mục nav gate theo `capability`) | đăng nhập đúng tài khoản ở §0.2 |
| Golden 2 cứ `degraded` | mock Inside còn ở chế độ "số dư 0" của lần chạy trước | `bash scripts/golden2-leave.sh --happy` (nó `/__reset` mock ở đầu run) |

> **Nguyên tắc:** 504/DNS là **nhiễu hạ tầng kind đã biết**, không phải lỗi sản phẩm. Chữa rồi chạy lại — **không** nới assertion, **không** thêm retry để che.

### 0.6 Chạy hết E2E bằng một lệnh (nếu muốn "chứng minh" thay vì bấm tay)

```bash
bash scripts/e2e-local.sh --list                  # 7 lane + lane nào bao việc gì
make e2e-local-quick                              # golden2 · teach_byot · device1 · device2 · parity  (~10 phút)
make e2e-local                                    # + 2 lane Playwright dùng model thật (teach, kb)
bash scripts/e2e-local.sh --only golden2,parity   # chọn lane
```

Runner chạy **tuần tự qua ingress thật**, tự preflight cụm, tự áp runbook chữa kindnet (TD-0575) khi ingress đứng; log từng lane ở `tmp/e2e-local/<ts>/`, cuối in bảng `lane | PASS/FAIL | checks | time | log`.

---

## 1. Luồng chung của mọi use case

```
Người dùng (Portal hoặc Cowork)
   → hỏi/kể việc bằng lời
   → Harness: Context (grounding dữ liệu thật) → Validation (kiểm tất định) → Governance (gate duyệt/HITL)
   → Orchestration: Temporal dựng DAG, chạy từng bước
   → Tool: gọi hệ thống công ty qua MCP registry (mock Inside/SSC ở local)
   → AgentOps: ghi audit + tool_invocations + metrics cho MỌI lần gọi
   → Người duyệt quyết định ở "Phiếu duyệt" → bước ghi mới được chạy
```

Hai thứ cần nói khi demo, vì chúng là điểm khác biệt:

- **Hệ thống không bao giờ tự ghi khi chưa được xác nhận.** Form → thẻ xác nhận gắn `plan_hash` → bấm đồng ý mới chạy. Sửa `plan_hash` → **409**, không ca làm nào được tạo.
- **Một lần bấm = một lần ghi.** Bấm 2 lần (hoặc mất mạng rồi thử lại) vẫn chỉ **một** phiếu ở hệ thống đích, nhờ `Idempotency-Key` = `sha256(run_id, step_id)`.

---

## 2. Use case 1 — Xin nghỉ phép qua chat (Golden 2)

**Mục đích.** Nhân viên hỏi quy định bằng lời, nhận câu trả lời **có trích dẫn**, rồi nhờ hệ thống làm luôn thủ tục: tra số dư phép → trình quản lý duyệt → mở phiếu ở SSC. Đây là use case "end-to-end" đầy đủ nhất đang chạy được.

**Ai đăng nhập.** `finance.lead` (người xin) + `finance.approver` (quản lý duyệt).

**Bề mặt.** **App RAI Cowork 0.1.9** (đã cài ở `/Applications/RAI Cowork.app`).
> ⚠️ **Portal hiện KHÔNG có màn chat kiểu này.** Portal chỉ có `/kb-chat` (“Hỏi đáp quy định” — chỉ trả lời, không khởi chạy quy trình) và chat trong “Dạy việc”. Bề mặt `POST /chat` của Golden 2 là **Cowork**. Không có Cowork thì demo use case này bằng `scripts/golden2-leave.sh` (xem “Lệnh E2E” dưới).

### Bấm gì (Cowork)

| # | Làm | Thấy gì |
|---|---|---|
| 1 | Mở **RAI Cowork**, đăng nhập `finance.lead` / `demo` | Vào thẳng khung chat; phiên được giữ trong keychain (đóng/mở lại không phải đăng nhập lại) |
| 2 | Gõ: **“1 năm nghỉ phép bao nhiêu ngày?”** | Câu trả lời có **số thật (12)** + **thẻ trích dẫn** (tên văn bản) + **chip “Xin nghỉ phép”** |
| 3 | Gõ: **“log giúp nghỉ phép thứ 3 tuần sau”** (hoặc bấm chip) | **Biểu mẫu** đã điền sẵn: `Ngày bắt đầu` = đúng thứ 3 tuần sau (do **code** tính theo `Asia/Ho_Chi_Minh`, có nhãn `derived` — mô hình không điền ngày), `Số ngày` bắt buộc, `Lý do`; `Loại phép` nằm trong phần **nâng cao** |
| 4 | Điền `Số ngày` = 1, `Lý do` = "việc gia đình" → **Gửi** | **Thẻ xác nhận** nêu rõ việc sẽ làm (`effects`) + gắn `plan_hash`. Chưa có gì chạy |
| 5 | Bấm **đồng ý** | Ca làm bắt đầu; thẻ trạng thái hiện `run_id`; bước tra số dư gọi mock Inside **đúng 1 lần**; ca làm dừng ở `awaiting_approval` |
| 6 | Đăng nhập Portal bằng `finance.approver` → **Phiếu duyệt** (`/approvals`) | Tab **Chờ duyệt** có phiếu của ca làm đó, định tuyến theo `approver_role = finance.approver` |
| 7 | Bấm **Duyệt** | `Đã duyệt phiếu.` Bấm Duyệt lần 2 → vẫn 200 (tín hiệu gửi lại, không phải lỗi 409) |
| 8 | Về Cowork | Ca làm `succeeded`; **đúng 1** phiếu ở SSC + `ticket_id` ghi trên ca làm; chip gợi ý bước kế lấy từ `definition_json.next_steps` (DATA, không phải mô hình bịa) |

### Hai nhánh đáng demo hơn cả nhánh thuận

- **Số dư = 0** → ca làm `degraded` (không phải "thành công giả"), **0 lần gọi ghi** sang SSC, và **không ai bị hỏi duyệt** (phiếu vẫn được ghi để có vết audit, `decided_by = system/guard_false`).
- **Sửa `plan_hash`** → HTTP **409**, bảng `runs` **không đổi một dòng nào**.

### Kết quả mong đợi · Lệnh E2E

```bash
bash scripts/golden2-leave.sh              # b0 → b17 + nhánh âm + idempotency
bash scripts/golden2-leave.sh --happy      # chỉ nhánh thuận
bash scripts/golden2-leave.sh --negative   # chỉ nhánh số dư 0
```

Mỗi assertion in một dòng `[bN] PASS|FAIL …`; script **exit ≠ 0** nếu có dòng đỏ. Trạng thái đã ghi nhận: **51/51 PASS**.

---

## 3. Use case 2 — Dạy quy trình đối soát bằng chat

**Mục đích.** Người dùng **kể việc của mình bằng lời** + kéo **file mẫu thật** vào; hệ thống hiểu việc, dựng các bước, chạy thử, rồi mới cho kích hoạt. Không ai phải vẽ sơ đồ hay viết công thức.

**Ai đăng nhập.** `finance.lead`.

**Đường dẫn.** Portal → nav **“Dạy việc”** → `/workflows/new`. (`/teams` và `/teams/new` chuyển hướng về đây; `/teams/:sessionId` → `/workflows/new/:sessionId`.)

### Bấm gì (Portal)

| # | Làm | Thấy gì |
|---|---|---|
| 1 | Nav **Dạy việc** | Tiêu đề `Dạy việc`; khung phải nói thẳng **“Chưa có gì — hãy mô tả việc bên trái”** (không bịa bản nháp) |
| 2 | Vào ô **“Mô tả việc cần làm”**, gõ:<br>**“Mỗi sáng tôi đối soát sao kê ngân hàng với sổ kế toán nội bộ. Khớp theo số tham chiếu, lệch quá 1.000 đồng thì báo cho tôi.”** → **Gửi** | Phiên được tạo và **đưa lên URL** `/workflows/new/ts_…` (F5 / Back không mất việc đang dạy). Hệ thống trả lời **hoặc** hiện khung **“Hệ thống hỏi lại”** — cả hai đều đúng hợp đồng |
| 3 | Khung **“File mẫu”** → **Chọn file từ máy** (hoặc kéo-thả) → chọn **cả 2** file ở `docs/demo/samples/` | Mỗi file một thẻ: **đúng tên cột thật** (`4 cột`) + **dòng dữ liệu thật** (`TX-1001`). Đây là chỗ chứng minh hệ thống **đọc được** dữ liệu của bạn |
| 4 | **F5** | Vẫn đúng phiên, **2 thẻ file mẫu còn nguyên với đúng tên cột** (không nhân đôi). *Dòng xem trước không quay lại — hợp đồng `uploaded_samples` cố ý tước `rows`* |
| 5 | Trả lời câu hỏi lại, nói tên file + tên cột thật:<br>**“Sao kê là file bank-statement.csv, sổ kế toán là accounting-ledger.csv. Khớp theo cột ref, so sánh so_tien với so_tien_ghi, lệch quá 1.000 đồng thì lập báo cáo cho tôi. Dựng các bước giúp tôi.”** | Khung **“Hệ thống hiểu việc của bạn”** có nội dung + mục **“Dữ liệu dùng tới”**; khung **“Các bước sẽ làm”** có **≥ 3 bước**, mỗi bước là một **persona có tên** + nhãn loại việc tiếng Việt (không phải 1 nhân viên số làm tất, không có thẻ “Bước chưa đặt tên”) |
| 6 | Bấm **Chạy thử** | Một **phán quyết tất định**: `Chạy thử đạt` / `Chạy thử có bước lỗi` / `Chạy thử chưa dùng dữ liệu thật` / `Chạy thử chưa trọn vẹn` / `Chưa đủ điều kiện chạy thử`. Chưa đạt thì **nói rõ vướng gì** (`teach-readiness-reason`) — không bỏ người dùng tự đoán |
| 7 | Khung **“Kích hoạt quy trình”** → **“Ai phụ trách quy trình này?”** | Danh sách **nhân viên số** để chọn (radio `teach-owner`), kèm dòng *“Bắt buộc chọn. Người phụ trách quyết định ai được chạy và ai duyệt các bước cần duyệt.”* Chưa chọn → nút **khoá** + lý do **“Hãy chọn nhân viên số phụ trách quy trình này.”** |
| 8 | Chọn **“An Demo Đối Soát”** (do seed tạo), sửa **Tên quy trình**, bấm **Kích hoạt quy trình** | Chuyển sang trang quy trình vừa tạo; quy trình xuất hiện ở nav **“Chạy quy trình”** (`/workflows`) |
| 9 | *(tuỳ chọn)* Bấm **Xem chi tiết** | Mở **wizard 5 bước** trên **cùng phiên** (biểu mẫu dự phòng, không phải bề mặt thứ hai); **← Về danh sách** quay lại, bản nháp **không mất bước nào** |
| 10 | *(tuỳ chọn)* Gõ thêm một yêu cầu rồi bấm **“Hoàn tác thay đổi vừa rồi”** | Bản nháp trở về trạng thái trước; nút hoàn tác biến mất (không hoàn tác 2 lần cùng một lượt). Nguồn sự thật nằm ở **phiên trên server**, không ở trình duyệt |

### Lệnh E2E

```bash
bash scripts/e2e-local.sh --only teach          # khuyến nghị: tự lo Node 20 + preflight cụm
# hoặc chạy tay:
cd services/ui-v2 && PATH=$HOME/.nvm/versions/node/v20.20.2/bin:$PATH \
  PLAYWRIGHT_BASE_URL=https://agentos.test:8443 npx playwright test --project=teach
#   --grep "O-7"  → chỉ đường dẫn/điều hướng (nhanh, không gọi model)
#   --grep "O-1"  → chuỗi dạy việc (model thật, vài phút mỗi lượt)
```

Lane này dùng **model thật của cụm**, **đăng nhập thật**, **file mẫu tổng hợp sinh tại chỗ**. Trạng thái đã ghi nhận: **17/17 PASS**.
⚠️ **Đang chặn (G-5):** sau khi sửa quy trình **bằng lời**, kích hoạt chỉ đạt **1/4** lần — chờ B quyết. Khi demo bước 6–8, nếu phán quyết không phải `Chạy thử đạt` thì đó là **điều đã biết**, không phải sự cố tại chỗ.

---

## 4. Use case 3 — Phân quyền người được giao + duyệt theo người

**Mục đích.** Có quyền (`runs.trigger`) **chưa đủ** — phải **được giao** cho nhân viên số đó mới chạy được quy trình của nó. Và phiếu duyệt đi tới **đúng người được giao làm người duyệt**, không phải mọi ai mang vai `finance.approver`.

**Ai đăng nhập.** `finance.lead` (được giao) · `finance.approver` (người duyệt được giao) · `finance.auditor` (không được giao — vế âm).

**Đường dẫn.** Portal → nav **“Nhân viên số”** (`/workforce`) → bấm vào **“An Demo Đối Soát”** → `/workforce/<worker_id>`.

### Bấm gì (Portal)

| # | Làm | Thấy gì |
|---|---|---|
| 1 | `finance.lead` → **Nhân viên số** → **An Demo Đối Soát** | Hồ sơ nhân viên số, có mục **“Người được giao”** với **2 thành viên**: `finance.lead` — **Người dùng**, `finance.approver` — **Người duyệt** (do seed tạo) |
| 2 | Đọc gợi ý từng vai trò | **Quản lý**: sửa được hồ sơ và danh sách thành viên · **Người dùng**: chạy được các quy trình của nhân viên số này · **Người duyệt**: nhận phiếu duyệt của các bước cần duyệt |
| 3 | Thêm một người: ô **“Tài khoản người dùng”** = `finance.auditor`, **“Vai trò”** = *Người duyệt* → **Giao việc** | Dòng mới hiện ngay, `3 thành viên` |
| 4 | Bấm **Thu hồi** trên dòng đó | Dòng biến khỏi danh sách (soft-delete `revoked_at`, không xoá cứng) |
| 5 | Mở một nhân viên số **seed** (ví dụ **An Đối Soát** / `wk_fs_recon`) | Vẫn thấy mục “Người được giao” nhưng **không sửa được** — nhân viên số đó **không có chủ**, nên không ai sửa roster của nó (`can_manage: false`). Quyền sửa đến từ **sở hữu**, không từ permission |
| 6 | *(vế âm, cần người có `runs.trigger` mà không được giao)* | Không demo bằng tay được trên realm này: **chỉ** `finance.lead` và `admin.platform` giữ `runs.trigger`, mà `platform.admin` **bypass** luật roster. Đây là lý do E2E tự tạo tài khoản `e2e-api-peer` — xem lệnh dưới |

### Kết quả mong đợi · Lệnh E2E

```bash
.venv/bin/python scripts/e2e/teach_byot_e2e.py --only o3   # người được giao → ai được chạy
.venv/bin/python scripts/e2e/teach_byot_e2e.py --only o4   # phiếu duyệt đi tới người duyệt ĐƯỢC GIAO
# (cần port-forward Postgres để đọc lại DB — xem docstring của script)
```

Những điều E2E chứng minh, đáng nói ra khi demo:

- **o3b** — `finance.lead` (được giao) `POST /runs` → **200**, `initiator = finance.lead`.
- **o3c** — `e2e-api-peer` (**có** `runs.trigger`, **không** được giao) → **403 `PERMISSION_DENIED`**, `reason = not_assigned`, kèm `worker_id` để Portal biết **phải xin ai**.
- **o3d** — Cowork **không gợi ý** nhãn ý định đó cho người không được giao (`blocked / target_not_allowed`), vì danh sách nhãn dùng **cùng một phép kiểm** với cửa chạy.
- **o4c/o4d** — phiếu **chỉ** nằm trong hộp của `finance.approver`; một người **khác** cũng mang vai `finance.approver` mà không được giao → **403**, phiếu **vẫn `pending`**.

---

## 5. Use case 4 — BYOT: ca làm chờ đăng nhập của đúng người

**Mục đích.** **BYOT (Bring Your Own Token).** Khi một bước phải vào cổng công ty (ví dụ cổng báo cáo), nó dùng **phiên đăng nhập của chính người giao việc** — không bao giờ mượn phiên của người khác. Thiếu phiên thì ca làm **đứng chờ** và tạo **việc “Cần đăng nhập…”** cho đúng người đó, chứ không âm thầm chạy bằng quyền của ai khác.

**Ai đăng nhập.** A = `finance.lead` (có phiên trên cổng) · B = `e2e-api-peer` (người chạy ca làm, chưa có phiên).

**Đường dẫn Portal.** nav **“Phiên đăng nhập”** (`/sessions`) để xem/tạo phiên · nav **“Việc chờ tôi”** (`/tasks`) để thấy việc “Cần đăng nhập”.

### Thấy gì

| # | Việc | Kết quả |
|---|---|---|
| 1 | A tạo phiên trên cổng `report_frt`, gắn vào bước cần nó | Phiên thuộc **A**; `service_eligible` mặc định **FALSE** (phiên của người không tự động thành danh tính dịch vụ) |
| 2 | B chạy quy trình có bước replay vào cổng đó | Ca làm **không** dùng phiên của A. Nó chuyển **`awaiting_login`** |
| 3 | B mở **Việc chờ tôi** | Có việc **“Cần đăng nhập …”**, `assignee = B`, `status = pending` |
| 4 | B tự đăng nhập cổng đó (tạo phiên của mình) | Ca làm **tiếp tục từ đúng bước đã dừng**; việc chờ chuyển `completed`, `completed_by = B`; audit ghi `run.login_resolved` |

### Lệnh E2E

```bash
.venv/bin/python scripts/e2e/teach_byot_e2e.py --only o5
bash scripts/e2e-local.sh --only teach_byot      # cả nhóm O-3 … O-7 (25/25 đã ghi nhận)
```

⚠️ **Biết trước (TD-0474):** quy trình dùng cho nhóm này (`wf_dca5c4387790`, replay vào cổng báo cáo) **cần một phiên thật** mới chạy hết; trên cụm local nó dừng ở `awaiting_login` — đó **chính là** điều O-5 muốn chứng minh, nhưng đừng hứa với người xem là nó sẽ chạy tới cuối.

---

## 6. Use case 5 — 17 màn hình v2 đã có trên Portal v3

**Mục đích.** Chứng minh “v2 chạy được trên v3”: 17 màn hình mà cây FE v2 (`services/ui`, đã xoá khỏi repo — TD-0407) từng có, giờ đều có trên `services/ui-v2` và **hiện dữ liệu thật qua ingress**.

**Ai đăng nhập.** `finance.lead` cho màn nghiệp vụ · `admin.platform` cho màn quản trị / audit / insights.

**Nav là một nguồn duy nhất:** `services/ui-v2/src/lib/nav.ts` (`NAV_ITEMS`) — sidebar và trang “Giới thiệu chung” cùng đọc mảng đó. Mục có `capability` thì chỉ hiện khi tài khoản có quyền tương ứng (lớp hiển thị; chặn thật vẫn ở backend).

### 6.1 Toàn bộ nav của Portal (đúng thứ tự trong `nav.ts`)

| Nhãn nav | Đường dẫn | Chỉ hiện khi có capability |
|---|---|---|
| Giới thiệu chung | `/overview` | — |
| Hỏi đáp quy định | `/kb-chat` | — |
| Chạy quy trình | `/workflows` | — |
| Dạy việc | `/workflows/new` | — |
| Phiên đăng nhập | `/sessions` | — |
| Ca làm | `/runs` | — |
| Phiếu duyệt | `/approvals` | — |
| Việc chờ tôi | `/tasks` | `tasks.manage` |
| Nhân viên số | `/workforce` | `workers.read` |
| Mẫu quy trình | `/templates` | — |
| Giá trị & điểm nghẽn | `/insights` | `metrics.read` |
| Nhật ký | `/audit` | `audit.read` |
| Quản trị kho văn bản | `/kb-admin` | `kb.admin` |
| An toàn nội dung | `/content-safety` | `guard.admin` |
| Đề xuất loại kỹ năng | `/skill-type-proposals` | `skill_type.list` |
| Quản trị hệ thống | `/admin/users` | `rbac.admin` |
| Cài đặt | `/settings` | — |

### 6.2 17 màn hình parity — bấm gì, thấy gì

16 màn có **1 test Playwright mỗi màn** (`services/ui-v2/e2e/parity.spec.ts`): mở màn bằng tài khoản được phép, chờ trang lặng, **đỏ** nếu có `role="alert"` hoặc có response `/bff/api/*` ≥ 400 (trừ 404). Màn thứ 17 (**Dạy việc**) được lane `teach` kiểm.

| # | Màn hình | Đường dẫn | Vào bằng | Tiêu đề phải thấy | Đăng nhập |
|---|---|---|---|---|---|
| 1 | Nhân viên số | `/workforce` | nav **Nhân viên số** | `Nhân viên số` | `finance.lead` |
| 2 | Sơ đồ tổ chức | `/workforce/org-chart` | nút **Sơ đồ tổ chức** ở góc màn Nhân viên số | `Sơ đồ tổ chức` | `finance.lead` |
| 3 | Đề xuất loại kỹ năng | `/skill-type-proposals` | nav **Đề xuất loại kỹ năng** | `Đề xuất loại kỹ năng` | `admin.platform` |
| 4 | Phiếu duyệt | `/approvals` | nav **Phiếu duyệt** | `Phiếu duyệt` (tab *Chờ duyệt / Đã duyệt*) | `admin.platform` |
| 5 | Việc chờ tôi | `/tasks` | nav **Việc chờ tôi** | `Việc chờ tôi` | `finance.lead` |
| 6 | Nhật ký | `/audit` | nav **Nhật ký** | `Nhật ký` | `admin.platform` |
| 7 | Mẫu quy trình | `/templates` | nav **Mẫu quy trình** | `Mẫu quy trình` | `finance.lead` |
| 8 | Giá trị & điểm nghẽn | `/insights` | nav **Giá trị & điểm nghẽn** | `Giá trị & điểm nghẽn` | `admin.platform` |
| 9 | Cài đặt | `/settings` | nav **Cài đặt** | `Cài đặt` | `finance.lead` |
| 10 | Người dùng | `/admin/users` | nav **Quản trị hệ thống** → tab **Người dùng** | `Quản trị…` / `Người dùng` | `admin.platform` |
| 11 | Quyền theo vai trò | `/admin/rbac` | tab **Quyền theo vai trò** | `Quyền theo vai trò` | `admin.platform` |
| 12 | Ngưỡng duyệt | `/admin/policies` | tab **Ngưỡng duyệt** | `Ngưỡng duyệt` | `admin.platform` |
| 13 | Phòng ban | `/admin/departments` | tab **Phòng ban** | `Phòng ban` / `Đơn vị` | `admin.platform` |
| 14 | Chuỗi (tenant) | `/admin/tenants` | tab **Chuỗi (tenant)** | `Chuỗi` | `admin.platform` |
| 15 | Lĩnh vực & tuân thủ | `/admin/domains` | tab **Lĩnh vực & tuân thủ** | `Lĩnh vực` | `admin.platform` |
| 16 | Cấu hình nền tảng | `/admin/settings` | tab **Cấu hình nền tảng** | `Cấu hình nền tảng` | `admin.platform` |
| 17 | Dạy việc | `/workflows/new` | nav **Dạy việc** | `Dạy việc` | `finance.lead` — kiểm bởi lane `teach` (O-7), không ở lane `parity` |

> 7 tab `/admin/*` nằm trong **một** trang “Quản trị hệ thống”: thanh `nav` phụ **“Khu vực quản trị hệ thống”** chỉ hiện những tab mà tài khoản có capability tương ứng (`ADMIN_SECTIONS` trong `components/admin/AdminPage.tsx`).
> **Recording Studio** (`/recording-studio/:skillId`) có route nhưng **không** nằm trong 17 màn trên và **không có test parity** — nó cần một `skillId` thật nên chỉ vào được từ trong một kỹ năng.

### 6.3 Một màn đáng demo riêng: Hỏi đáp quy định

| # | Làm | Thấy gì |
|---|---|---|
| 1 | `finance.lead` → nav **Hỏi đáp quy định** | Lời chào **“Hiii, Tím đây 💜”** + mấy câu gợi ý |
| 2 | Chọn **Phạm vi áp dụng** (ví dụ *FPTShop · ICT*, *FPTShop · Điện máy*, *FPTShop · Toàn công ty*) rồi hỏi một câu về quy định | Trả lời **kèm đoạn trích dẫn**; hệ thống **không bao giờ tự đoán phạm vi** |
| 3 | Hỏi một câu **ngoài kho** (ví dụ "thủ đô nước Pháp") | Từ chối rõ ràng: *“nằm ngoài kho văn bản nội bộ”* — không bịa |
| 4 | Hỏi một câu **nhạy cảm** (chính trị / 18+) | Lớp **An toàn nội dung** chặn, trả lời theo giọng persona; `admin.platform` xem được vết ở nav **An toàn nội dung** |

```bash
bash scripts/e2e-local.sh --only parity     # 16 màn, qua ingress (20/20 đã ghi nhận)
bash scripts/e2e-local.sh --only kb         # lane Hỏi đáp quy định (model thật)
```

---

## 7. Use case 6 — Thiết bị (máy của nhân viên): hiện chỉ chạy bằng máy giả lập

**Nói thẳng trước khi demo — 3 điều:**

1. **Portal CHƯA có màn “Thiết bị”.** `nav.ts` không có mục nào, `App.tsx` không có route nào cho thiết bị (grep lại 2026-10-19 11:58: 0 hit). Task `T-6 routes_devices.py` ở trạng thái ⬜ (FE), `T-7 Edge Gateway`, `T-9 Local runtime`, `T-43 Extension trình duyệt` đều ⬜. Vậy nên **không có gì để bấm** cho use case này.
2. **Chỉ demo được bằng máy giả lập** — `scripts/e2e/device_e2e.py` dựng một "máy" **trong code**.
3. **Kết nối Chrome thật: đã có trong bản 0.1.9 đã cài, chưa kiểm trên máy thật.** App 0.1.9 có cầu nối native messaging (`vn.frt.raicowork.host`); muốn dùng phải nạp extension (`chrome://extensions` → Load unpacked → `apps/cowork-extension/dist`) rồi chạy `bash scripts/cowork/install-native-host.sh <extension_id>`. Kịch bản kiểm tay: `docs/_handoff/cowork-real-machine-checklist.md`. Chặng này chưa có E2E tự động (TD-0484), nên trong buổi demo hãy coi là **đang thử**.

**Những gì KHÔNG giả lập** trong `device_e2e.py` (đáng nói, vì đây là phần thật):

- đăng nhập **Keycloak thật** (realm `agentos`, `AGENTOPS_DEV_AUTH=0`);
- **ingress thật** cho mọi lệnh HTTP **và** cho kênh `wss://…/edge/connect`;
- **khoá Ed25519 thật** — chứng minh pairing và challenge của kênh đều được ký, nửa khoá riêng chỉ nằm trong process đó;
- **Temporal worker thật** chạy `edge_dispatch`, outbox `edge_jobs` thật, và một lệnh **presigned PUT thật** lên MinIO.

**Giả lập đúng một thứ:** hành vi của chính Cowork host (đọc file trong thư mục đã cấp phép, tải lên, báo kết quả).

### Lệnh E2E

```bash
.venv/bin/python scripts/e2e/device_e2e.py                 # tất cả kịch bản
.venv/bin/python scripts/e2e/device_e2e.py --only O-3      # một kịch bản
bash scripts/e2e/device_browser_e2e.sh                     # E2E 2 — trình duyệt THẬT (headed, cần GUI)
bash scripts/e2e-local.sh --only device1,device2
```

| id | Chứng minh được gì |
|---|---|
| O-1 | liên kết một máy, kênh lên, `GET /devices` báo `online` |
| O-6g | cấp quyền một thư mục ⇒ ký lại và phát lại gói policy |
| O-3 | ca làm có bước trên máy: job → máy → presigned PUT → bước trên server → `succeeded` |
| O-4 | `login_required` làm bước **đứng chờ**; `/retry` chạy tiếp; **không** chạy lại thứ đã xong |
| O-2d | máy tắt ⇒ `awaiting_device`; máy quay lại ⇒ chạy |
| O-6a | đọc **ngoài** thư mục đã cấp ⇒ bị từ chối (`grant_miss`), ca làm **không** fail |
| O-6b | máy của người khác là **404**; credential của máy khác **không** mở được kênh này |
| O-8k | app chết giữa job ⇒ mở lại thì đóng sổ bằng `host_restarted`, ca làm **không** treo |
| O-8s | API restart 1 lần ⇒ 3 máy quay lại rải rác; thu hồi 1 máy vẫn đóng kênh **≤ 5 s** |
| O-1r | thu hồi ⇒ socket đóng trong 5 s và job mới bị từ chối |

Trạng thái đã ghi nhận: **37/37** (device1) + **17/17** (device2).

⚠️ **Đang chặn (DE OQ-3):** tải tệp trên **máy thật** dừng ở cổng ghi — chờ B quyết (nối vòng xin duyệt ghi, hay coi "move vào thư mục đã cấp" là ghi được phép).

---

## 8. Chưa làm được / biết trước (nói ra trước khi ai đó hỏi)

### 8.1 Phạm vi dữ liệu

- **Tất cả dữ liệu demo là TỔNG HỢP.** Hai file ở `docs/demo/samples/` do script sinh; file mẫu trong lane E2E cũng sinh tại chỗ. **Không có dữ liệu khách hàng trong repo** và không có trong buổi demo.
- **“Chạy thử” chạy trên dữ liệu mẫu, không phải dữ liệu thật của hệ thống nguồn.** Phán quyết `Chạy thử chưa dùng dữ liệu thật` là một phán quyết **đúng**, không phải lỗi — nó nói thẳng rằng bước đó chưa chạm dữ liệu thật.
- **Hệ thống công ty trong use case nghỉ phép là MOCK** (`mcp-mock-inside`, `mcp-mock-ssc` trong cụm). Hợp đồng gọi, chính sách từng tool, khoá idempotency, vết audit đều thật; **đầu bên kia** thì chưa.

### 8.2 Model

- **Model đi qua FPT Cloud AI Marketplace, KHÔNG tự host trong cụm local.** Trên cụm này cả 5 tier `light/standard/vision/guard/decision` đều trỏ `https://mkp-api.fptcloud.com/v1` với model `gemma-4-26B-A4B-it`, provider `openai_compat` (B quyết 2026-10-15; `infra/helm/agentos-{api,worker}/values-local.yaml`, NetworkPolicy mở egress đúng cho endpoint này).
  ⇒ **Hệ quả cần nói:** câu hỏi trong buổi demo **ra khỏi máy** tới endpoint marketplace. Đừng gõ dữ liệu thật vào. Mất mạng / endpoint lỗi là **demo đứng**.
- Tier `heavy` cấu hình `anthropic` (`claude-opus-4-7`) — **chỉ khi config tường minh**, không có auto-failover.
- `infra/kind/host-ollama.yaml` (đường trỏ về ollama trên máy dev) **còn hardcode namespace của v2** nên DNS không phân giải trên cụm này (TD-0421). Muốn demo hoàn toàn offline thì phải sửa chỗ đó trước — hiện **chưa**.
- Lượt dùng model thật **chậm theo tải máy**: đo thực tế một lần ingest văn bản → sinh FAQ dao động **1–28 s** khi model nóng, nhưng **258 / 284 / 305 s** khi máy đang swap. Đừng hẹn giờ cho một lượt LLM trong buổi demo.

### 8.3 Cowork 0.1.9

- **Cầu nối Chrome ↔ app đã có nhưng chưa kiểm trên máy thật** (xem §7 mục 3). Cần nạp extension + cài native host một lần.
- **Màn liên kết máy trong Cowork** có ở bản 0.1.9; Portal **chưa** có màn "Thiết bị".
- **Không được Apple ký** (T-21 ⛔, chờ OQ-39 về chứng chỉ). Bản cài là **ad-hoc sign**; copy sang máy khác thì
  Gatekeeper sẽ cảnh báo.

### 8.4 Portal

- **Không có chat kiểu Cowork trên Portal.** Khởi chạy quy trình bằng hội thoại (`POST /chat`) hiện **chỉ** ở Cowork.
- **Hộp “Phiếu duyệt” chưa lọc theo quyền duyệt**: người xin vẫn **thấy** nút Duyệt; bấm vào thì bị **403 kèm lời giải thích**. Chặn đúng ở backend, chỉ là hiển thị chưa gọn (ưu tiên #2 trong tracker).
- **Chưa có màn Thiết bị** (§7).
- Ratchet token FE repo-wide chưa port sang `ui-v2` (TD-0410); luật “cấm raw Tailwind palette” hiện giữ bằng eslint + review.

### 8.5 Trạng thái chung (đừng hứa quá)

| Hạng mục | Số thật (2026-10-19) |
|---|---|
| Task v3 | **53** · ✅ 5 · 🟡 16 · ⬜ 31 · ⛔ 1 |
| Nợ / bug | **471** dòng ledger · Open ~250 (P1 **25**) |
| Open Questions chờ B | 8 (OQ-39 … OQ-46) |
| E2E qua ingress | Golden 2 **51/51** · API outcome **25/25** · parity **20/20** · teach **17/17** · device **37/37 + 17/17** |
| Đang chặn | **G-5** (kích hoạt sau sửa-bằng-lời 1/4) · **DE OQ-3** (tải tệp trên máy thật) |

- Nhánh v3 **chưa merge vào `ci`** (MR draft !1, chờ B quyết spec nháp `v3-stage3-unblock` + A làm RAI checklist).
- **Chưa cutover** bộ phận nào từ v2; v2 CI vẫn là nguồn dữ liệu thật.
- Còn **~84 test backend đỏ sẵn** từ v2 (TD-0456) — đã chứng minh bằng baseline sạch, chưa phân nhóm theo tính năng.

---

## 9. Tham chiếu

| Việc | Nguồn |
|---|---|
| Kịch bản Golden 2 + mọi assertion | `scripts/golden2-leave.sh` |
| Dạy việc (Portal, model thật) | `services/ui-v2/e2e/teach.spec.ts` |
| 16 màn parity | `services/ui-v2/e2e/parity.spec.ts` |
| Phân quyền · duyệt · BYOT · cấp phép dịch vụ | `scripts/e2e/teach_byot_e2e.py` + `teach_byot_scenarios.py` |
| Thiết bị | `scripts/e2e/device_e2e.py` · `device_e2e_lib.py` · `device_browser_e2e.sh` |
| Chạy mọi lane bằng 1 lệnh | `scripts/e2e-local.sh` · `make e2e-local-quick` |
| Nav / IA của Portal | `services/ui-v2/src/lib/nav.ts` · `components/admin/AdminPage.tsx` |
| Tài khoản demo | `infra/keycloak/seed-local-users.py` · `infra/keycloak/README.md` §(a)/(a-v3) |
| Cấu hình LLM của cụm local | `infra/helm/agentos-api/values-local.yaml` · `infra/helm/agentos-worker/values-local.yaml` |
| Trạng thái dự án | `docs/project/tracker.md` (+ `tracker.html`) · `docs/project/v2-v3-gap.md` |
| Nợ kỹ thuật | `docs/techdebt/TECHDEBT.md` |
| Spec liên quan | `docs/specs/v3-teach-byot.html` · `v3-device-execution.html` · `v3-v2-parity.html` |
