# Composable Đối-soát — Stage 1 DONE (Foundation)

> Branch `harden/uc10-succeed`. PG-only. NOT committed yet (commit after senior review + security scan).
> Verified BY COMMAND by the orchestrator (re-ran both PG tests independently).

## Exit-gate verdict: PASS (all 4 by command)
- [x] Existing-ops chain on REAL FAF001 → **exactly 10108 matched / 1 lệch** (the BI-only invoice Số Đơn Hàng 1856022568, Phan_loai "Có trên BI, không có trên CQT"), via the **real** `Interpreter.run_agent_spec(..., validate=True)`.
- [x] **No new op** — `services/runtime/operations/*` untouched (git-verified); every step is existing-op CONFIG only. Touched files all <500 LOC (except pre-existing `routes_teams.py` 1349→1361, new logic isolated in an 86-LOC module — flagged for senior review as pre-existing debt).
- [x] On a TAUGHT session, Mode-B trial → fetch agent `executed` (replayed), NOT simulated; fail-loud when unbound.
- [x] New + 220 existing trial/recording + 126 op/interpreter/validator tests pass on PG.

## W-A — the canonical op-chain (generic kinds only)
Builder: `services/runtime/ai/reconciliation_chain.py` → `build_reconciliation_spec(column_map, keys, tolerance, integrated_suffixes, *, bi_input, cqt_inputs, agent_id, agent_name) -> agent_spec dict`. Config-driven → reusable for cash/e-wallet by swapping `column_map`. **Stage 2's extractor + FE preset MUST import/reference this** (single source of the chain shape).

Op-chain (operations[] for the interpreter; reconcile uses left_ref/right_ref, merge takes list input_ref):
```
CQT: merge(concat, expected_parts=6) → transform(rename hddt/mtt→TemplateCode/InvoiceSerial/InvoiceNo/InvoiceDate/NetAmount/VatAmount/TotalAmount;
       normalize strip_apostrophe/trim + InvoiceDate=date; keep_rows TemplateCode=='1'; drop null InvoiceNo; cast money)
     → derive_column(MAP = TemplateCode+InvoiceSerial+InvoiceNo.zfill(8); InvoiceSymbol = TemplateCode+InvoiceSerial)
     → aggregate(group MAP: first InvoiceSymbol/InvoiceDate, sum NetAmount/VatAmount/TotalAmount)
BI:  transform(rename→InvoiceSymbol/RedInvoiceNo/OrderNo/OrderNoRsa/Province/ReturnDocNo/InvoiceDate/OrderType/NetAmount/VatAmount/TotalAmount;
       normalize strip_apostrophe/trim + InvoiceDate=date; fill ''; cast money)
     → aggregate(group 8 business cols: sum money)   # reproduces golden sorted "first"
     → derive_column(MAP = InvoiceSymbol+RedInvoiceNo)
     → aggregate(group MAP: first others, sum money)   # dup-MAP collapse
reconcile(key=[MAP], compare_fields=[NetAmount,VatAmount,TotalAmount], tolerance=100, on_mismatch=flag)
  → derive_column(InvoiceSymbolFinal, Phan_loai 4-case[date-priority], CL_*)
  → transform(keep_rows: (last3 ∈ integrated_suffixes OR one-side) AND Phan_loai != '')
  → transform(rename → 19 golden cols; Ghi_chu='') → report(xlsx, 19 cols)
```
Autonomous decisions (logged in SDD): (a) no TenSP filter → keeps the empty-MAP BI-only row = the 1 lệch; (b) BI 8-col pre-group → stable sort so the BI-only row reports Số Đơn Hàng 1856022568; (c) InvoiceDate normalized to dd/MM/yyyy both sides → day-level date compare (else all 10109 both-rows misclassify as date-diff).

Test: `services/tests/test_composable_reconciliation_chain.py` (reads real files read-only; asserts via real interpreter: matched==10108, CQT-only==0, BI-only==1, 19 cols, exact invoice). NO domain import.

## W-C — RC-6 recording-bind (trial replays taught recording)
Root cause: the Mode-B trial was the ONE consumer that never resolved `rec_pending_*`→real (build/activate/read all do). Fix REUSES the existing mechanism — no parallel resolver.
- NEW `services/api/_teams_trial_binding.py` (86 LOC): `bind_recordings_into_proposal(team_proposal)` = `_hydrate_recording_bindings` → `recording_bindings_from_proposal` → `_resolve_recording_id_for_spec` (in place, read-time).
- `routes_teams.trial_run`: +12 LOC, calls it via `asyncio.to_thread` only when `runner_mode=='B'`.
- Producer↔consumer: producer = teach writes recording to `agents.config_json` (+ session_agent_binding); trial re-hydrates into the session at read-time; consumer = `run_real_trial` reads resolved id → `_replay_recording_fetch` replays → frame chains downstream. Fail-loud: unbound → `{}` → op stays pending → honest `simulated` (never silent-green).
Test: `services/tests/test_rc6_recording_bind_trial.py` (2 passed; genuineness proven by toggling the fix).

## Files (Stage 1)
- NEW `services/runtime/ai/reconciliation_chain.py` (345)
- NEW `services/tests/test_composable_reconciliation_chain.py` (133)
- NEW `services/api/_teams_trial_binding.py` (86)
- NEW `services/tests/test_rc6_recording_bind_trial.py` (253)
- MOD `services/api/routes_teams.py` (+12; pre-existing 1349 LOC — debt flag for review)
- SDD `docs/design/teams-new-composable-reconciliation.html` (Stage-1 W-A + W-C sections complete)

## For Stage 2
- Agent A (extractor): `intake_extractor` must compose the chain from `build_reconciliation_spec` (do NOT re-author the chain); wire golden-gate (R-10 `expected` dry-run diff vs DS_HD_Lech in `routes_intake`) → fail-loud on non-match.
- Agent B (FE): OpChainEditor "đối-soát" preset = this chain shape; user fills column_map/keys/tolerance. Prove a SECOND đối-soát (cash/ewallet) composes by config (same ops).
