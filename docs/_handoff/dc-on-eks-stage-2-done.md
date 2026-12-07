# dc-on-eks — stage 2 (T-4, T-5, T-6, T-7) và báo cáo so với pilot trên Mac

Spec `docs/specs/dc-on-eks.html` · issue #2568 (Refs #1983) · nhánh `feat/2568-dc-on-eks` · 2026-11-30.
Kit `origin/ci` @ 72f91de9 (dc 4.0.0) · AgentOS `origin/ci` @ 34c77eae.

## Điều đã đổi so với stage 1

Từ 2026-11-11 kit mang cả lớp chạy trên cụm vào `cluster/` (kit#434): image, entrypoint, probe, khuôn Job, lệnh chạy
một issue (`cluster.launch`), chạy lô (`cluster.batch`) và luồng Jira theo lịch (`cluster.flowcron`). Launcher của repo
này (`scripts/dc/run-eks.sh`, `scripts/lib/dc-eks.sh`, `infra/docker/dc.Dockerfile`) không còn dùng; giữ lại để tra
cứu, đầu mỗi file có ghi chú.

AgentOS chạy dc bằng CronJob `dc-flow-agentos-5b72ba` (ns `dc-kit`, 5 phút một lần, từ 2026-11-23): ticket Jira project
AG gắn nhãn `dc` → kế hoạch → issue GitLab → Job pha 2 → MR. Mọi agent chạy backend `kiro` (`DC_BACKEND_LOCK=kiro`).
Cấu hình đang chạy: ConfigMap `dc-flow-agentos-5b72ba-config` (không chứa bí mật). Sáu CronJob dc trong `dc-kit`
(AgentOS, LAB x2, Pharmacy x3) dùng chung các Secret `dc-gitlab`, `dc-claude`, `dc-kiro`, `dc-jira`, `dc-context`.

## Task

| Task | Kết quả |
|---|---|
| T-4 nhiều Job song song | Kit làm thay: `cluster.batch --max-parallel`, CronJob của luồng Jira. Lượt 2026-11-10 21:39–22:03 (tên nhánh) ra 6 MR !416–!421, đều đã merge. |
| T-5 Postgres + pytest trong lệnh kiểm | Bước 4 của `check.sh` (xem dưới), đo trong lab. Chưa bật trên CronJob: ba chỗ thiếu ở dưới. |
| T-6 báo cáo | File này. |
| T-7 backend kiro trên EKS | CronJob khoá `kiro` từ 2026-11-23; `.dc.toml` đổi sang `backend = "kiro"`, `budget_credits = 150` (bằng kit). |

## T-5: bước pytest của lệnh kiểm

- Chạy khi lượt có Postgres: `DC_SERVICE_DIR` do sidecar của kit (kit#445) đặt, socket unix ở
  `$DC_SERVICE_DIR/postgres`, không TCP. Không có biến ⇒ bỏ qua như trước. Có biến mà thiếu socket, thiếu gói
  pytest/psycopg/xdist, hay không tạo được DB ⇒ thoát 2 (lỗi hạ tầng, dc không giao cho agent sửa).
- File chạy (`checklib.py pytest-related`): mọi `test_*.py` bị đổi (dưới `services/` và `scripts/ci/tests/`) + mọi file
  trong `services/tests` nhắc tên module bị đổi (`services.runtime.store`, `from services.runtime import store`). Nhiều
  hơn `DC_PYTEST_MAX_FILES` thì chỉ chạy file test bị đổi và in một dòng ghi chú.
- Chỉ test đỏ ở đây mà không đỏ trên merge-base mới chặn: có test đỏ thì chạy lại đúng các file đó trên cây merge-base
  (`git archive`), so danh sách `class::test` từ junit, như vitest.
- DB: `AGENTOPS_TEST_PG_URL=postgresql://postgres@/dc_check_<ngẫu nhiên>` + `PGHOST=<thư mục socket>`. Không đặt
  `host=` trong chuỗi kết nối: `_pg_admin.swap_db` thay MỌI đoạn `/<tên>` cuối chuỗi, kể cả đường socket. Harness tự tạo
  DB mẫu + DB theo worker (`agentos_flip_*`) và giữ lại giữa các lượt kiểm của cùng một pod, nên migration chạy một lần
  mỗi cây; sidecar chết theo pod.

### Ngưỡng file liên quan

Đo trên `ci` @ 34c77eae: 2.008 module dưới `services/`, 1.974 file test. Theo 5.458 lần sửa module từ 2026-06-01:

| Ngưỡng | Lần sửa chạy đủ test liên quan |
|---|---|
| 10 | 74,6% |
| 20 | 86,8% |
| 30 | 92,1% |
| 50 | 95,0% |
| 80 | 96,6% |

Module hay sửa có nhiều test nhất: `migrations/__init__.py` 136 file, `store.py` 88, `tools/mcp_client_hub.py` 83,
`workflow.py` 57.

### Đo trong lab (Docker Desktop, 2026-11-30)

Không chạy được trên cụm từ máy Windows (kit không import trên Windows), nên lab dựng lại đúng điều kiện của Job:
container image `agentos-test:dc-dev-b8ef9dfa20ae-dirty-1795754051` (image dc cũ của `run-eks.sh`, có gói bộ test),
`--network none`, 2 CPU, 6 GiB; Postgres 17 chạy riêng, chỉ socket unix gắn vào `/work/svc/postgres`, xác thực trust;
repo = clone của `origin/ci` 34c77eae + file dc của nhánh; `DC_PYTEST_MAX_FILES=50`. Script lab nằm ngoài repo.

| Ca | Kết quả | Giây (cả lệnh kiểm) |
|---|---|---|
| Test mới: 1 đạt, 1 đỏ | RED, nêu đúng `services.tests.test_zz_dc_lab::test_fails_on_purpose` | 41 |
| Test mới: 1 đạt | GREEN | 37 |
| Sửa 1 dòng chú thích `services/api/routes_approvals.py` | 15 file, 418 passed trong 79 s, GREEN | 102 |
| Sửa 1 dòng chú thích `services/runtime/workforce_seed/loader.py` | 34 file, 795 test trong 163 s, 15 đỏ, cả 15 đỏ sẵn trên merge-base (lượt chạy lại 2 phút rưỡi) ⇒ GREEN | 354 |
| Postgres không có pgvector | migration dừng ở `CREATE EXTENSION vector`; merge-base cũng không khởi động được ⇒ thoát 2 | — |

- Sau mỗi ca chỉ còn DB của harness (`agentos_flip_tmpl_*`, `agentos_flip_*_gw0/gw1/master`); DB `dc_check_*` đã xoá.
- **Postgres của sidecar phải có pgvector** (`intent_gateway` migration gọi `CREATE EXTENSION vector`). Mẫu của kit
  (`docker.io/library/postgres:17`) không đủ; lab dùng `pgvector/pgvector:pg17`. `test-eks` dùng
  `postgresql-pgvector` (Bitnami) trong ECR; kit chạy sidecar theo quy ước image Postgres chính thức (lệnh `postgres`,
  `pg_isready -U postgres`), nên image Bitnami chưa chắc chạy được dưới khuôn sidecar: chưa thử.
- **Ngưỡng giữ 30.** Ở 2 CPU, mỗi file test mất khoảng 5 giây và có test đỏ thì lệnh kiểm chạy lại cùng các file trên
  merge-base, nên thời gian gần gấp đôi. `ci` hiện có test đỏ sẵn trong các vùng hay sửa (15/34 file ở ca 4), nên lượt
  chạy lại xảy ra thường. 30 file ≈ 2,5 phút, ≈ 5 phút khi chạy lại; 50 file ≈ 4 và 8 phút, mỗi lần dc gọi lệnh kiểm
  (sau mỗi task và ở bước accept), để phủ thêm 3% số lần sửa. Đo lại khi chạy trên cụm (Job của AgentOS xin 3 CPU).

### Ba chỗ thiếu trước khi bật trên CronJob (#2584)

1. **Kit**: `cluster.flowcron` chưa truyền image service xuống Job pha 2 (`_namespace_args` không có `service_image`,
   `[cluster]` không có khoá service). Khai `services = ["postgres"]` trong `.dc.toml` bây giờ thì mọi Job pha 2 dừng
   `SidecarError`. `cluster.launch` / `cluster.batch` thì đã cho sidecar (`--service-image postgres=<ref>@sha256:…`).
2. **Image Job**: image của CronJob (`agentos-kit-2f13584981e1-2ae5f5-75ce7c`) dựng trên nền mặc định của kit
   `python:3.12-slim` (nhãn `dc.base-image`): không có `psycopg`, `pytest`, `pytest-xdist` hay gói nào của
   `services/requirements.txt`. Bước 4 trên image đó thoát 2. Cần một image nền dự án có các gói của bộ test (như
   `infra/docker/test.Dockerfile`) và các thứ kit đòi ở image nền (Debian, `bubblewrap`, `glab`, Python ≥ 3.11); người
   vận hành đặt nó vào `[cluster] base_image`. Toolchain Rust của `contracts/` (`cargo` + `cargo-typify` 0.8.0) cũng
   đi vào image đó.
3. **Image sidecar Postgres** phải có pgvector (đo ở lab) và chạy được dưới khuôn sidecar của kit.

## T-6: so với pilot trên Mac

Pilot trên Mac (2026-11-10, kit 74fa4b9, backend claude, `docs/_handoff/dc-pilot-report.html`): 5/5 issue ra MR, 5/5
merge, 1.615 giây máy chạy, 11,26 USD (2,25 USD mỗi MR), 1/5 MR phải sửa thêm, cổng chặn nhầm 0.

| | Pilot trên Mac (11-10) | dev EKS, launcher của repo (11-10) | dev EKS, lớp cluster của kit (11-11 → 11-30) |
|---|---|---|---|
| Backend | claude | claude | kiro (CronJob), claude/kiro (chạy tay) |
| MR | 5 (!392–!396), 5 merge | !414 (#631, 6 lượt, 8,44 USD, 1 lượt ra MR); !416–!421, 6 merge | !549 merge, !558 đóng; luồng Jira: !664, !666, !668, !669 merge, !667 đóng, !748 merge vào `dc/AG-12` (nhánh chưa vào `ci`) |
| Nhận xét của người trên MR | 0 | 0 | 1 (!667, MR đóng) |
| Mở → merge | 5–39 phút | 0–12 phút | 6–12 phút |
| Chi phí | 11,26 USD | !414: 1,69 USD lượt đạt; !416–!421: không có trong repo | không có trong repo (sổ của kit trên PVC của CronJob) |
| pytest của MR | người vận hành chạy `test-eks` tay | như Mac | như Mac (bước 4 chưa bật, xem T-5) |

Số lấy từ GitLab (MR, nhánh, nhận xét không phải system note và không bắt đầu bằng `[dc-pilot]`). Chi phí của các lượt
trên cụm nằm trong sổ của kit (`python3 -m cluster.flowcron --config <dc-project.toml> exec -- report --all`, cần clone kit
trên Linux) và sổ đo của người vận hành; chưa đối chiếu ở đây.

Điều rút ra:
- Việc chạy trên cụm đã thành của kit; phần riêng của AgentOS chỉ còn `.dc.toml`, `check.sh` và image nền dự án.
- Bước kiểm thật cho Python (pytest cần Postgres) vẫn là việc tay sau MR, như ở pilot: ba chỗ thiếu ở T-5 (#2584).
- MR của luồng Jira đi qua nhánh `dc/AG-<n>`; `dc/AG-12` có !748 merge nhưng nhánh chưa vào `ci`.

## Khi nào coi là triển khai xong (B 2026-11-30)

dc đã chạy thật cho AgentOS (CronJob từ 2026-11-23, AG-1 và AG-6 đã vào `ci`) nhưng chưa coi là triển khai xong. Bốn
điều kiện, đều chưa đạt lúc viết:

1. Team AgentOS có ít nhất một người vận hành ngoài KhoiPD (hôm nay: một người vận hành, commit dc mang tên KhoiPD,
   `dc-project.toml` chỉ có trên máy anh ấy).
2. Trần chi phí theo ngày do team lead duyệt và đã áp lên CronJob (ConfigMap 2026-11-27: `day_usd` và `day_credits`
   của AgentOS = không giới hạn; LAB và Pharmacy để 40 USD / 300 credit).
3. Bước pytest chạy được trên CronJob (#2584).
4. Một đợt chạy đo được tỷ lệ MR merge và chi phí mỗi MR, so với pilot trên Mac (2,25 USD mỗi MR).

## Còn lại

- #2584 (`kind::tech-debt`, chưa ai nhận): ba chỗ thiếu của T-5 — image nền dự án cho Job dc (gói bộ test + Rust,
  người vận hành đặt `[cluster] base_image`), sidecar Postgres có pgvector, kit truyền image service ở flowcron (không
  mở issue kit, B 2026-11-30) — rồi khai `services = ["postgres"]` trong `.dc.toml`.
- Đối chiếu chi phí từ sổ của kit; `dc/AG-12` vào `ci`.
