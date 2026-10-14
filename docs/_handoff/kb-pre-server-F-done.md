# kb-pre-server — Stage F done (three infra debts from the alpha review)

> Nhánh `feat/khoipd-kb-policy-chatbot` · 2026-10-13 · phạm vi: **TD-0344 · TD-0345 · TD-0348**
> **KHÔNG commit, KHÔNG deploy, KHÔNG sửa `docs/techdebt/TECHDEBT.md`** (đúng đề bài). Các dòng ledger cần ghi nằm ở §5 để orchestrator áp.
> Nguồn: `docs/_handoff/kb-alpha-release-review.md` §1 (3 finding P2/P3) · rules §5, §6.3, §6.4, §13.

## 0. Tóm tắt

| TD | Tầng sửa | Kết quả |
|---|---|---|
| **TD-0344** | `services/runtime/cache.py` (gateway) + `services/api/sse_bus_redis.py` | SSE bus lấy **cả hai** client từ MỘT factory; thêm `make_async_pubsub_client()` Sentinel-aware, dedicated connection. Ngữ nghĩa `SSE_BUS_MODE` giữ **nguyên** (`redis`=fail loud khi start · `auto`/`memory`=degrade). |
| **TD-0345** | `infra/k8s/local/pgbouncer.yaml` (đúng tầng nuốt tham số) | PgBouncer **track** 2 GUC trong `options` thay vì nuốt im lặng. **Không** đổi giá trị timeout, **không** đổi code app. |
| **TD-0348** | `services/requirements.txt` | `redis>=5.0` → **`redis==8.1.0`** (bằng version pod đang chạy); đã cài vào `.venv` để test chạy client thật. |

Files changed (đúng FILES TO WRITE, không hơn):
```
services/runtime/cache.py                           +79   (async pub/sub builder)
services/api/sse_bus_redis.py                       103 ±  (bỏ đường dial thứ 2)
infra/k8s/local/pgbouncer.yaml                      +37/-5
services/requirements.txt                           +12/-2
services/tests/test_cache.py                        +145  (TestAsyncPubSubBuilder + async fakes)
services/tests/test_sse_bus_factory.py              NEW   268 LOC
services/tests/test_pgbouncer_session_timeouts.py   NEW   133 LOC
```
**KHÔNG** chạm `db_pool.py` / `db_scaling.py`: bản sửa timeout không thuộc tầng app (lý do ở §2). `db_pool.py` đang đúng ceiling **500/500** nên mọi dòng thêm vào đó sẽ phá budget §6.2 — thêm một lý do để fix đứng đúng tầng.

---

## 1. TD-0344 — SSE bus phải lấy Redis từ MỘT factory

### Root cause
`sse_bus_redis.py` tự dial Redis ở **2 chỗ**: `_publish_client()` gọi `redis.from_url(...)` và `start()` gọi `redis.asyncio.from_url(...)`. Đây là **đường kết nối thứ hai** song song với `services/runtime/cache.py` (§6.4 một gateway/factory cho mỗi client ngoài; §13.1.3 không mở đường thứ hai). Hệ quả thực tế không chỉ là trùng code:

1. **Không Sentinel-aware.** `from_url` ghim đúng một host. Khi `settings.redis_sentinels` được bật (R-11), mọi tier khác đi qua `Sentinel(...).master_for(...)` nên failover được follow; riêng fan-out cross-pod ghim node cũ → **im lặng mất fan-out** trong khi pod vẫn chạy và vẫn đếm `published_total{redis}`.
2. **Hand-roll lại cơ chế đã có.** `_PUBLISH_RETRY_COOLDOWN_S = 30.0` + `_pub_last_attempt` là bản sao của `cache._RETRY_AFTER_S = 30.0` + `_failed_at`; `resolve_url()` là bản sao của `cache._purpose_url(PURPOSE_PUBSUB)`.
3. **Cache client vĩnh viễn trên `self._pub`** nên kể cả sau khi gateway re-dial (hết cooldown / đổi master) bus vẫn giữ handle cũ.

### Fix
**Gateway (`cache.py`)** — thêm `make_async_pubsub_client()`, cùng `_purpose_url` / `_sentinel_hosts` / `_sentinel_master_name` / `_db_from_url` / `_conn_kwargs` / `_count_error` như các purpose khác. Hai quyết định có chủ ý, đã ghi docstring:

* **Dedicated connection.** `client.pubsub()` **rút một connection ra khỏi pool và giữ** suốt subscription (`asyncio.client.PubSub` sở hữu `self.connection` — đọc trong source 8.1.0 đã cài), nên subscriber không được dùng chung client command đang bị caller khác gọi song song. Đây đúng yêu cầu đề bài.
* **KHÔNG memoize** (khác 3 purpose sync): async client gắn với event loop tạo ra nó; một singleton process-wide sẽ có lúc trả về client có pool thuộc loop đã đóng. Caller sở hữu và `aclose()`. Factory vẫn là nơi DUY NHẤT biết cách tới Redis — nó *build*, chỉ không *nhớ*.

**Bus (`sse_bus_redis.py`)** — xoá cả hai chỗ dial + `resolve_url()` + `_PUBLISH_RETRY_COOLDOWN_S` + `_pub_last_attempt`:
* publish → `cache.get_pubsub_client()` (singleton sync, đã có cooldown + Sentinel), **không** cache lên `self` để lần publish sau nhận được client đã re-resolve.
* listener → `await cache.make_async_pubsub_client()`.
* `stop()` chỉ đóng async client (của riêng transport); **không** đóng client publish — đó là singleton của gateway, đóng ở đây sẽ rút chân mọi caller pub/sub khác trong pod.

**Ngữ nghĩa `SSE_BUS_MODE` giữ nguyên tuyệt đối.** Gateway là **fail-safe** (trả `None`, không raise), nên phần "ồn ào theo mode" vẫn nằm nguyên trong `_degrade()`: `redis` → `SSEBusRedisUnavailable` (fail loud lúc `start_redis_bridge`, tức lúc pod khởi động) · `auto` → `False` + `fallback_total{auto}` · `memory` → không hỏi gateway một lần nào. Publish vẫn best-effort ở **mọi** mode (local đã deliver xong).

### Context7 / bằng chứng
* Context7 `/redis/redis-py` — `redis.asyncio.sentinel.Sentinel([...]).master_for("mymaster")`: *"Sentinel client will detect failover and reconnect Redis clients automatically."* Đúng API đang dùng.
* Context7 `/redis/redis-py` — pub/sub asyncio hiện hành: `async with r.pubsub() as pubsub: await pubsub.subscribe(...)` + reader coroutine. Vòng `listen()` hiện tại của bus khớp API 8.x ⇒ **không restructure** (ngoài scope, và sẽ phá fake `FakePubSub.listen` của test multipod).
* Xác nhận trên **source 8.1.0 đã cài** (không tin trí nhớ): `asyncio/sentinel.py::Sentinel.master_for(service_name, redis_class=Redis, connection_pool_class=SentinelConnectionPool, **kwargs)` → kwargs merge vào connection pool, nên `_conn_kwargs()` truyền được nguyên vẹn; `Redis.from_url` / `aclose` / `pubsub` / `PubSub.psubscribe|listen|aclose` đều tồn tại.
* **Phát hiện quan trọng (nối sang TD-0348).** `_conn_kwargs()` có `socket_timeout=2.0`; với listener blocking điều này **chỉ an toàn trên 8.x**:
  `asyncio/client.py::PubSub.parse_response` → `read_timeout = math.inf if block else timeout`; `asyncio/connection.py::read_response` → `if timeout == math.inf: read_timeout = None else: read_timeout = timeout if timeout is not None else self.socket_timeout`.
  Tức 8.1.0 chặn **vô hạn** đúng ý; bản cũ truyền `timeout=None` nên **rơi về `socket_timeout`** ⇒ listener rảnh sẽ raise mỗi 2 s và churn reconnect. Đã ghi chú ngay trong docstring `make_async_pubsub_client` + comment pin ở requirements.

### Tests
`services/tests/test_sse_bus_factory.py` (**8 test, mới**) + `TestAsyncPubSubBuilder` trong `test_cache.py` (**6 test, mới**):

| Nhóm | Pin điều gì |
|---|---|
| publish | envelope hạ cánh trên client **gateway** trả về (channel R-17 không đổi) · gateway được hỏi lại **mỗi** publish (không cache ⇒ failover được nhận) · gateway `None` ⇒ không mirror, đếm `memory`, local publish vẫn trả event id |
| listener | `start()` psubscribe `sse:v1:*` trên client gateway, `pubsub_calls == 1` (dedicated) · `stop()` đóng async client nhưng **không** đóng client publish dùng chung |
| mode | `redis` + gateway `None` ⇒ raise `SSEBusRedisUnavailable` + `fallback_total{redis}` · `auto` ⇒ `False`, không raise · `memory` ⇒ gateway bị patch thành raise `AssertionError`, test xanh ⇒ **chưa từng được gọi** |
| gateway | dùng `redis_pubsub_url` (không phải `REDIS_URL`) + fallback `REDIS_URL` · **Sentinel `master_for` với `db` lấy từ path URL** (chính lỗ hổng TD-0344) · mỗi lần gọi là client mới · ping lỗi ⇒ `None` + `agentops_redis_errors_total{purpose="pubsub"}` +1 · chưa cấu hình ⇒ `None` **không** tăng metric (đó là lựa chọn deploy, không phải lỗi) |

**Đỏ-khi-gỡ (đã chạy thật):** revert 2 chỗ dial về `redis.from_url` / `redis.asyncio.from_url` ⇒ `4 failed, 4 passed`. Phục hồi ⇒ xanh.
**Không hồi quy:** `test_sse_bus_redis_fanout.py` (8) + `test_sse_bus_multipod.py` (4) + mới (8) = **20 passed**.

---

## 2. TD-0345 — PgBouncer nuốt im lặng timeout phiên

### Root cause
App build GUC ở **một chỗ** (`db_pool.session_options()` → `-c idle_in_transaction_session_timeout=… -c statement_timeout=…`) và gắn vào libpq `options` cho **cả** đường pool lẫn direct-connect. PgBouncer **chỉ** áp các tham số bên trong `options` mà nó **TRACK**; thứ chỉ xuất hiện trong `ignore_startup_parameters` thì được nhận rồi **bỏ**. Config cũ chỉ có `ignore_startup_parameters = extra_float_digits,options,search_path` ⇒ sau pooler, app tin là đã dựng guard mà guard **không bao giờ tới Postgres**, và **không có gì fail** — đúng dạng silent-wrong (§0 invariant 4).

Không phải rủi ro lý thuyết: `statement_timeout` mặc định `0` (tắt, opt-in) ⇒ operator bật `AGENTOPS_DB_STATEMENT_TIMEOUT_MS` sẽ nhận **con số không** khi đi qua pooler. (`idle_in_transaction` hôm nay còn được đỡ bởi `ALTER ROLE` trong `install-data-ha.sh:78`, nhưng đó là sàn server-side, không phải giá trị app.)

### Vì sao fix ở PgBouncer, KHÔNG phải `SET` ở app
`pool_mode = transaction` (đã verify trong ini). Trong transaction pooling mỗi transaction có thể rơi vào **server connection khác**, nên:
* `SET` mức session ở app → chỉ guard đúng backend tình cờ phục vụ nó; PgBouncer cũng **không** chạy `server_reset_query` ở chế độ này nên state lệch còn dính lại.
* `psycopg_pool` `configure` callback → chạy một lần trên **client→PgBouncer** connection, trong khi PgBouncer remap sang server connection khác mỗi transaction ⇒ vô ích cho GUC phiên.
* `SET LOCAL` mỗi transaction → an toàn nhưng phải chèn vào **mọi** transaction của mọi caller: một round-trip thêm cho mỗi lần dùng DB và một đường thứ hai cạnh `session_options()`.
* `ALTER ROLE … SET` → đúng kỹ thuật nhưng nằm trong `install-data-ha.sh` (**ngoài** FILES TO WRITE) và **nhân đôi giá trị** vào infra: operator đổi env thì đường pooler lặng lẽ giữ số cũ ⇒ tạo lại silent-wrong ở chỗ mới.

### Fix (chỉ `infra/k8s/local/pgbouncer.yaml`)
```ini
track_extra_parameters = idle_in_transaction_session_timeout,statement_timeout
ignore_startup_parameters = extra_float_digits,options,search_path   ; giữ nguyên
```
* **Giá trị vẫn do app sở hữu** (`config_flags_extra` → `session_options()`): không có con số nào bị chép vào infra, đổi env vẫn có hiệu lực qua pooler. Đúng §6.4/§13.1.3 — vẫn **một** nguồn.
* Giữ `options` trong `ignore_startup_parameters`: điều đó chỉ làm các tham số **unknown** bên trong `options` được bỏ qua (vd `extra_float_digits` không reject connection), tham số đã track vẫn được áp.
* Comment trong ini được viết lại (comment cũ nêu lý do đã sai) + ghi residual.

### Context7 / bằng chứng (docs chính thống, không phải trí nhớ)
* `pgbouncer.org/config.html` → `ignore_startup_parameters`: *"they are handled by the admin and it can ignore them"* ⇒ xác nhận đây là **accept-and-discard**.
* `track_extra_parameters`: *"For a tracked parameter that Postgres does not report (…), PgBouncer only knows the value that a client specified in its startup packet (**or in the `options` startup parameter**). That value is **applied to the server connection whenever the client becomes active**"* — đúng cơ chế cần cho transaction pooling. Cả 2 GUC này **không** phải `GUC_REPORT` nên rơi đúng nhánh này. Docs cũng nói rõ *"it's not possible to include `options` itself in track_extra_parameters, only the parameters contained in options"* (đã có test chặn).
* `pgbouncer.org/changelog.html` 1.20.0: *"Add support for the `options` startup parameter … **This only works for PostgreSQL parameters that PgBouncer tracks through `track_extra_parameters`**"* — và `track_extra_parameters` cũng ra ở 1.20.0. Image đang ghim **`edoburu/pgbouncer:v1.24.1-p1`** (1.24.1 ≥ 1.20.0) ⇒ **có** tính năng này.
* **Residual đã ghi vào ini + §5:** trước PgBouncer **1.26** (upstream PR #1576, merged 2026-09-02), tham số được track mà server không report **không được RESET** cho client sau không khai nó ⇒ giá trị có thể "dính" trên server connection tái dùng. Vô hại ở đây: `agentops` là principal **duy nhất** của pool này (`[databases]` một entry, `stats_users = agentops`) và mọi connection app gửi **cùng** giá trị; thêm nữa `ALTER ROLE` vẫn là sàn. PR đó cũng vá kèm một out-of-bounds write 1 byte null trong `varcache.c` → lý do nên nâng image khi tiện (đề xuất ledger, §5).

### Tests — `services/tests/test_pgbouncer_session_timeouts.py` (6 test, mới)
Đây là **boundary test** (§8.5) giữa producer `session_options()` và consumer ConfigMap — thứ mà test một phía không bắt được:
1. `test_the_app_emits_both_session_timeout_gucs` — chặn tiền đề (nếu builder ngừng emit, so sánh dưới sẽ pass rỗng).
2. `test_pgbouncer_tracks_exactly_the_gucs_the_app_sends` — **đẳng thức hai chiều**: thiếu entry = timeout vô hiệu âm thầm; entry dư = pooler SET thứ app không còn điều khiển.
3. `test_options_is_ignorable_but_never_tracked_itself` — chặn bản "fix" sai theo docs.
4. `test_transaction_pooling_is_the_premise_of_this_fix` — pin `pool_mode = transaction`; đổi sang session pooling thì lựa chọn fix khác đi, phải fail thay vì để lý do mục ruỗng.
5–6. Phía app: DSN qua pooler **vẫn** mang `options` (cả 2 GUC) + `prepare_threshold=None` (T-3); DSN trực tiếp không đổi. Đỏ nếu ai "sửa" TD-0345 bằng cách strip `options` sau pooler.

**Đỏ-khi-gỡ (đã chạy thật):** xoá dòng `track_extra_parameters` ⇒ `1 failed, 5 passed` (chính test #2). Phục hồi ⇒ `6 passed`.
**Không đổi giá trị timeout nào** — `db_pool.py` / `db_scaling.py` / `config_flags_extra.py` không bị chạm; `TestSessionOptionsBuilder` cũ vẫn xanh.

> Chưa verify E2E được trên cluster: manifest này theo thiết kế **không apply trực tiếp** (`install-data-ha.sh` tạo Secret userlist trước), primary cũng **chưa** route qua pooler (TD-0318), và đề bài cấm deploy. Phần verify bằng lệnh là: docs chính thống + version image + boundary test trên manifest đã commit. Khi nào route qua pooler, bước kiểm thật là `SHOW statement_timeout` / `SHOW idle_in_transaction_session_timeout` trên connection đi qua `pgbouncer:6432`.

---

## 3. TD-0348 — pin `redis`

### Root cause
`services/requirements.txt:30` để `redis>=5.0`. Không chỉ là vệ sinh phụ thuộc (§G5): **ngữ nghĩa blocking của `PubSub` đổi trong chính khoảng 5.x→8.x đó**, và SSE bus phụ thuộc đúng hành vi ấy (xem bằng chứng source ở §1). Image build theo range ⇒ một bản rebuild có thể đổi hành vi listener mà không ai sửa gì.

### Fix
`redis==8.1.0` + comment nêu lý do đúng-sai (không phải "pin cho vui") và yêu cầu đọc lại `PubSub.parse_response` trước khi bump.

### Bằng chứng (lệnh thật)
* Pod: `kubectl exec -n ho-agentops deploy/agentops-api -c api -- pip show redis` → **`Version: 8.1.0`**.
* PyPI: `pip index versions redis` → `redis (8.1.0)` ⇒ pin **trùng cả pod lẫn latest**, không kéo lùi.
* `.venv` trước đó **không có** `redis` (`WARNING: Package(s) not found: redis`) ⇒ đã `pip install 'redis==8.1.0'` **chỉ vào `.venv`** → `installed 8.1.0`. Test giờ chạy trên client thật (các test gateway vẫn chủ động inject fake vào `sys.modules` để pin WIRING — docstring `test_cache.py` đã sửa lại cho khớp sự thật mới).

---

## 4. Verify tổng

| Gate | Kết quả |
|---|---|
| Lane đề bài: `pytest services/tests -k 'sse or cache or redis or db_pool or pgbouncer or db_scaling' -q` (PG port-forward 5433) | **491 passed, 2 failed, 5 skipped** (2:07) |
| 2 test đỏ | **đỏ sẵn** — `git worktree add --detach /tmp/wt-F HEAD` rồi chạy đúng 2 test đó ⇒ `2 failed` y nguyên. `test_db_pool…test_zero_leaves_server_default` = **TD-0319**, `test_worker_memory_activation…test_passes_dsn_from_store_to_connect` = **TD-0256**. ⇒ **nhánh không thêm failure mới**. Worktree đã `git worktree remove`. |
| Đỏ-khi-gỡ | TD-0344: 4 failed · TD-0345: 1 failed · phục hồi xanh cả hai |
| `ruff check` 5 file py đã sửa | **All checks passed** |
| Budget §6.2 | `sse_bus_redis.py` 376/500 (**-17**) · `cache.py` 432/500 · test 587/800, 268/800, 133/800 — không file nào mới vượt; `db_pool.py` giữ nguyên 500/500 vì không bị chạm |
| §6.3 env | Không thêm `os.getenv`/`os.environ` ở đâu (test dùng `monkeypatch.setenv`) |
| `secret-scan.sh` 7 file | **BLOCK=0 WARN=0 INFO=2 → CLEAN** (2 INFO là DSN placeholder `u:p@postgres` trong test, whitelisted path) |
| `lint-guardrails.sh` whole-repo | 2 BLOCK **đỏ sẵn** ở file không chạm (`spec_workflow.py`, `intake_from_columns.py`) — khớp báo cáo alpha review |
| Import cycle | `services.api.sse_bus` + `sse_bus_redis` + `services.runtime.cache` import OK; `make_async_pubsub_client` là coroutine function |
| Dangling refs | `resolve_url` / `_PUBLISH_RETRY_COOLDOWN_S` không còn trong `services/**`. Còn **một** lần xuất hiện trong handoff cũ `enterprise-scale-25k-stage-1-E1-bus-done.md:22` (liệt kê API lúc E1 tạo module) — tài liệu lịch sử, **không sửa**. |

Chưa làm (đúng đề bài): không commit · không deploy · không sửa `TECHDEBT.md` · không chạy E2E kind/golden.

---

## 5. TD status lines để orchestrator ghi vào `docs/techdebt/TECHDEBT.md`

```
TD-0344 → Status: Done (stage F — SSE bus lấy cả 2 client từ cache.py: get_pubsub_client +
  make_async_pubsub_client mới, Sentinel-aware + dedicated connection; bỏ redis.from_url /
  redis.asyncio.from_url, bỏ resolve_url + _PUBLISH_RETRY_COOLDOWN_S trùng gateway; SSE_BUS_MODE
  giữ nguyên. Test: test_sse_bus_factory.py 8 mới + test_cache.py::TestAsyncPubSubBuilder 6 mới;
  đỏ-khi-gỡ 4 failed; fanout+multipod+mới = 20 passed. Chưa deploy.)

TD-0345 → Status: Done (stage F — pgbouncer.yaml thêm
  track_extra_parameters=idle_in_transaction_session_timeout,statement_timeout nên 2 GUC trong
  libpq `options` được ÁP vào server connection thay vì nuốt; giá trị vẫn do app sở hữu, không
  đổi số, không sửa db_pool/db_scaling. Bằng chứng: pgbouncer docs track_extra_parameters +
  changelog 1.20.0 ("options chỉ chạy với tham số được track"), image ghim 1.24.1 ≥ 1.20.0.
  Test: test_pgbouncer_session_timeouts.py 6 mới (boundary session_options() ↔ ConfigMap);
  đỏ-khi-gỡ 1 failed. Chưa verify trên cluster: primary chưa route qua pooler, TD-0318.)

TD-0348 → Status: Done (stage F — services/requirements.txt redis>=5.0 → redis==8.1.0 = version
  pod đang chạy (pip show redis) = latest PyPI (pip index versions redis); đã cài vào .venv.
  Lý do pin chặt chứ không phải range: PubSub blocking read 8.x truyền math.inf ⇒ "no deadline",
  bản cũ rơi về socket_timeout ⇒ listener SSE rảnh sẽ churn reconnect mỗi 2 s.)
```

**Đề xuất 1 dòng mới** (ID kế tiếp — orchestrator xác nhận chưa trùng, review alpha dừng ở TD-0349 ⇒ dự kiến **TD-0350**):
```
| TD-0350 | 2026-10-13 | P3 | infra/db | stage F (TD-0345) | PgBouncer image ghim 1.24.1 < 1.26:
  tham số trong track_extra_parameters mà Postgres không report thì KHÔNG được reset cho client
  sau không khai nó (upstream #1576, fix ở 1.26), nên giá trị có thể dính trên server connection
  tái dùng; PR đó cũng vá kèm một out-of-bounds write 1 byte null trong varcache.c. Vô hại hôm nay
  (agentops là principal duy nhất của pool, mọi connection gửi cùng giá trị, ALTER ROLE vẫn là sàn).
  | Nâng edoburu/pgbouncer lên tag ≥ 1.26 khi có bản ổn định; verify lại SHOW statement_timeout qua
  pooler sau khi nâng. | Open |
```

Giữ **Open**: TD-0319 (`test_zero_leaves_server_default`) và TD-0256 (`test_worker_memory_activation`) — stage này đã **chứng minh lại** cả hai đỏ sẵn ở HEAD sạch, không chase ngoài scope (§10).

## 6. Còn lại cho orchestrator

1. **Deploy rồi mới kết luận TD-0344**: `./scripts/deploy-fast.sh api worker` (bản vá mới ở repo, chưa vào pod). Sau deploy, kiểm fan-out thật qua ingress với ≥2 replica api, và xem `agentops_redis_errors_total{purpose="pubsub"}` + `agentops_sse_bus_fallback_total` ở `/api/metrics`.
2. **TD-0345 chỉ kích hoạt khi primary route qua pooler** (TD-0318). Lúc đó verify: `SHOW statement_timeout` + `SHOW idle_in_transaction_session_timeout` trên connection qua `pgbouncer:6432`, và đối chiếu `SHOW POOLS`.
3. `pgbouncer.yaml` là ConfigMap **không apply trực tiếp** — phải qua `infra/helm/bootstrap/install-data-ha.sh` (nó tạo Secret `pgbouncer-userlist` trước). Xem `docs/runbook/data-ha-local.md`.
4. Commit: `git add` **đúng 7 file** ở §0 (cây làm việc còn thay đổi của stage khác: `values-*.yaml`, `routes_kb_chat.py`, `admission.py`, `kb_answer_store.py`, `kb_conversation_page.py`, `heldout.json`, …). **Không** `git add .`.
5. Nếu image API được rebuild: `redis==8.1.0` giờ là pin chặt — rebuild sẽ cài đúng version pod đang chạy, không có delta.
