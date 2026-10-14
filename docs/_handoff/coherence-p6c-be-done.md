# Coherence P6c-BE — done (debt for consistency)

> Branch `harden/uc10-succeed`. Behavior-preserving split of `services/api/routes_teams.py`
> (1390 LOC → 322) + surgical old-data compat scan. **No commit/push** (per task). Prose VI; code EN.

## Tóm tắt

`routes_teams.py` đã phình tới **1390 LOC** (3.5× guardrail 400). P6c-BE là một **MECHANICAL,
behavior-preserving MOVE**: tách các nhóm endpoint theo phase thành các sibling router module
(mỗi module `APIRouter(prefix="/v1/teams")`, include riêng trong `app.py` — đúng pattern
`routes_teams_directives`/`routes_teams_chat` đang dùng). FastAPI gộp các router cùng prefix → 15
endpoint đăng ký byte-identical. Không đổi logic, không đổi hành vi endpoint.

Đã chạy baseline TRƯỚC khi sửa (885 passed / 5 skipped / 0 failed) và SAU split (= y hệt 885/5/0)
để chứng minh behavior-preserving.

## 1. Modules extracted (LOC — mỗi module <500, main <400)

| Module | LOC | Nội dung |
|--------|-----|----------|
| `services/api/routes_teams.py` | **322** | (giữ lại) recruit/analyze: `POST /from-requirement`, `GET /{id}/stream` (SSE), `POST /{id}/refine` + `_detect_required_sessions` + re-exports |
| `services/api/routes_teams_drafts.py` | 270 | list / detail / meta / delete + `_draft_summary`, `_hydrate_recording_bindings` (F-31), `_active_domain_slugs`, `DraftMetaBody` |
| `services/api/routes_teams_propose.py` | 261 | `POST /{id}/propose` + `_analysis_input_hash` + `_ensure_and_attach_specs` |
| `services/api/routes_teams_trial.py` | 213 | `POST /{id}/trial` + `_trial_mode_to_runner`/`_summarize_trial`/`_build_session_agent_map` + `TrialBody` |
| `services/api/routes_teams_activate.py` | 182 | `POST /{id}/validate` + `POST /{id}/activate` + `ActivateBody` (consume `_teams_contract` + `_teams_gates`) |
| `services/api/routes_teams_specs.py` | 193 | spec GET/PATCH + fetch-source/fetch-secret + `SpecEditBody`/`FetchSourceBody`/`FetchSecretBody` |
| `services/api/_teams_gates.py` | 125 | **(no router)** gate helpers `_intake_structured_enabled_flag`/`_publish_gate_enabled`/`_publish_gate_block_reason`/`_intake_dry_run_gate_satisfies` + `_PUBLISH_GATE_FLAG` |

Tổng 7 file API = 1566 LOC (so với 1390 ở 1 file — chênh ~176 do docstring header mỗi module + import block; mỗi file giờ <500, dễ đọc/sửa).

## 2. Files modified (ngoài 6 module mới)

- `services/api/app.py` — thêm import + `include_router` cho 5 endpoint module mới (ngay sau `routes_teams.router`; thứ tự không ảnh hưởng — không có path/method trùng).
- `services/api/routes_teams.py` — rewrite gọn; **re-export** cho external lazy importer giữ nguyên path `services.api.routes_teams.X`: `_analysis_input_hash` (← propose), `_hydrate_recording_bindings` (← drafts), `_publish_gate_block_reason`/`_intake_dry_run_gate_satisfies` (← gates) + giữ các re-export test-fixture từ `_teams_helpers`. Bỏ 2 dead import (`llm_mock_enabled`, `sse_bus` — chỉ ở dòng import, không dùng).
- `services/tests/test_routes_teams.py` — `TestPublishGate._enable_gate` đổi patch target sang `routes_teams_activate._publish_gate_enabled` (xem §4 boundary).
- `docs/design/teams-wizard-coherence.html` — append section "Stage P6c-BE" (W2 SDD).

## 3. Invariants P2a/P2b — preserved byte-for-byte

- **P2a convergence guard**: `cached_proposal.get("source") == "intake"` → `/propose` trả AS-BUILT, NEVER recompose, bất kể hash drift. → `routes_teams_propose.py:175` (exit gate 4 grep xác nhận).
- **P2b single-composer path**: `compose_team_from_analysis` (op→agent). KHÔNG có `propose_team()` composition call trong bất kỳ `routes_teams*.py` nào (grep `propose_team\(` = rỗng).

## 4. Boundary fix (§5.3) — monkeypatch qua module-object

Bug tôi suýt miss (grep string-path không bắt): `TestPublishGate._enable_gate` patch gate helper qua
**module object**: `import services.api.routes_teams as rt; monkeypatch.setattr(rt, "_publish_gate_enabled", …)`.
Sau split, `activate` (ở `routes_teams_activate`) resolve `_publish_gate_enabled` từ namespace của chính nó
(import từ `_teams_gates`), nên patch trên `routes_teams` vô tác dụng (và `routes_teams` không còn attr đó).
→ Fix: đổi patch target sang `routes_teams_activate._publish_gate_enabled` (đúng nơi `activate` lookup) —
**tương đương byte hành vi forced-ON cũ**, chỉ theo symbol đã move. 6 test fail → 8/8 pass.

Các consumer khác (chỉ IMPORT trực tiếp, không patch) đã được re-export xử lý: `test_intake_dry_run_gate`
(`from routes_teams import _publish_gate_block_reason` + gọi trực tiếp), `chat_agent_tools`/`routes_intake`
(`_analysis_input_hash`), `routes_workflows`/`_teams_trial_binding` (`_hydrate_recording_bindings`). Đã assert
re-export trỏ về CÙNG object (identity).

## 5. Item 2 — old-data compat scan: KHÔNG còn gì remove an toàn

Scan teams/intake BE (`routes_teams*`, `_teams_*`, `routes_intake`, `_intake_*`, activate bridge, composer BE-facing surface).
**Các stage trước (P2a/P2b/P6a/P6b) đã retire toàn bộ old-compat rồi**:

- `team_composer_mock`/`mock_compose` — **file không còn tồn tại**, 0 live importer (chỉ docstring/test nhắc tới khái niệm đã retired). Không có gì để xoá.
- LLM agent-decomposition + random "An &lt;tên&gt;" naming + synthesize agent-attachment cho classic propose — đã retire ở P2b.
- `persona_registry` đã wipe old role-named teams ở P6a (no migration).

**KEPT (legit-and-current, đã verify KHÔNG phải old-shape)** — per task:
- `source:"intake"` — cờ convergence P2a do bridge set (KEEP).
- `propose_team` thin wrapper + no-op `mock`/`llm` params — dùng bởi conversational `build_team` executor (`chat_agent_tools`) + tests; signature back-compat cho caller HIỆN TẠI (task nói KEEP nếu còn dùng → còn dùng).
- propose idempotency cache; `_ensure_and_attach_specs` spec-heal (root-fix, không phải compat); `preserve_trial_status_if_unchanged` (idempotent re-confirm hiện hành).
- filter `predicate` raw-expr mode; `provenance` optional (structural ops không có); `.get("agents") or []` null-safety; in-memory store fallback (test infra).

→ Không remove gì ở item 2 (đúng guidance "If unsure → LEAVE + note"). Debt chính (file size) đã xử lý ở item 1.

## 6. Exit-gate outputs (verify by command)

**Gate 1 — LOC** (`wc -l`): routes_teams **322** (<400) · drafts 270 · propose 261 · trial 213 · activate 182 · specs 193 · gates 125 — mỗi file <500. ✅

**Gate 2 — import**: `import services.api.app` → `IMPORT OK; 28 /v1/teams routes registered`. ✅ (15 route gốc của routes_teams đều hiện diện đúng 1 lần; tổng 28 = + directives + chat + intake + telemetry — verified bằng enumerate (method,path) từ live app).

**Gate 3 — pytest** (`-k "routes_teams or propose or compose or team or intake or activate or golden or coherence"`):
- baseline (pre-split): `885 passed, 5 skipped, 4763 deselected, 0 failed`
- **post-split (final): `885 passed, 5 skipped, 4763 deselected, 0 failed`** ✅ (= baseline, sau fix boundary §4)

**Gate 4 — convergence guard** (`grep -rnE "propose_team\(|cached_proposal.*source.*intake" services/api/routes_teams*.py`):
```
services/api/routes_teams_propose.py:175:        and cached_proposal.get("source") == "intake"
```
→ guard còn nguyên; KHÔNG có `propose_team()` composition call. ✅

## 7. Scope notes / lưu ý cho người sau

- **KHÔNG commit** (per task). Diff của tôi = 10 file: 4 modified (`app.py`, `routes_teams.py`, `tests/test_routes_teams.py`, SDD html) + 6 module mới. Không introduce secret nào (pure mechanical move + đổi 1 patch target + append HTML doc) → security scan (W5/§6) chỉ fire khi commit/push, hiện không commit.
- `git status` còn thấy các file FE (`services/ui/.../AgentProfilePanel.tsx`, `agent-spec.ts`, `AgentProfileChat.tsx`, `AgentSourceSection.tsx`, `AgentSpecTab.tsx`, `docs/_handoff/coherence-p6c-fe-done.md`) — đó là từ **session P6c-FE chạy song song, KHÔNG thuộc scope P6c-BE**; tôi không đụng tới.
- Logger name của các module mới giữ nguyên `"agentops.api.routes_teams"` (giống `routes_teams_directives`) để log behavior không đổi.
- Pattern split: mỗi router include RIÊNG trong app.py (không `router.include_router` lồng prefix) — nhất quán với precedent directives/chat; an toàn vì không có path/method trùng nên thứ tự đăng ký không đổi kết quả match.
