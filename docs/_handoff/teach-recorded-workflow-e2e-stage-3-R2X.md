# teach-recorded-workflow-e2e — Stage 3 · R2-X (golden round 2, structure: data-flow placement)

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_r2x` · branch `feat/v3-teach-recorded-workflow` (uncommitted)

Harness components: **Context** (a rule is placed by the columns it names, grounded in the real
headers of each stream) + **Validation** (an unplaceable rule degrades to a question, never a
silent placement) + **Orchestration** (per-item sources fold into one map). Independence kept:
`cases.json` not opened; inputs = cause groups (S3-L/S3-M), case ids, `scores.json` failed
checks and structural dumps of `results.jsonl` (source names / op kinds / applies_to /
params_sketch keys — no description text).

## 1. §13.3 write-up (BEFORE the fix)

### Reproduce
`scratchpad/teach_s3m/runs/{r2,r5}` (S3-M final image): strict 0.6957 both. Structural dump
`scratchpad/r2x_dump.txt`. Every golden case has `uploaded_samples = 0` — the headers are pasted
in the requirement text and never reach the composer.

### Failure groups (union r2 + r5, the structure-owned ones)

| Group | Cases (run) | Count | Symptom |
|---|---|---|---|
| **A — rule placed on the wrong side of the fan-in** | tc01 (r5), tc02 (r2, r5) | 3 | a per-source cleaning rule composed AFTER the reconcile (edges 4/7, 5/6) or a source's clean slot missing (`unmatched clean_ledger`) |
| **B — per-item sources not folded into one map** | tc05 (r2), tc06 (r5) | 2 | N device steps instead of 1 map (`device_map 0 vs 1`, `device_single 3/4 vs 0/1`) |
| (R2-Y) vague / invented rules composed | tc12, tc13, tc15, tc18, tc21 | 7 | extra clean / detect nodes — analyzer grounding, not this slice |

### Root cause by layer

- **A — Context/Orchestration, `services/runtime/ai/_compose_sources.py:86-122` (`split_prep_ops`).**
  A rule's stream was decided ONLY from the model's `applies_to` string (exact source name, else
  ≥2-token overlap with source names) plus a positional rule (a rule after a `fetch` inherits that
  fetch's source). Anything unresolved fell through to the main chain, i.e. AFTER the fan-in —
  a silent placement at a boundary (§0 silent-wrong). Concretely:
  - tc01 r5: `applies_to = "hoadon_chi_nhanh_a.xlsx"` (the per-item file name) shares no 2 tokens
    with the source name → unresolved → main chain → after the reconcile.
  - tc02 r5: `_device_map.py:109-150` (`fold_iterate_groups`) folds `Tồn kho Bắc/Trung/Nam` into
    ONE map source and DROPS the member names, so `applies_to = "Tồn kho Trung"` / `"Tồn kho Nam"`
    no longer resolve → two of three per-item rules land after the reconcile; the aggregate that
    follows the map's collector merge has no `applies_to` → main chain.
  - The data that decides the question — which stream owns the columns a rule names — was never
    consulted: there is no column-ownership model in the classic composer, and the golden path
    carries no headers into it at all (samples = 0).
- **B — Orchestration, `services/runtime/ai/_device_map.py:133-135`.** A group is folded only
  when one member already carries `iterate`; N sources replaying one site that differ only by an
  item token (`users_tenant_1/2/3`, `Sao kê tài khoản 1/2/3` in one `recording_group`) stay N
  device steps.

### Why not caught before
- Tests and lane doubles always wrote `applies_to` equal to a source name, so the positional and
  evidence rules were only exercised on the happy shape; no test fed an `applies_to` naming a
  file, a folded member, or nothing.
- Round 1 measured the residual (S3-M §2 residuals) and hit the 2-attempt rule on this region:
  both attempts changed how the `applies_to` STRING is read; neither changed the evidence used.
- No unit test asserted "a rule the composer cannot place is asked, not placed".

### Change of approach (B authorised 2026-10-22)
Placement by DATA FLOW, not by the hint string: a column-ownership map per stream (real sample
headers, the headers the person wrote, declared source columns; a map's collector owns its body's
columns). A rule whose named columns all belong to exactly one stream runs on that stream before
the first multi-input op; columns that exist only after the join ⇒ after it; no stream / an
ambiguous tie ⇒ `rule_question` (R-9 degrade-to-resolvable). `applies_to` is only a tie-breaker.
The positional fetch inheritance and the string-only resolution are removed (one path).

## 2. Fix (one mechanism per group, generic tier)

**A — `services/runtime/ai/_column_ownership.py` (new, 323 LOC), wired in `_compose_sources.compose_source_branches`.**
- Streams = the input sources after folding; **aliases** = name + folded member names (`folded_names`) +
  recording group + map item key/label/item labels.
- **Column ownership**: uploaded samples paired by the ONE upload binder (`bind_upload_inputs`); every other sample
  (a device download's file, a header the person wrote — `analysis.grounding.headers`) paired by its file name with the
  ONE stream whose aliases it names (`best_overlap` evidence rule, margin required); a source's `columns`; the
  `fields`/`columns` of a `fetch` that names the stream (partial). A real header makes a stream `complete`; the
  header's spelling also feeds param synthesis for that branch.
- **Placement** (`place_ops`, ≥ 2 streams; one stream = main chain as before):
  columns named by the rule (structured `params_sketch` / `rule` keys + known multi-word/long column names in its
  words) → one owner ⇒ that stream before the fan-in · spread / created after the fan-in ⇒ after it · tie ⇒
  `applies_to` among the tied streams, else question `ambiguous` · column nobody has (all headers known) ⇒ question
  `unknown_columns`. No column evidence ⇒ `applies_to` (exact alias / evidence) ⇒ stream; sketched after a real fan-in
  ⇒ after it; else question `no_evidence`. A map's collector `merge` (parts all name one stream) is dropped; a `merge`
  beside a `reconcile` is not a fan-in (the chain drops it). A rule repeated per folded item with the same sketch is one
  rule. Placed rules then fuse per stream (D-2, unchanged `_prep_chain`).
- **Removed** (superseded, no parallel path): `split_prep_ops` (string-only `applies_to` + positional fetch inheritance).

**B — `_device_map.fold_iterate_groups(plain=is_grounded(analysis))`.** Plain device sources of ONE recording (same
group, same address, or an item-numbered name template `… 1/2/3`, `… A/B` with the same params) fold into one map:
`_plain_iterate` takes the one differing fixed field (values), else the one differing name token (rows = tokens; key =
the single shared run param, else the word before the token); nothing distinguishing ⇒ map with empty rows + a
`map_items` question. Words that differ by meaning (`Nhập kho` / `Xuất kho`) never fold. Unstamped analyses keep N
steps (`device_recon` double).

**Consumed from R2-Y** (not edited): `grounded: false` / `open_question` ops are held (`hold_open_questions`, reason
`ungrounded` / `open_question`); `_op_grounding.regate_rule_ops` is now called at compose time with the bound real
headers (it had no caller); the structured `rule` object is read for column names.

## 3. Contracts / shapes
- `rule_questions[]` items gain `reason` (`open_question` · `ungrounded` · `no_evidence` · `ambiguous` ·
  `unknown_columns` · `items_missing`) and, for placement, `candidates` (stream names); `map_items` asks carry
  `op_index: null`, `kind: "map_items"`, `map_step_id`. Route passes `rule_questions` through unchanged
  (`routes_teams_propose.py:290`).
- Source dicts after folding carry `folded_names` (internal to the composer).
- Consumed (optional) analysis input: `grounding.headers = [{file, columns[]}]`, `data_sources[].columns[]` — see §7.

## 4. Tests / gates (PG 5434, `-n 0`, worker `teach_r2x`)
- New `services/tests/test_teach_rec_r2x_placement.py`: **18 tests**. Mutation (`scratchpad/r2x/mut.py`, 17 reverts
  in place, restored): **17/17 RED**.
- Edited (modules I own changed behaviour): `test_teach_rec_compose.py` (unknown `applies_to` ⇒ asked),
  `test_teach_rec_s3m_compose.py` (file-name hint via `place_ops`; positional test replaced by "not inherited").
- Regression: 61 files (every test importing `_compose_sources|work_chain|_device_map|team_compose|team_composer|
  _reground_ops|_column_ownership|routes_teams_propose` + all `test_teach_rec*.py` + `test_guard_surfaces.py`):
  **851 passed, 0 failed** (97 s). A first run showed 11 reds in `test_teach_rec_r2y_grounding.py` + my regate test
  while R2-Y was mid-edit of `_op_grounding.py`; rerun after their edit: green — no pre-existing red to prove.
- `ruff` clean; LOC ≤ 500 (`_column_ownership` 323, `_device_map` 355, `_compose_sources` 288, test 312); no env
  reads; `secret-scan.sh` on changed paths: CLEAN.
- Dry compose of the stored round-1 analyses (`runs/{r2,r5}`, no model, no deploy): tc01 (r2,r5) map-stream and BI
  cleaning both before the reconcile; tc02 r5 three per-item rules → one map-stream step, ERP rename on ERP, the
  header-less aggregate after the collector asked; r2 tc05 and r5 tc06 → ONE map. Not a golden measurement — the
  orchestrator runs the golden.

## 5. Decisions (autonomous)
- AD-R2X-1 Column evidence beats the hint; the hint only breaks ties or decides when no column is known.
- AD-R2X-2 Free-text column matches need ≥ 2 words or ≥ 6 chars (a column "Ngày" is not evidence in "quá 3 ngày").
- AD-R2X-3 "Unknown column ⇒ ask" only when every stream's header is real; with partial headers an unowned name can
  only belong to a stream whose header is unknown.
- AD-R2X-4 A rule after a real fan-in with no evidence stays after it (the analysis' own data flow); before any fan-in
  with no evidence it is asked (the positional fetch inheritance is gone).
- AD-R2X-5 Plain folding is limited to grounded analyses; item-numbered name templates fold only for ordinal tokens
  (digits / one letter) — word tokens need a shared group or address.

## 6. Debt / residuals (for the ledger)
| Sev | Area | Description | Fix |
|---|---|---|---|
| P1 | ai/teach | In the golden path the composer has **no headers** (samples = 0; headers only pasted in the text) ⇒ column evidence is empty and rules without a usable `applies_to` before the fan-in are ASKED (e.g. tc02 aggregate). Correct but costs structure in the golden | R2-Y / analyzer: stamp `grounding.headers` (§7 REQUEST 1) |
| P2 | ai | r2 tc23-shape: the model lists the per-item downloads as extra upload sources next to the map ⇒ 3 streams | analyzer/Context: a source whose name is an item of a map's iterate is that map's download |
| P2 | ui | Portal does not render `rule_questions` (incl. new `map_items` / placement asks) | T-9 owner (S3-M debt row) |
| P3 | ai | `_column_ownership` partial evidence from `fetch.fields` is model-declared (never `complete`) | revisit once headers are always grounded |

## 7. REQUESTS TO OTHER OWNERS
1. **R2-Y (analyzer / `_analysis_grounding.ground_analysis`)**: stamp the headers the person wrote as
   `analysis.grounding.headers = [{"file": <name as written>, "columns": [<header cells>]}]`, parsed deterministically
   from lines of the form `<file>: a | b | c` (also `,` / `;` separators) — each cell kept only if written in the text.
   The composer already consumes it (`_compose_sources.text_header_samples`) and binds by file-name evidence. Without
   it, the golden's pasted headers never reach placement. Optionally pass the same headers as `headers=` to
   `ground_operations` (you already accept it).
2. **R2-Y**: `regate_rule_ops(analysis, *, headers, rows=None)` is now called from
   `_compose_sources.compose_source_branches` (union of bound real headers, no rows). Keep that signature, or tell the
   orchestrator.
3. **Orchestrator**: ledger rows §6; spec §D-19 AD-R2X-1…5; rerun golden after R2-Y + R2-X land
   (`teach_compose_report --compare r5 <new>`).

## 8. Files
| File | Change |
|---|---|
| `services/runtime/ai/_column_ownership.py` | **new** — streams, aliases, header binding, column evidence, `place_ops` |
| `services/runtime/ai/_compose_sources.py` | placement via `place_ops`; `text_header_samples`; header binding for all streams; compose-time `regate_rule_ops`; `hold_open_questions` holds `grounded: false`; `map_items` ask; `split_prep_ops` removed |
| `services/runtime/ai/_device_map.py` | `fold_iterate_groups(plain=)` + `_plain_iterate` / `_varying_token` / `_plain_group_key`; `folded_names` |
| `services/tests/test_teach_rec_r2x_placement.py` | new (18) |
| `services/tests/test_teach_rec_compose.py`, `services/tests/test_teach_rec_s3m_compose.py` | updated for the removed `split_prep_ops` |
| `team_compose.py`, `work_chain.py` | unchanged |

Versions: no new dependency (stdlib only) — Context7 not needed.
