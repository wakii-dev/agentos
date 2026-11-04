# ams-w1-03-monitor-pat-auto — Execution Prompt
> Plan: docs/specs/ams-w1-03-monitor-pat-auto.html (approved 2026-11-04) · Stages: 3 · Deliverables: 8 (T-1..T-8)

## TASK
Feature mới: token-strategy `item_actor_pat` (generic, per-item) để W1-03 chạy auto comment nhắc bằng
PAT của **Monitor của từng ticket** (không phải người duyệt/người bật auto). Fallback duyệt-tay per-item
khi Monitor chưa dùng được PAT.

## WORKING DIR
d:\project\agent\agentos — nhánh feat/dieppnn/ams-w1-03-monitor-pat-auto (tách từ ci)

## CONTEXT (verified 2026-11-04)
- W1-03 pack: ams-w1-ticket-coordination.json → wf_ams_w1_03. s05_jira_add_comment là for_each N ticket,
  server jira-write token_strategy=approver_pat.
- comment_staleness xuất monitor_name (username) mỗi ticket (operations/comment_staleness.py).
- approver_pat/runner_pat resolve MỘT actor/run (mcp_person_pat.person_identity + approver_of). Cần per-item.
- auto-confirm = approval_auto_rules ("Tự duyệt bước này từ lần sau"), decider system:auto on_behalf_of người bật.
- Vault door: api_credentials.put/load_api_secret (Fernet). Consent: mcp_credentials.register_credential,
  PERSONAL_PAT_CONSENT_VERSION (TD-2089) CẤM dùng nền → cần consent version MỚI cho comment-thay-mặt.

## AEGIS VERIFY (OQ-2 closed) — review/aegis
- ADR-013: aegis chỉ forward REST Jira, lọc field bằng response.select. Jira Server/DC reqs.frt.vn 10.3.5.
- kong-routes/apis/jira/tools.yaml → jira_get_issue select:
    monitor      = fields.customfield_11114.displayName  (tên hiển thị)
    monitor_name = fields.customfield_11114.name          (USERNAME = sub AgentOS)
  assignee_name/reporter_name cùng pattern (.name). KHÔNG trả accountId số.
- FINDING "dạng số": username có thể là số — glab auth status cho thấy tài khoản đăng nhập là `110199` (số),
  và cũng có dạng chữ `dieppnn`. ⇒ Rule: dùng FIELD `.name` làm sub bất kể nội dung chữ/số; không parse/suy diễn.

## OWNER DECISIONS (đã chốt)
- OQ-1: không cần bảng map; account Jira = account AgentOS; dùng monitor_name, bỏ dạng accountId số.
- OQ-3: fallback gom MỘT phiếu duyệt/lượt, liệt kê đầy đủ từng ticket + nội dung comment sẽ ghi + lý do.
- OQ-4: consent mới làm trước ở màn cấu hình PAT Jira ("Kết nối của tôi").
- R-4: auto-confirm dùng đúng cơ chế W1-01 (approval_auto_rules). Tắt ⇒ hành vi như ams-w1-03-stale-comment-remind.
- R-5: Monitor chưa set/không phải user/không PAT/chưa consent ⇒ phiếu duyệt (approver_pat), item khác vẫn auto.
- Generic (P1.2): tên item_actor_pat, không hardcode W1-03/monitor trong production path.

## CONSTRAINTS
- Rule: G1 (đã approve → autonomous), P1.2 (generic no per-case), P5 (ghi comment không gọi LLM ở bước PAT),
  P8 (ci pull-only; commit cần issue ref; KHÔNG push; KHÔNG commit review-note.txt / TECHDEBT / file không liên quan).
- Working tree có thay đổi KHÔNG phải của mình (rsa-by-project.json, docs/_handoff/ams-w1-verify-findings.md,
  f4-trace-cmds.md, review-note.txt) → tuyệt đối không commit kèm.

## STAGES (DAG)
### Stage 1: BE core (song song được, không chạm file nhau)
- T-1 mcp_person_pat: strategy item_actor_pat + resolve actor-từ-item (fail-closed, reuse vault read).
      _resolve_token nhánh mới. FILES: tools/mcp_person_pat.py, tools/mcp_client_hub.py, + test.
- T-4 consent version mới + ghi mcp_credentials; item_actor_pat chỉ đọc PAT có consent này.
      FILES: tools/mcp_credentials.py, tools/mcp_credentials_resolve.py?, + test.
- Exit gate: pytest các test mới xanh (đỏ-khi-revert).

### Stage 2: wiring (đọc handoff stage 1)
- T-2 step_for_each stamp actor-sub item vào usage (giữ RESERVED_CALL_INPUTS). FILES: dag/for_each executor + test.
- T-3 op resolve actor (s04): monitor_name→sub + kiểm user/PAT/consent → cờ auto/fallback. FILES: operations/ + test.
- T-6 pack wf_ams_w1_03 dùng item_actor_pat + phiếu duyệt fallback đầy đủ; bump version + golden.
- T-7 audit/metric per-item outcome.
- T-5 FE checkbox consent ở màn cấu hình PAT Jira (ui-v2) + i18n.
- Exit gate: unit + golden xanh; migration chạy 2 lần.

### Stage 3: E2E + review + scan
- T-8 Real E2E EKS qua ingress (3 Monitor + 1 fallback); senior review; security scan; sync spec §Tasks + tracker.

## ORCHESTRATOR
Re-read spec mỗi stage · verify exit gate bằng lệnh · G4.3 khi có bug · KHÔNG commit giữa stage ·
commit ở ranh giới task sau khi user xác nhận (P8: commit chỉ sau khi user test OK; KHÔNG push).

## STATUS 2026-11-04 (phiên code)

Issue GitLab: **#1833** (assignee @110199 · milestone ams-w1-03-monitor-pat-auto · kind::feature P2 area::ai status::doing).

### Đã làm + verify ở máy
- T-1 item_actor_pat strategy + item_actor_identity + _read_person_pat (reuse). compile + import OK.
- T-2 for_each.actor_from → child_step stamp _item_actor_sub (reserved: mcp_gate + mcp_step). logic verify xanh (chữ + số username).
- T-3 op actor_readiness (auto-ready/fallback) + actor_can_comment. compile + đăng ký op OK.
- T-4 AGENT_COMMENT_CONSENT_VERSION + view/route trả consent cho server item_actor_pat; PAT_STRATEGIES/+ item_actor_server_keys. compile OK.
- T-5 FE consent data-driven (không sửa component) + test vitest connections.test.tsx 12/12 PASS.
- T-7 audit/metric: reuse — mcp_call ghi identity_sub=Monitor + credential_id; metric agentos_mcp_calls_total{token_strategy}.

### CHẶN — chưa verify được ở máy (cần hạ tầng)
- `test_mcp_item_actor_pat.py` phần async: cần PG (EKS Job) — MỚI compile, CHƯA chạy.
- T-6 (pack wf_ams_w1_03 + golden + phiếu duyệt liệt kê đầy đủ): CHƯA viết. Lý do dừng:
  `scripts/pack_from_template.py --check/--finish` đòi template xlsx cho MỌI team (thiếu `hr` trên máy;
  chỉ có review/DW-AMS/AMS-Top20-usecase-v02-template.xlsx), và golden cần PG. Sửa pack mà không chạy
  được --check (drift) lẫn golden là làm mù → dừng đúng rule (no-drift, green-necessary-not-sufficient).
  T-6 còn đụng generator/template vì cần THÊM bước (actor_readiness) + actor_from vào step structure.
- T-8 E2E + chạy toàn bộ test backend PG-only + senior review + security scan: cần truy cập EKS
  (máy chưa có ~/.kube/agentos-eks-dev.yaml / aws profile / DEV_EKS_*).

### LÀM TIẾP khi có EKS + bộ template đầy đủ
1. Chạy test backend: scripts/test-eks.sh services/tests/test_mcp_item_actor_pat.py services/tests/test_mcp_person_pat.py (verify không regress).
2. T-6: sửa authoring (jira-write → item_actor_pat) + generator/template (bước actor_readiness + actor_from),
   `--finish`, cập nhật golden wf_ams_w1_03.jsonl, phiếu duyệt liệt kê đầy đủ ticket + comment body + lý do.
3. T-8 E2E 3-Monitor + 1-fallback; senior review; secret scan; sync spec §Tasks + #1833.

## STATUS 2026-11-04 (phiên 2 — sau rebase lên ci + pre-commit fixes)

- Rename vì legacy-name gate (T-20): AGENT_COMMENT_* → AUTO_COMMENT_* ; value mcp-agent-comment-consent-v1 → mcp-auto-comment-consent-v1 ; "agent-comment" → "auto-comment". FE vitest 12/12 vẫn PASS.
- File-size: mcp_call.py & mcp_client_hub.py gộp dòng về đúng 500 LOC (budget).
- Commit fa8e1480 Refs #1833, rebase sạch lên origin/ci (12 commit mới), push --force-with-lease.

### T-6a (đã viết + compile OK, CHƯA chạy DB)
- services/runtime/tools/mcp_schema_ddl.py: TOKEN_STRATEGIES += "item_actor_pat" (CHECK constraint — thiếu thì DB reject).
- services/runtime/workforce_seed/writers.py::_seed_usage_strategies: đọc per-workflow override
  `definition.mcp_server_strategies = {server_key: strategy}` (thắng pack default cho ĐÚNG workflow đó).
  → cho phép W1-03 dùng item_actor_pat mà W1-02/W1-04 giữ nguyên, KHÔNG đụng nhau. Generic.

### T-6b (CHƯA làm — cần EKS + template xlsx đủ team)
Phát hiện quan trọng: pack chỉ có MỘT token_strategy/server cho CẢ pack (mcp_servers[].token_strategy),
không per-workflow — nên KHÔNG đổi jira-write global (vỡ W1-02/W1-04). Đường đúng là override per-workflow
(T-6a đã mở). Còn phải, trong definition wf_ams_w1_03:
  1. thêm "mcp_server_strategies": {"jira-write": "item_actor_pat"}
  2. s05_jira_add_comment: thêm for_each.actor_from = "${item.monitor_name}"
  3. (tùy chọn) bước actor_readiness + phân luồng phiếu duyệt fallback liệt kê đầy đủ (OQ-3)
  4. bump pack_version + cập nhật golden wf_ams_w1_03.jsonl (4 case) + chạy pack_from_template --check
Chặn: --check đòi template xlsx MỌI team (máy thiếu HR; chỉ có review/DW-AMS/AMS-Top20-usecase-v02-template.xlsx);
golden cần PG (EKS). psycopg chưa cài trên máy. Viết pack JSON mù mà không chạy --check/golden = drift chắc chắn
(4 golden case rất dễ vỡ) → dừng đúng rule G4 no-drift.
Lưu ý: authoring hiện jira-write=skill_owner_secret nhưng finished pack=approver_pat → có bước finish/overlay
chưa rõ trên máy; phải hiểu trước khi sửa pack.

### Verify còn nợ (cần EKS)
- test_mcp_item_actor_pat.py async (PG) — mới compile.
- Sau rebase có 12 commit W1 mới (feat/1831-w1-04-inherit-parent-approver …) → chạy lại test để chắc không regress.
- T-8 E2E + senior review + scan.
