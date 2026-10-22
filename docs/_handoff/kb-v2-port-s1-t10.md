# kb-v2-port — S1 · T-10 done (golden and eval fixtures, R-30)

> Branch `feat/v3-kb-v2-port` (worktree `tmp/wt-kb`), not committed. Owner: KhoiPD@fpt.com.
> Harness component: **Security** (redaction) + **Validation** (eval fixtures).

## 1. Fixture sets ported (from v2 `frt-aix-bo` git HEAD `5daf8ee6`, tracked files only)

| Set (under `services/tests/fixtures/`) | Contents | Change vs v2 |
|---|---|---|
| `kb_retrieval_bench/` | `cases.yaml` 97 cases / 117 retrieval · `heldout.yaml` 92 / 66 · `documents.yaml` 35 · `scopes.yaml` 2 · README | `AGENTOPS_EMBEDDING_BACKEND` → `AGENTOS_` (README, heldout header); "written by an agent" → "independent author" (T-20 legacy-name gate) |
| `kb_feedback_regression/` | `cases.yaml` 10 cases · `baselines/feedback-regression-seed{11,23}.json` | Baselines moved from v2 `data/knowledge-base/eval-baselines/` (v3 has no `data/`); absolute `/Users/.../frt-aix-bo/` prefixes stripped to repo-relative paths |
| `kb_tool_calc/` | `cases.yaml` 2 tables / 25 cases | none |
| `pii_heldout/` | `places.json` 50 persons / 40 places | `_meta.source` wording (legacy-name gate) |
| `kb_golden_synth/` | `documents.yaml` 13 → **14** (`fs_beta_rate_table`) | added a 3-line v3 note: v3's `kb_golden_synth_pack.seed` ingests `markdown` only, so the table doc is text until the table-ingest port lands |
| `kb_release_check/` | `dialog.json` | already identical in v3 (checked with `cmp`) — no change |
| `kb_golden/` | **empty — nothing added** | see §4 |

Not done here (outside my file set): guard held-out +22 (`guard_golden/`), v2-only modules
(`kb_feedback_lane`, `kb_tool_calc` runner) that consume these sets — T-18 wires them.

## 2. Sanitiser — `services/runtime/ai/eval/kb_golden_sanitise.py` (new, 439 LOC)

CLI: `python -m services.runtime.ai.eval.kb_golden_sanitise --in <jsonl> --out <jsonl> [--sample N --sample-out <jsonl> --seed S]`.
Writes `<out>.manifest.json` (rule_version, source/output sha256, counts per kind/tenant, tokens per category, drops). Prints counts only.

Rules (deterministic; Presidio OFF because whether it is installed varies by machine):
1. **One token map per conversation**: question, reference answer, key facts, must_not, accept and anchor share `«CAT_n»` tokens, so expectations stay consistent. Tokens are sequential, never a hash.
2. **Extra rules first**: personal email (role mailboxes `hr@`, `cskh@`… kept), VN mobile (with `+84`/spaces/dots), Luhn card, 13–19 digit `LONGID`, 9-digit CMND (`GOVID`), keyword-anchored employee code (`EMPID`), street address (`ADDR`), and person names from the redactor's `_find_identities`, trimmed to the span that starts at a VN family name (`_vn_lexicon.VN_SURNAMES`). This keeps lead-ins like "Chị", "Anh" or "Liên hệ" unmasked.
3. **Platform `Redactor.redact`** (identity policy) masks CCCD/TAXID/INV. False-positive spans are shielded first with `«KEEP_n»` and put back word for word. This covers NAME hits that are not people (63 provinces, places/faiths, "Long Châu", "Khối Alpha") and INV hits with no digit. Without it, `HĐLĐ` came out as `LĐ` (found and fixed: the redactor keys the token on the capture group but replaces the whole match).
4. **Drop, never fudge**: a conversation is dropped and counted if any turn's key facts still contain a token after redaction.
5. **Fail-closed**: the output is re-scanned with the same detectors; any residual hit raises `SanitiseError` (exit 2). A token collision between stages also raises.

Tests: `services/tests/test_kb_golden_sanitise.py`, 18 pass on PG 5434 (`-n 0`). Mutation-checked: each of these changes turns its test red: removing the province allow-list, `_protect`, the shared map, the drop, the residual check, `LONGID`, or the lead-in trimming. Neighbour suites `test_kb_golden_synth`, `test_kb_release_check` and `test_redactor`, run together with mine, give 125 passed.

## 3. Run on the local-only v2 golden (output OUTSIDE git: `tmp/kb-golden-sanitised/`, `git check-ignore` ✅ via `.gitignore:31 tmp/`)

| File | in → out | dropped | tokens |
|---|---|---|---|
| `conversations.jsonl` | 3,074 → 3,074 (5,050 turns) | 0 | EMAIL 1018 · NAME 789 · PHONE 215 · LONGID 10 |
| `conversations.multiturn.jsonl` | 900 → 900 | 0 | EMAIL 347 · NAME 219 · PHONE 68 · LONGID 1 |
| `baseline_v1/conversations.jsonl` | 3,076 → 3,076 | 0 | EMAIL 1024 · NAME 802 · PHONE 217 · LONGID 11 |

- Integrity: `HĐLĐ` 744 / `Hà Nội` / `Hồ Chí Minh` 422 / `Long Châu` 60 occurrences are the same in raw and output. A re-run is byte-identical (sha256 match).
- `scripts/secret-scan.sh` on all 4 output files: **BLOCK=0 WARN=0 INFO=0, CLEAN**. The first pass had found 5 phone-shaped hits inside an 18-digit document-URL id; that is why `LONGID` was added.
- On the committed fixtures, the sanitiser and its test: **BLOCK=0 WARN=0 INFO=2, CLEAN**. Both INFO hits are the sample phone constant in the test file.

## 4. Review sample for A, and repository visibility

- **Sample for A**: `tmp/kb-golden-sanitised/review-sample-30.jsonl` (30 conversations, stratified round-robin over 14 kind×tenant strata, seed 20261021; it is the sanitised text only). ⚠ The spec §Design 6 says **100**; this brief said 30. Re-run with `--sample 100` if A wants the spec size.
- **Visibility**: `glab api projects/frt-public-projects%2Faix-bo%2Fagentos` → `visibility=private` (namespace kind `group`). It was read-only; nothing was changed.
- **The sanitised 3,074 set is NOT in git.** OQ-4 still needs (a) B/A to confirm that the API's `private` is enough, given the group name `frt-public-projects`, and (b) A's sign-off on the sample. After that, copy `tmp/kb-golden-sanitised/*` into `services/tests/fixtures/kb_golden/` together with the manifest (T-18 points the golden runner there).

## 5. Gaps and residual risk (for the spec / ledger owner)

- The spec names `redactor_ner` and a `pii_heldout` recogniser. **Neither exists in v3** (checked: `services/runtime/ai/` has only `redactor.py` and `redactor_hr.py`). Rule 3 above covers names with the regex plus the surname gate.
- Residual risk: a name without a VN family name (a given name alone, or a foreign name) is not masked. A's sample review is the backstop.
- Company policy text (not PII) stays in the output by design; its confidentiality depends on OQ-4.
