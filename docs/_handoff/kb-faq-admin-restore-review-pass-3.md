# kb-faq-admin-restore — Senior review pass 3 (rules §8) · commit c8e7cefe (R-16 / T-17)

> Scope: aspect-driven two-pass FAQ generation. Read: spec R-16/T-17, `kb-faq-admin-restore-stage-5-aspect.md`, `git show c8e7cefe`.
> Patched in the worktree, **not committed** (the orchestrator commits). Kind/CI not touched. PG 5434, `-n 0`.

## Verdict

**0 P0, 0 P1 remain.** I found one P1 and fixed it, along with two P2 and one P3. Two P3 items are left as ledger proposals.

## Findings

| Sev | File:line | Finding | Action |
|---|---|---|---|
| **P1** | `knowledge/faq_aspect_gen.py` pass-2 loop | When one pass-2 `_derive_call` raised (LLM down, breaker open, timeout), the exception escaped `propose_section_by_aspect`. The whole section was then lost, including FAQ already collected from the other aspects. | **Fixed.** Each aspect call now catches the same exception set as `propose_for_sections` (`RuntimeError`, `ValueError`, `TimeoutError`, `OSError`; anything else still propagates). A failure logs a warning and increments `agentos_kb_faq_aspects_total{outcome="failed"}`, and the other aspects' FAQ are kept. If **every** pass-2 call raised, the last exception is re-raised, so the section shows up in `DerivedProposals.errors` and is never a silent empty section. A fail-closed `None` from `_derive_call` (unrestored redaction token) is also counted as `failed`. |
| P2 | `faq_aspect_gen.verify_aspects` (label) | Prompt-injection surface: the model's `label` went into the pass-2 payload with only an 80-char cap. Newlines and control characters were kept, and a known kind could carry any label the model chose. It already travels as redacted, `defended_prompt`-wrapped DATA (gateway `call_tool`), so this is defence in depth. | **Fixed** with `_clean_label`. A known kind always uses its taxonomy label. Only `other` keeps a free label, which is flattened to one printable line and capped at `MAX_LABEL_CHARS = 80`, falling back to the taxonomy label when empty. The evidence span is bounded by the section itself, because it must pass `verify_spans`. |
| P2 | `faq_aspect_gen.verify_aspects` | A duplicate `(kind, span)` was dropped without being counted, so the outcome counts did not add up to what pass 1 returned. | **Fixed.** New `duplicate` outcome. |
| P3 | `metrics_extra.FAQ_ASPECT_OUTCOMES` | Added `duplicate` and `failed`. The label set is still bounded, and unknown values fold to `invalid`. | Done. |
| P3 | `faq_aspect_gen` pass-2 loop | Once `kb.faq.max_per_section_aspect` is reached, the remaining aspects still cost one call each. They can only add facts. With the default cap (= K×N) this cannot happen. | **Proposed TD** (below). Not changed: stopping early would drop facts, which is a behaviour choice. |
| P3 | `faq_gen._derive_call` | Pass 1, pass 2 and single all audit under the same `feature=kb_derive`, so `ai_invocations` cannot split cost by pass. The `calls_per_section{mode}` histogram covers the count. | **Proposed TD** (below). This would need `metadata={"derive_pass": …}` through `call_tool`. |

## Checklist (evidence)

- **Single mode unchanged.** Old and new `_llm_section` were compared line by line in `git show c8e7cefe`. The `call_tool` kwargs are the same: feature, system_prompt, `derive_payload(...)`, tool, `capture_spec_policy()`, tenant, `extra_body`, `max_tokens`. The order is the same: `record_derive_max_tokens_hit` runs before the leftover check. Leftover tokens still give `[], []`. The only addition is the `calls_per_section{mode="single"}` observation, which is metrics only. This is pinned by `test_single_mode_makes_the_same_calls_with_the_same_payload`.
- **`_derive_call` keeps all four guards.**
  - Redaction and the injection wrapper: gateway `call_tool` → `Redactor.redact(payload)` + `defended_prompt`.
  - Audit: `LLMService` `ai_invocations`.
  - Per-call options: `extra_body` and `max_tokens`.
  - Fail-closed leftover-token check.
- **Pass-1 span check** uses `faq_gate.verify_spans`, the gate's own matcher (→ `ai.eval.grounding.verify_span`).
  - Unknown kinds are dropped as `invalid`.
  - K, N and the cap are enforced, with tests.
  - The taxonomy is data (`faq_aspect_taxonomy.fixture.json`, same pattern as `faq_qualifier.fixture.json`; it ships in the image through `COPY services`).
  - No per-case constants.
- **Cost and latency.**
  - Worst case per section is 1 + K calls (K ≤ 20 by the setting bound). The zero-aspect fallback costs 2.
  - Every call is bounded by the `LLMService` timeout (`httpx.Timeout` read 90 s; per-tier `timeout` = whole-call budget, TD-0349) and by `kb.faq.max_tokens`.
  - Calls are metered in `agentos_kb_derive_calls_per_section{mode}`, with buckets up to 30 ≥ 21.
- **Metrics / TD-1325.** The new series live in `metrics_extra` and are only imported lazily inside functions. `worker._start_metrics_endpoint` imports `metrics_extra` outside the sandbox, so the new series are registered at boot too.
  - Temporal sandbox: `faq_aspect_gen` does no module-level prometheus or IO. The taxonomy is read lazily (`lru_cache`) inside the activity path.
- **LOC.** `faq_aspect_gen.py` is 190 (≤ 500) and `test_kb_faq_aspect_gen.py` is about 300 (≤ 800). The other files are unchanged by this pass.
- **Settings ↔ UI boundary.**
  - `kb.faq.generation_mode` is `kind="enum"` with `choices=("single","aspect")`. It is validated by `admin_settings` (`must be one of`) and rendered by `KbSettingRow` (`setting.kind === "enum"` → `<select>` over `choices`), the same path as `kb.faq.prompt_variant`.
  - The int keys have min/max.
  - All four keys have VN label and hint in `KbSettingsPanel.COPY`. They are audited through the existing `admin.kb_setting.set` path and listed in `test_kb_settings_admin._EDITABLE`.
- **Red-when-reverted.** Each new fix was mutated back, one at a time, and the test suite rerun (file restored and diff-checked after each):
  - per-aspect catch removed → 1 failed
  - all-fail re-raise removed → 1 failed
  - label cleaning removed → 1 failed
  - duplicate count removed → 1 failed

## Files changed (this pass)

- `services/runtime/knowledge/faq_aspect_gen.py`: per-aspect failure isolation and all-fail re-raise, `_clean_label` + `MAX_LABEL_CHARS`, `duplicate` count, docstring (worst-case calls, failure semantics).
- `services/runtime/knowledge/metrics_extra.py`: `FAQ_ASPECT_OUTCOMES` gains `duplicate` and `failed`.
- `services/tests/test_kb_faq_aspect_gen.py`: counts expectation updated, plus 4 tests:
  - duplicate counted
  - label flattened, bounded, and free only for `other`
  - one failed aspect keeps the others
  - all aspects failing fails the section loudly

## Tests (real output)

```
pytest services/tests/test_kb_faq_aspect_gen.py -n 0               → 13 passed
pytest test_kb_faq*.py + test_kb_settings*.py (26 files, 2 chunks)  → 277 passed · 272 passed
ruff (changed .py) → All checks passed · lint-guardrails → PASSED WITH WARNINGS (none on these files)
secret-scan (changed files) → CLEAN · cd services/ui-v2 && npm run check:fe → rc 0
```

## Proposed TD entries (orchestrator assigns ids)

- P3 worker: aspect mode keeps calling pass 2 after the section FAQ cap is reached, and those calls only add facts. Option: stop once `len(faqs) >= cap` and facts are at `MAX_FACTS_PER_SECTION`. Decide after the T-18 measurement.
- P3 worker: `ai_invocations` cannot tell pass 1, pass 2 and single apart (all are `feature=kb_derive`). Option: pass `metadata={"derive_pass": "list|aspect|single"}` through `_derive_call` → `call_tool`.

## Not done here

T-18 (V7/V8 measurement on kind/H100) is still ⬜. Its blocker is outside this review: kind is held by another session.
