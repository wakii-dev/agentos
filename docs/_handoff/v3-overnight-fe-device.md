# v3-overnight-fe-device — Execution Prompt (Stage 4)
> Plan: docs/specs/v3-overnight-fe-device.html (B duyệt 2026-10-19) · Stage 0–3A đã commit · file này viết 2026-10-20 cho Stage 4 (lẽ ra phải có từ đầu — §2).

## TASK            Đưa nhánh lên `ci`: E2E hồi quy + senior review + test PG + đồng bộ tài liệu + MR.
## WORKING DIR     /Users/koi/Documents/workspaces/agentos, nhánh `feat/v3-overnight-fe-device` (rebase lên `origin/ci` 2026-10-20)
## QUYẾT ĐỊNH B    R-4 ❌ tách làm sau (OQ-R4); terminate workflow kẹt trên cụm `agentos` (đã làm: 91 run).

## ĐÃ XONG (bằng chứng)
| Việc | Kết quả |
|---|---|
| Rebase lên origin/ci | 5 commit, không conflict; backup `backup/v3-overnight-pre-rebase` |
| Deploy api/worker/ui-v2/bff | ✅; ui-v2 deploy lại 10:20 sau bản vá review |
| E2E device2 (extension) | 17/17 |
| E2E parity · teach (model thật) | 20/20 · 19/19 |
| E2E golden2 · device1 · teach_byot | 50/50 · 48/48 · 25/25 sau khi dọn 91 run kẹt (TD-0596); o3e chập chờn 1/3 (TD-0597) |
| Senior review Pass 1 | 0 P0–P1; vá 2 P1 + 1 P2 + 1 P3 kèm test; TD-0588…0595; FE vitest 556/556, tsc 0 |

## BACKLOG CÒN LẠI (DAG)
| ID | Việc | Phụ thuộc | Owner | Files | Exit gate |
|---|---|---|---|---|---|
| B1 | Test backend PG nhánh vs baseline `origin/ci` (container `agentos-test-pg` :5434, 6 chunk) | — | nền | `tmp/stage4/pg-*` | `failed.txt` nhánh ⊆ baseline (0 net-new) |
| B2 | Đồng bộ tài liệu | — | sub-agent | `docs/project/tracker.md`, `docs/project/tracker.html`, `docs/specs/v3-overnight-fe-device.html` (TO-4 + Pass 2), `docs/_handoff/v3-overnight-fe-device-stage-4-done.md` | grep: TO-4 có kết quả; tracker có dòng Nhật ký 2026-10-20 |
| B3 | Điền số PG + scan + commit | B1, B2 | orchestrator | — | `secret-scan.sh` CLEAN; pre-commit xanh |
| B4 | Push + MR vào `ci` | B3 | orchestrator | — | MR mở; merge = B |
