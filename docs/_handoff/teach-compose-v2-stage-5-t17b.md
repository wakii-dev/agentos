# teach-compose-v2 — Stage 5 · T-17b (held-out v3) — t17b, independent author C

## Files changed
- NEW `services/tests/fixtures/teach_compose_golden/heldout_v3.json` (24 cases + `_meta`). Nothing else touched.
- Generator (not in repo, author's scratch): plain Python, no repo imports / no pandas; every expected row is computed from the rule written in the case description.

## Independence
Read only: spec R-17…R-25, D-27 (+ the one-line AD-T1B-4 compare rule D-27 cites), `teach_compose_golden/README.md` (format).
Not read: prompts, Process IR schema, scorer, `cases*.json` / `heldout*.json`, `services/runtime/ai/**`.

## Shape (per case, D-27 fields + v2 base)
`id, domain, title, description, samples[{file, columns, rows≥5}], answers: [], boundary_rows[], skills[{match{kind,keywords}, expected_output{columns,rows}, corrections[{when,text}], fallback}], add_missing[{kind,text}], wiring, expected_edges, expected_result{file,columns,rows,keys}, exam_fallback, budget{k}` (+ `notify_recipients` on hv3-06, hv3-17).
Conventions documented in `_meta.conventions`: skills[] in topo order, letters A.. = index; kinds `source|clean|merge|reconcile|report|notify`; Source counted as a skill (R-17); notify output = pass-through frame; reconcile output = key, left, right, Chênh lệch = left − right, Kết quả ∈ {Khớp, Lệch, Thiếu bên trái, Thiếu bên phải}; `answers` empty because v3 scripted answers are `corrections[when=pending]`; k = len(skills) (3–6, so N = k+4 ≤ 10 < 12).

## Coverage
24 domains (HR leave, pharmacy expiry, IT SLA, procurement PO, training, delivery, store audit, overtime, returns, supplier quality, fleet fuel, events, loyalty points, recruitment, asset maintenance, marketing vouchers, insurance claims, energy, software licences, CSAT, stock count, canteen, sales two regions, contracts). 34 sample files, 93 skills.
Patterns: sequential (most), parallel sources → join (hv3-03/07/16/18), concat + dedupe (hv3-12), parallel cleans → concat → aggregate (hv3-23), reconcile with tolerance 0/2 incl. left-only/right-only (hv3-04/13/19/21), aggregate before reconcile (hv3-21), two-key group (hv3-22), notify FPT Chat + extra recipient (hv3-06/17).
Every case has rows exactly on a rule boundary (listed in `boundary_rows`): e.g. Số ngày = 3, Còn = 30/0/60/−1, Giờ = SLA, |chênh| = tolerance, tổng = 40, tỉ lệ = 2.00/80.00, L/100km = 12.00, avg = 4.0, Số tiền = 5.000.000, Ngày đến hạn = Ngày kiểm tra, case/whitespace variants, duplicates, zero values.

## Exit gate (run)
- `python -c` check: PASS 24 cases; all D-27 fields; every sample ≥ 5 rows; every skill has expected_output/corrections/fallback; last non-notify skill output == expected_result; expected_edges use only valid letters; `when` ∈ D-27 enum.
- `bash scripts/secret-scan.sh services/tests/fixtures/teach_compose_golden/heldout_v3.json` → BLOCK=0 WARN=0 INFO=0 CLEAN.
- No "agent" in the file; all emails `@example.test`.

## Decisions
- AD-T17B-1: ratio rounding avoided exact .xx5 halves (hv3-11 adjusted to 97.2 L) so half-up vs half-even cannot change a result.
- AD-T17B-2: added `expected_edges` (explicit edge list for the wiring sentence) and `boundary_rows` (human notes, unscored) beyond the D-27 example; `_meta` documents them.
- AD-T17B-3: reconcile output column layout is stated in each case's description (teacher-defined), since the executor's reconcile frame shape was not read.

## Debt / requests
- REQUEST (README owner, T-17a/orchestrator): add a one-paragraph "v3 held-out — `heldout_v3.json`" section to `teach_compose_golden/README.md` (author C, independence, conventions in `_meta`). Not done here: README is outside my FILES TO WRITE.
- REQUEST (T-24 scorer/student): honour `_meta.conventions` — letters are by skills[] order, Source is a skill; if the student's matcher does not treat `source` as a skill, k should be recomputed (would lower N by #sources).
- None to ledger.
