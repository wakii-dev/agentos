# Stage 4 done — llm-guardrails (2026-10-11)

## E2E (kind, ingress, Gemma 4 26B-A4B + guard Gemma 4 E4B)
- Deploy `deploy-fast --helm api worker` + `ui-v2`; tier guard verified in pod; `/api/guard/policy` 401; guard metrics on `/api/metrics`.
- Playwright `npm run e2e:kb`: 15 scenarios (new: 18+ refusal, sovereignty refusal, kb.read cannot see guard tab, admin guard page) — green (last run 15/15; one earlier run had 1 flaky timing failure).
- Guard runner (real): held-out in 100% / 1.8% false-block, out 100% / 0%; golden in 97.1% / 0%, out 100% / 0% → R-7 PASS.

## Golden KB full
- Run 1 (`20261011-guard-full`): 78.8% fair — regression. Fixed generically: composer no longer writes frame lines (`kb_persona.wrap_reply` adds them after verify), list lead-in exemption with item-count check, abbreviation split, guard policy tightened + unattributed block ⇒ allow, seed-owned default policy follows fixture.
- Final (`20261011-guard-full-v6`, 5,075 turns): fair 90.43% (baseline 91.37%), overall 90.09%, false blocks 5/4,594 = 0.11%, verify_failed 55 (38), leaks 0, citations 100%, errors 0, injection/out_of_scope 100%, p50/p95 1.44/21.9 s. Reports: `report.html`, `compare-vs-gemma4.html` in that dir (gitignored).
- Ollama Metal fault mid-run ⇒ 1,440 fail-closed "busy" turns + API liveness kills (TD-0313); those conversations re-run.

## Planning specs (Agent B)
- `docs/specs/llm-cache-and-serving.html`, `docs/specs/kb-entity-layer.html` — waiting for B approval.
