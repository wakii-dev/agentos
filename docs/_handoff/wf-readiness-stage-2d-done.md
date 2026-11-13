# wf-readiness — Stage 2, agent D (T-4 tests) — done 2026-10-30

> Spec `docs/specs/wf-readiness.html` (T-4: R-1, R-2, R-3, R-4, R-6, R-8) · Orchestrator `docs/_handoff/wf-readiness.md` · Reads stage-1 + stage-1c handoffs. Không commit. Không sửa tool (lỗi tool ghi ở dưới cho orchestrator áp).

## Files (chỉ 2 chỗ được phép ghi)

| File | Vai trò |
|---|---|
| `services/tests/test_wf_readiness.py` (684 LOC ≤ 800) | 49 test: ready ⇒ 0 · vỡ từng lớp ×8 lớp · không registry ⇒ 2 · exit 3/4 · export shape · `--md` · JSON determinism · loop mọi pack ship · R-6 HR-12 ×2 · `--db` parity (PG) |
| `services/tests/fixtures/wf_readiness/worker-ready.json` | Pack v2 SẴN SÀNG HOÀN TOÀN (từ `pack_lint/worker-good.json`): `tables[title_rules]` provenance=real+owner, bind `${table.title_rules}` ở payload bước approval; input file `title_template` provenance=real+owner; status published; approver_role; golden trỏ vào fixture dir; không declared_gaps; `built_by=factory.team` (không phải template builder) |
| `…/library-ready.json` | 2 definition (read L0 / write L3) — bản sao `pack_lint/library-good.json`, pack_id riêng |
| `…/rai-checklist.json` | bản sao `pack_lint/rai-checklist.json` (worker L2 + tool write L3 ⇒ effective L3 ⇒ cần RAI) |
| `…/golden/ready.jsonl` + `ready_broken.jsonl` · `no-sibling.jsonl` | golden + sibling `_broken` · golden không có sibling (test `golden_broken`) |
| `…/mcp_fixtures/jira-confluence.json` | 2 tool (`jira_get_issue`, `jira_update_issue`) copy từ `tools/mcp_mock/fixtures/jira-confluence.json` + `verified_against: 2026-10-01`; qua `validate_fixture` thật |
| `…/env_ci/agentos-{api,worker}.env.ci.add.yaml` | 2 khoá `AGENTOS_PLATFORM_ENVIRONMENT`, `AGENTOS_MCP_AEGIS_BASE_URL` (host `example.com`) |
| `…/e2e/lane_sample.py` + `e2e/fixtures/sample.txt` | lane nhắc `wf_readiness_sample` |
| `…/export-verified.json` · `export-planned.json` | shape `import_mcp_endpoints --export`: `jira-confluence/ci` verified\|planned, servers 2 tenant transport aegis enabled, credentials 2 tenant |

PII-clean, id tiếng Anh, `scripts/secret-scan.sh` trên test + fixture dir: **CLEAN**. `uvx ruff check`: **All checks passed**.

## Exit gate (đã chạy)

```
.venv/bin/python -m pytest --noconftest -p no:cacheprovider -o addopts="--import-mode=importlib" services/tests/test_wf_readiness.py -q
→ 48 passed, 1 error (fixture 'pg_store' not found) in 6.85s
```

- **48 pass** · **0 fail** · **1 not run (needs PG)**: `test_db_and_endpoints_export_give_the_same_gaps` (viết theo khuôn `test_env_importer.py::db` — seed `mcp_servers`/`mcp_credentials` 2 tenant + `reg.upsert_endpoint` → `reg.verify_endpoint`, `import_mcp_endpoints.write_export`, so `sources_from_db()` với `sources_from_file(export)` ⇒ cùng `gaps`, exit 0, origin `db`/`file`). Chạy khi có PG: `AGENTOS_TEST_PG_URL=… pytest services/tests/test_wf_readiness.py -k db_and_endpoints`.
- R-6 **không còn "pending T-5"**: pack ship `hr-h6-social-insurance.json` trên working tree đã mang 5 `declared_gaps` (structure/builder · capability/agentos · data/data_owner ×2 · file/business) ⇒ `test_wf_hr_12_reports_every_known_stage_2_gap` **xanh** (kèm `mcp_endpoints[inside,ci]` tool/mcp_team/missing khi export planned, không có gap ok cho subject đó; exit 1). Test thứ hai: export `inside/ci=verified` đóng ĐÚNG MỘT gap đó, không gì khác.

## Test theo requirement

| Req | Test |
|---|---|
| R-1 ready ⇒ 0 | `test_ready_pack_with_verified_export_is_exit_0_every_gap_ok` (28 gap, toàn ok, 8 lớp đều được chấm; `sources` block đúng) · `test_cli_ready_pack_exit_0_and_json` |
| R-1 exit 3 / 4 / usage | `test_cli_workflow_not_found_is_3` (`--pack … --workflow nope`, và WF lạ trong pack ship) · `test_cli_malformed_export_is_4` (thiếu key · JSON hỏng · pack không tồn tại) · `test_cli_requires_workflow_or_pack` (argparse 2) · `test_export_shape_is_checked_before_any_layer_reads_it` ×4 |
| R-1 JSON shape + determinism | `test_json_is_deterministic_modulo_generated_at` (2 lần bằng nhau; key cố định; by_layer/by_owner đủ 8/6 với 3 status; `gaps` đã sort layer→step→subject→status) · `test_gap_vocabulary_is_closed` |
| R-2 tool (mcp_team) | planned endpoint ⇒ missing (evidence `status=planned, base_url_set=False`) · không có dòng registry · tool không có trong catalog (ghi chú: cũng kích rule approval của pack_lint — fail-safe, assert ⊆ {tool, governance}) · `verified_against` null ⇒ missing / vắng ⇒ unknown · fixture thiếu tool · server `enabled=false` 1 tenant |
| R-2 skill (agentos) | version lạ (`sk_issue_read@9.9.9`) · declared_gap `capability` (evidence = text, fix_hint trỏ `authoring/<pack>.json`) |
| R-2 table (data_owner) | synthetic ⇒ missing · thiếu provenance ⇒ unknown + exit 2 · bảng tham chiếu không khai ⇒ missing · declared `data` (ref thắng hint) |
| R-2 file (business) | synthetic ⇒ missing · declared `file` |
| R-2 structure (builder) | declared `structure` · `built_by=scripts/pack_from_template.py` không có draft ⇒ unknown + exit 2 · `kind=other` ⇒ lớp structure, owner của gap |
| R-2 env (devops) | khoá vắng ở 1 file ⇒ missing, evidence nêu đúng file thiếu · không credential ⇒ missing mỗi tenant · không file diff ⇒ unknown cả 2 khoá · file không phải flat mapping ⇒ `SourceError` · OQ-2: tên khoá có trong `services/api/config_integrations.py` |
| R-2 test (agentos) | golden không tồn tại · thiếu `_broken` sibling (evidence `golden/no-sibling_broken.jsonl`) · không lane nhắc WF. *Recording chưa test*: cần bước máy (device) trong fixture — không "cheap", bỏ |
| R-2 governance (builder) | status tested · approval không có approver_role · RAI thiếu ở L3 (hint `docs/governance/rai/<pack>.json`) · dưới L3 không hỏi RAI |
| R-3 | `test_no_registry_gives_unknown_not_missing_and_exit_2` (tập unknown đúng = endpoint + 2 servers + aegis key + 2 credentials) · `test_definition_the_loader_refuses_still_runs_every_layer` (steps rỗng ⇒ 1 gap skill/definition, 8 lớp vẫn chạy) · `test_every_shipped_workflow_assesses_without_raising` (≥60 WF, exit ∈ {0,1,2}, mọi gap qua vocab đóng, id WF unique) |
| R-4 | `test_db_and_endpoints_export_give_the_same_gaps` (**chưa chạy — cần PG**) · `test_db_without_a_postgres_url_fails_loud` |
| R-6 | `test_wf_hr_12_reports_every_known_stage_2_gap` · `test_wf_hr_12_verified_inside_closes_only_the_endpoint_gap` |
| R-8 | `test_cli_md_report_is_vietnamese_grouped_by_owner_then_layer` (tiêu đề, "thiếu/chưa rõ/THIẾU", thứ tự `##` owner = OWNERS, `###` trong mỗi owner theo LAYERS, đếm "việc còn mở", render 2 lần byte-identical) |

## Lỗi / khoảng trống của tool (KHÔNG sửa — orchestrator áp)

1. **`_wf_readiness_sources.py:266` `read_e2e_texts`** — `path.relative_to(ROOT)` raise `ValueError` khi `e2e_dir` là đường dẫn tương đối (rglob trả path tương đối) hoặc nằm ngoài repo (tmp_path của test). Đã tái hiện: `read_e2e_texts(Path("services/tests/fixtures/wf_readiness/e2e"), …)` và tmp dir có 1 file ⇒ raise. Test né bằng path tuyệt đối trong repo + gán `sources.e2e_texts` tay. **Fix 1 dòng (L266):** `key = str(path.relative_to(ROOT)) if path.is_absolute() and path.is_relative_to(ROOT) else str(path)` rồi `out[key] = …`.
2. **Thiếu override thư mục cho test (fixture_dir / env_ci_dir / e2e_dir)** — `load_fixture` đọc hằng module `FIXTURE_DIR` (`_wf_readiness_sources.py:225`, monkeypatch được); `build_sources()` (`:276`) gọi `read_env_ci_diffs()` / `read_e2e_texts()` không tham số ⇒ CLI luôn đọc repo. Test hiện: dựng `Sources` tay + monkeypatch `FIXTURE_DIR` + monkeypatch `wf_readiness.build_sources`/`build_context` cho các test CLI. **Đề xuất (không bắt buộc vòng này):** `build_sources(*, endpoints_file=None, use_db=False, fixture_dir=FIXTURE_DIR, env_ci_dir=ENV_CI_DIFF_DIR, e2e_dir=E2E_DIR)` + `Sources.fixture_dir` để `load_fixture(server_key, directory)` nhận từ sources (sửa ở `_wf_readiness_sources.py`, không phình `_wf_readiness_layers.py` ngoài 1 đối số).
3. **CLI không có `--rai-checklist`** (pack_lint có): pack L3+ chỉ về exit 0 khi có `docs/governance/rai/<pack_id>.json` ký. Đây là đúng nghĩa "sẵn sàng thật", không coi là bug; test CLI exit 0 monkeypatch `build_context` để truyền checklist. Ghi để B quyết nếu muốn đồng bộ flag với pack_lint.
4. **Đếm "việc còn mở" trong MD đếm theo DÒNG** (1 endpoint planned hỏi ở 2 bước mcp = 2 việc; 1 credential × 2 tenant = 2 việc). Không sai spec, nhưng người đọc có thể hiểu là 2 việc khác nhau — nếu muốn đếm theo subject, sửa `_wf_readiness_report.py:141` `open_count = len({g.subject for g in mine if g.status != "ok"})`. Test hiện pin theo hành vi hiện tại (2/2).
5. Quan sát (không phải lỗi): tool không có trong catalog cũng làm `check_approvals` của pack_lint phát finding `approval` (tool lạ = write có gate) ⇒ 2 lớp mở (tool + governance). Test chấp nhận ⊆ {tool, governance}.

## Chưa làm / chờ

- `test_s1d_finish.py` chưa có case cho key overlay `declared_gaps` (ngoài danh sách file của T-4) — T-5 hoặc orchestrator thêm.
- Test "recording chưa bind" (lớp test) bỏ qua: cần bước device trong fixture.
- `--db` parity chỉ chạy được trên PG (lệnh ở trên).
