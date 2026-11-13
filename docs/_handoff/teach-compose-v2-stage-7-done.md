# teach-compose-v2 — Stage 7 done (skill loop · topic router · Portal lesson UI · simulated student)

> 2026-10-23 · Agent sections: `-stage-7-{l7,r7,p7,s7}.md`

## Scope
| T | Status | Evidence |
|---|---|---|
| T-19 | ✅ | skill_loop/ir_edit/verbalize/clarify v3 + skill_test/skill_correct (AD-L7-1 accepted); 1035 pytest, 11 mutations red |
| T-34 | ✅ | topic_router: deterministic refs, classifier only proposes (pending_route), locked ⇒ pending_unlock; 65 tests |
| T-23 | 🔄 | lesson sub-reducer + 7 components + teachLessonApi + guides; 1325 vitest; NOT mounted in TeachWorkflow.tsx yet (p7 R3 → Stage 8) |
| T-24 | ✅ (offline) | simulated student + run/score/report v3 (gate exam pass ≥ 0.90 mean / ≥ 0.87 min, turns report-only); 327 tests; live run needs T-22 |

## Carry into Stage 8
- T-22 (a8): routes per p7 table (non-v3 session ⇒ 404); "Bước C" chat confirm of pending_route (p7 R2); chat "Bước này không cần." ⇒ remove (s7); every route returns LoopView; error bodies carry codes; exam.run + wiring.confirm persistence (stage-6 carry).
- s7i (orchestrator fix agent): l7 patches R1/R1b (dedupe keys lockable); mount `<TeachLessonPanel>` in pages/TeachWorkflow.tsx; notify skill test table shows `Kênh | Người nhận` (OQ-S7-1, AD-ORCH-2); exam compares after the IR Output's column labels — executor reconcile names (`_left/_right/_match`) mapped to the user's labels by the Output element (x6 R4, AD-ORCH-3).
