# rules-global-gitlab-tracker — Rev 4 done (#1623, R-9 / T-9)

> B duyệt phạm vi 2026-10-31: "làm đi em". Nhánh `feat/1623-claim-guard` (worktree `tmp/wt-1623`). Chưa commit (orchestrator commit).

## Files

| File | Đổi |
|---|---|
| `scripts/gitlab/claim.sh` | **mới** — một lệnh nhận việc (bash 3.2 + python3 heredoc, seam `CLAIM_GLAB`, `CLAIM_INTEGRATION_BRANCH`=ci) |
| `scripts/gitlab/issue_meta.py` | **mới** — luật nhãn/milestone dùng chung (`load_vocab`, `spec_exists`, `label_problems`, `milestone_problems`, `staged_spec_slugs`) |
| `scripts/check-commit-ref.sh` | claim check mở rộng (cùng một lần gọi python3): kiểm nhãn + milestone + spec đang sửa; FREE in lệnh `claim.sh` |
| `scripts/ci/tests/test_commit_ref_claim.py` | +10 ca (19 tổng); fake glab trả `labels` + `milestone` |
| `scripts/ci/tests/test_gitlab_claim.py` | **mới** — 12 ca, fake glab có trạng thái (ghi PUT/POST vào JSON) |
| `.kiro/steering/rules.md` | G10 (chép nguyên văn global) + P8.2 lệnh nhận việc mới |
| `docs/specs/rules-global-gitlab-tracker.html` | Rev 4: Changelog (trích B), R-9, T-9, Autonomous Decisions Rev 4; Reviewer Log không đụng |
| `~/.kiro/steering/rules.md` (ngoài repo) | G10 bullet "Claim before you start" + gate (3) |
| `~/.claude/hooks/commit-ref-guard.sh` (ngoài repo) | kiểm nhãn + milestone (GitLab), selftest 30 → 42 ca |
| `tmp/gitlab-issue-kit/` + `tmp/gitlab-issue-kit.zip` (ngoài repo) | + claim.sh, issue_meta.py, test_gitlab_claim.py, hook mới; README mục "Nhận việc"; install.sh chép claim.sh/issue_meta.py |

CLAUDE.md không nêu lệnh nhận việc cũ ⇒ không đổi.

## Hành vi hook `commit-msg` (issue của commit mở, đã gán cho mình)

| Check | Chặn khi | Lệnh sửa in ra |
|---|---|---|
| nhãn kind:: | 0 hoặc >1, hoặc ngoài `labels.json` | `glab issue update <n> --label "kind::<bug\|…>" --unlabel "…"` |
| nhãn P | 0 hoặc >1 `P<n>`, hoặc ngoài vocab | `--label "<P1\|P2\|P3>"` |
| nhãn area:: | 0 hoặc >1, hoặc ngoài vocab | `--label "area::<…>"` |
| (repo không có labels.json) | chỉ kiểm hình dạng một-mỗi-nhóm | như trên, placeholder `<…>` |
| không milestone | milestone rỗng | `bash scripts/gitlab/claim.sh <n> --spec <slug>` (hoặc `--milestone backlog`) |
| milestone lạ | ≠ `backlog` và không có `docs/specs/<m>.html` | `bash scripts/gitlab/claim.sh <n> --spec <slug>` |
| spec đang sửa (#1485) | commit A/M `docs/specs/<slug>.html` mà milestone ∉ các slug đó (`_*.html`, thư mục con bỏ qua) | `bash scripts/gitlab/claim.sh <n> --spec <slug>` |
| chưa gán | (cũ) | nay in `bash scripts/gitlab/claim.sh <n> --spec <slug>` |

Không đổi: issue đóng ⇒ qua; người khác ⇒ chặn; forge không tới ⇒ cảnh báo; skip env, merge/rebase/fixup/amend, TD-/cross-project.

## claim.sh

Từ chối: issue đóng · gán người khác ("talk to <user>") · nhãn sai (in lệnh sửa, không ghi gì) · `--spec` không có file · không `--spec` mà milestone rỗng/lạ. Làm: tạo milestone nếu thiếu (title = slug, description "Spec docs/specs/<slug>.html") · PUT issue (milestone_id, assignee_ids, add/remove_labels) · fetch `origin ci` · nhánh `feat|fix/<n>-<slug>` + worktree `<main checkout>/tmp/wt-<n>` (hoặc chỉ nhánh với `--no-worktree`; nhánh `feat|fix/<n>-*` có sẵn ⇒ dùng lại) · note "Nhận việc: nhánh `…`" (chỉ khi chưa có). Chạy lại ⇒ "already yours — no change". `--dry-run` ⇒ chỉ GET, không fetch/branch/worktree.

## Tests + số đo

- `.venv/bin/python -m pytest scripts/ci/tests/test_commit_ref_claim.py scripts/ci/tests/test_gitlab_claim.py -q` → **31 passed** (19 + 12).
- Đột biến (gỡ từng luật trong `issue_meta.py`): nhãn → 5 đỏ · spec đang sửa → 1 đỏ · không milestone → 1 đỏ · milestone lạ → 1 đỏ; khôi phục → 31 xanh.
- `bash ~/.claude/hooks/commit-ref-guard.sh --selftest` → **42 cases, 0 mismatches**; đột biến nhãn/spec-đang-sửa/không-milestone/milestone-lạ → 3/1/1/1 mismatch. `repo_facts` thật kiểm trên repo nháp (39 nhãn, spec `ui-i18n-en` staged ⇒ chặn kèm lệnh claim).
- `bash -n`: claim.sh, check-commit-ref.sh, .githooks/commit-msg, hook global, kit install.sh — ok. ruff: sạch.
- Dry-run thật (chỉ đọc): `bash scripts/gitlab/claim.sh 1623 --spec rules-global-gitlab-tracker --dry-run --no-worktree` → `#1623: dry-run, nothing written · assignee @37700 · status::doing · milestone rules-global-gitlab-tracker · branch feat/1623-claim-guard` (rc 0).
- `diff` G0–G13 global vs repo → rỗng.
- Kit: `install.sh` vào repo git nháp → `pytest scripts/ci/tests -q` → **46 passed** (python3 hệ thống không có pytest ⇒ chạy bằng `.venv` của repo).
- `scripts/secret-scan.sh` trên file đổi/mới → CLEAN.

## Kit

`/Users/koi/Documents/workspaces/agentos/tmp/gitlab-issue-kit/` + `/Users/koi/Documents/workspaces/agentos/tmp/gitlab-issue-kit.zip` (ditto `--norsrc`, không `._*`). Script build: scratchpad `build_kit.py <kit> <source-checkout>` (thêm tham số nguồn; `test_close_merged_issues.py` giữ bản kit cũ vì bản trong worktree nhắc #1591).

## Còn lại

Commit + MR (orchestrator). Bản sao trước khi sửa: scratchpad `global-rules.before-1623.md`, `commit-ref-guard.before-1623.sh`, `kit-before-1623/`.
