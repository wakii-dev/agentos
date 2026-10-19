# v3-stage3-unblock — T-14 DONE

> Spec: `docs/specs/v3-stage3-unblock.html` §Open Questions **câu 10 = A** (B chọn 2026-10-19 08:07) · ledger **TD-0554**
> Vào từ: `docs/_handoff/v3-stage3-unblock-T-1-done.md` (hàm `_synth_params`) + `…-stage-4-done.md` (O-1 3/5)
> Thành phần harness: **Context** (ground luật + header thật vào bước) + **Validation** (cổng kích hoạt vẫn chặn cái không ground được). KHÔNG "làm LLM đúng hơn" (§0 bất biến 2).
> KHÔNG commit, KHÔNG push, KHÔNG deploy (đúng yêu cầu).

## 0. Kết quả một dòng

Luật có cấu trúc ghi **SAU** khi đội đã dựng giờ tới được các bước một cách **tất định**: `reconcile.tolerance` 0 → **1000**, `compare_fields` `[]` → **`["so_tien"]`** nhờ **bước `transform rename` được chèn đúng đường composer**, predicate bước kiểm tra `expr: True` → **`expr: col['_match'] != 'match'`**; cổng kích hoạt từ `['NEEDS_REFINEMENT']` → **`[]`**. Bước người dùng/AI sửa tay **giữ nguyên**; phiên cũ không có dấu vết vẫn xử đúng nhờ **so với bản composer dựng lại từ phân tích CŨ**; xoá luật thì **trở về khung + cổng chặn lại**. 7 nhóm sửa đều có test **đỏ-khi-gỡ chứng minh bằng lệnh** (§3.3).

## 1. FILES WRITTEN (đúng danh sách được phép — không chạm file ngoài)

| File | LOC (budget) | Việc |
|---|---|---|
| `services/runtime/ai/_reground_ops.py` | **375** (500) | **mới** — toàn bộ cơ chế: `params_fingerprint` · `synth_provenance` · `op_is_pristine` · `reground_draft` · `reground_analysis_change` (+ `_is_rebuildable`, `_structural_patch`, `_params_patch`, `_carry_node_state`) |
| `services/runtime/ai/team_compose.py` | 494 (500) | +1 import, 3 chỗ `op_to_skill(provenance=…)` đổi sang `synth_provenance(...)` — dấu vết tính trên params **CUỐI** (sau khi gộp ref) |
| `services/api/teams_draft_mutations.py` | **499** (500) | **+2 dòng** trong `mutate_draft`: gọi `reground_analysis_change(before, patch, fields)` ngay sau `build_patch` (trong cùng row lock) |
| `services/tests/test_reground_ops.py` | 581 (800) | **mới** — 20 test, 7 nhóm đỏ-khi-gỡ + 2 test PG thật qua cửa ghi |

**KHÔNG cần sửa** (và đã KHÔNG sửa): `_synth_params.py` (498/500 — module mới không thêm dòng nào vào đó vì nó đi qua **composer**, canonical path, chứ không gọi lại từng hàm synth ⇒ **không phải tách file**, đề xuất tách ở T-1 IR-3 vẫn còn hiệu lực cho lát sau) · `chat_worker_tools.py` (499/500 — hook ở điểm chung nên không phải thêm dòng) · `chat_requirement_change.py` · và các file của T-15 (`intake_column_check.py`, `_intake_column_refs.py`, `intake_column_thread.py`, `contract_validator.py`).

## 2. THIẾT KẾ ĐÃ CHỐT (4 mục của đề bài → hiện thực)

### 2.1 Dấu "do hệ thống sinh" — **nằm TRONG `provenance`, không mint key op mới**

```jsonc
// op do composer sinh
{"id": "op_reconcile_0", "kind": "reconcile",
 "params": {"key": ["ref"], "compare_fields": ["so_tien"], "tolerance": 1000,
            "key_normalize": [...], "left_ref": "...", "right_ref": "op_0_align_out"},
 "provenance": {"intake_idx": 0, "entry_mode": "analysis",
                "synth": {"by": "composer", "params_hash": "<sha256 canonical-json của params>"}}}
```

- **Vì sao KHÔNG `op['_synth']`:** `operation_kinds.schema.json` `$defs/operation` có **`additionalProperties: false`** ở cấp op ⇒ một key op mới làm **mọi spec fail validation**. `provenance` ngược lại là object lineage **đã mở** ("Left open (no additionalProperties) for additive lineage fields in later phases") ⇒ đặt vào đó là **0 thay đổi hợp đồng**: không regen `contracts/`, không sửa validator, không sửa FE.
  Đã verify bằng lệnh (§3.1) **và** có test đỏ-khi-gỡ (`test_the_stamp_validates_against_the_op_schema`: chuyển sang `op['_synth']` ⇒ đỏ).
- `op` còn **nguyên bản** ⇔ `sha256(canonical_json(params hiện tại)) == provenance.synth.params_hash`. Hash đổi = bằng chứng DƯƠNG rằng có người sửa, không phải suy đoán.
- Hash tính trên **params CUỐI** (sau khi `left_ref`/`right_ref`/`expected_parts` được gộp vào) — nếu tính sớm thì mọi op vừa sinh ra đã "trông như bị sửa tay" (có test ghim: `test_the_stamp_describes_the_params_that_were_persisted`).

### 2.2 MỘT hàm dựng lại — đi qua **composer**, không chép logic `_synth_params`

`reground_draft(draft, *, old_analysis, new_analysis)` chạy **composer 2 lần** (thuần tính toán, không LLM, không I/O):

| Lần | Gọi | Dùng để |
|---|---|---|
| **target** | `compose_team_from_analysis(new_analysis, tenant_id=…, samples=…)` | câu trả lời tất định cho luật MỚI |
| **baseline** | `compose_team_from_analysis(old_analysis, …)` cùng `samples` | bản composer **đã dựng** phiên này ⇒ mốc so cho op **không có dấu vết** |

> Vì composer thuần + tất định, baseline tái tạo **đúng** đội đã dựng. Đây chính là dạng **tổng quát** của luật mục (4) đề bài ("params bằng đúng output không-check của composer") — **không hardcode shape khung** (`tolerance 0`, `expr: True`) nên không drift khi composer đổi (§3.2 rules).
> Gọi `compose_team_from_analysis` **không truyền `name`** — y hệt `propose_team` (cửa `build_team` thật) ⇒ baseline khớp byte-for-byte.

Hai nhánh:

1. **`_params_patch` (cùng bộ bước, số mới)** — mỗi op nguyên bản lấy params vừa composer sinh cho **cùng `skill_id` + cùng `op.id`**, **với điều kiện wiring không đổi** (`input_ref`, `params.left_ref/right_ref`). Rồi **restamp** hash. Op có wiring lệch ⇒ **bỏ qua**: ghi `compare_fields=["so_tien"]` lên một reconcile mà nguồn phải vẫn là `so_tien_ghi` + `right_ref` trỏ `op_0_align_out` không tồn tại = **silent-wrong lúc chạy** (§0 bất biến 4). Có test đỏ-khi-gỡ riêng cho đúng guard này.
2. **`_structural_patch` (cấu trúc đổi: thêm/bỏ bước rename)** — thay `skill_specs` + `current_graph` + `team_proposal` bằng bản composer mới, **CHỈ KHI** cả 4 điều kiện: (a) có baseline; (b) `{skill_id}` hiện tại == `{skill_id}` baseline (**người dùng chưa thêm/bỏ bước nào**); (c) `{node id}` graph hiện tại == `{node id}` graph baseline (**canvas vẫn là của composer**); (d) **mọi op** đều nguyên bản. Sai bất kỳ điều ⇒ rơi về nhánh 1, **không bao giờ xoá việc của người dùng**.
   `skill_id` tất định (`op_{idx}_{kind}`) nên bước còn tồn tại **giữ nguyên id**; `position` người dùng kéo + `data.config` được **mang sang**; `parallel_groups` tính lại bằng đúng `_find_parallel_groups` mà cửa graph-ops đang dùng; cuối cùng **`assert_membership_coherent`** (invariant của chính cửa ghi) — không coherent ⇒ **từ chối dựng lại** (log + `{}`), không ship đội lệch.

### 2.3 Cửa ghi — **MỘT điểm chung: `mutate_draft`**

```python
patch, fields = build_patch(before)
from services.runtime.ai._reground_ops import reground_analysis_change  # T-14
patch, fields = reground_analysis_change(before, patch, fields)  # see its docstring
```

- **Trong cùng giao dịch/CAS**: nằm trong `with store.locked_session(...)`, sau `expect_version` CAS, trước `locked.merge` ⇒ phân tích + params dựng lại vào **MỘT commit, MỘT version**; `invalidate_trial` đánh dấu trial stale như mọi thay đổi spec. (test PG thật: `receipt.after_version == 4`, `draft_version == 4`.)
- **Phủ mọi cửa đang sống**: `_exec_submit_refined_analysis`, `_exec_apply_requirement_change` (+ `apply_requirement_change`), và **mọi cửa mới sau này** — vì chúng đều bắt buộc đi qua `mutate_draft` (đã grep: 9 call-site, không có đường khác ghi `skill_specs`/`analysis` có version).
- **Sửa tay NGAY TRONG CÙNG COMMIT vẫn được tôn trọng**: dựng lại tính trên `{**before, **patch}` ⇒ spec `apply_requirement_change` vừa sửa bị thấy là **đã sửa tay** (lệch hash) nên không bị ghi đè, các op còn lại vẫn theo luật mới. Có test đỏ-khi-gỡ.
- `patch` **không có `analysis`** ⇒ trả về nguyên trạng (commit graph/spec không kéo theo dựng lại).

### 2.4 Phiên cũ không có dấu vết

`op_is_pristine(op, baseline_op)` — **thứ tự có chủ ý**: có dấu vết ⇒ xử **CHỈ** bằng hash (một trùng hợp với baseline không được quyền ghi đè bằng chứng đó); không có dấu vết ⇒ so `params` với `baseline_op`. **Không baseline (không có `old_analysis`, hoặc composer từ chối analysis cũ) ⇒ `False` ⇒ không đụng.** Sau khi dựng lại thì **restamp** nên lần đổi luật kế tiếp không cần baseline nữa.

## 3. BẰNG CHỨNG (lệnh thật — §12)

### 3.1 `provenance.synth` qua được schema op (và key cấp op thì KHÔNG)
```
$ .venv/bin/python -c "…validate_skill_spec(spec có provenance.synth)…"
ok: True []
# gỡ sang op['_synth'] ⇒ test_the_stamp_validates_against_the_op_schema FAILED (§3.3 nhóm 6)
```

### 3.2 Tái hiện đúng shape phiên `ts_a4689bd5a0a6` → trước/sau (exit gate a + d)

Hai cột tiền **khác tên** (`so_tien` ↔ `so_tien_ghi`), đội dựng khi luật **chỉ có văn xuôi**, sau đó ghi `check {gt, 1000, amount_diff}` qua cửa chat:

```
== diff-spelling ==  cổng TRƯỚC: ['NEEDS_REFINEMENT']
  patch: ['current_graph', 'skill_specs', 'team_proposal']     ← dựng lại cấu trúc
  cổng SAU: []                                                 ← kích hoạt được
  tol: 1000   cmp: ['so_tien']   pred: expr: col['_match'] != 'match'
  chuỗi: [... , op_0_align, op_0_reconcile, op_1_detect, report_output]   ← bước rename hiện ra
  right_ref: op_0_align_out                                    ← reconcile đọc OUTPUT của bước rename
  chạy lần 2: {} (idempotent)
  xoá check: tol 0 · cmp [] · pred expr: True · right_ref so_ke_toan_noi_bo_data · cổng ['NEEDS_REFINEMENT']

== same-spelling ==  cổng TRƯỚC: ['NEEDS_REFINEMENT']
  patch: ['skill_specs', 'team_proposal']                      ← KHÔNG đụng graph (không cần bước rename)
  cổng SAU: []     tol: 1000   cmp: ['so_tien']   pred: expr: col['_match'] != 'match'
  chạy lần 2: {} (idempotent)
  xoá check: tol 0 · cmp ['so_tien'] · pred expr: True · cổng ['NEEDS_REFINEMENT']
```

Idempotent ở **cấp cửa ghi** (exit gate e):
```
pass 1 → version 4 · tolerance 1000 · [... op_0_align, op_0_reconcile, op_1_detect ...]
pass 2 → DraftNoChangeError (không bump version) · state không đổi
```

### 3.3 Test đỏ-khi-gỡ — **7 nhóm, mỗi nhóm chứng minh bằng lệnh**

| # | Cách gỡ | Kết quả |
|---|---|---|
| 1 | bỏ dòng `reground_analysis_change(...)` trong `mutate_draft` | **5 failed** (`…rule_recorded_after_the_build…`, `…raising_the_threshold…`, `…deleting_the_check…`, `…hand_edits_committed_with_the_analysis…`, `…write_door_commits_the_reground…`) |
| 2 | `op_is_pristine` bỏ kiểm hash (luôn nguyên bản) | **3 failed** (`…hand_edited_step_keeps_the_users_params`, `…blocks_the_structural_rebuild…`, `…hand_edits_committed…`) |
| 3 | bỏ nhánh baseline cho op không dấu vết | **4 failed** (gồm `…legacy_session_without_a_stamp_is_regrounded…` và chính nhóm 1 — phiên không dấu vết đứng im = lỗi TD-0554 chưa sửa) |
| 4 | bỏ guard `_wiring(op) != _wiring(fresh)` trong `_params_patch` | **1 failed** `test_params_are_not_copied_onto_a_chain_that_lacks_the_new_step` |
| 5 | quên `_restamp(op)` sau khi ghi params mới | **1 failed** `…legacy_session_without_a_stamp_is_regrounded…` |
| 6 | chuyển dấu vết sang key cấp op `op['_synth']` | **1 failed** `test_the_stamp_validates_against_the_op_schema` |
| 7 | tính dựng lại từ `before` (bỏ `{**before, **patch}`) | **1 failed** `test_hand_edits_committed_with_the_analysis_are_seen_as_hand_edits` |

Khôi phục sau mỗi lần gỡ ⇒ **20 passed**.
> ⚠️ Ghi nhận trung thực: nhóm 4 **lúc đầu KHÔNG đỏ** — bộ test ban đầu không có case nào chạm guard wiring (test "sửa tay chặn dựng lại" bỏ qua op vì nó không-nguyên-bản, chẳng cần guard). Đã **thêm test mới** đúng case (người dùng sửa bước KIỂM TRA, reconcile vẫn nguyên bản, cấu trúc cần bước rename) rồi mới đạt đỏ-khi-gỡ. Một assert khác trong test đó (`cổng còn báo != []`) cũng **sai với hành vi thật** (cổng qua được, vì predicate người dùng tự viết là hợp lệ) ⇒ đã **sửa assert theo thực tế đo được**, không nới luật (xem §5 Gap-1).

### 3.4 Exit gate
```
pytest test_reground_ops.py test_synth_detect_grounded.py test_chat_worker*.py \
       test_team_composer.py test_teams_unified_flow_be.py test_routes_teams_chat.py -q -n 4
→ 150 passed, 4 warnings
```

### 3.5 Lan toả — **0 net-new failure** (đã chứng minh trên baseline sạch)
109 file test `*teams|chat|intake|trial|activate|propose|draft|coherence|team_comp|synth|work_chain|sample_source*`:
**1700 passed**, 15 failed + 5 errors.
**Toàn bộ 15+5 là PRE-EXISTING**, chứng minh trên `git worktree add --detach tmp/wt-t14 HEAD` sạch — **cùng tên test, cùng số**:
`test_intake_builder` (2) · `test_intake_extractor::test_mock_doisoat_chain_builds_end_to_end` · `test_intake_sheet_pick_route` (4) · `test_intake_zip_upload` (1) · `test_rc6_recording_bind_trial` (1) · `test_routes_intake::TestSampleColumns` (6) + 3 ERROR `TestSessionSourceText` · `test_intake_source_metrics` (2 ERROR) → HEAD: `15 failed, 202 passed, 5 errors`; nhánh: y hệt.
`test_spec_workflow.py` (1 failed + 2 errors) cũng pre-existing → HEAD: `1 failed, 27 passed, 2 errors`. Worktree đã `git worktree remove --force`.

### 3.6 Cổng chất lượng code
```
ruff check <4 file T-14>                → All checks passed!
LOC                                     → mọi file ≤ budget (bảng §1)
lint-guardrails.sh                      → BLOCKED duy nhất: services/runtime/ai/contract_validator.py (643 > 634)
                                          ← file của T-15 đang chạy song song, KHÔNG thuộc T-14
secret-scan.sh <4 file T-14>            → BLOCK=0 WARN=0 INFO=0 CLEAN
git diff --stat (file T-14)             → teams_draft_mutations.py +2 · team_compose.py +14/-3 (mọi dòng trace về T-14)
```

## 4. §13.1 — vị trí · khuôn · canonical path · hợp đồng biên

- **Canonical path tái dùng, KHÔNG mở đường thứ hai:** params op vẫn CHỈ sinh bởi **composer** (`compose_team_from_analysis` → `synthesize_op_params`) — module mới **gọi composer**, không gọi lẻ từng hàm `_synth_params` nên không thể lệch với lúc dựng đội; op→skill vẫn CHỈ `_skill_factory.op_to_skill`; ghi draft vẫn CHỈ `mutate_draft`; projection card vẫn `project_specs_to_proposal` / invariant vẫn `assert_membership_coherent`; parallel group vẫn `_find_parallel_groups`; cột thật vẫn `sample_source_binding.read_uploaded_samples`.
- **Khuôn đã đọc làm mẫu:** `_chat_contract_feedback.py` (module riêng vì file gọi đã sát trần LOC + chỉ-một-cửa) · `test_teams_draft_coherence.py` (`_Store`/`_Locked` fake cho `mutate_draft`) · `test_teams_draft_mutations_pg.py` (`pg_store` + `TeamsSessionStore` thật) · `test_synth_detect_grounded.py` (`_analysis`/`_samples`/`_gate_codes`).
- **Hợp đồng biên — đọc CẢ HAI PHÍA:**
  | Biên | Phía A | Phía B | Verify |
  |---|---|---|---|
  | op dict ↔ schema op | `provenance.synth` | `operation_kinds.schema.json` `$defs/operation` (`additionalProperties: false`, `provenance` mở) | §3.1 + test đỏ-khi-gỡ nhóm 6 |
  | op ↔ hợp đồng contracts | `provenance.synth` | `contracts/schemas/skill-spec.schema.json` `SkillSpecOperation` (`additionalProperties: true`; TS `[k: string]: unknown`) | đọc cả 2 — additive, **0 regen** |
  | op ↔ FE | `provenance.synth` | `services/ui-v2` **không đọc op provenance** (không có op-chain surface — ADR) | grep: 0 hit ngoài `TrustReconciliation` (nghĩa khác) |
  | op ↔ cổng/badge | `provenance.synth` | `_contract_noop.op_provenance` / `is_unrefined_noop_op` (chỉ đọc `params.checks[].predicate`) | đọc code — không đụng |
  | round-trip sửa spec | `prepare_spec_edit` nhận `operations` từ model/FE | `op_is_pristine` | giữ provenance + params đổi ⇒ lệch hash (đúng); bỏ provenance ⇒ rơi về baseline (đúng); giữ cả hai không đổi ⇒ nguyên bản (đúng) — cả 3 nhánh đều **mặc định an toàn là không đụng** |
  | patch ↔ `mutate_draft` | field thêm (`skill_specs`/`current_graph`/`team_proposal`) | `CANONICAL_DRAFT_FIELDS` | cả 3 đều trong set ⇒ không vướng check `unknown` |
  | reconcile out ↔ detect in | `right_ref = op_0_align_out` | predicate `col['_match']` | trace 1 giá trị (1000) E2E ở T-1 §3.3, shape giữ nguyên |
- **Không bịa:** mọi symbol dùng (`mutate_draft`, `assert_membership_coherent`, `project_specs_to_proposal`, `DraftInvariantError`, `_find_parallel_groups`, `read_uploaded_samples`, `compose_team_from_analysis`, `validate_skill_spec`, `TeamsSessionStore.locked_session`) đã **grep/đọc/chạy** xác nhận.
- **Phạm vi tối thiểu:** 0 cờ config mới, 0 endpoint mới, 0 op/kind mới, 0 lib mới, 0 trang/tab mới. `_synth_params.py` **không đổi 1 dòng** (không phải tách file).

## 5. GAP / INTEGRATION REQUEST (file NGOÀI danh sách — KHÔNG sửa, orchestrator áp)

### IR-1 · Cửa `/refine` HTTP **không** đi qua `mutate_draft` (P2 — hiện **dormant**)
`services/api/routes_teams.py::refine_analysis` (`POST /teach/{id}/refine`) ghi `store.update(session_id, analysis=…)` **trực tiếp**, nên không được dựng lại. **Đã verify là chưa có người gọi:** `services/ui-v2/src/lib/api.ts::refineTeam` được khai nhưng **0 call-site trong FE** (grep toàn `services/ui-v2`), cửa sống là lane chat. Việc cần làm (file ngoài scope T-14): cho `/refine` đi qua `mutate_draft(action="refine_analysis", target="analysis")` — 1 chỗ sửa, dựng lại có ngay. Đề nghị ledger **P2**.

### IR-2 · Trường hợp hỗn hợp: ngưỡng mới KHÔNG được áp khi cần thêm bước mà có op sửa tay (P3)
Người dùng sửa bước KIỂM TRA + luật mới cần **thêm** bước rename ⇒ dựng lại cấu trúc bị từ chối (đúng: không xoá việc người dùng) **và** params reconcile bị bỏ qua (đúng: không silent-wrong) ⇒ **ngưỡng 1000 không được áp**, mà cổng kích hoạt lại **không báo** (predicate người dùng tự viết là hợp lệ). Người dùng vẫn thấy được trong **form Đặc tả** của bước reconcile (`compare_fields` rỗng, `tolerance` 0) nên là *resolvable*, nhưng **không phải fail-loud**. Đây đúng là phương án B chốt ở câu 10 ("ngược lại chỉ cập nhật params và để cổng báo") nên **không đổi trong T-14**; muốn fail-loud thì cần **mã cổng mới** ("luật có ngưỡng nhưng không bước nào áp") trong `contract_validator.py` — **file của T-15**. Đề nghị ledger **P3** + nhắc T-15.

### IR-3 · Tài liệu hoá `synth` ở nơi khai provenance (P3)
`operation_kinds.schema.json` `$defs/operation.provenance.description` và `work_chain.OpProvenance` (TypedDict) nên nêu `synth` cho người đọc sau (hiện chỉ mô tả `intake_idx`/`entry_mode`; schema **đã** mở nên **không bắt buộc về mặt kỹ thuật** — chỉ là tài liệu). Cả 2 file ngoài danh sách T-14.

### IR-4 · Nguồn/báo cáo **không** được dán dấu vết (P3)
`build_source_skill` (`_source_adapter.py`) và `build_report_skills` (`_intake_build_parts.py`) nằm ngoài danh sách nên op của chúng **không có `provenance.synth`** ⇒ với phiên cũ/không baseline chúng đọc là "không nguyên bản", làm nhánh dựng lại cấu trúc **bảo thủ hơn cần thiết** (phải có baseline mới dựng lại được). Không sai, chỉ hẹp hơn. Fix: dán `synth_provenance` ở 2 factory đó.

### IR-5 · Ledger + tracker (file ngoài danh sách)
- `docs/techdebt/TECHDEBT.md`: **TD-0554 → `Done`** (evidence: `services/runtime/ai/_reground_ops.py` + `services/tests/test_reground_ops.py`, 20 test, 7 nhóm đỏ-khi-gỡ, handoff này §3). Thêm IR-1 (P2), IR-2/IR-3/IR-4 (P3).
- `docs/project/tracker.md`: T-14 ✅ (tầng tất định) + 1 dòng Nhật ký; **O-1 ≥4/5 vẫn CHƯA đo lại** (xem §6).
- `services/runtime/ai/contract_validator.py` 643 > 634 đang **BLOCKED** ở guardrails — **của T-15**, cần đóng ở cổng stage.

## 6. T-14 **CHƯA** làm (nói rõ để không overstate)

- **CHƯA chạy E2E O-1 với model thật qua ingress kind** (`https://agentos.test:8443`, lane Playwright `teach`, ngưỡng ≥4/5). T-14 chứng minh **tầng tất định**: unit + cửa ghi thật + Postgres thật + cổng `contract_validate` thật đi từ `['NEEDS_REFINEMENT']` → `[]` trên **đúng shape phiên lỗi**. Đo lại 5 lượt là việc của stage E2E (cần `deploy-fast.sh` trước).
- Không `deploy-fast.sh`, không `kubectl`, không commit/push (đúng yêu cầu).
- Lane **intake** (`intake_builder.build_from_mapped`) **không** được dán dấu vết: params ở lane đó đến từ `intake.transforms` do người dùng/AI khai, không phải suy ra từ `business_rules[].check` ⇒ ngoài phạm vi câu 10. Hệ quả: draft intake chỉ được dựng lại khi nó cũng có `skill_specs` do composer classic sinh.
- Dựng lại cấu trúc **có thể đổi tên hiển thị** (`assign_team_display_names` chạy lại trên danh sách đã có bước mới) — đúng theo "dựng lại chuỗi đó qua đúng đường composer"; `skill_id`, `position`, `data.config` thì giữ.

## 7. Lệnh tái lập

```bash
PW=$(docker inspect agentos-test-pg --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n 's/^POSTGRES_PASSWORD=//p')
AGENTOPS_TEST_PG_URL=postgresql://agentos:$PW@127.0.0.1:5434/agentos_test .venv/bin/python -m pytest \
  services/tests/test_reground_ops.py services/tests/test_synth_detect_grounded.py \
  services/tests/test_chat_worker*.py services/tests/test_team_composer.py \
  services/tests/test_teams_unified_flow_be.py services/tests/test_routes_teams_chat.py \
  -q -n 4 -p no:logging                                               # → 150 passed
.venv/bin/ruff check services/runtime/ai/_reground_ops.py services/runtime/ai/team_compose.py \
  services/api/teams_draft_mutations.py services/tests/test_reground_ops.py   # → All checks passed!
bash scripts/lint-guardrails.sh        # → 0 BLOCKED cho file T-14 (còn contract_validator.py của T-15)
bash scripts/secret-scan.sh services/runtime/ai/_reground_ops.py services/runtime/ai/team_compose.py \
  services/api/teams_draft_mutations.py services/tests/test_reground_ops.py   # → CLEAN
```
