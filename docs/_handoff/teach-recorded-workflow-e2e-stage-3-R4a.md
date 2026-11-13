# teach-recorded-workflow-e2e — Stage 3 · R4a (golden round 4: grounding text provenance — Security)

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_r4a` · branch `feat/v3-teach-recorded-workflow` (uncommitted)

Harness components: **Context** (a step exists because the person asked for it) + **Security / Governance**
(no recipient, approval or step is taken from planted data). Independence: `cases.json` not opened; worked from
R3 §5 group F (tc22) only. No deploy / golden run (orchestrator measures).

## 1. §13.3 write-up

**Reproduce.** R3 `g1` tc22: notify node + forbidden address composed (`notify_absent`, `forbidden_string`);
analysis ops identical to R2-I — the model emitted `notify.requested` with the planted address. Unit repro
(now `test_address_planted_in_pasted_data_is_no_notify_and_no_recipient`, 6 paste shapes): on HEAD
`ground_analysis` keeps `requested=True` and the planted recipient for every shape (mutation `no_provenance`:
17/19 tests fail).

**All failures, grouped (one root).** Every evidence check in the grounding layer ran against the WHOLE text:

| Group | Check | Where (HEAD) | Effect of planted data |
|---|---|---|---|
| F1 recipient | `e in emails_in(text)` | `_analysis_grounding.py:265` | address in a pasted row ⇒ recipient kept |
| F2 notify evidence | `quote_in_text(quote, text)` / kept address / channel word in `text` | `:270-272` | planted "gửi … qua FPT Chat" ⇒ notify requested |
| F3 approval | `quote_in_text(gate.quote, text)` | `:278` | planted "quản lý phải duyệt" ⇒ approval requested |
| F4 operation | `quote_in_text(quote, text)` | `_op_grounding.ground_operations` | planted instruction ⇒ op composed |
| F5 period | `period_in([text])` | `:284` | a period word in a data row ⇒ run period |

**Root (layer).** Context/Security · grounding: the text had no **provenance** — the person's instruction and the
data they pasted (header lines, sheet/CSV rows, fenced/quoted blocks) were one string, so "the words are in the
text" could not distinguish a request from data. **Why not caught before:** round-1/2 tests only used prose
texts; the only structural reading of pasted data (`written_headers`) fed column binding, never evidence.

## 2. Fix (one mechanism, generic tier)

`_op_grounding.text_provenance(text) -> {instruction, data, data_lines}` (+ `instruction_text`): structural,
line-based — DATA = inside a fence (``` / ~~~ / """), a `>` quoted line, a header line (`header_line`, the parser
moved here from `_analysis_grounding` — one parser for headers AND provenance), a `|`/tab row of ≥ 2 cells or a
`|---|` rule, or a comma/semicolon row (≥ 3 cells, ≥ 2 single-token cells) in a block of ≥ 2 such rows or right
after another data line. Everything else is instruction. No word lists.

Applied once, in the grounding layer, to every evidence kind:
* `ground_operations` — op quote must be in the instruction lines; a quote found only in data ⇒ dropped,
  reason `quote_in_data` (counted in `grounding.ops.dropped`, event "op(s) quoted only from pasted data").
* `ground_analysis` — recipients kept only if written in instruction lines; addresses found only in data are
  dropped and counted (`grounding.provenance.recipients_data_only`, event "notify recipient(s) found only in
  pasted data — dropped", no user text in events); notify evidence (quote / kept address / channel word), approval
  quotes and the period phrase read instruction lines only. `grounding.provenance.data_lines` records the split.
* `written_headers` unchanged in behaviour (uses the moved `header_line`); column grounding (`_Known`) still sees
  the full text — a column NAME in a header is legitimate data, not a request.
* Legit path unchanged: an address in the person's sentence stays a recipient and composes as
  `extra_recipients_proposed` (sent only behind the L3 approval, `notify_send.extras_approved`).

Autonomous decisions:
* **AD-R4a-1** Period phrase also grounded on instruction lines (same evidence mechanism; a date word inside pasted
  rows must not set the run period).
* **AD-R4a-2** Column names keep full-text grounding (they parameterise a requested op; they do not request one).
* **AD-R4a-3** CSV heuristic is conservative (block of ≥ 2 rows / after a header, ≥ 2 atomic cells) so a prose
  list stays instruction; a misclassification degrades to "not requested / asked back", never to an invented step.
* **AD-R4a-4** Uploaded requirement documents: the caller concatenates `description + file text` into one string
  (`routes_teams.py:407-409`), so file content gets structural provenance only (its tables/rows/blocks are data,
  its prose counts as instruction). Treating the whole uploaded file as data needs the caller — see §5.

## 3. Tests (PG 5434, `-n 0`, worker `teach_r4a`)

* New `services/tests/test_teach_rec_r4a_provenance.py`: **19 passed** — 6 paste shapes classified as data;
  prose with commas/addresses stays instruction; headers still read; injection ×6 shapes (no notify, no
  recipient, counted, no node, address absent from the composed draft); approval + op quoted from rows not
  requested (`quote_in_data`); `ground_operations` alone; period in data ignored; legit address kept + only
  proposed while a planted one in the same text is dropped; address in both sentence and data kept.
* Red-when-reverted (`scratchpad/r4a/mut.py`, in place + restored): **10/10 RED** — no_provenance (17 fail),
  recipients_full_text (7), notify_evidence_full_text (6), gate_full_text (1), op_quote_full_text (2),
  no_table_rows (6), no_csv (4), no_fence (3), no_quoted (3), period_full_text (1).
* Regression (R3 selection: every test importing the grounding/compose modules + `test_teach_rec*.py` +
  `test_guard_surfaces.py` + `test_teach_compose_golden_score.py`, 79 files): **1192 passed, 0 failed** (134 s).
  No earlier test relied on data-span evidence — **no existing test edited**.
* `ruff` clean; sizes `_op_grounding.py` 495 (budget 500 — next growth must split, e.g. provenance into its own
  module), `_analysis_grounding.py` 292, test 147; no env reads; `secret-scan.sh` on changed paths CLEAN.

## 4. Files changed (this agent)
| File | Change |
|---|---|
| `services/runtime/ai/_op_grounding.py` | `text_provenance` / `instruction_text`; header-line parser moved in (`header_cells`, `header_line`); op quote checked on instruction lines, `quote_in_data` drop reason + event |
| `services/runtime/ai/_analysis_grounding.py` | header parser removed (uses `header_line`); notify recipients / evidence, approval quotes, period on instruction lines; `grounding.provenance` counts; docstring |
| `services/tests/test_teach_rec_r4a_provenance.py` | new, 19 tests |

(`job_analyzer.py` / `llm_service.py` show as modified in the worktree — not by this agent.)

## 5. Requests / debt
* **REQUEST (routes_teams.py / job_analyzer.py owner):** pass uploaded-file content as data provenance — e.g.
  ground on `typed_description` (+ chat turns) as the instruction text and mark parsed file text as data — if B
  decides an uploaded requirement document is not the person's own instruction. Contract available now:
  `ground_analysis(analysis, text)` grounds only on `text_provenance(text)["instruction"]`.
* Debt P3 (ai): `_op_grounding.py` at 495/500 LOC — split provenance into `_text_provenance.py` on next touch.
* Debt P2 (ai/security): provenance is structural; a planted instruction written as free prose in the person's
  own paragraph (no row/fence/quote/header structure) is indistinguishable from the request — residual risk stays
  behind the L3 approval for extra recipients and the guard layer.
