# kb-chat-run-recap — Stage 1 done (2026-11-10)

> Spec `docs/specs/kb-chat-run-recap.html` · Issue #1979 · branch `feat/1979-kb-chat-run-recap` from `ci` @ 05741b22

## Files changed
- New: `services/runtime/ai/run_recap_facts.py` (223), `services/runtime/ai/run_recap.py` (416),
  `services/runtime/ai/eval/run_recap_golden.py` (425), `services/tests/test_run_recap.py` (415),
  `services/tests/test_run_recap_hook.py` (223), `services/tests/test_run_recap_golden_runner.py` (237),
  `services/tests/fixtures/run_recap_golden/{golden,heldout}.json`,
  `docs/roadmap/decisions/0102-kb-chat-run-recap-default-on.md` (Proposed).
- Changed: `ai/chat_run_followup.py`, `ai/kb_run_message.py`, `ai/guard/__init__.py`, `ai/llm_feature_tier.py`,
  `ai/kb_persona_copy.py`, `ai/kb_persona.py`, `services/api/_kb_chat_follow.py`, `services/tests/test_guard_surfaces.py`,
  `services/ui-v2/src/{lib/kbCardTypes.ts, components/kb/{runResultPoll,ChatBubble}(.test).ts(x), pages/KbChat.tsx, i18n/en/kb.json, i18n/vi.json}`,
  `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html`.

## Contract / shape
- `kb_message` assistant row `intent = run_recap`, `next_step = {run_id, kind: "run_recap", phase, cards: []}`.
- `run_result` envelope gains `recap_expected: true` only when a recap will follow (absent otherwise).
- Recap written only by the creator of the `run_result` row (worker `post_result` → `run_recap.post`;
  API relay `_record` → `run_recap.schedule`, thread pool).
- Tenant key `kb_chat.run_recap_enabled` (absent ⇒ on); light tier must resolve to `openai_compat`.
- Metrics `agentos_run_recap_total{group,outcome}`, `agentos_run_recap_seconds`; feature `run.recap` (tier light).

## Tests (run on the dev machine, no DB)
- `pytest --noconftest`: `test_run_recap.py` + touched suites 544 passed (2 PG tests deselected);
  `test_run_recap_golden_runner.py` 17 passed.
- `npm run check:fe` exit 0; `vitest src/components/kb` 513 passed. Pre-existing reds elsewhere: #1839.
- NOT run: `test_run_recap_hook.py` (all, PG) + 2 PG tests in `test_run_recap.py` → CI `be-checks`.

## Review + scan
- Senior review pass 2: 4 P1 + 2 P2 fixed, 1 P2 → #1985, spec drift fixed (spec §Reviewer Log).
- `scripts/secret-scan.sh --staged`: BLOCK 0 / WARN 0 / INFO 0. Semantic scan: only synthetic trap
  values inside `services/tests/fixtures/run_recap_golden/*` and `services/tests/test_run_recap.py`.

## Versions
- No new Python / npm dependency. ruff 0.16.0 (pinned in CI `be-checks`).

## Open (not done)
- T-0 ADR-0102 needs B's sign-off before merge.
- T-5 golden run on H100 and T-7 E2E through ingress: only after merge into `ci` + `deploy-eks`
  (B 2026-11-10: no EKS from the dev machine).
