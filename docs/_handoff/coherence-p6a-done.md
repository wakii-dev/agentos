# teams-wizard-coherence — Stage P6a done (LLM-style personal display-name layer)

> Branch `harden/uc10-succeed`. Autonomous; **NOT committed/pushed** (per task). Prose VI, code EN.
> SDD: `docs/design/teams-wizard-coherence.html` → "Stage P6a".

## TL;DR

Sau P2b agent đặt tên theo VAI TRÒ (`resolve_persona` → "An Đối Soát") ⇒ **đụng độ R-6** khi hai agent cùng vai + mất cảm giác đồng-đội. P6a khôi phục **tên cá nhân kiểu LLM** (An Hải, An Linh…) nhưng **deterministic + ổn định + duy nhất theo đội** (KHÔNG LLM — pool tên + stable hash). **Tổ = `archetype`** vẫn là cầu nối vai trò + lineage (không đổi).

## Naming SoT — `persona_registry.py`

### Given-name pool (48 tên riêng, distinct, có dấu, title-case)
```
Hải, Linh, Phúc, Bảo, Trung, Khoa, Duyên, Quang, Thu, Minh,
Nam, Hà, Vy, Khánh, Sơn, Tú, Nhi, Trâm, Phương, Hương,
Lan, Mai, Cường, Dũng, Huy, Kiên, Lâm, Long, Nghĩa, Phong,
Quân, Tài, Thành, Tiến, Tuấn, Việt, Yến, Châu, Giang, Hoàng,
Khải, Ngân, Như, Thảo, Trí, Uyên, Vân, Đạt
```
- `GIVEN_NAMES: tuple[str, ...]` — order là một phần của mapping deterministic (đổi thứ tự = re-map; P6a được phép wipe đội cũ, không migrate).
- Tránh trùng chuỗi ASCII trong `BANNED_DISPLAY_NAMES` (banned là ASCII; pool dùng dấu → khác chuỗi); không chứa "An" (tránh "An An"); không chứa từ vai (Đối Soát…).

### Signatures
```python
def _stable_index(key: str, modulo: int) -> int        # BLAKE2b(agent_id) % modulo — KHÔNG dùng hash() (salted per-process)
def assign_team_display_names(agent_specs: list[dict]) -> None   # mutate spec["name"] in place
```
`assign_team_display_names`: với mỗi spec theo thứ tự → `name = "An " + GIVEN_NAMES[_stable_index(agent_id) ...]`, **linear-probe** bỏ qua tên đã có trong `taken` (R-6 uniqueness) → tên DUY NHẤT; khoá trên **agent_id ổn định** → CÙNG agent → CÙNG tên (deterministic, ổn định re-render/re-propose). Đội > pool → hậu tố số ("An Hải 2"). Spec thiếu `agent_id` → bỏ qua.

`resolve_persona` / `agent_name_for` / `canonical_persona_conflicts` / `PERSONA_BY_OP|ARCHETYPE` **GIỮ NGUYÊN** — `resolve_persona` giờ chỉ là role-LABEL resolver (gate cards + canonical R-6 maps), KHÔNG còn là nguồn tên hiển thị agent.

### Node-label sync companion — `_agent_factory.py`
```python
def apply_names_to_nodes(nodes: list[dict], agent_specs: list[dict]) -> None  # node.data.label/title = spec.name (giữ desc)
```
Pure, leaf (chỉ import persona_registry). Khớp `node.id == agent_id`. Node không có spec (gate approval/notify) → bỏ qua (giữ nhãn vai).

## Gọi ở đâu (CẢ HAI composer)

| Composer | File | Vị trí |
|---|---|---|
| Intake | `intake_builder.build_from_mapped` | sau refusal checks, **trước** `build_workflow_definition` gate: `assign_team_display_names(agent_specs)` → `apply_names_to_nodes(nodes, agent_specs)` |
| Classic | `team_compose.compose_team_from_analysis` | sau khi ráp `agent_specs` + `nodes`, **trước** gate/cards |

`propose_team` (team_composer) là wrapper mỏng delegate sang `compose_team_from_analysis` ⇒ chat-built team + `/propose` cũng nhận tên cá nhân. **MỘT điểm đặt tên** (post-pass), không scatter.

## Tổ vẫn là cầu nối vai trò (bridge)

- Post-pass **KHÔNG đụng `archetype`** — vai trò sống trên `archetype`.
- FE: `AgentProfilePanel` header = `agent.name` (cá nhân); Tổ badge = `GROUP_LABELS[archetype]`; graph relabel dùng `agent.name`. `step.title` (spec_workflow) = `node.data.label` → đã sync = tên cá nhân ⇒ Đề xuất card + Đặc tả + graph CÙNG MỘT tên.
- Phân tích (pre-build, chưa có agent) vẫn hiện Tổ/role + lineage (P4) — không có agent name. **KHÔNG cần đổi FE source** (đã render `agent.name`+Tổ sẵn).

## Tên deterministic (golden)

- **Intake example**: cong_bi→**An Bảo** (fetch), file_cqt→**An Vy** (form_upload), transform_0_join→**An Phong**, transform_1_group→**An Yến**, transform_2_derive→**An Giang**, transform_3_filter→**An Tuấn** (transform), report_output→**An Long** (report). → 4 agent cùng Tổ `transform` nhận 4 tên KHÁC NHAU (R-6 collision đã hết).
- **Classic recon**: op_0_reconcile→**An Trí** (reconcile), op_1_detect→**An Lan** (detect); gate giữ **"An Phê Duyệt (…)" / "An Thông Báo"**.

## Golden / test updates

- **NEW** `services/tests/test_coherence_p6a.py` — **16 tests** (SoT uniqueness/stability/collision-skip/pool/oversize; intake 7-agent unique + 4-same-archetype-distinct + node==spec==step.title + deterministic + archetype unchanged; classic data-unique + reconcile personal-not-role + gates keep role + graph label == card + deterministic).
- `test_coherence_p2a.py` — `test_transform_agents_are_role_named_via_resolve_persona` → `..._personal_named_role_via_archetype`: golden tên cá nhân (An Phong/An Yến/An Giang/An Tuấn) + archetype==transform + name != role title.
- `test_coherence_p2b.py` — bỏ set `_ROLE_PERSONA_BASES`, thêm `_PERSONAL_NAMES`(từ GIVEN_NAMES)+`_GOVERNANCE_BASES`; reconcile golden → "An Trí" + archetype reconcile; 2 loop (`not_random`, `/propose` E2E) → data agent ∈ personal pool, gate ∈ governance.
- `test_generic_autobuild_reconciliation.py` — reconcile golden (cqt/ewallet) → personal (name != "An Đối Soát") + archetype reconcile.
- `test_team_composer.py` — `test_reconcile_agent_is_role_named_not_random` → `..._personal_named_role_via_archetype`.
- `test_fe_be_op_taxonomy_pin.py` — FE `PERSONA_BY_OP` đã **retire ở P4** (opChainHelpers.ts comment "OLD PERSONA_BY_OP … RETIRED"); 2 test op→persona pin **fail PRE-EXISTING** (không do P6a — tôi không đụng FE/test này). Reconcile cùng chủ đề: bỏ pin op→persona, **giữ pin op→archetype (Tổ)** (`_load_fe_maps` → chỉ OP_TO_ARCHETYPE; gỡ `_canonical_persona_for_verb` + `persona_by_op` khỏi `_backend_canonical`).

## Exit-gate results (verified by command)

1. **BE pytest (gate 1)** — `test_coherence_p6a.py + p2a + p2b`: **38 passed** in 16.78s.
2. **Backward-compat (gate 2)** — `-k "persona or compose or team or build or intake or golden or propose"`: **1046 passed, 4 skipped, 0 failed** in 463.67s.
3. **FE (gate 3)** — `npx tsc --noEmit` → **0 errors** (TSC_EXIT=0); `npx vitest run` → **74 files, 741 tests passed, 0 failed**.
4. **architecture-conformance §3 (6 Qs) = YES** (xem SDD Stage P6a). Tóm tắt: generic naming SoT, post-pass ở CẢ HAI generic composer; chỉ đổi tên hiển thị (persona+archetype shape giữ); không tên/logic per-case; user vẫn edit qua Đặc tả; R-6 collision sửa ở generic tier, ca đối-soát chỉ là test.

## File LOC (guardrail <500)
persona_registry 378 · _agent_factory 134 · team_compose 440 · intake_builder 496 · test_coherence_p6a 238 — tất cả < 500.

## P6b note (next)

- **Governance gate naming**: hiện gate cards (approval/notify) vẫn role-named ("An Phê Duyệt"/"An Thông Báo") — CHỦ Ý (gate là vai, không phải đồng đội; không nằm trong `agent_specs`). Nếu muốn gate cũng personal-named → cần đưa chúng qua post-pass (mở rộng scope sang non-op cards) — quyết định UX cho P6b.
- **Pool size vs đội rất lớn**: đội > 48 agent → hậu tố số ("An Hải 2"); hiếm trong thực tế. Nếu cần, mở rộng `GIVEN_NAMES` (append-only để giữ mapping ổn định cho đội cũ — nhưng P6a đã được phép wipe nên không bắt buộc).
- **FE persona retire**: `opChainHelpers.ts` đã bỏ `PERSONA_BY_OP` (P4). Nếu P6b thêm hiển thị tên ở Phân tích pre-build, NHỚ: pre-build CHƯA có agent → chỉ Tổ/role, không tên cá nhân (đừng tái sinh map op→tên-giả).
- **Stable hash collision với domain capability personas**: pool tên riêng có thể trùng tên một domain persona đã `register_persona` (vd "An Hoa") — hiện không cross-check (post-pass chỉ set `spec.name`, không qua register_persona). Không phải lỗi (chỉ là trùng hiển thị hiếm); nếu cần phân biệt tuyệt đối, P6b có thể loại các given-name đụng domain roster.

**STOP — no commit (per task).**
