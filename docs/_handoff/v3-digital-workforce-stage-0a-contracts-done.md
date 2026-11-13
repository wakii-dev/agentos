# v3-digital-workforce — Chặng 0a / agent `contracts` (T-34) — DONE

> Task: T-34 "Hợp đồng gốc + codegen 3 ngôn ngữ" (R-38 · ADR-0067 · ADR-0068) · Ngày: 2026-10-15
> Đọc trước: `docs/_handoff/v3-digital-workforce.md` · spec §R-38/T-34/D-1/D-5/D-6 · SDD ch.4 §4.8, ch.5 §5.3/§5.6, ch.11 · quyết định B 2026-10-14 §2/§3/§4
> Stage sau (T-2, T-6, T-35…) đọc mục **Hợp đồng ở biên** + **Việc còn mở** trước khi code.

## 1. Exit gate — đã chạy, có bằng chứng

```
$ make contracts-check     # lần 1
[contracts/bundle] 5 schema file(s) -> 41 type(s) -> tmp/contracts/agentos-contracts.bundle.json
[contracts/gen] ts  <- openapi -> contracts/generated/ts/openapi.ts
[contracts/gen] ts  <- schemas -> contracts/generated/ts/schemas.ts
[contracts/gen] py  <- openapi -> contracts/generated/python/openapi_models.py
[contracts/gen] py  <- schemas -> contracts/generated/python/schemas.py
[contracts/gen] rs  <- schemas -> contracts/generated/rust/schemas.rs
[contracts/gen] ts  typecheck ok (tsc --noEmit)
[contracts/verify-python] ok — models import and construct
[contracts/gen] py  import ok (pydantic models construct)
[contracts/gen] rs  parse ok (rustfmt --check)
[contracts/check] OK — contracts and generated clients are in sync.
EXIT=0

$ make contracts-check     # lần 2 (ngay sau) → EXIT=0
$ make contracts-check     # lần 3 sau khi chạy lại scripts/contracts/install.sh (npm ci + venv + cargo pin) → EXIT=0
```

**Gate chứng minh được là đỏ khi lệch** (không phải chỉ "xanh một lần"):

| Thử | Tác động | Kết quả |
|---|---|---|
| Sửa 1 `description` trong `edge-job.schema.json`, không gen lại | gate phải thấy drift | `EXIT=2` + in diff + hướng dẫn `make contracts-gen` |
| Đổi `title` `EdgeJob` → `EdgeJobX` (lệch tên file) | bundler phải chặn | `EXIT=1` — *"declares title "EdgeJobX" but its filename implies "EdgeJob""* |
| Trỏ `$ref` sang `edge-task.schema.json` (không tồn tại) | ref treo phải chặn | `EXIT=1` — *"references … but edge-task.schema.json is not in contracts/schemas"* |
| Thêm `$defs.EdgeJobKind` vào `bff-frame.schema.json` (trùng tên) | va tên phải chặn | `EXIT=1` — *"declared by both bff-frame.schema.json and edge-job.schema.json"* |

Khác đã chạy: `bash scripts/secret-scan.sh --staged` → **CLEAN (BLOCK=0 WARN=0 INFO=0)**; `/bin/bash` 3.2.57 chạy `gen.sh` OK (macOS default shell, không dùng mảng kết hợp/mapfile).

## 2. Version công cụ (verify thật, 2026-10-15)

| Công cụ | Pin | Latest stable kiểm được | Cách kiểm |
|---|---|---|---|
| `openapi-typescript` | **7.13.0** | 7.13.0 | `npm view openapi-typescript version` · Context7 `/openapi-ts/openapi-typescript` (flag `--output/--root-types/--alphabetize/--redocly` còn hiện hành) |
| `json-schema-to-typescript` | **16.0.0** | 16.0.0 | `npm view … version` |
| `typescript` | **5.9.3** | 7.0.2 (`latest`) | `npm view typescript@5 version`. **Cố ý không lấy 7.x**: `npm view openapi-typescript peerDependencies` = `{ typescript: '^5.x' }` ⇒ 7.x nằm ngoài peer range. |
| `ajv` / `ajv-formats` | **8.20.0 / 3.0.1** | 8.20.0 / 3.0.1 | `npm view` |
| `datamodel-code-generator` | **0.83.0** | 0.83.0 | `pip index versions` + PyPI JSON · Context7 `/datamodel-code-generator/datamodel-code-generator` (`--disable-timestamp`, `--formatters`, `--output-model-type pydantic_v2.BaseModel`) |
| `pydantic` | **2.14.1** | 2.14.1 | `pip index versions` |
| `cargo-typify` / `typify` | **0.8.0** | 0.8.0 stable (0.10.0-alpha.2 = pre-release) | `cargo search typify` + crates.io API `max_stable_version` · Context7 `/oxidecomputer/typify`. **Không dùng alpha** cho generator mà output được commit. |
| Toolchain nền | Node v26.0.0 · npm 11.12.1 · Python 3.12.13 · rustc/rustfmt 1.99.0 | — | `node -v`, `python -V`, `rustc -V` |

Ghi chú deprecation đã xử: `datamodel-codegen` phát `FutureWarning: Default formatters will change to builtin` ⇒ pin tường minh `--formatters builtin`; đã so output trước/sau → **byte-identical**, chỉ mất warning.

## 3. Files đã viết (đúng danh sách được phép, không lệch)

```
contracts/README.md                              124 dòng
contracts/openapi/agentos-core.yaml             1571
contracts/schemas/edge-job.schema.json           137
contracts/schemas/edge-frame.schema.json         279
contracts/schemas/policy-pack.schema.json        172
contracts/schemas/skill-spec.schema.json         215
contracts/schemas/bff-frame.schema.json           41
contracts/generated/ts/openapi.ts               1851   (openapi-typescript)
contracts/generated/ts/schemas.ts                711   (json-schema-to-typescript)
contracts/generated/python/openapi_models.py     775   (datamodel-codegen, pydantic v2)
contracts/generated/python/schemas.py            903   (datamodel-codegen, pydantic v2)
contracts/generated/rust/schemas.rs             3969   (cargo typify, serde)
scripts/contracts/{install,gen,check}.sh         82/160/52
scripts/contracts/{bundle,gen-ts-schemas}.mjs    207/38
scripts/contracts/verify-python.py                75
scripts/contracts/{package.json,package-lock.json,requirements.txt,tsconfig.check.json}
Makefile                                         +2 target (contracts-gen, contracts-check) + 2 dòng help; KHÔNG đổi target khác
```

`git diff --cached --name-status` khớp đúng danh sách trên. **Không chạm `contracts/naming-map.json`** (agent naming) — nó từng bị `git add contracts/` kéo vào index, đã `git reset` trả lại trạng thái untracked gốc, nội dung file không bị sửa.

## 4. Deliverables

| # | Yêu cầu | Trạng thái | Bằng chứng |
|---|---|---|---|
| 1 | Schemas dùng tên mới (D-4b), `edge_jobs.kind` **không có `op`** | ✅ | `EdgeJobKind` = `['replay_web','record_web','file_read','file_write','desktop_action']` **giống nhau cả 3 ngôn ngữ** (TS union · Python `StrEnum` · Rust `enum` với `serde(rename)`). `verify-python.py` có assert cứng: `'op' in EdgeJobKind` ⇒ **AssertionError** ⇒ `make contracts-gen` đỏ. `grep` tên cũ ở **key/enum position** trong `contracts/` = 0 (chỉ còn trong *văn bản mô tả* giải thích việc đổi tên — cố ý giữ để người đọc truy được) |
| 2 | OpenAPI khung 6 resource, không tiền tố version | ✅ | 20 path key: `/catalog · /workers(+{id},/transfer,/archive) · /skills(+{id},/versions,/publish,/deprecate) · /runs(+{id},/steps,/cancel) · /devices(+/pairings,/enroll,{id}) · /issues(+{id})`. `grep '^  /(v[0-9]|api)'` = NONE. `servers.url=/api` (ingress strip) còn path key để trần |
| 3 | Codegen 3 ngôn ngữ, chạy offline sau khi cài | ✅ | mọi tool resolve từ `scripts/contracts/{node_modules,.venv}` + `~/.cargo/bin`; `gen.sh` không gọi `npx`/registry. Preflight thiếu tool ⇒ **die** kèm lệnh cài (không skip âm thầm một ngôn ngữ) |
| 4 | `make contracts-check` = gen rồi `git diff --exit-code contracts/generated` | ✅ | §1. Exit 0 in-sync · 1 gen fail · 2 drift |
| 5 | Công cụ cài pin version chính xác | ✅ | `package-lock.json` (npm ci) · `requirements.txt` `==` · `TYPIFY_VERSION=0.8.0` trong `install.sh` (`cargo install --locked`, bỏ qua nếu version đã khớp) |

Thêm (không nằm trong yêu cầu nhưng cần để output đáng tin): generated code phải **hợp lệ trong chính ngôn ngữ của nó** mới được ghi — `tsc --noEmit` (strict) · import **và** construct pydantic model (pydantic chỉ build model ở lần dùng đầu, nên chỉ `import` là kiểm yếu) · `rustfmt --check`. Và mỗi schema được Ajv compile trước khi bundle, bundle được compile lại ⇒ ref treo không thể thành "type biến mất im lặng ở một ngôn ngữ".

## 5. Hợp đồng ở biên — ai sở hữu gì (stage sau đọc mục này)

| Biên (D-5) | Schema sở hữu | Phía A | Phía B |
|---|---|---|---|
| (1) frame máy | `edge-frame.schema.json` (10 loại `t`) | `services/edge-gateway/` (Rust) | `apps/cowork/src-tauri/` (Rust) |
| job trên frame | `edge-job.schema.json` — **một shape duy nhất** | gateway dispatch | host báo kết quả (**cùng body, 2 chiều**) |
| (4) policy pack | `policy-pack.schema.json` — **một shape duy nhất** | `services/runtime/edge/policy_pack.py` (ký) | enforcer Rust (verify) |
| (3) `/workers`,`/skills`,… ↔ FE | `openapi/agentos-core.yaml` | `routes_workers.py`… | typed client ui-v2 / BFF |
| (5) BFF ↔ FE (stream) | `bff-frame.schema.json` | BFF relay | `lib/sse.ts` |
| node spec | `skill-spec.schema.json` | wizard/composer | `skill_versions.spec_json` |

**B-P1-03 / B-P1-04 được tôn trọng dù có 5 file**: `edge-frame` **`$ref`** sang `edge-job` và `policy-pack` chứ không chép lại ⇒ job và policy pack mỗi thứ đúng **một** định nghĩa. Kiểm được: bundle có `EdgeJob` và `PolicyPack` mỗi cái **1 lần** trong 41 type.

Vocabulary enum sinh ra (dùng cho migration T-33 — phải khớp CHECK constraint SDD ch.2.3/§5.3):
`EdgeJobStatus` 8 · `EdgeFrameType` 10 · `PolicyPackGrantMode` `['read','read_write']` · `SkillSpecInputSource` `['user','skill','fetch','upload','const']` (v2 `'agent'` → **`'skill'`**) · OpenAPI: `RunStatus` 7 · `WorkerStatus` 4 · `SkillStatus` 5 · `DeviceStatus` 4 · `IssueKind` 4 · `IssueStatus` 6 · `Visibility` 4 · `Workplace` 3.

Hai điểm dễ gây silent-wrong, đã tách tên rõ ràng:
- `skill_spec.skill_id` = định danh **trong một definition** (`^[a-z][a-z0-9_]*$`), **khác** `skills.id` (row id, dùng trên path `/skills/{skill_id}`). Đừng bind lẫn.
- `EdgeJobKind` (`file_read`) **khác** `DeviceCapability` (`file.read`) — hai vocabulary khác nhau, xem §7 mục bất nhất nguồn.

## 6. Quyết định tự chọn (ghi để §Design/SDD cập nhật)

1. **Có bước bundle** (`scripts/contracts/bundle.mjs`). Lý do đo được: `cargo typify` panic *"external references are not supported: job.schema.json"* ⇒ không thể cho Rust đọc trực tiếp schema có `$ref` chéo file. Thay vì bỏ `$ref` (sẽ phải chép shape ⇒ phá B-P1-03), bundle 5 file thành **một document self-contained** rồi đưa **cùng một byte** cho cả 3 generator ⇒ 3 ngôn ngữ không thể lệch tên type. Bundle ghi ra `tmp/contracts/` (gitignored) vì nó là trung gian, không phải sản phẩm.
   Hai luật kéo theo, **có gate**: `$defs` key phải **unique toàn thư mục** (prefix theo contract) và `title` phải **khớp tên file**. Cả hai fail-loud (§1).
2. **Đường dẫn output**: `contracts/generated/{ts,python,rust}/` theo danh sách file của orchestrator. SDD §11.3 ghi đích cuối theo service (`services/ui-v2/src/lib/contracts.gen.ts`, `services/bff/src/contracts.gen.ts`, `apps/cowork/crates/contracts/src/lib.rs`, `services/edge_gateway/src/contracts.rs`, `services/runtime/specs/contracts_gen.py`). Các cây đó **chưa tồn tại** (T-35 mới tạo) ⇒ T-35 nên **re-export/symlink từ `contracts/generated/`**, tuyệt đối không copy (copy = 2 bản = đúng thứ task này tồn tại để chặn).
3. **Script ở `scripts/contracts/`** (danh sách file được phép) chứ không `scripts/codegen/` như SDD §11.3 ghi. Nếu muốn giữ đúng SDD, đổi tên ở một MR riêng + sửa SDD cùng lúc.
4. **Tên file schema kebab-case** (`edge-job.schema.json`) theo spec T-34 + rules §13.1 ("tên file/thư mục trong repo" = kebab ASCII). SDD ch.4/ch.5 có chỗ viết `edge_job.schema.json` / `policy_pack.schema.json` (snake) — **SDD cần sửa theo kebab**. File `.py`/`.rs` sinh ra vẫn snake_case vì ngôn ngữ bắt buộc.
5. **`edge-job` + `edge-frame` là 2 file nhưng 1 shape job** (xem §5) — đọc "một schema duy nhất" theo nghĩa *một định nghĩa*, không phải *một file*.
6. **`policy-pack.rules[]` để opaque `object`**: DSL đã có chủ duy nhất `templates/_schema/policy-dsl.v1.json` (compile bởi `services/runtime/policy_dsl.py::compile_policy`). Chép DSL vào đây = bản thứ 2 sẽ drift.
7. **`skill-spec.operations[]` chỉ require `kind`**: catalog op đầy đủ vẫn ở `services/runtime/specs/schemas/operation_kinds.schema.json` (521 dòng) và giữ quyền sở hữu tới khi được **chuyển nguyên khối** vào `contracts/schemas/` (SDD §11.7 "di chuyển dần … một lần"). Không có regression: contracts/ chưa thay chỗ validate cũ.
8. **`DeviceCapability` = string có cận, không enum**: danh sách duyệt thật thuộc registry `services/runtime/edge/capabilities.py` (D-5), hiện chưa tồn tại; đóng băng enum bây giờ là bịa. Bằng chứng trong nguồn chỉ có `replay_web`, `file.read`, `desktop_action`, `screen`.
9. **`edge-frame.job.evidence_manifest` để lỏng (`object|null`)**: SDD §4.8 đặt tên `evidence_manifest.schema.json` nhưng shape thuộc task Cowork host.
10. **Không sinh client Rust từ OpenAPI**: tầng Rust nói frame, không gọi API nghiệp vụ lõi (SDD §11.1/§11.3) ⇒ sinh ra sẽ là dead code có chi phí bảo trì.
11. **Banner Rust dùng `//`** chứ không `/* */`: block comment của Rust **lồng nhau**, mà banner có chuỗi `contracts/openapi/*.yaml` → `/*` mở comment lồng không đóng ⇒ `error[E0758] unterminated block comment`. Đã gặp thật và sửa.
12. **Không để `description` cạnh `$ref`**: json-schema-to-typescript coi đó là type vô danh mới và sinh alias trùng (`EdgeFrameSeq1`, `PolicyPackDelegationLevel1`, …). Đã gộp câu mô tả vào `description` của object cha ⇒ 42 export, 0 alias trùng. Luật này đã ghi vào `contracts/README.md`.
13. **`tenant_id` không có trong bất kỳ request body / response** nào của OpenAPI — server lấy từ token (`tenant_of(p)`). Enforce bằng `additionalProperties: false` trên mọi body.
14. **Envelope lỗi giữ `{detail}`** theo `docs/conventions/api-contract.md` §4 (đổi cần ADR), phân trang theo cursor `{items, next_cursor, has_more}` theo §3.

## 7. [BLOCKER commit] Guardrail size chặn file generated — cần sửa ở `scripts/lint-guardrails.sh`

File đó **không nằm trong danh sách file tôi được sửa**, nên báo lại kèm patch sẵn.

```
$ bash scripts/lint-guardrails.sh --staged
── File Size ──
BLOCKED: contracts/generated/python/openapi_models.py (775 LOC > 500 budget; no legacy baseline)
BLOCKED: contracts/generated/python/schemas.py        (903 LOC > 500 budget; no legacy baseline)
BLOCKED: contracts/generated/ts/openapi.ts           (1851 LOC > 500 budget; no legacy baseline)
BLOCKED: contracts/generated/ts/schemas.ts            (711 LOC > 500 budget; no legacy baseline)
FAILED: 4 error(s), 0 warning(s)
# 7 check còn lại (config scatter · CORS · SQLite · path traversal · except · one-reader · boot retry): PASS
```

`.githooks/pre-commit` bước C gọi script này cho mọi `.py/.ts/.tsx` staged ⇒ **commit chặng 0a sẽ bị chặn** nếu không xử.

**Cách đúng** (sửa ở tầng generic, không per-file): thêm predicate rồi skip trong `check_file_size`.

```bash
# scripts/lint-guardrails.sh — cạnh is_test_file()
# Output do máy sinh: kích thước do generator quyết, không do người viết; drift
# đã có gate riêng là `make contracts-check`.
is_generated_file() {
  case "$1" in
    contracts/generated/*|*/contracts/generated/*) return 0 ;;
    *.gen.ts|*.gen.tsx|*_gen.py) return 0 ;;
  esac
  return 1
}

# trong check_file_size(), ngay sau `[ -f "$file" ] || return 0`
is_generated_file "$file" && return 0
```

**Không nên** ghi 4 file vào `scripts/.code-health-size-baseline.tsv`: baseline là ratchet cho nợ legacy ("giữ hoặc giảm"), còn output generated **được phép lớn thêm** khi hợp đồng lớn thêm ⇒ dùng baseline sẽ tạo gate đỏ giả mỗi lần thêm endpoint. Chủ sở hữu: agent/stage sở hữu `scripts/lint-guardrails.sh` (T-20 gate tên sạch / chặng 0c).

## 8. Việc còn mở (giao stage sau)

| # | Việc | Giao cho |
|---|---|---|
| O-1 | Patch `is_generated_file` ở §7 | T-20 / chặng 0c |
| O-2 | Nối `scripts/contracts/check.sh` vào `.githooks/pre-commit` khi `contracts/**` staged (SDD §11.5) | chủ `.githooks/pre-commit` |
| O-3 | 3 job linter CI (`ruff`/`eslint`/`clippy`) + pre-commit cho cả 3 — phần này của T-34 **chưa làm**: `.gitlab-ci.yml` ngoài danh sách file, và **chưa có cây TS/Rust nào để lint** (BFF, edge-gateway, cowork do T-35 tạo) | T-35 |
| O-4 | OTel xuyên tầng + `/metrics` mọi service — phần này của T-34 **chưa làm**, cùng lý do O-3 (chưa có service) | T-35 |
| O-5 | Re-export generated vào từng service theo SDD §11.3, **không copy** (xem §6.2); crate Rust include `schemas.rs` cần deps `serde`(derive) · `serde_json` · `chrono`(serde) · `regress` — đã verify bằng `grep '::[a-z_]*::'` trên output thật | T-35 |
| O-6 | Chuyển `operation_kinds.schema.json` và `policy-dsl.v1.json` vào `contracts/schemas/` (mỗi cái một lần, nguyên khối) rồi siết `skill-spec.operations[]` / `policy-pack.rules[]` | task sở hữu từng file |
| O-7 | Bổ sung `/workflows`, `/upgrade-proposals`, `/skill-types`, `/workforce/org-chart` vào **cùng** `agentos-core.yaml` (đừng mở file OpenAPI thứ 2 cho cùng một API) | T-1/T-2 và task tương ứng |
| O-8 | `evidence-manifest` + `native-msg` schema (SDD §4.8) thêm vào `contracts/schemas/` | task Cowork host (T-8/T-9) |
| O-9 | Pin `DeviceCapability` thành enum khi registry capability ra đời | task edge capabilities |

**Bất nhất trong nguồn — cần chốt (ứng viên ledger, tôi không sửa `docs/techdebt/TECHDEBT.md` vì ngoài danh sách file):**

- SDD §5.3 `chk_edge_jobs_kind` dùng **underscore** (`file_read`, `file_write`) nhưng SDD §5.7 placement ví dụ `"kind_job": "file.read"` dùng **dấu chấm**, và `edge_devices.capabilities` cũng dạng chấm (`file.read`). Tôi lấy **CHECK constraint làm SoT** cho `EdgeJobKind` (underscore) và tách hẳn `DeviceCapability` thành vocabulary riêng. **Task placement (T-10) phải map tường minh** `capability → kind`, nếu không sẽ là silent-wrong ở biên `placement.kind_job` ↔ `edge_jobs.kind`. Đề nghị: ledger P2, hoặc sửa SDD §5.7 cho `kind_job` dùng underscore.
- SDD §5.6 liệt kê 10 loại frame và **không có** loại báo kết quả job. Tôi cho frame `job` chạy **2 chiều** (dispatch và report cùng body) thay vì bịa thêm `job_result` — khớp "edge-job là nguồn duy nhất cho job". Nếu B/owner muốn tách loại riêng thì phải sửa ở `edge-frame.schema.json`, không thêm shape ở chỗ khác.

## 9. Lệnh cho stage sau

```bash
bash scripts/contracts/install.sh     # 1 lần/máy (npm ci + venv 3.12 + cargo-typify 0.8.0 --locked)
make contracts-gen                    # sau khi sửa bất kỳ thứ gì trong contracts/
make contracts-check                  # gen + git diff --exit-code contracts/generated
```

Luật khi đổi shape: **sửa `contracts/` trước → gen lại → sửa cả hai phía của biên trong CÙNG một MR.** Thêm field optional + default = tương thích; bỏ field hoặc đổi kiểu = phải sửa cả 3 đích cùng lúc.
