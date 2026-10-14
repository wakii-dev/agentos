# Stage 3 done — llm-guardrails (2026-10-10)

## Files
- New: `guard/surface_copy.py`, `ai/chat_agent_guard.py`, `guard/event_query.py`, `api/routes_guard.py` (284), tests `test_kb_guard_wiring.py` (6), `test_guard_surfaces.py` (6), `test_guard_routes.py` (21); ui-v2 `lib/guard{Api,Types}.ts`, `pages/GuardAdmin.tsx`, `components/guard/*` (+12 vitest), route `/an-toan-noi-dung`, nav item gated by capability.
- Modified: `guard/__init__.py` (CONVERSATIONAL_SURFACES), `kb_answer{,_stages,_frames}.py`, `chat_agent.py` (487), `api/{permissions,app}.py` (`guard.admin`), `tests/conftest.py` (autouse guard allow), `test_chat_agent.py`, `test_rbac_matrix.py`.

## Contracts (frame changes)
- KB T2 answered: no incremental deltas; ONE delta with verified + topic-safe text, then done.
- Input block: done{verdict:"abstained", tier:"G_input", reply: refusal_for(category), contact:""}; no kb_unanswered; no rewrite/retrieval/composer. Guard error ⇒ GUARD_BUSY_REPLY.
- Output block: done{verdict:"verify_failed", tier:"T2", reply: output_blocked_reply()}; no kb_unanswered.
- teams_chat: input block ⇒ neutral refusal done; output block replaces done.reply (internal surface may stream).
- Admin API: GET/PATCH /guard/policy (409 VERSION_CONFLICT, 422 per field), GET /guard/events (keyset), GET /guard/stats; permission `guard.admin`.

## Numbers
- Gate: guard+kb+llm+chat_agent+rbac+config green; FE vitest 105 passed, check:fe green.
- Pre-existing reds (HEAD, stash-verified): 7 in test_platform_context / test_authz_evaluator / test_intake_builder → ledger.
