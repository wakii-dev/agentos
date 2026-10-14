# Coherence P4 — DONE (lineage + naming UI + friendly advanced — coherence made VISIBLE)

> Stage P4 of teams/new coherence. Branch `harden/uc10-succeed`. FE-only. Reused the ONE shared
> `OpChainEditorCore` render slots (no fork, no 3rd surface, no new endpoint). ONE SoT for the Tổ
> label (`archetypeGroupLabel`) + ONE op→archetype map (`OP_TO_ARCHETYPE`). SDD: `docs/design/
> teams-wizard-coherence.html` (Stage P4 appended). **No commit** (orchestrator commits).

## 1. Phân tích org line = Tổ/vai trò (no fake employee name)
- **Retired** the fabricated-name map: `PERSONA_BY_OP` / `personaForOp` / `DEFAULT_PERSONA`
  (`opChainHelpers.ts`) — pre-build NO agent exists, so showing "An Gộp Nguồn"/"An Chuẩn Hoá" was a
  fake employee NAME. `StepOrg` is now `{archetype, category, categoryLabel}` (dropped `persona`,
  `archetypeLabel`); `stepOrg` no longer computes a persona.
- `OrgLine` (`OpRowParts.tsx`) now renders **"Tổ {role} · Phòng {category}"** (role + department,
  degrades to "Tổ {role}" when no category, renders **null** when the archetype can't be resolved —
  the card header still shows the op badge, never a guessed name). The Phòng keeps the editable
  `/archetypes` category label (R-7; not shown elsewhere → no cross-step constraint).
- Derived from the SAME SoT mapping `OP_TO_ARCHETYPE` (op→archetype) — no second table.

## 2. Lineage hint shape + where rendered
- **Shape** (`LineageHint`, `OpRowParts.tsx`, reads `op.provenance` stamped by BE in P2/P2b):
  - `provenance.intake_idx == null` → render **null** (a hand-added op never came from Phân tích).
  - `entry_mode === 'analysis'` → **"← từ phân tích"** (no per-step index).
  - else (intake / missing) → **"← từ bước {intake_idx+1} (Phân tích)"**.
  - The "←" is an aria-hidden `ArrowLeft` icon; the text ("từ bước N (Phân tích)" / "từ phân tích")
    carries the meaning for screen readers. i18n keys: `team_creation.opChain.lineage.intake` /
    `.analysis` (en+vi).
- **Where rendered:** through the SHARED `OpChainEditorCore.renderOpLead` slot, filled by
  `AgentOpChainContainer` (`renderOpLead={(i) => <LineageHint provenance={spec.operations[i]?.provenance} …/>}`).
  Because that ONE container backs BOTH **Đề xuất** (`AgentOperationsList`) and **Đặc tả**
  (`AgentSpecForm`), the lineage shows in both. NOT a fork of the core (the IntakeOpChainContainer
  fills the same slot with OrgLine+JoinSuggest; the core is data-agnostic). Renders for read-only ops too.

## 3. Tổ consistency source (one SoT across 3 steps)
- **ONE SoT = `archetypeGroupLabel`** (`components/neon-flow/statusVisual.ts`) — i18n-first via
  `ARCHETYPE_GROUP_KEY` (`team_creation.group.*`), fallback to `/archetypes` display_name.
  - **Phân tích** (op role): `OrgLine` now calls `archetypeGroupLabel(org.archetype, intl, displayName)`
    — `displayName` Map built in `IntakeOpChainContainer` from the existing `['archetypes']` query.
  - **Đề xuất** (agent badge): already `archetypeGroupLabel(a.archetype, intl, archetypeDisplayName)`
    (`TeamCreation.tsx`). → byte-identical Tổ label to Phân tích now.
  - **Đặc tả** (agent header): `AgentProfilePanel.GROUP_LABELS` → the SAME i18n keys
    (`team_creation.group.*`), byte-identical to `ARCHETYPE_GROUP_KEY`. **Verified, not changed**
    (`AgentProfilePanel.tsx` is a pre-existing 573-LOC file > 500; consolidating the duplicate map +
    splitting the file is out of P4 scope → deferred, tracked). The rendered label is identical.
- Pre-P4 inconsistency fixed: Phân tích previously used the `/archetypes` display_name
  ("Chuẩn hoá dữ liệu") ≠ Đề xuất's i18n group label ("Xử lý"/"Processing"). Now both use
  `archetypeGroupLabel`.

## 4. Advanced-shrink logic
- `AgentSpecAdvanced` raw operations list now renders `OperationRowEditor` **ONLY for ops where
  `!canEditAsPicker(op)`** (the SAME deepEqual round-trip gate the friendly picker uses — FINAL
  AUTHORITY), keeping each op's ORIGINAL index for patch/remove/testid. Picker-editable ops are
  edited friendly in the op-chain core above → not forced into raw. A note
  (`agent-ops-editable-above`, i18n `agent_spec.advanced.editable_above`) states how many ops are
  managed above. The "+ Thêm bước" raw add still works (a fresh bare transform is non-picker → shows raw).
- `OpParamsEditor` (`AgentSpecRows.tsx`): added `PARAM_KEY_LABEL` (generic key→i18n label:
  source/url/format/rules/compare_fields/tolerance/on_mismatch/key) so a non-picker op's read-only
  params preview reads friendly ("Source", "Dung sai") instead of the raw key. `merge`'s editable
  fields unchanged.

## 5. Test counts (exit gate #2)
- Full UI suite: **74 files, 741 passed, 0 failed** (was 738 in P3; +3 new P4 tests).
- New/updated tests:
  - `OpChainEditor.test.tsx` — R-5 org line UPDATED: pre-dry-run shows Tổ/role ("Processing") NOT a
    fake name ("An Gộp Nguồn"/"An Tổng Hợp"); R-5/R-7 post-dry-run shows the shared Tổ label
    ("Team Processing") + editable Phòng ("Department Chuẩn hoá"), no raw id leak.
  - `AgentOperationsList.test.tsx` — NEW lineage test: intake op → "from step 3 (Analysis)";
    analysis op → "from analysis"; no-provenance op → no `op-lineage-N`.
  - `AgentSpecForm.test.tsx` — NEW advanced-shrink test: a picker-editable normalize op is NOT in the
    raw editor (`operation-row-0` absent) while a fetch op IS (`operation-row-1` present) +
    `agent-ops-editable-above` note; NEW friendly-param-label test (fetch preview shows "Source"/"URL").

## 6. Exit-gate evidence
1. **#1** `tsc --noEmit` → **0**.
2. **#2** `vitest run` (full UI) → **74 files, 741 passed, 0 failed**. Tests (a) org line=Tổ/role not
   fake name ✓; (b) provenance op renders lineage hint ✓; (c) picker-editable op not forced raw ✓.
3. **#3** i18n balance node check → **en 1856, vi 1856, equal=true, 0 0** (+12 keys each; removed the
   old `step.orgline`). Raw-palette grep on changed files → **0**. `wc -l` changed source .tsx/.ts:
   opChainHelpers 296 · OpRowParts 282 · IntakeOpChainContainer 381 · AgentOpChainContainer 195 ·
   AgentSpecAdvanced 223 · AgentSpecRows 334 — all **<500**. (`AgentProfilePanel.tsx` 573 is pre-existing
   and was reverted to HEAD → NOT a changed file; split out of P4 scope.)
4. **#4** teams-wizard-architecture §3 (6 Qs) = **YES** (see §7).

## 7. teams-wizard-architecture §3 — verdict: YES (all 6)
1. **Shared core + Container (reuse), no per-step editor?** YES — lineage + org line via the SAME
   `OpChainEditorCore.renderOpLead` slot; advanced-shrink reuses `canEditAsPicker` + `OperationRowEditor`.
2. **DraftState the only durable store, flows forward?** YES — lineage/org line are READ-only of
   provenance/archetype; no sidecar state; edits still flow via `onOperationsChange` → PATCH /spec.
3. **Step-by-step chain holds?** YES — P4 is display + advanced-filter only; reducer/stale/resume
   untouched; lineage is the P2 data contract.
4. **Friendly-first consistent across 3 steps?** YES — Phân tích Tổ/role (no fake name), Đề xuất/Đặc tả
   lineage + agent name, advanced shrinks to rare ops, friendly param labels.
5. **Reuse endpoints + shared, no one-off?** YES — no new endpoint; ONE Tổ SoT (`archetypeGroupLabel`),
   ONE op→archetype map; LineageHint consumes existing provenance.
6. **Structurally compared to canonical refs?** YES — Tổ label = the exact fn the Đề xuất badge uses;
   lineage via the core render slot like IntakeOpChainContainer; advanced gate = the round-trip
   `canEditAsPicker` (FINAL AUTHORITY).

architecture-conformance §3: all generic (op→archetype, archetypeGroupLabel, provenance lineage,
canEditAsPicker) — no per-use-case symbol; use cases only in tests.

## 8. P5 note (next stage — real-UI E2E + senior review + security + push)
- Deploy kind (`./scripts/deploy-fast.sh api ui`), then Playwright through the 5 steps proving:
  - **Continuity:** a Phân tích op-chain step → the built agent's op carrying `provenance.intake_idx`
    → the **lineage hint** "← từ bước N (Phân tích)" visible in Đề xuất + Đặc tả.
  - **Naming/Tổ consistency:** the SAME Tổ label (archetypeGroupLabel) on the Phân tích op role, the
    Đề xuất agent badge, and the Đặc tả header — verify a real value reads identically in all 3.
  - **Editability:** a picker-editable op (filter/merge/normalize/…) edits friendly in the op-chain
    core; the advanced raw editor shows ONLY the non-picker ops (shrunk).
- Senior review (W4): include §3 gate + boundary-shape (BE provenance ↔ FE LineageHint; op→archetype
  FE↔BE; archetypeGroupLabel Phân tích↔Đề xuất) + tech-freshness + no-branch audit.
- Consider (deferred from P4): consolidate `AgentProfilePanel.GROUP_LABELS` → `ARCHETYPE_GROUP_KEY`
  AS PART OF an AgentProfilePanel file split (it is 573 LOC > 500).
- Security scan (W5) before push MR #261.

## Scope checklist
- [x] (1) Phân tích org line = Tổ/vai trò (retired `PERSONA_BY_OP`/`personaForOp`); derived from `OP_TO_ARCHETYPE` SoT; no fake employee name.
- [x] (2) Lineage hint ("← từ bước N (Phân tích)" / "← từ phân tích") via the shared core renderOpLead slot in Đề xuất + Đặc tả; a11y + i18n; gated on `provenance.intake_idx`.
- [x] (3) Consistent Tổ across 3 steps via ONE SoT `archetypeGroupLabel` (Phân tích switched to it; Đề xuất already uses it; Đặc tả's GROUP_LABELS verified byte-identical).
- [x] (4) Advanced raw editor shrinks to non-picker ops (`canEditAsPicker`); friendly per-key param labels in `OpParamsEditor`.
- [x] tsc 0; full suite 741/0; i18n balanced 1856/1856 (0 0); palette 0; changed source files <500; W1 Context7 (no new dep); W2 SDD Stage P4 appended.

## STOP — no commit (orchestrator commits P4).
