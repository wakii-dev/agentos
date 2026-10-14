# Stage 2 done — Patch generic tier (no hardcode)

> Reads: stage-1-done. Branch `harden/uc10-succeed`. Next: Stage 3 (Đặc tả form coverage).

## Change (generic, GAP-2)
`services/runtime/ai/operation_synthesizer.py`:
- Added class-generic vocab `_KEY_HINT_VOCAB` (số hóa đơn / mã giao dịch / mã đơn hàng / mã chứng từ / mã khách hàng + EN synonyms) + `_COMPARE_HINT_VOCAB` (số tiền / ngày + EN).
- Added `_first_label(text, vocab)` + `_reconcile_key_compare(business_rules, mission)`.
- Wired into the `reconcile` branch of `_mock_synthesize`: the scaffold now names a plausible join key + compare column derived from the mission/BR text, instead of the misleading `id`/`amount`. Falls back to `["id"]`/`["amount"]` when no hint (hint-less reconcile unchanged). tolerance + key_normalize preserved.

This is a STARTING POINT the user confirms/edits via the Đặc tả form; the golden-gate is the correctness chokepoint. No `if CQT` branch — the vocab is generic to the reconciliation use-case CLASS.

## Verified
- Per-UC derivation (proves generic, not CQT-tuned): CQT→key=`["số hóa đơn"]`, e-wallet→key=`["mã giao dịch"]`, both compare=`["số tiền"]`; no-hint→`["id"]/["amount"]`.
- New test `test_reconcile_key_compare_is_class_generic_not_per_case` in `test_generic_autobuild_reconciliation.py` (now 6 tests).
- Regression: **169 passed** (team_composer + spec_generator + operation_synthesizer + autobuild + intake_extractor).
- Conformance §3 = YES; precise composition-hardcode gate = 0; team_composer_mock unchanged (0 added lines).

## Note (pre-existing, OUT OF SCOPE)
`team_composer_mock._portal_session_source` maps known portal names (cqt/alepay/bi/bravo) → session-source ids with a generic `{name}_portal` fallback. Pre-existing fetch-config convenience (a known-integration registry), NOT autobuild composition. Untouched by this task. The builtin tax pipeline (`activities/tax.py` reserved activities `reconcile_bi_cqt`/`detect_anomalies`, `preview.transform_cqt_files`, `live_fetch.fetch_cqt_sources`, CQT URL config) is the KEPT golden-measure (plan "GIỮ NGUYÊN").

## Stage 3 target
Ensure every synthesized op-kind is editable in the Đặc tả form (round-trip-safe) or has a clear advanced fallback:
- merge {mode, expected_parts, on_missing_part, dedupe_key}
- transform {rules: rename/cast/derive/filter/dedupe/drop_rows/keep_rows/fill}
- derive_column (MAP / Phan_loai)
- aggregate {group_by, aggregations}
- reconcile {key, compare_fields, tolerance} (picker already exists — kept)
- report {format, columns}
FE surfaces: `services/ui/src/components/builder/agentOpAdapter.ts(.test.ts)`, `pages-next/teamCreation/OpChainPickers.tsx`/`OpChainPickers2.tsx`, `AgentOpChainView`, `OpChainEditor.tsx`. vitest + tsc must stay green; design-token net-zero.
