# kb-v2-port — S0 · T-1 done (guard policy fingerprint) — R-15

Owner: KhoiPD@fpt.com · 2026-10-21 · branch `feat/v3-kb-v2-port` (worktree `tmp/wt-kb`) · not committed

## Component / canonical path
Security (guard, `services/runtime/ai/guard/`). Key builder stays the canonical `redis_keys.guard_verdict_key`.
Template: v2 `a51e47ba` `guard/{engine,prompt}.py` + `test_kb_guard_sampling.py`.

## Files
| File | Change |
|---|---|
| `services/runtime/ai/guard/prompt.py` | + `policy_fingerprint(policy)` = sha256(`build_policy_prompt`)[:16]; exported in `__all__` (verbatim v2 port) |
| `services/runtime/ai/guard/engine.py` | `_cache_key(..., fingerprint=None)`; `check_input` + `check_output` pass `policy_fingerprint(policy)`. 500 LOC (= budget) |
| `services/tests/test_kb_guard_sampling.py` | new, 8 tests (layers 1–4 + engine-level cache-miss on input and output) |
| `services/tests/fixtures/guard_golden/heldout.json` | v2 copy: 170 in / 31 out (+16 allow, +6 block; first 148 + output byte-identical; `_meta.note` updated) |
| `services/tests/test_guard_golden_runner.py` | **outside the owned list:** heldout count 148 → 170. This is the fixture's own count assert, and v2 has the same one-line delta. No other agent owns this file. |

## Contract (deviation from v2)
v3 `redis_keys.guard_verdict_key` has no `policy_fingerprint` kwarg, and `redis_keys.py` is not in T-1's list. So the
fingerprint goes in as a leading hashed part `pf=<fp>` (`engine._cache_key`), not as v2's `:pf<fp>` segment.
Effect: a policy or prompt-builder edit at the same `policy_version` rotates the key. Every existing cached verdict
misses once after deploy (one TTL, 900 s default). No other callers of `_cache_key` (`test_cache.py` uses the
positional form, still green).

## Gate (checked)
- `pytest test_kb_guard_sampling.py test_guard_*.py test_cache.py -n 0` on PG `127.0.0.1:5434/agentos_test`: **230 passed**.
- Red when reverted (fingerprint disabled in `_cache_key`): 3 failed (key rotation, input cache-miss, output cache-miss). Fix restored.
- `ruff check`: clean. `scripts/lint-guardrails.sh --staged` (my 5 files): ALL CLEAN. Index reset afterwards (`git reset -q`). That also unstaged any index entries of other S0 agents (working tree untouched).
- Guard bake-off held-out R-7 on the real endpoint: **not run** (needs card #2 / S4).

## Debt (for the ledger, orchestrator owns TECHDEBT.md)
- P3: move the fingerprint into `redis_keys.guard_verdict_key` as the v2 `:pf<fp>` segment (canonical key builder). Needs a `redis_keys.py` owner.
- T-18 handoff: v2 `test_kb_guard_sampling` also tests `kb_golden_report.tier_shares` / `_cache_tier_card` (T2_cache cold-cache banner). v3 lacks these, so they were not ported here. Port them with the eval work.
- P3: `engine.py` is at the 500-LOC budget, so the next change must split it.
