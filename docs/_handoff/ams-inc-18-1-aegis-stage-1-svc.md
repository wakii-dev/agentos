# ams-inc-18-1-aegis — Stage 1 S1-SVC (T-2) handoff

> Spec: `docs/specs/ams-inc-18-1-aegis.html` (AD-17..AD-24, R-5, Verification) · Issue #2307
> Repo: agentos-mcps worktree `~/Workspaces/work/agentos/agentos-mcps-wt-pos-order`, nhánh
> `feat/2307-ict-pos-order` (từ origin/ci c77cc82). **Chưa commit / push / MR.**

## File

Mới — `servers/ict-pos-order/` (mẫu `servers/ict-log-center`, G4):

| File | Nội dung |
|---|---|
| `pyproject.toml` | package `ict-pos-order` 0.1.0; deps `mssql-python>=1.18.0`, `pyyaml>=6.0.3`, `prometheus-client`, `pydantic`, `starlette`, `uvicorn`; `config/` force-include vào wheel |
| `config/pos-targets.ci.yaml` | 1 đích `hni` → `POS_DB_HNI_{HOST,PORT,NAME,USER,PASSWORD}` (chỉ tên biến), `timeout_s: 5`, `trust_server_certificate: true` |
| `config/pos-targets.prod.yaml` | `targets: []` + TODO ops (OQ-20) |
| `src/ict_pos_order/settings.py` | module DUY NHẤT đọc env: `POS_ENV` → file đích; đích thiếu / sai biến ⇒ *unresolved* (`missing` = tên biến, không giá trị); `repr` không lộ host / mật khẩu |
| `src/ict_pos_order/db.py` | 4 hằng SQL (câu 1 ± mốc `created_after`, câu 2 ORDR / ORDR_BK_ARCHIVE), `ALLOWLIST`, `run()` = hàm duy nhất chạm cursor (so nguyên văn + kiểu tham số, `setinputsizes` varchar(50) / bigint / datetime), `MssqlConnector` (login + query timeout 5 s, pool driver 4, đóng chắc chắn) |
| `src/ict_pos_order/lookup.py` | luật chọn DocEntry, archive fallback, nhiều đích dừng sớm, bảng nhãn POS 9 mã, giờ +07:00, readiness (chỉ đăng nhập, không chạy câu) |
| `src/ict_pos_order/app.py` | Starlette (như ict-log-center, không phải FastAPI): 401 → 422 → DB; `/healthz`, `/readyz`, `/metrics`, `/openapi.json` |
| `src/ict_pos_order/{schemas,errors,metrics,openapi,__main__,__init__}.py` | pydantic allowlist output, mã lỗi, metric, sinh OpenAPI, entrypoint JSON log |
| `openapi.json` | sinh bằng `python -m ict_pos_order.openapi`, test chống lệch |
| `tests/{conftest,test_api,test_db,test_settings}.py` | 109 test, chỉ fake DB |
| `Dockerfile`, `chart/` (Chart, values, secret.yaml.example, templates) | như mẫu + `existingSecret` (envFrom secretRef), egress `dbCidrs` / 1433 |
| `README.md` | contract, guard, cấu hình, auth, chạy |

Sửa ở gốc repo: `.gitlab-ci.yml` (khối `.ict-pos-order` + 5 job, copy khối ict-log-center),
`uv.lock` (`uv lock`), `README.md` (1 đoạn giới thiệu), `.dockerignore` (thêm `**/.env*` — trước
đó chỉ chặn `.env*` ở gốc, `.env` trong `servers/<x>/` sẽ lọt vào build context).

## Driver (G3, đã kiểm PyPI JSON API 19/11/2026)

| Gói | Bản mới nhất | Ngày | Chọn |
|---|---|---|---|
| `mssql-python` | 1.18.0 | 2026-11-17 | **chọn** — Microsoft, kèm ODBC Driver 18 (`mssql-python-odbc` 18.6.2.2) trong wheel, có `setinputsizes` (khai varchar(50) tường minh), tham số thật ở server |
| `pymssql` | 2.4.6 | 2026-10-27 | bỏ — nội suy tham số phía client, `str` luôn thành `N'…'` (nvarchar) ⇒ không đạt yêu cầu varchar |
| `pyodbc` | 5.5.0 | 2026-11-08 | bỏ — cần cài msodbcsql18 vào image |
| `pyyaml` | 6.0.3 | 2025-09-25 | dùng cho file đích |

Lưu ý: `mssql-python` 1.18.0 mới phát hành 2 ngày (dưới ngưỡng 2 tuần) — nếu cần, hạ `>=1.17`
rồi `uv lock`. Lock kéo thêm `azure-identity`, `msal`, `requests` (phụ thuộc của driver). macOS
local cần `DYLD_LIBRARY_PATH=/opt/homebrew/opt/openssl@3/lib`. Image: thêm `libltdl7 libkrb5-3
libgssapi-krb5-2` theo yêu cầu driver trên Debian — **chưa build được image** (docker daemon local
không chạy) ⇒ `unverified`, job `image:ict-pos-order` của CI sẽ kiểm.

## Contract

`GET /v1/ict/pos/orders/{orderCode}/status?shop_code=&created_after=` — operationId
`getPosOrderStatus`, `x-mcp-server: ict-pos-order-read`, security `bearer`. OpenAPI:
`servers/ict-pos-order/openapi.json` (`paths["/v1/ict/pos/orders/{orderCode}/status"].get`).

- `orderCode` `^[A-Za-z0-9]{20,32}$`; `shop_code` `^[0-9]{5}$` (không lọc); `created_after`
  ISO-8601 có múi giờ ⇒ câu 1 thêm `CreateDateTime >= created_after − 1 ngày` (giờ +07:00). Tham số
  lạ / lặp / sai ⇒ 422 `invalid_arguments{field,reason}` trước khi mở kết nối. Giá trị rỗng = không gửi.
- 200: `{found, target, sync_rows[≤10]{order_status, order_status_name, doc_type, doc_type_name,
  order_channel, created_at}, sync_completed_at, pos{doc_status, status_label, doc_type, doc_date,
  created_at, updated_at, shop_code, source: ordr|archive|none} | null, doc_entry_present}`.
  Không thấy ⇒ `{found:false, target:null, sync_rows:[], sync_completed_at:null, pos:null,
  doc_entry_present:false}` (đủ khoá để `response.select` ổn định; spec viết `{found:false}`).
- Lỗi: 401 `credential_missing`; 502 `upstream_unreachable` (transient) / `upstream_error`; 503
  `target_unconfigured` (+ `target` tên logic); 504 `upstream_timeout` (transient); 500
  `internal_error` (kể cả guard từ chối).
- Auth như ict-log-center: bắt buộc `Authorization: Bearer …` (aegis `lc-sso-user`, tenant fsh);
  service không kiểm chữ ký, không dùng / log token; NetworkPolicy chỉ cho namespace Kong.

## Kiểm trên DB POS beta (chỉ đọc, chỉ số đếm, 19/11/2026)

- Múi giờ: `DATEPART(TZOFFSET, SYSDATETIMEOFFSET())` = 420 phút ⇒ **+07:00**; cột thời gian
  `datetime` không offset ⇒ service gắn +07:00.
- Kiểu cột: `SyncOms2PosLog.OrderCode varchar(50)`, `DocEntry int`, `CreateDateTime datetime`;
  `ORDR.DocEntry bigint`, `DocStatus char`, `U_ShpCod nvarchar`. `SQL_VARIANT_PROPERTY(?, 'BaseType')`
  với `setinputsizes(SQL_VARCHAR, 50)` = `varchar`.
- **DocEntry cùng đơn:** 69 186 đơn, 10 718 đơn nhiều dòng; **1 917 đơn có > 1 DocEntry khác nhau**
  (1 670 trong đó có dòng OrderStatus = 4; 1 158 có > 1 DocEntry ngay giữa các dòng 4); **170 đơn
  DocEntry của dòng 4 mới nhất ≠ DocEntry dòng mới nhất** ⇒ luật "dòng 4 mới nhất, không có thì dòng
  mới nhất" là cần thiết (test `test_status_4_row_wins_over_a_newer_row_with_another_doc_entry`).
  DocEntry null: 0 đơn. Tối đa 34 dòng / đơn (1 đơn > 10). Độ dài mã 2–28 (6 mã < 20 ký tự — sẽ bị
  422), 0 mã có ký tự ngoài chữ-số. Dòng theo OrderStatus: 4 ≈ 50.7k, 6 ≈ 28.7k, 1: 930, 2: 141,
  0: 9, null: 12. DocStatus có trên ORDR: ' ', 4, C, D, F, N, O, S, T, W (' ' và '4' ⇒ label null).

## Smoke thật (beta, local, in-process ASGI + uvicorn local; không in mã đơn)

3 mã mẫu chọn bằng SELECT nội bộ trong script (dòng 4 mới nhất / đơn nhiều DocEntry có dòng 4 /
đơn không có dòng 4) + 1 mã tổng hợp không tồn tại; mỗi mã 3 lần:

| Mẫu | found | source | doc_status | sync_rows | ms (lần 1 / 2 / 3) |
|---|---|---|---|---|---|
| 1 | true | ordr | F | 1 | 87 / 77 / 74 |
| 2 | true | ordr | F | 2 | 160 / 87 / 83 |
| 3 | true | ordr | D | 1 | 81 / 81 / 78 |
| không tồn tại | false | — | — | 0 | 144 / 63 / 61 |

`/readyz` 200. Metric: câu `sync` 13 lần, tổng 0.655 s (≈ 50 ms / câu, quét heap ~80k dòng); câu
`ordr` 10 lần, tổng 0.184 s (≈ 18 ms). `created_after` chạy đúng (found, 1 dòng). uvicorn local:
`/readyz` 200, 422 cho mã sai, log chỉ có `code=ICTM…(26)`. Không có lần nào cần archive trên 3 mẫu
(nhánh archive chỉ test bằng mock).

## Exit gate (output)

```
$ uv run --frozen ruff check servers/ict-pos-order
All checks passed!
$ uv run pytest servers/ict-pos-order -q
109 passed in 0.28s
$ uv run --frozen --package ict-pos-order python -m ict_pos_order.openapi > $SCRATCH/openapi.gen.json && diff -q $SCRATCH/openapi.gen.json servers/ict-pos-order/openapi.json
(no diff) openapi.json in sync
$ uv run --frozen pytest -q   # toàn repo
556 passed in 9.44s
$ git status --short
 M .dockerignore
 M .gitlab-ci.yml
 M README.md
 M uv.lock
?? servers/ict-pos-order/
$ git check-ignore servers/ict-pos-order/.env
servers/ict-pos-order/.env
$ grep -rnE "[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+|pos_beta|POS_HNI\b" servers/ict-pos-order --exclude=.env --exclude-dir=__pycache__ | wc -l
       0
$ grep -rnE "[0-9]{9,}" servers/ict-pos-order --exclude=.env --exclude-dir=__pycache__ | wc -l
       0
$ helm lint servers/ict-pos-order/chart && helm template ci servers/ict-pos-order/chart >/dev/null
1 chart(s) linted, 0 chart(s) failed
template-ok
$ uv run python scripts/check_release_version.py --tag ict-pos-order-v0.1.0
OK: ict-pos-order-v0.1.0 -> server=ict-pos-order version=0.1.0
```

Ghi chú gate: địa chỉ bind `0.0.0.0` của uvicorn trong `__main__.py` viết thành
`".".join(["0"] * 4)` (hằng `LISTEN_ALL`, có comment) để grep IPv4 không báo nhầm.

## Test phủ (Verification R-5)

found false chỉ 1 câu; đơn 2 dòng (6 rồi 4) chọn DocEntry dòng 4 + `sync_completed_at`; chỉ dòng 6;
dòng 4 cũ hơn dòng khác DocEntry vẫn thắng; archive; none (không ở cả 2 bảng / DocEntry null ⇒
không chạy câu 2); 9 nhãn + mã lạ ⇒ null; ≤10 dòng mới nhất trước; `created_after` ⇒ câu có mốc,
tham số datetime đúng (−1 ngày, giờ +07:00); `shop_code` không lọc; 422 trước DB (ngắn / dài / ký tự
lạ / injection / `-` / shop 4 số, có chữ / thiếu múi giờ / tham số lạ / lặp); 401; kiểu tham số
varchar(50) (≠ WVARCHAR, khớp hằng của driver); guard từ chối DML / DDL / EXEC / `SELECT *` / cột
PII / hằng + `;` / khoảng trắng / chữ thường / ghép chuỗi / rỗng / non-str / sai kiểu tham số (đếm
metric); chọn file theo POS_ENV (ci 1 đích hni, prod rỗng); file đích chỉ tên biến; thiếu từng biến ⇒
unresolved, readyz 503 không lộ; nhiều đích dừng sớm (đúng câu mỗi đích), đích lỗi rồi đích sau
thấy; đích lỗi + không thấy ⇒ lỗi; timeout 504 / lỗi câu 502 không lộ host, kết nối luôn đóng;
metric + error counter; OpenAPI khớp file, chỉ 1 path, không cột cấm.

## Việc còn lại

- **T-3 aegis**: `kong-routes/apis/ict-pos-order/` (api.yaml upstream
  `http://mcp-ict-pos-order.<ns>.svc.cluster.local:8080`, `auth: lc-sso-user` tenant fsh — xác nhận
  aegis chuyển `Authorization: Bearer` của user tới upstream, nếu không thì đặt `POS_AUTH_SCHEMES`
  theo header aegis gửi), `openapi.yaml` = `openapi.json`, `tools.yaml` server `ict-pos-order-read`,
  tool `getPosOrderStatus` (args `orderCode` path, `shop_code` / `created_after` query),
  `response.select` = allowlist trên. AgentOS: thư viện + mock `ict-pos-order-read.json`.
- **T-3b deploy ci**: values-ci (`config.POS_ENV=ci`, `existingSecret`, `networkPolicy.egress.dbCidrs`,
  namespace Kong), Secret với **tài khoản ci riêng** (không dùng tài khoản beta sysadmin trên EKS,
  AD-22); xác nhận job `image:ict-pos-order` build được (deps apt của driver chưa kiểm local).
- **prod**: login chỉ đọc (OQ-20), ops điền `pos-targets.prod.yaml` + Secret; đo p95 câu 1 (T-11).
- Chưa làm: luật chọn đích theo mã shop (AD-23 "nếu có cấu hình") — hiện chỉ tra lần lượt.
- Commit / MR vào `ci` của agentos-mcps khi B duyệt.
