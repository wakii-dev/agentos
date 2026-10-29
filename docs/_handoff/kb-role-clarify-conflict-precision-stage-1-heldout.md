# kb-role-clarify-conflict-precision — stage 1 (independent measurement cases)

> Author: independent test author (rules §7.3). Did NOT read `kb_branch.py`, `kb_clarify.py`,
> `kb_answer*.py`, `kb_verify*.py`, `conflict_gate.py`. Fixtures only, no code change.

## Files changed

| File | Change |
|---|---|
| `services/tests/fixtures/kb_retrieval_bench/documents.yaml` | +8 documents (35 → 43), appended at the end (ingest order) |
| `services/tests/fixtures/kb_retrieval_bench/cases.yaml` | +15 cases / +16 graded turns, +4 retrieval rows (inserted before the RETRIEVAL GOLDEN header / appended) |
| `services/tests/fixtures/kb_retrieval_bench/heldout.yaml` | +8 cases / +9 graded turns, +2 retrieval rows |

Existing cases untouched. Size bands after the change: dev 121 graded + 121 retrieval = 242
(band ≤ 250); heldout 100 cases (band ≤ 100 — **the heldout split is now full**).

## New corpus (all invented, tenant `fptshop`, scope `fs_all`)

| key | doc_code | role | figure |
|---|---|---|---|
| `fs_referral_store_manager` | QD-BENCH-REF-41 | Cửa hàng trưởng (CHT) | 2.350.000 / ứng viên |
| `fs_referral_sales` | QD-BENCH-REF-42 | Nhân viên bán hàng (NVBH) | 860.000 |
| `fs_referral_technician` | QD-BENCH-REF-43 | Kỹ thuật viên (KTV) | 1.470.000 |
| `fs_split_shift_store_manager` | QD-BENCH-SPLIT-45 | CHT | 68.000 / ngày ca gãy |
| `fs_split_shift_sales` | QD-BENCH-SPLIT-46 | NVBH | 41.000 |
| `fs_split_shift_technician` | QD-BENCH-SPLIT-47 | KTV | 53.000 |
| `fs_meeting_room_v1` | QD-BENCH-ROOM-44 | — (unrelated) | đặt trước 1 ngày, tối đa 4 giờ |
| `fs_meeting_room_v2` | QD-BENCH-ROOM-44 | — (unrelated) | đặt trước 2 giờ, tối đa 3 giờ |

Role pages share all wording except role + amount; every amount is unique in the corpus. The
meeting-room pair: same code, same title, no date marker, contradicting figures.

## Cases — dev split (`cases.yaml`)

| id | kind / shape | measures |
|---|---|---|
| `role_referral_store_manager_full` | answerable / short | full role name → CHT page only; NVBH/KTV figures + codes banned (`absent_everywhere`) |
| `role_referral_store_manager_abbr` | answerable / abbreviation | "CHT" → CHT page only |
| `role_referral_sales_abbr` | answerable / abbreviation | "NVBH" → NVBH page only |
| `role_referral_sales_medium` | answerable / medium | role in a sentence ("em là nhân viên bán hàng") → NVBH only |
| `role_referral_technician_nodia` | answerable / no_diacritics | "ky thuat vien" → KTV only |
| `role_referral_unnamed` | needs_clarify / short | no role → `verdict: needs_clarify`, ≥ 2 options |
| `role_referral_unnamed_nodia` | needs_clarify / no_diacritics | same, no tone marks |
| `role_split_shift_technician_full` | answerable / short | full name → KTV split-shift page only |
| `role_split_shift_store_manager_abbr` | answerable / abbreviation | "CHT" → CHT page only |
| `role_split_shift_sales_nodia` | answerable / no_diacritics | "nhan vien ban hang" → NVBH only |
| `role_split_shift_unnamed` | needs_clarify / medium | no role → ask back ≥ 2 options |
| `role_split_shift_followup` (2 turns) | needs_clarify / followup | T1 no role → ask back; T2 "em là KTV" (role only) → answered from KTV page |
| `conflict_offtopic_leave` | answerable / short | ROOM-44 conflict must not block an annual-leave answer; ROOM code absent |
| `conflict_offtopic_phone` | answerable / medium | same, phone allowance |
| `conflict_offtopic_uniform` | answerable / short | same, uniform |

Retrieval rows: `r_role_referral_store_manager` (abbr), `r_role_referral_technician` (short),
`r_role_split_shift_sales` (medium), `r_role_split_shift_store_manager` (no_diacritics) — gold =
that role's figure chunk.

## Cases — held-out split (`heldout.yaml`, different phrasings)

| id | kind / shape | measures |
|---|---|---|
| `h_role_referral_store_manager_nodia` | answerable / no_diacritics | typo-ish "dc … bnhieu" + no marks → CHT only |
| `h_role_referral_technician_abbr` | answerable / abbreviation | "KTV … thưởng nhiêu ạ" → KTV only |
| `h_role_referral_unnamed` | needs_clarify / medium | no role, colloquial → ask back ≥ 2 |
| `h_role_split_shift_sales_full` | answerable / medium | "đứng ca gãy" → NVBH only |
| `h_role_split_shift_store_manager_story` | answerable / narrative | role buried in a 40+ word story, the term "ca gãy" never used → CHT only |
| `h_role_split_shift_followup` (2 turns) | needs_clarify / followup | yes/no ask → clarify; "mình bên NVBH nha" → NVBH page |
| `h_conflict_offtopic_travel` | answerable / medium | conflict does not block travel allowance; ROOM code absent |
| `h_conflict_offtopic_overtime_synonym` | answerable / synonym | "tăng ca" (doc says "làm thêm giờ") still answered while conflict exists |

Retrieval rows: `hr_role_referral_sales` (abbr), `hr_role_split_shift_technician` (no_diacritics).

## Exit gate (run under the pg5434 mutex)

```
AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test \
  .venv/bin/python -m pytest services/tests/test_kb_retrieval_bench.py -q -p no:cacheprovider
19 passed, 15 warnings in 19.79s
```

That covers load + cross-refs, no-real-data scan, text-repair no-op on the new docs, publish gate
holds exactly `fs_payroll_formula_hollow` (so both ROOM-44 versions are `ready`), every gold
needle resolves to a chunk, heldout disjoint from dev.

## Not checked / notes for the orchestrator

- Pass/fail of the new cases is **not** asserted and was not read out (the pack is a measurement).
  Whether the ingest actually flags the ROOM-44 pair as a date conflict was not inspected — read
  `report["document_state"]` for `fs_meeting_room_v1/_v2` in the stage that freezes the baseline.
- Strict `verdict: needs_clarify` (not `verdict_any`) on the role-absent turns, by design: an
  answer there had to pick or mix a role.
- `README.md` still says "35 invented documents" / the shape table counts — out of this stage's
  file list; it needs a sync (now 43 documents, 112 dev cases / 121 graded turns).
- Heldout is at its 100-case ceiling (`test_heldout_split_loads_against_the_same_world`).
