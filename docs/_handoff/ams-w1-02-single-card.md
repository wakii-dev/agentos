# ams-w1-02-single-card — Execution Prompt
> Plan: docs/specs/ams-w1-02-single-card.html (approved 2026-11-18) · Stages: 2 · Deliverables: T-1..T-9 · Issue #2259

## TASK            Một phiếu W1-02 đang mở mỗi (ticket, flow đích, giai đoạn); ghi Jira theo Monitor hiện tại; tự gắn Assignee.
## WORKING DIR     ~/agentos/tmp/wt-2259 (agentos-box), branch fix/2259-w1-02-single-card (từ origin/ci)
## OWNER DECISIONS OQ-1 business_keys theo đề xuất; OQ-2 Monitor trên phiếu thắng Monitor trên ticket.
## CONSTRAINTS     G0, G4, P1.2, P5, P8.4; không làm gap «To Do», không sửa luật Monitor INC-07.1; không commit trong stage.

## STAGES (DAG)
### Stage 1 (song song, Kiro — file không chồng)
| Agent | T | FILES TO WRITE |
|---|---|---|
| K1 | T-1, T-2 | activities/handoff.py, handoff_compile.py, handoff_single_card.py (mới), migrations/approvals_surfaced_at.py (mới) + registry, store.py (list_approvals), tests/test_2259_handoff_single_card.py |
| K2 | T-3, T-4 | packs/{,authoring/,drafts/}ams-w1-ticket-coordination.json, golden wf_ams_w1_01/02.jsonl, tests/test_s1_w1_pack.py, tests/test_2259_w1_pack.py |
| K3 | T-5, T-9 | api/_approval_actor_ready.py, api/routes_approvals.py, tests/test_approval_actor_ready.py, ui-v2 approvals components + lib + i18n en, docs/guide/*.html |
| K4 | T-6, T-7 | packs/{,drafts/,authoring/}ams-w{2,3,4}-*.json, tests/test_2259_w1_02_handoff_keys.py, docs/roadmap/decisions/<n>-ams-w1-02-assign-only-auto-approve.md |

- Exit gate: ruff; json.load mọi pack; `npm run check:fe && npm run test` (ui-v2); `scripts/test-eks.sh` trên test mới + test pack/approval liên quan, so danh sách đỏ với merge-base.
- Handoff: docs/_handoff/ams-w1-02-single-card-stage-1-done.md

### Stage 2 (Claude): golden W1-01/02 → deploy-fast api worker ui-v2 → E2E dev EKS (ticket test) → review → scan → commit → MR.
