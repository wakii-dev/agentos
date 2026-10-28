# Đưa vòng đời Văn bản & FAQ của KB lên CI

> **Spec:** `docs/specs/kb-doc-faq-lifecycle.html` · **ADR:** ADR-0097 (quyền Cấp 1 / Cấp 2 lấy từ hệ thống định danh).
> **Cluster:** CI, namespace `agentos`. **Repo app:** nhánh `ci` từ commit merge MR `feat/kb-doc-faq-lifecycle` trở lên.
> **Thời gian:** DevOps khoảng 20 phút (phần A). Phần B do team AgentOS tự làm.
> **Không có secret trong tài liệu này.** Mọi lệnh kiểm secret chỉ in TÊN key, không in giá trị.

## Bản này có gì

- Mỗi phòng ban có chuỗi duyệt 2 cấp: **Cấp 1** (nhân viên soạn) → **Cấp 2** (trưởng bộ phận). Quyền đọc từ token (group `/kb/<phòng ban>/<author|lead>`), AgentOS không lưu quyền.
- Cổng tra cứu: văn bản chỉ được chatbot dùng khi đang hiệu lực, đã xử lý xong và có ít nhất 1 FAQ đã duyệt.
- Job hằng ngày `kb-lifecycle-daily` (00:05 giờ Việt Nam): đổi trạng thái theo ngày hiệu lực / hết hiệu lực, chạy cutover văn bản thay thế, gửi cảnh báo.
- Màn Portal: cây Văn bản → FAQ, nút theo quyền, tab Cảnh báo, Chỉ số AI (M1–M9), Cấu hình vòng đời.
- Migration mới (bảng `kb_cancel_reason`, `kb_quality_threshold`, `kb_lifecycle_setting`, `kb_job_run`, `kb_display_seq` và cột mới trên `kb_document`) **tự chạy khi api khởi động**, không có bước migrate riêng.

---

## A. Việc DevOps làm (4 việc, theo thứ tự)

### Việc A1. Deploy 4 service từ `ci`

Deploy `agentos-api`, `agentos-worker`, `agentos-ui-v2`, `agentos-bff` từ nhánh `ci` (sau khi MR merge) theo pipeline thường. Không có chart mới, không có key `env.ci` mới.

Thứ tự: **api trước** (chạy migration), rồi worker, bff, ui-v2.

**Kiểm:**
```bash
kubectl -n agentos get deploy agentos-api agentos-worker agentos-bff agentos-ui-v2 \
  -o custom-columns=NAME:.metadata.name,READY:.status.readyReplicas,IMAGE:.spec.template.spec.containers[0].image
# đúng: 4 deploy đủ replica, image tag mới

kubectl -n agentos logs deploy/agentos-api -c python --tail=300 | grep -iE "traceback|migration.*(fail|error)" || echo "log api sạch"
```

### Việc A2. Kiểm secret admin Keycloak (chỉ kiểm, không thêm mới)

Worker cần `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` để tìm người nhận thông báo (Cấp 2 của phòng ban). Key này đã được yêu cầu ở **Việc 5a** của `ci-factory-deploy-steps.md` cho cả worker và api. Bản này không thêm key nào; chỉ cần xác nhận key đã có.

**Kiểm** (chỉ in tên key):
```bash
for s in agentos-worker-secret agentos-api-secret; do kubectl -n agentos get secret $s -o json \
  | python3 -c "import json,sys; print('$s', [k for k in json.load(sys.stdin)['data'] if 'ADMIN_CLIENT_SECRET' in k])"; done
# đúng: mỗi dòng có ['AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET']

kubectl -n agentos exec deploy/agentos-worker -c python -- python -c \
  "import os; print(bool(os.environ.get('AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET')))"
# đúng: True
```
Nếu thiếu: làm đúng Việc 5a của `ci-factory-deploy-steps.md` (Vault path `bo-ci/data/agentos-worker` và `bo-ci/data/agentos-api`), rồi restart worker. Thiếu key thì thông báo không gửi được và được ghi rõ lỗi `directory_unavailable` (không im lặng).

### Việc A3. Kiểm lịch chạy hằng ngày `kb-lifecycle-daily`

Worker tự tạo/cập nhật lịch này mỗi lần khởi động (cron và múi giờ đọc từ bảng `kb_lifecycle_setting`). DevOps không phải tạo gì.

**Kiểm:**
```bash
kubectl -n agentos logs deploy/agentos-worker -c python --tail=2000 | grep -E "kb lifecycle schedule (armed|failed)"
# đúng: "kb lifecycle schedule armed: kb-lifecycle-daily (5 0 * * * Asia/Ho_Chi_Minh)"
# sai:  "arming the kb lifecycle schedule failed" → gửi log cho team AgentOS

kubectl -n agentos exec deploy/agentos-worker -c python -- python -c "
import asyncio
from temporalio.client import Client
from services.api.config_infra import get_temporal_host, get_temporal_namespace
async def main():
    c = await Client.connect(get_temporal_host('localhost:7233'), namespace=get_temporal_namespace())
    d = await c.get_schedule_handle('kb-lifecycle-daily').describe()
    print(d.schedule.spec.cron_expressions, d.schedule.spec.time_zone_name)
asyncio.run(main())"
# đúng: ['5 0 * * *'] Asia/Ho_Chi_Minh
```

### Việc A4. Kiểm migration đã chạy

```bash
kubectl -n agentos exec deploy/agentos-api -c python -- python -c "
import psycopg
from services.api.config import get_db_url
with psycopg.connect(get_db_url()) as c:
    t = [r[0] for r in c.execute(\"select table_name from information_schema.tables where table_name in ('kb_cancel_reason','kb_quality_threshold','kb_lifecycle_setting','kb_job_run','kb_display_seq') order by 1\")]
    k = [r[0] for r in c.execute(\"select column_name from information_schema.columns where table_name='kb_document' and column_name in ('lifecycle_status','serving','serving_since','row_version','display_code') order by 1\")]
    print(t); print(k)"
# đúng: 5 bảng và 5 cột
```

Xong A1–A4 thì báo KhoiPD. Phần B dưới đây team AgentOS tự làm.

---

## B. Việc team AgentOS tự làm (không cần DevOps)

### B1. Tạo group quyền KB trên realm `ain-dev` và gán account test HR

Script `infra/keycloak/provision-kb-groups.py`: tạo group `/kb/<phòng ban>/<author|lead>`, bảo đảm token mapper `groups` (full path) trên client `agentos-web` và `rai-cowork`, gán user vào group. Script **không bao giờ xoá**; mặc định chỉ đọc (plan).

Credential admin Keycloak đưa qua biến môi trường `KC_ADMIN_USER` / `KC_ADMIN_PASS` hoặc stdin (`user` dòng 1, `pass` dòng 2). Không đưa lên dòng lệnh, script không in ra.

```bash
export KC_URL=https://ci-keycloak.frt.vn
# 1) Plan (chỉ GET) — đọc kỹ danh sách "+ create"
python3 infra/keycloak/provision-kb-groups.py \
  --assign hr.operator=kb/hr/author --assign hr.lead=kb/hr/lead < <file creds cục bộ>
# 2) Apply — ghi, plan lại, phải ra toàn bộ "= ok"
python3 infra/keycloak/provision-kb-groups.py --apply \
  --assign hr.operator=kb/hr/author --assign hr.lead=kb/hr/lead < <file creds cục bộ>
```
- Realm mặc định là `ain-dev`. Realm khác phải thêm `--allow-realm <tên>`.
- Phòng ban = `owner_department_slug` của danh mục KB (tiếng Anh, kebab-case), vd `hr`, `finance-accounting`. Thêm phòng ban khác bằng `--group kb/<phòng ban>/author` hoặc thêm `--assign`.
- Thành viên thật của HR (không phải account test) do quản trị định danh gán, không dùng script này.

**Kiểm:** đăng nhập `https://ci-agentos.frt.vn` bằng `hr.operator`, mở **Quản trị kho văn bản → Văn bản**: thẻ **Quyền của tôi** ghi "Nhân viên soạn (Cấp 1) — hr". Với `hr.lead`: "Trưởng bộ phận (Cấp 2) — hr". Hoặc gọi `GET /kb/me/permissions` qua BFF: `source = "groups"`. User phải đăng nhập lại sau khi được gán group.

### B2. Xoá KB cũ của HR bằng `kb_reset` (dry-run → apply)

B chốt 2026-10-28: **chỉ xoá HR** (danh mục có phòng ban sở hữu `hr`) **cộng kho cũ chưa có danh mục** (chính sách nhân sự cũ của chatbot HR), giữ nguyên văn bản các phòng ban khác. Danh mục `eval-faq-golden` luôn được giữ. Script tự tìm mọi dòng phụ thuộc theo khoá ngoại và xoá cả file gốc trên MinIO. `--apply` chỉ chạy được khi môi trường là `development` hoặc `ci`.

Image CI để code ở `/app` (không phải thư mục làm việc `/usr/src/app`), nên phải `cd /app`:
```bash
API="kubectl -n agentos exec deploy/agentos-api -c python -- sh -c"
SCOPE="--department hr --uncategorized"
# 1) Dry-run: chỉ đếm, không ghi
$API "cd /app && python scripts/kb_reset.py $SCOPE"
$API "cd /app && python scripts/kb_reset.py $SCOPE --json" > tmp/kb-reset-plan-ci.json  # bằng chứng
# 2) Apply: một transaction, ghi audit `kb.reset.apply` cho từng tenant
$API "cd /app && python scripts/kb_reset.py $SCOPE --apply --actor KhoiPD"
# 3) Chạy lại dry-run: phải báo không còn gì để xoá
$API "cd /app && python scripts/kb_reset.py $SCOPE"
```
Mã thoát: `0` xong · `1` lỗi cấu hình/DB · `2` từ chối (sai môi trường hoặc xung đột với dòng golden, không ghi gì) · `3` DB đã xoá nhưng một số object MinIO chưa xoá được (in danh sách, xoá tay sau).

**Kiểm:** Portal → Văn bản: không còn văn bản HR / chưa có danh mục; văn bản các phòng ban khác còn nguyên. Chatbot KB trả lời "chưa có tài liệu" cho câu hỏi HR (đúng, vì chưa có văn bản phục vụ).

### B3. Mở cho HR tải lại văn bản

- Báo HR: đăng nhập bằng account đã gán ở B1, tải lại văn bản ở **Quản trị kho văn bản → Văn bản** (chọn danh mục của phòng ban, ngày hiệu lực / hết hiệu lực nếu có).
- Luồng: tải lên → AI sinh FAQ (trạng thái **Mở**) → Cấp 1 **Duyệt** → **Chờ duyệt** → Cấp 2 **Duyệt** → **Đã duyệt** → văn bản "● Đang tra cứu".
- Văn bản scan: vào "Chờ duyệt OCR" trước, Cấp 2 duyệt chữ OCR rồi mới sinh FAQ.

### B4. Bổ sung FAQ bằng skill `kb-faq-curate` (hybrid)

Sau khi HR tải xong một đợt văn bản và AI đã sinh FAQ, team AgentOS chạy skill `kb-faq-curate` (cục bộ) cho các văn bản mới để bổ sung FAQ còn thiếu, rồi nạp lên CI theo đường ghi chuẩn mà skill hướng dẫn. Hỏi B trước mỗi đợt văn bản mới. FAQ nạp vào phải hiện trong cây Văn bản → FAQ của đúng văn bản; người duyệt của HR vẫn quyết định ở chuỗi 2 cấp.

### B5. Người nhận cảnh báo chất lượng AI (nhập trên Portal)

Setting `ai_quality_recipients` (ai nhận thông báo "chỉ số chất lượng FAQ do AI sinh vượt ngưỡng") là **cấu hình nghiệp vụ**, không phải phân quyền, và **không được seed**. Chưa nhập ⇒ cảnh báo chỉ hiện trên Portal và dòng thông báo ghi `failed: ai_quality_recipients_not_configured` (thấy được, không im lặng); các thông báo khác (Cấp 1, Cấp 2, người tải lên) không bị ảnh hưởng.

Cách nhập (cần quyền `kb.config` = platform admin; người không có quyền chỉ xem):
1. Portal → **Quản trị kho văn bản → Cấu hình vòng đời** → mục **Thiết lập vòng đời**.
2. Ô **Thiết lập** chọn **Người nhận cảnh báo chất lượng AI** (áp cho cả đơn vị — ô phòng ban bị khoá).
3. Ô **Người nhận (tên đăng nhập)**: gõ tên đăng nhập SSO của từng người (vd `nguyen.van.a`) → **Thêm người nhận**; bấm `×` để bỏ một người. Tối đa 50 người; tên sai định dạng hoặc trùng bị báo lỗi ngay.
4. **Lưu thiết lập** → dòng mới hiện trong bảng (Phạm vi "Cả đơn vị"); thao tác được ghi audit `kb.lifecycle_setting.write`. Lưu danh sách rỗng = xoá người nhận.

Thư được gửi tới địa chỉ mà danh bạ Keycloak giữ cho từng tên đăng nhập (cùng đường với các thông báo khác); tên không có trong danh bạ ghi `no_address` trên dòng thông báo. Không sửa tay trong DB.

**Kiểm job hằng ngày sau 1 ngày:** bảng `kb_job_run` có lượt chạy của ngày hôm trước:
```bash
kubectl -n agentos exec deploy/agentos-api -c python -- python -c "
import psycopg
from services.api.config import get_db_url
with psycopg.connect(get_db_url()) as c:
    for r in c.execute('select * from kb_job_run order by 1 desc limit 3'): print(r)"
```

---

## Rollback

| Thành phần | Cách làm |
|---|---|
| api / worker / bff / ui-v2 | deploy lại image tag trước đó qua pipeline (hoặc `kubectl -n agentos rollout undo deploy/<tên>`). Migration chỉ THÊM bảng/cột (idempotent), bản cũ chạy được trên schema mới. |
| Lịch `kb-lifecycle-daily` | worker bản cũ không tạo lại lịch nhưng lịch cũ vẫn còn: xoá bằng `temporal schedule delete --schedule-id kb-lifecycle-daily` (hoặc `get_schedule_handle(...).delete()` như lệnh kiểm ở A3). |
| Group Keycloak (B1) | script không xoá; quản trị Keycloak gỡ user khỏi group `/kb/...` trong admin console nếu cần. Group thừa không ảnh hưởng bản cũ. |
| `kb_reset` (B2) | **không hoàn tác được** (xoá cứng theo quyết định B). Chỉ chạy B2 sau khi A1–A4 đã xong và quyết định đi tiếp. Nếu cần dữ liệu cũ: khôi phục từ bản backup Postgres + MinIO trước thời điểm chạy. |
