# Chặng 1 · Wave 1 — agent `etl` (T-41) — **DONE**

> Repo `/Users/koi/Documents/workspaces/agentos` (remote `…/aix-bo/agentos.git`, branch `main`) ·
> spec `docs/specs/v3-digital-workforce.html` T-41 / R-30 · ADR-0069 §4–§5 ·
> brief `docs/_handoff/v3-chang1-wave1-brief.md`
> Owner: KhoiPD@fpt.com · Ngày: 2026-10-16 · **KHÔNG commit, KHÔNG push** (theo brief)

## TASK

ETL v2 → v3 idempotent + báo cáo đối soát (số dòng + checksum) cho 5 nhóm:
workflow/version · recording · KB (văn bản + chunk + FAQ) · user/role/tenant · ca làm 90 ngày.
Dịch tên theo `contracts/naming-map.json`. Chạy 2 lần không nhân đôi. Checklist cutover theo bộ phận.

## EXIT GATE — kết quả thật

```
$ AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test \
  AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL .venv/bin/python -m pytest services/tests/test_etl_v2_*.py -n 4 -q
43 passed in 28.31s

$ .venv/bin/python scripts/legacy_name_gate.py --staged <17 file của agent này>
EXIT=0                     # 0 finding trong file của agent này

$ bash scripts/lint-guardrails.sh | grep -E "etl_v2|scripts/etl|test_etl_v2"
(none)                     # 0 finding code-health trong file của agent này

$ .venv/bin/python -m ruff check services/runtime/etl_v2/ scripts/etl/ services/tests/test_etl_v2_*.py
All checks passed!
```

**File size §6.2** — lớn nhất: `test_etl_v2_migration.py` 539 (budget test 800) ·
`engine.py` 429 · `source_schema.py` 327 · `plan_workforce.py` 270 (budget 500). Tất cả trong budget.

**⚠️ `legacy_name_gate.py` chạy TOÀN REPO đang exit 1 — KHÔNG phải do agent này.** 8 finding nằm ở file
của agent khác trong cùng wave, đã chứng minh bằng `git status` (tất cả là file **untracked `??`** do
agent khác vừa tạo, hoặc file tracked do agent khác đang sửa `M`), không nằm trong FILES TO WRITE của
agent này:

| File | Trạng thái git | Token |
|---|---|---|
| `services/api/_workforce_permissions.py` | `??` (agent khác tạo) | `agents`, `agent` |
| `services/runtime/workers/org_seed.py` | `??` | `archetype` |
| `services/tests/test_skills_routes.py` | `??` (xuất hiện GIỮA lúc chạy ⇒ agent khác đang ghi) | `agent` |
| `services/tests/test_workforce_workers_api.py` | `??` | `archetype` |
| `services/ui-v2/src/lib/authToken.ts` + `.test.ts` | `M` (tracked, agent khác sửa) | `agentops` |

Cách kiểm lại: `.venv/bin/python scripts/legacy_name_gate.py --staged services/runtime/etl_v2/*.py scripts/etl/run_etl.py services/tests/test_etl_v2_*.py` ⇒ **exit 0**.
*(KHÔNG dùng `git stash` để chứng minh: working tree đang được nhiều agent dùng chung, stash sẽ xoá việc của họ.)*
→ **Orchestrator ghi ledger** (các agent đó cần `naming-ignore` kèm lý do, hoặc đổi từ ngữ).

## FILES CHANGED (chỉ trong ranh giới của agent này)

**`services/runtime/etl_v2/`** (mới, 19 file):

| File | LOC | Vai trò |
|---|---|---|
| `__init__.py` | 20 | public surface + lý do cây này được allowlist khỏi gate T-20 |
| `errors.py` | 16 | `EtlError` — MỘT họ exception, để CLI không bao giờ in traceback |
| `config.py` | 174 | env **duy nhất** của package (§6.3 allowlist theo tên `*config.py`) |
| `spec.py` | 168 | `EntitySpec` / `DerivedId` / `UNKNOWN_TIMESTAMP` + validate plan lúc import |
| `plan.py` | 81 | lắp plan + `specs_for` / `spec_by_entity` |
| `plan_workforce.py` | 270 | plan rows: identity · workflows · recordings |
| `plan_knowledge.py` | 211 | plan rows: knowledge · ca làm |
| `naming.py` | 213 | đọc `contracts/naming-map.json` + `verify_plan_against_contract` |
| `schema.py` | 249 | introspect 2 phía: cột/NOT NULL/default/GENERATED, CHECK vocab, FK, PK, `setval`, role/RLS |
| `translate.py` | 172 | v2 row → v3 row + canonical render cho checksum (MỘT bản dịch, 2 người dùng) |
| `engine.py` | 429 | engine DUY NHẤT: stream → translate → dedupe → audit → FK check → upsert |
| `reconcile.py` | 239 | số dòng + checksum nguồn↔đích, scope qua `etl_id_map` |
| `job.py` | 199 | điều phối 1 lượt: verify hợp đồng tên → migrate → đối soát → báo cáo |
| `report.py` | 166 | báo cáo JSON + Markdown (bằng chứng cutover) |
| `objects.py` | 179 | copy artifact recording giữa 2 object store (idempotent) |
| `bookkeeping.py` | 123 | `etl_id_map` + `etl_watermark` (ADR §4.1) |
| `metrics.py` | 35 | `agentos_etl_*` (rows/seconds/errors/mismatch/objects) |
| `source_schema.py` | 327 | DDL v2 nguồn (sinh từ introspect commit `54d9eed`) + `required_source_columns` |
| `source_sample.py` | 195 | dataset synthetic nhỏ, mỗi dòng phủ 1 hành vi |

**`scripts/etl/run_etl.py`** (115) — CLI: `--dry-run` · `--incremental` · `--group` · `--window-days` ·
`--report-dir` · `--no-artifacts` · `--quiet`. Exit `0` certifiable · `1` lệch/từ chối · `2` sai config.

**`services/tests/test_etl_v2_migration.py`** (539, 18 test) — PG thật, 2 schema thật.
**`services/tests/test_etl_v2_plan.py`** (375, 25 test) — plan/contract/translate/report.
**`docs/runbook/etl-v2-to-v3.md`** (243) — preflight · 2 loại pass · checklist cutover theo bộ phận ·
rollback · việc hậu-ETL · troubleshooting.

## HỢP ĐỒNG BIÊN (API shape)

```python
# services/runtime/etl_v2/job.py — entry point duy nhất
run(*, groups=GROUPS, dry_run=False, incremental=False, window_days=None,
    report_dir=None, copy_artifacts=True) -> JobOutcome   # raise EtlFailure khi không certify được
JobOutcome: .body (dict báo cáo) · .json_path · .markdown_path · .ok

# báo cáo (JSON) — khoá ổn định cho CI/wave sau diff
{ "report": "etl-v2-to-v3", "adr": "ADR-0069 §4.2",
  "mode": {"dry_run", "incremental", "groups", "run_window_days", "shift_cutoff"},
  "destination_connection": {"role", "bypasses_rls"},
  "entities": [{entity, group, source_table, destination_table, read,
                folded_onto_existing_key, inserted, updated, unchanged,
                source_columns_absent, status_distribution, sequence_set_to, seconds}],
  "reconciliation": [{entity, source_rows, expected_keys, destination_rows,
                      expected_checksum, actual_checksum, folded_keys, compared, ok, problems}],
  "recording_artifacts": {status, keys, copied, already_present, missing_at_source, reason, …},
  "verdict": {"ok", "failed_entities", "certifiable"} }
```

**Bảng (ETL tự tạo trong DB v3, idempotent)** — xem INTEGRATION REQUESTS #1:
`etl_id_map(entity, src_id, dst_id, first_seen, last_seen)` PK `(entity, src_id)` ·
`etl_watermark(entity, last_run_at, watermark_value, rows_read, rows_written, status)` PK `entity`.

**16 entity / 5 nhóm** (thứ tự phụ thuộc): `tenants · domains · org_units · workers ·
user_domain_assignments | workflows · workflow_versions | skills · skill_recordings |
kb_collection · kb_document · kb_section · kb_chunk · kb_faq | runs · run_steps`.

## CÁCH ĐẠT IDEMPOTENT (không phải bằng bookkeeping)

1. **Upsert theo khoá tự nhiên** — `ON CONFLICT` trên unique index thật, đã verify từng entity.
2. **Derivation thuần** — `org_units.id = 'ou_' + sha1(slug)[:16]`, lượt 2 sinh đúng id cũ.
3. **No-op khi không đổi** — `DO UPDATE … WHERE (row) IS DISTINCT FROM (EXCLUDED row)`.
4. **Không có wall-clock trong dữ liệu** — cột NOT NULL mà v2 để NULL được điền
   `UNKNOWN_TIMESTAMP` (1970-01-01Z), **không** phải `now()`.
5. **Dedupe trong batch theo khoá đích** — 2 dòng v2 fold về 1 khoá v3 (`frt`+`ho`) chỉ ghi 1 lần.

Bằng chứng: `test_second_pass_writes_nothing_and_duplicates_nothing` (inserted=0, updated=0,
unchanged = read − folded, số dòng + checksum + số dòng `etl_id_map` không đổi) và
`test_second_pass_does_not_touch_trigger_owned_timestamps`.

## E2E NGOÀI PYTEST — chạy trên **schema v2 THẬT** (commit `54d9eed`)

Dựng worktree detached `54d9eed` → migrate schema v2 vào DB `v2probe`; migrate schema v3 vào `etlprobe`;
chạy CLI thật. Kết quả:

- `--dry-run` trên 16 entity: preflight **không thiếu cột nào** ⇒ plan khớp schema v2 thật (không chỉ fixture).
- 4 nhóm (trừ `recordings`): pass 1 exit **0** `verdict: CERTIFIABLE`, pass 2 exit **0**,
  `read=15 inserted=0 updated=0 unchanged=15` ⇒ idempotent trên schema thật.
- Nhóm `recordings`: exit **1** với thông điệp xử lý được (xem Open Question #1).

Worktree + 2 DB probe đã **dọn** sau khi đo (`git worktree remove`, `DROP DATABASE`).
Dựng lại: `git worktree add --detach tmp/wt-v2 54d9eed` rồi `AGENTOPS_DB_URL=… python -m services.runtime.migrate` trong worktree đó.

## LỖI THẬT ĐÃ BẮT ĐƯỢC TRONG LÚC LÀM (ghi theo §13.3 — sửa ở tầng, không vá mẫu)

| # | Lỗi | Gốc (tầng) | Sửa |
|---|---|---|---|
| 1 | `CheckViolation user_domain_assignments.skill_type` | `status_columns` là **danh sách khai tay** ⇒ quên được. Thiếu 2 cột (`domains.status`, `user_domain_assignments.skill_type`) | **Bỏ hẳn field đó**; engine tự introspect CHECK của MỌI cột nó ghi ⇒ không còn gì để quên |
| 2 | `CheckViolation kb_document_doc_date_span_chk` | fixture DDL v2 **không có CHECK** ⇒ chứa dữ liệu v2 thật không thể có | sinh lại `MINIMAL_DDL` **kèm CHECK** (2 phía giống nhau, đã verify từng cặp) |
| 3 | `DataError: text fields cannot contain NUL` | `NULL_TOKEN = "\x00…"` dùng cho **cả** digest **lẫn** khoá `etl_id_map` (PG text không lưu được 0x00) | đổi marker sang `\x1e`; thêm test chặn |
| 4 | `etl_id_map.src_id` rỗng với `run_steps` | PK nguồn không chắc nằm trong SELECT (plan không mang `run_steps.id`) | SELECT **luôn** gồm PK nguồn |
| 5 | **Không idempotent**: `tenants` updated=2 mỗi lượt | 2 dòng fold về 1 khoá, nội dung khác nhau ⇒ ghi đè qua lại mãi | dedupe trong batch theo khoá đích, last-writer-wins theo thứ tự PK nguồn |
| 6 | **Không idempotent**: `workers.created_at` trôi mỗi lượt | điền NULL bằng `now()` ⇒ dòng dịch ra KHÁC mỗi lượt ⇒ upsert ghi lại mãi, `created_at` lùi dần | `UNKNOWN_TIMESTAMP` tất định |
| 7 | `ForeignKeyViolation` trần trụi (`skill_type=governance`) trên dữ liệu v2 THẬT | không có lớp kiểm FK ⇒ lỗi không nêu entity/số dòng/cách xử lý | `engine.check_references` generic: nêu cột, bảng cha, giá trị + số dòng; bỏ qua self-FK và (khi dry-run) bảng cha do chính pass này ghi |
| 8 | Báo cáo lượt 2 **ghi đè** lượt 1 | tên file chỉ tới giây | thêm microsecond; test `test_two_passes_write_two_reports` |
| 9 | `optional_column_map` **không bị** gate hợp đồng tên | verifier chỉ soi `column_map` | verifier soi cả 2 map + báo **exemption cũ không còn tác dụng** |

## INTEGRATION REQUESTS (agent này KHÔNG được sửa các file đó)

**#1 — `services/runtime/migrations/` (agent `schema` / T-33): nhận sở hữu 2 bảng bookkeeping của ETL.**
Hiện `services/runtime/etl_v2/bookkeeping.py::DDL` tự `CREATE TABLE IF NOT EXISTS`. Copy nguyên văn vào
một migration step là xong (đã viết đúng khuôn idempotent + `TIMESTAMPTZ`):

```sql
CREATE TABLE IF NOT EXISTS etl_id_map (
    entity TEXT NOT NULL, src_id TEXT NOT NULL, dst_id TEXT NOT NULL,
    first_seen TIMESTAMPTZ NOT NULL DEFAULT NOW(), last_seen TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (entity, src_id));
CREATE INDEX IF NOT EXISTS idx_etl_id_map_dst ON etl_id_map(entity, dst_id);
CREATE TABLE IF NOT EXISTS etl_watermark (
    entity TEXT PRIMARY KEY, last_run_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    watermark_value TIMESTAMPTZ, rows_read BIGINT NOT NULL DEFAULT 0,
    rows_written BIGINT NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'ok');
```
Khi migration đã có, `bookkeeping.ensure_tables` thành no-op (vẫn `IF NOT EXISTS`) — không cần sửa ETL.

**#2 — `services/infra/s3_client.py`: thêm factory nhận credential tường minh.**
ETL cần client cho object store **v2** nên đang dựng boto3 riêng trong `objects.py`, lặp lại block
`Config(request_checksum_calculation="when_required", …)`. Đề xuất:
`get_s3_client_for(endpoint, access_key, secret_key, region)` (cùng wrapper metering), rồi
`objects.build_source_client` gọi nó.

**#3 — `skill_types` seed (T-33) hoặc `contracts/naming-map.json::enum_values`:** xử lý archetype v2
không có trong seed v3 — xem Open Question #1.

**#4 — `env.ci` / Helm (DevOps, §5.10):** 4 khoá mới khi chạy ETL trong cluster:
`AGENTOS_ETL_SOURCE_DB_URL`, `AGENTOS_ETL_SOURCE_S3_{ENDPOINT,ACCESS_KEY,SECRET_KEY,BUCKET,REGION}`,
`AGENTOS_ETL_RUN_WINDOW_DAYS`, `AGENTOS_ETL_REPORT_DIR`. Tên lấy **đúng** theo ADR-0069 §4.4.

## OPEN QUESTIONS (cần B)

**#1 — Archetype v2 không có trong `skill_types` v3 ⇒ nhóm `recordings` không chạy được trên dữ liệu thật.**
Đo được trên schema v2 thật: `agents.archetype = 'governance'`, còn seed v3 có 17 type
(`action … transform`) **không** có `governance`. `skills.skill_type` là FK thật ⇒ ETL dừng (đúng thiết kế,
fail-loud, thông điệp nêu rõ). Hai lựa chọn, **B chọn**: (a) seed thêm type vào v3 (nếu năng lực còn dùng),
hoặc (b) duyệt một mapping `governance → <type đã có>`, khi đó phải vào **cả** `value_maps` của plan **và**
`contracts/naming-map.json::enum_values` để 2 nguồn không lệch. ETL **không** tự chọn (sẽ là bịa dữ liệu).
Runbook §2a đã có câu query để liệt kê toàn bộ archetype thật trước mỗi wave.

**#2 — `workers`/`skills` migrate vào tenant nào?** v2 `agents` **không có** cột tenant (đã verify).
Hiện dùng `DEFAULT_TENANT='ho'` (thực thể còn lại sau ADR-0062, HO là tenant tổng hợp/chỉ-đọc).
Nếu B muốn gán theo tenant nhà của từng bộ phận thì cần nguồn dữ liệu "agent thuộc bộ phận nào" —
v2 không có. Runbook §6 để việc này thành bước per-wave.

**#3 — `workflow_versions.definition_hash` để `''`.** DDL định nghĩa `sha256(canonical_json(definition))`
nhưng chưa có code v3 nào tính. Nếu T-26 chốt canonicalisation trước cutover, ETL điền luôn được;
nếu không, backfill sau (runbook §6).

## NỢ PHÁT HIỆN (orchestrator ghi `docs/techdebt/TECHDEBT.md`)

| Sev | Area | Mô tả | Fix đề xuất |
|---|---|---|---|
| P2 | test | `legacy_name_gate.py` toàn repo đỏ vì file của agent khác (5 file, 8 dòng — xem bảng ở EXIT GATE) | agent sở hữu thêm `naming-ignore` + lý do, hoặc đổi từ ngữ |
| P2 | infra | `agentos-test-pg` (:5434) **đóng kết nối giữa lúc chạy** 2 lần trong phiên này; lúc đó còn 73 DB test rò rỉ (`agentos_t_*`, `agentos_flip_*`, `agentos_tmpl_*`). Đã dọn 36 DB `agentos_t_*`/`agentos_etl_src_*` **không có kết nối** (uuid, không tái dùng ⇒ an toàn); **không** chạm `agentos_flip_*`/`tmpl_*` vì agent khác đang dùng | fixture `pg_store`/`_pg_template` nên dọn chắc hơn, hoặc thêm job dọn định kỳ; cân nhắc nâng RAM container (đang 1 GB) |
| P3 | api | `services/infra/s3_client.py` chưa có factory nhận credential tường minh ⇒ `etl_v2/objects.py` lặp block `Config` | INTEGRATION REQUEST #2 |
| P3 | docs | `contracts/naming-map.json::enum_values` chưa khai mapping nào cho `agents.archetype`; nếu OQ#1 chọn (b) thì phải thêm | theo quyết định B |

## AUTONOMOUS DECISIONS (rules §1)

**#1 — Config env đặt ở `services/runtime/etl_v2/config.py`** (không phải `services/api/config_etl.py`).
Đã verify bằng cách chạy chính `scripts/lint-guardrails.sh::is_config_file` trên 3 đường dẫn:
`etl_v2/config.py` ALLOWLISTED · `api/config_etl.py` BLOCKED · `etl_v2/reconcile.py` BLOCKED.
Allowlist là glob theo **tên file** (`*config.py`) ⇒ chỗ này thoả sẵn, 0 integration request.

**#2 — Canonical path `services/runtime/etl_v2/`** — `contracts/naming-map.json::exclude_paths` có entry
đúng glob cây này ("ETL đọc schema v2 ⇒ tên cũ là ĐÚNG ở phía nguồn"). Vì vậy **DDL v2 nguồn + sample
nằm trong cây này**, còn `services/tests/**` (gate có soi) được viết **không chứa** từ vựng v2: test lấy
tên bảng/cột qua `spec.src_table` / `SAMPLE` chứ không hardcode.

**#3 — Tên env theo ADR, không theo bản nháp trước.** Lượt trước đặt `AGENTOS_ETL_V2_*`; ADR-0069 §4.4
ghi `AGENTOS_ETL_SOURCE_DB_URL` / `AGENTOS_ETL_SOURCE_S3_*` ⇒ đã đổi đúng ADR.

**#4 — Checksum tính trên dòng ĐÃ DỊCH, dùng chung `translate_row` với lúc ghi.** Nó chứng minh
"v3 có đúng cái ETL định ghi từ v2" (mất dòng / nhân dòng / sai lệch khi truyền) và **không** chứng minh
bản dịch đúng — việc đó do `verify_plan_against_contract` + CHECK/FK của v3 + test lo. Đã ghi rõ trong
docstring `translate.py` để không ai tin checksum nhiều hơn mức nó bảo đảm.

**#5 — Phạm vi so đích = các khoá ETL đã ghi (join `etl_id_map`)**, không phải cả bảng: v3 là hệ đang
sống (T-23 seed tenant, user tạo quy trình sau cutover) nên so cả bảng sẽ "lệch" vì lý do lành tính.

**#6 — `--incremental` chỉ giới hạn phần ĐỌC; đối soát luôn chạy full window**, và watermark chỉ được
nâng sau khi entity đó đối soát khớp (lệch ⇒ `status='mismatch'`, `watermark_value=NULL` ⇒ lượt sau
không thể bỏ qua đúng những dòng vừa sai).

**#7 — Nguồn mở `read_only=True`** ở mức transaction ⇒ một-chiều (ADR §4.3) do PostgreSQL ép, không
nhờ reviewer để ý.

## SCOPE CHECK (T-41)

| Deliverable | Trạng thái | Bằng chứng |
|---|---|---|
| Job idempotent, UPSERT theo khoá tự nhiên, chạy 2 lần không nhân đôi | ✅ | `test_second_pass_writes_nothing_and_duplicates_nothing` + 2 lượt CLI trên schema v2 thật (`inserted=0 updated=0`) |
| 5 nhóm: workflow/version · recording · KB (văn bản+chunk+FAQ) · user/role/tenant · ca làm 90 ngày | ✅ | `test_first_pass_moves_all_five_groups_and_reconciles` (16 entity, đủ 5 group) |
| Ca làm chỉ 90 ngày, cũ hơn ở lại v2 | ✅ | `test_shift_window_leaves_old_history_in_v2` (cả `runs` lẫn `run_steps`) |
| Dịch tên theo `contracts/naming-map.json` | ✅ | `test_plan_agrees_with_the_naming_contract` = 0 problem; 3 exemption + 1 table-override đều có lý do, và exemption cũ bị báo |
| Báo cáo đối soát (số dòng + checksum nguồn vs đích) | ✅ | `reconciliation` trong report; `test_first_pass…` so từng entity |
| Lệch ⇒ exit ≠ 0 | ✅ | `test_tampered_destination_row_is_detected` + `test_incremental_pass_still_verifies_everything_and_exits_nonzero` (CLI `main()` trả **1**) |
| CLI trong `scripts/etl` | ✅ | `scripts/etl/run_etl.py`, đã chạy thật (dry-run + write + incremental) |
| Checklist cutover theo bộ phận trong runbook | ✅ | `docs/runbook/etl-v2-to-v3.md` §5 (10 bước + rollback §5.3) |
| Test PG thật: schema v2 nguồn + schema v3 qua `migrate.py`, chạy ETL 2 lần | ✅ | `_source_template` (DDL sinh từ `54d9eed`) + `pg_store` (migrate thật); 43 test xanh |
| Dry-run (ADR §4.5) | ✅ | `test_dry_run_validates_without_writing` (0 dòng ghi, `etl_id_map` chưa tồn tại) |
| Artifact recording (ADR §4 bảng phạm vi) | ✅ | `objects.py` + 3 test (copy idempotent · thiếu artifact được báo · chưa cấu hình ⇒ `skipped` có lý do) |
| `etl_id_map` + watermark (ADR §4.1) | ✅ | `bookkeeping.py` + `test_derived_id_and_provenance_are_recorded` |
| Nguồn một chiều / cấu hình tách riêng (ADR §4.3, §4.4) | ✅ | `read_only=True`; `test_same_dsn_for_both_sides_is_refused` |

## CÁCH CHẠY

```bash
export AGENTOS_ETL_SOURCE_DB_URL=postgresql://…/agentops_v2   # v2 (chỉ đọc)
export AGENTOS_DB_URL=postgresql://…/agentos                  # v3
python scripts/etl/run_etl.py --dry-run     # rehearse, không ghi
python scripts/etl/run_etl.py               # lượt đầy đủ
python scripts/etl/run_etl.py --incremental # lượt chốt ngắn của một bộ phận
```

## CONTEXT7

Không thêm dependency mới. Dùng đúng thứ repo đã có: `psycopg` 3.x (sync, không ORM — §5.1),
`prometheus_client`, `boto3` (gián tiếp qua `services/infra/s3_client.py`). API đã verify trên máy thay vì
đoán: `dict`→`jsonb` **phải** bọc `psycopg.types.json.Jsonb` (probe cho `ProgrammingError: cannot adapt
type 'dict'`), và `cursor.executemany(..., returning=True)` trả 1 result set mỗi dòng —
`[(True,)]` insert · `[(False,)]` update · **rỗng** khi `IS DISTINCT FROM` bỏ qua (đã probe) — đó là cơ chế
đếm insert/update/unchanged chính xác.
