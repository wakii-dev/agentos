# v3-digital-workforce — chặng 0e: xoá FE legacy `services/ui` — DONE

> B duyệt 2026-10-15 (TD-0407 / TD-0408). v3 chỉ dùng `services/ui-v2`; cây v2 vẫn còn ở repo `frt-aix-bo`.
> **KHÔNG commit** (theo yêu cầu). Thay đổi đã **staged** đúng phạm vi; WIP có sẵn của người khác để nguyên.

## 1. Kết quả một dòng

`services/ui/**` (678 file tracked, 6.9 MB) đã xoá khỏi repo cùng Dockerfile, 4 gate FE chỉ-của-v1, 1 generator mồ côi và 2 test parity không có hợp đồng tương đương ở `ui-v2`. Mọi tham chiếu code/config còn lại trỏ `services/ui-v2`. **Không thêm net-new test failure; `lint-guardrails.sh` giữ nguyên exit 0 / 60 warning = bằng baseline `HEAD`.**

## 2. EXIT GATE — kết quả thật (đã chạy)

| Gate | Lệnh | Kết quả |
|---|---|---|
| Cây đã xoá | `test -d services/ui` | **MISSING (ok)** — `git rm -r` 678 file + `rm -rf` phần còn lại trên disk |
| Không còn tham chiếu | `grep -rn 'services/ui/' --include=*.py --include=*.sh --include=*.yml --include=*.yaml --include=Makefile --include=*.mjs . \| grep -v ui-v2 \| grep -v ^./docs/` | **rỗng** |
| Code-health | `bash scripts/lint-guardrails.sh` | **exit 0**, `PASSED WITH WARNINGS: 60` — baseline `HEAD` (worktree) cũng **exit 0 / 60** ⇒ không thêm error/warning |
| Test đã sửa | `pytest` (xem §5) với `AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test`, `AGENTOS_DB_URL` cùng giá trị | **26 passed** (4 file nhóm 1) · **64 passed / 1 failed đỏ-có-sẵn** (nhóm 2) · **53 passed / 1 failed đỏ-có-sẵn** (assurance) |
| Thu gom cả suite | `pytest services/tests --collect-only -q` | **11540 collected, 0 error** (không vỡ import nào do xoá) |

⚠️ Dùng container `agentos-test-pg` (127.0.0.1:**5434**) như yêu cầu — KHÔNG dùng PG của cluster v2.
`conftest` yêu cầu đúng tên biến `AGENTOPS_TEST_PG_URL` (đã verify `services/tests/conftest.py:526,589`).

## 3. Đã xoá (9 file ngoài cây `services/ui`)

| File | Lý do |
|---|---|
| `infra/docker/ui.Dockerfile` | chỉ phục vụ `services/ui` (`COPY services/ui/ ./`) |
| `scripts/check-fe-tokens.mjs` + `scripts/.fe-checks-allowlist.json` | gate token **riêng cây v1**. Đã đo: trỏ sang `ui-v2` cho **470 violation + 34 allowlist quá hạn** ⇒ không port 1:1 → **TD-0410** |
| `scripts/check-pwa-manifest.mjs` | cần `public/manifest.webmanifest`; `ui-v2` **không có** thư mục `public/` |
| `scripts/post-visual-diff-comment.mjs` | chỉ dùng bởi job `e2e-visual-regression` (baseline ảnh nằm trong cây đã xoá) |
| `scripts/gen-expr-vocabulary.py` | output duy nhất là artifact FE đã xoá → **TD-0413** |
| `services/tests/test_session_contract_ui_parity.py` | `ui-v2` KHÔNG có `sessionContracts.ts` / `api-errors.ts` / `i18n/{en,vi}.json` ⇒ **không có hợp đồng tương đương**. Vế backend vẫn pin ở `test_session_remediation_routes_pg.py` (34 ref code/status) + `test_error_contract_*`. **KHÔNG uốn assertion** sang `'agent'` (TD-0408) |
| `services/tests/test_fe_be_op_taxonomy_pin.py` | `ui-v2` **không có op-chain surface** (grep `OP_TO_*`/`opChain` = rỗng) theo ADR `adr-v2-experience-layer-no-opchain-surface.html` |

**Phục hồi khi cần:** `git show <commit-trước>:<path>`.

## 4. Test parity: 3 hàm bị xoá (KHÔNG nới assertion)

Phát hiện muộn vì các test này dựng path bằng **segment** (`parents[1] / "ui" / "src"`), không khớp grep `services/ui/`. Cả 3 **xanh ở baseline** ⇒ do lần xoá này, đã xử lý:

| Test | Xử lý |
|---|---|
| `test_discrepancy_clusters::test_message_catalog_placeholders_match_evidence_contract` | **xoá hàm** — đọc i18n `en.json`/`vi.json` của cây cũ; `ui-v2` không có i18n (không `react-intl`, copy Việt inline `lib/labels.ts`) |
| `test_intake_extractor::test_r08_flag_i18n_labels_present_both_locales` | **xoá hàm** — cùng lý do |
| `test_expr_vocabulary_parity::test_committed_fe_artifact_matches_full_language_contract` | **xoá hàm**, giữ `test_runtime_metadata_is_complete` (thuần BE) → **TD-0413** |

Mỗi chỗ xoá để lại comment `NOTE (TD-0407, …)` nêu rõ **mất gì** và **điều kiện phục hồi** — không im lặng.
`test_ma5_ui_alignment::test_ui_run_detail_imports_all_panels` cũng **xoá** (đọc `RunDetail.tsx` đã mất; `ui-v2` chưa có màn run-detail) → **TD-0411**; 3 test tên-nhân-viên trong file đó giữ nguyên.

## 5. Lệnh test đã chạy (dán lại để tái lập)

```bash
export AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test
export AGENTOS_DB_URL="$AGENTOPS_TEST_PG_URL"

# nhóm 1 — file sửa tham chiếu/bỏ test FE  → 26 passed
.venv/bin/python -m pytest services/tests/test_ma5_ui_alignment.py \
  services/tests/test_error_contract_inventory.py \
  services/tests/test_routes_teams_trial_readiness.py \
  services/tests/test_routes_teams_trial_lifecycle_pg.py -q

# nhóm 2 — file gỡ hàm parity FE       → 64 passed, 1 failed (đỏ có sẵn)
.venv/bin/python -m pytest services/tests/test_expr_vocabulary_parity.py \
  services/tests/test_discrepancy_clusters.py services/tests/test_intake_extractor.py -q

# assurance (fixture path → ui-v2)      → 53 passed, 1 failed (đỏ có sẵn)
.venv/bin/python -m pytest scripts/ci/tests/test_assurance_manifest.py \
  scripts/ci/tests/test_assurance_bootstrap.py -q -p no:cacheprovider -o addopts=''

ruff check <các file đã sửa>            # All checks passed!
```

## 6. Đỏ CÓ SẴN — đã chứng minh trên baseline, KHÔNG phải do chặng này (→ TD-0415)

Chứng minh bằng `git worktree add --detach tmp/wt-head HEAD` rồi chạy **cùng lệnh** (worktree đã remove sau khi đo):

| Test | Baseline `HEAD` | Working tree |
|---|---|---|
| `test_intake_extractor::test_mock_doisoat_chain_builds_end_to_end` | **FAILED** (1 failed / 18 passed) | FAILED — y nguyên |
| `test_assurance_manifest::ManifestCoverageGuards::test_every_tracked_path_is_classified` | **FAILED** — 441 path tracked không được phân loại (`.audit/security-skips.log`, `contracts/**`…), diff 33166 ký tự | FAILED — cùng diff 33166 ký tự |

⇒ **Branch không thêm net-new failure.**

## 7. Quyết định tự chọn (Autonomous Decisions) — cần B biết

1. **Re-baseline ratchet error-contract (→ TD-0414).** `scripts/error_contract_inventory.py` quét FE: trỏ `services/ui/src` → `services/ui-v2/src`. Ratchet báo **5 risk MỚI** (đo trước khi sửa) ⇒ **nếu không re-baseline thì pre-commit bước E + job `error-contract-check` chặn MỌI commit**. Đã regenerate `docs/reports/error-contract-inventory.{json,html}` (frontend_findings 55, raw_render_risks 5, backend_parse_errors 0) → gate **exit 0**. 2 file này **ngoài danh sách FILES TO WRITE** nhưng do script in-scope sinh ra; 5 call-site được grandfather đã liệt kê đủ trong TD-0414 để không bị "nới gate trong im lặng". *Phương án khác cho B: sửa 5 call-site trong `services/ui-v2` (ngoài scope lần này) rồi re-baseline về 0.*
2. **Xoá 3 job Playwright** (`e2e-smoke`, `e2e-full`, `e2e-visual-regression`) thay vì trỏ sang `ui-v2`: project `auth-setup`/`smoke`/`contracts`/`visual-regression` + baseline ảnh nằm trong cây đã xoá; `ui-v2` chỉ có project `kb-auth` + `kb`. Trỏ bừa sẽ ra job đỏ/0-test. Đã để **comment trong `.gitlab-ci.yml` nói rõ "đừng coi việc thiếu job E2E là gate đã pass"** → **TD-0411**.
3. **`.github/workflows/ci.yml`**: bỏ 6 step `UI *` (ui-v2 đã có step riêng từ trước), `cache-dependency-path` → `services/ui-v2/package-lock.json`. Mất **coverage gate FE** (`test:fe:coverage` không có bản `ui-v2`; không tự thêm script vào `services/ui-v2` vì ngoài scope) → ghi TD-0410.
4. **3 sửa comment-only NGOÀI danh sách file** (`services/runtime/text_utils.py`, `services/runtime/migrations/tenants.py`, `services/api/auth.py`): bắt buộc để EXIT GATE sạch — chúng là chỉ dẫn **sai sự thật** trỏ file đã xoá ("The FE mirror is … keep the two in lock-step"). Không đổi code, chỉ đổi lời.
5. **`.kiro/steering/rules.md`**: ngoài §3.4–§3.9 còn sửa 4 chỗ **cùng file** đã thành chỉ dẫn sai (§5.2 `.dockerignore`, §5.4 lệnh test FE, §5.5, §8.6 bước 9).

## 8. rules.md — §3.4–§3.9 sau khi sửa

- **§3.4 (INV-1)**: giữ **invariant** (các bước là MỘT workflow, MỘT state container durable là SoT), bỏ path đã chết. Ghi rõ: **wizard "Dạy việc" của v3 = T-4, CHƯA CÓ** (`docs/specs/v3-digital-workforce.html` dòng 453, trạng thái ⬜). `ui-v2` hiện chỉ có **wizard shell Tier-0/1** (`components/wizard/`) — **không có reducer SoT** (grep `DraftState|draftReducer|PHASES` trong `ui-v2` = **rỗng**).
- **§3.5 (INV-2)**: `ui-v2` **cố tình không có op-chain edit surface** (ADR). Invariant giữ nguyên dạng "điều kiện bắt buộc NẾU surface quay lại".
- **§3.6**: bỏ tên symbol đã xoá, giữ nguyên 7 BLOCK + 5 câu gate.
- **§3.7**: **scope rule FE = `services/ui-v2`**. Bảng anti-pattern trỏ entry-point thật đã verify: `lib/api.ts` + `lib/http.ts` + `lib/queryClient.ts` (TanStack Query), `useNavigate()` + `lib/nav.ts`, token `src/styles.css` `@theme` (Tailwind v4). Nêu thẳng: enforcement hiện chỉ còn eslint diff-scoped + `check:fe`; **rời gate** = scanner token repo-wide (TD-0410) và i18n `en`==`vi` (ui-v2 không có i18n).
- **§3.9**: 7 dòng FE cũ → 5 dòng mới; **đã verify tồn tại từng path** (18/18 OK).

## 9. Nợ mới ghi ledger

| ID | Sev | Nội dung |
|---|---|---|
| TD-0410 | P2 | Không còn ratchet token/palette repo-wide cho FE (+ mất i18n-balance, coverage FE) |
| TD-0411 | P2 | CI không còn job Playwright; `ui-v2` có `e2e:kb` nhưng chưa có job + 2 test wiring FE đã xoá |
| TD-0412 | P3 | Tham chiếu chết **ngoài scope**: `contracts/naming-map.json` glob `services/ui/**`, 6 dòng `.gitignore`, `infra/docker/ui-nginx.conf` mồ côi, `scripts/check-prototype-coverage.mjs` mồ côi |
| TD-0413 | P2 | Mất pin FE↔BE expr-vocabulary (artifact + generator + test) |
| TD-0414 | P2 | 5 raw-render risk của `ui-v2` được grandfather vào baseline error-contract |
| TD-0415 | P2 | 2 test đỏ **có sẵn** (chứng minh trên worktree HEAD) |

TD-0407 / TD-0408 → **Done (working tree 2026-10-15)**.

## 10. ⚠️ CHẶN TRƯỚC KHI CHẠY BOOTSTRAP — việc PHẢI làm ngay (ngoài scope lần này)

`infra/helm/**` **không nằm** trong FILES TO WRITE nên **chưa sửa**, nhưng cây FE đã mất ⇒ 2 chỗ sẽ **vỡ**:

1. `infra/helm/bootstrap/install-all.sh:110` — `docker build -t agentops-ui:dev -f infra/docker/ui.Dockerfile` → **Dockerfile không còn** ⇒ `bash infra/helm/bootstrap/install-all.sh` (quick-start trong README) **fail**. Kèm dòng `117` (`kind load agentops-ui:dev`) và `158` (`helm upgrade --install agentops-ui`).
2. `infra/helm/agentops-ui/` (Chart.yaml + values.yaml) — chart của FE đã xoá, cần remove; `agentops-ui-v2` đã có sẵn và không bị ảnh hưởng.

`scripts/deploy.sh` và `scripts/deploy-fast.sh` (trong scope) **đã** gỡ target `ui` nên hai lối deploy nhanh không bị ảnh hưởng. Khuyến nghị: 1 MR nhỏ `infra` gộp với TD-0412.

## 11. Trạng thái git khi bàn giao

- **Staged**: đúng 687 deletion (678 `services/ui/**` + 9 file ở §3) + 28 file sửa. `git diff --cached --name-status` khớp danh sách FILES TO WRITE (+ 3 comment-only ở §7.4 + 2 file generated ở §7.1).
- **KHÔNG commit, KHÔNG push.**
- **Để nguyên (WIP có sẵn, không phải của chặng này):** `services/bff/`, `services/edge-gateway/`, `apps/`, `docs/_handoff/v3-digital-workforce-stage-0d-bff-done.md`, `docs/architecture/AgentOS-v0.1.zip` (và `AgentOS.zip` bị xoá sẵn trên disk), 4 file `docs/architecture/**` đang `M`.
  ⚠️ `git add -A` ở repo-root sẽ kéo cả khối WIP này vào commit — **hãy commit theo path**, đừng `-A`.
- `docs/techdebt/TECHDEBT.md` đã có sẵn thay đổi chưa commit của người khác (sửa dòng TD-0366/0367/0368) **trước** khi tôi ghi thêm TD-0410…TD-0415 — commit file này sẽ mang theo cả phần đó.
