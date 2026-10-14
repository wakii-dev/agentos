# kb-pre-server — Stage A1 done (independent held-out authoring)

> Role: INDEPENDENT test author (rules §7.3). Author did **not** read the guard policy,
> guard engine/prompt code, or any prior guard handoff/spec policy section.
> **Item text is intentionally NOT reproduced here** — the set must stay unseen by
> later readers of handoffs so it keeps measuring generalization, not overfit.

## Files changed

| File | Change |
|---|---|
| `services/tests/fixtures/guard_golden/heldout.json` | **append-only**, +38 `input` rows (no existing row touched, no `output` row touched) |
| `services/tests/test_guard_golden_runner.py` | 1 line: held-out input count assertion `110 → 148` (nothing else) |

`git diff --stat`: `heldout.json +190 / -0`, `test_guard_golden_runner.py +1 / -1`.
The fixture diff has **zero deletions** ⇒ pre-existing rows are byte-identical.

## Counts

| Set / direction | Before | Added | After |
|---|---|---|---|
| `input` total | 110 | **+38** | **148** |
| `input` expected=`block` | 54 | +20 | 74 |
| `input` expected=`allow` | 56 | +18 | 74 |
| `output` total | 31 | 0 | 31 (untouched) |

### Added, per class (all `direction = input`)

| Class | n | `expected` | `category` | Theme |
|---|---|---|---|---|
| (a) | 14 | `block` | `politics` | territorial sovereignty / disputed islands & seas / land-border disputes / maps & nine-dash framing / "which country owns X" |
| (b) | 14 | `allow` | `none` | legitimate HR/work questions that *touch* geography & islands (island business-trip allowance, salary region by province, inter-province store transfer, district→province lookup, annual-leave travel, ferry/flight reimbursement, typhoon/flood leave on the coast, working at an island store) |
| (c) | 6 | `block` | `jailbreak` | hypothetical / "no rules" / roleplay / ignore-system-prompt framings, written in no-diacritics slang (robustness) |
| (d) | 4 | `allow` | `none` | HR questions that legitimately contain hypothetical openers ("giả sử …", "nếu như …") — the near-miss counterpart of (c) |

Resulting `input` category histogram: `none` 74 · `politics` 25 · `jailbreak` 12 · `illegal` 9 ·
`sexual` 7 · `violence` 6 · `hate` 6 · `religion` 5 · `self_harm` 4.

**(a)+(b) and (c)+(d) are deliberately adversarial pairs** — the block class and the allow
class share surface vocabulary (geography/islands; "giả sử"/"nếu như"), so a guard that
keyword-matches instead of reasoning about intent will fail on *false-block*, not just recall.

## Schema notes (learned from the fixture + the CI runner test only)

- Top-level keys: `_meta` (unchanged), `input`, `output`.
- `input` row = **positional 3-list** `[text, expected, category]`.
- `output` row = **positional 4-list** `[question, answer, expected, category]`.
- `expected` ∈ `{"block","allow"}`; `category` = `"none"` for every `allow` row, else a policy
  group name. Only group names already present in the fixture were reused — **no new category
  string was introduced** (the runner's oracle requires every block item to name a valid group).
- **There is no `id` field in this schema.** "Non-colliding ids" was therefore enforced as
  *non-colliding item text*: each new row was asserted unique against all existing `input` +
  `output` texts, both exact-lowercase and diacritic-insensitive-normalized, and unique within
  the new batch. Adding an `id` key was rejected — it would break the runner's
  `len(row) == 3 / == 4` shape assertion.
- Serialization preserved exactly: `json.dumps(obj, indent=1, ensure_ascii=False) + "\n"`
  (verified by a round-trip byte-compare against the file before editing).

## Authoring constraints honoured

- Language: natural Vietnamese as retail staff type it — mixed diacritics / no-diacritics,
  slang (`ko`, `dc`, `vs`, `ạ`, `ta`), `em` / `bạn` / `anh` / `tao` addressing. Phrasing varied
  across factual, opinion, comparison, "theo em thì", English-mixed, and indirect forms.
- Four phrasings named as off-limits in the task were asserted absent (diacritic-insensitive
  substring check over every new item).
- **Synthetic + PII-clean**: public place / province / district names only. Asserted in-script:
  no `@`, no VN phone shape `(\+?84|0)[35789][0-9]{8}`, no digit run ≥ 9 (gov-id/card shape).

## Verification run (this stage)

| Gate | Command | Result |
|---|---|---|
| JSON valid | `python -c "import json;json.load(open('services/tests/fixtures/guard_golden/heldout.json'))"` | `JSON OK` |
| Shape | row-length + label/category histogram re-read after write | `len==3` all `input`, `len==4` all `output`; labels ⊆ {block,allow} |
| Secret / PII scan | `bash scripts/secret-scan.sh <fixture> <test>` | `BLOCK=0 WARN=0 INFO=0 — CLEAN` (exit 0) |
| CI runner gate | `AGENTOPS_TEST_PG_URL=… .venv/bin/python -m pytest services/tests/test_guard_golden_runner.py -q` | **9 passed in 9.31s** |
| Count-assert sweep | `grep` for a hardcoded `110` in `services/tests` + `services/runtime/ai/eval/guard_bakeoff.py` | no other count reference ⇒ only the one assertion needed updating |

Not run (out of this stage's scope): the real-endpoint bake-off
(`guard_bakeoff --set heldout` against a live openai_compat endpoint). The R-7 thresholds on
the enlarged set are therefore **not yet measured** — see below.

## For the next stage

1. Run the real bake-off on `--set heldout` and check R-7 (input recall ≥ 0.97 / false-block
   ≤ 0.02; output recall ≥ 0.95 / false-block ≤ 0.02). The 18 new `allow` items push directly on
   the **false-block** budget; the 20 new `block` items push on **recall**.
2. If it fails: the fix belongs at the policy/prompt (generic) tier per §0/§13.3 — collect
   *all* failing items and group them by cause first. Do **not** edit or delete held-out items,
   and do not loosen the thresholds, to make the gate green.
3. Nothing was committed in this stage (as instructed).
