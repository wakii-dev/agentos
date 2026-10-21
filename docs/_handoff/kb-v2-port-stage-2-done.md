# kb-v2-port — Stage S2 done (2026-10-21)

Per-agent detail: `kb-v2-port-s2-t11.md` … `-s2-t14.md`. T-9b (ETL through `etl_id_map`) is running in parallel; it owns `etl_v2/*`, `scripts/etl/*`, the runbook and `migrations/kb_entity_layer.py` (`pham_vi` → `admin_area`), and lands separately.

| Task | Result |
|---|---|
| T-11 | Answer path ported. One `emit_done` door holds every answered turn that lacks a valid citation: the user gets the refusal, the turn is logged as unanswered, and it is never cached. `merge_formulation_hits` deleted. Leave requests stay with the Intent Gateway. Small v2 deltas also went into the chat route, `redis_keys`, LLM temperature and `TurnRedaction`. |
| T-12 | FAQ lifecycle + approval chain as data; `faq_rebind`; HR roles join `kb.admin` / `kb.faq.edit` in `permissions.py`; chain checks run after RBAC writes and at boot; the demo seeder walks the chain (`knowledge/approval_seed.py`, AD-S2-1). |
| T-13 | Dictionary + shorthand + synonym mining + T0 re-ask through the Intent Gateway; audited writes; Excel via `csv_io`. |
| T-14 | Documents / doc detail / doc link / categories / worklist / feedback / unanswered API; `source_store` journals archive and restore; `audit_events` + `kb_gate_log`; `routes_kb_unanswered` registered in `_app_bootstrap.py`. |
| Orchestrator fix | `test_kb_scope_resolver.py` replaced by v2's version (B principle: v2 behaviour); 65/65 pass. |

## Exit gate
`pytest` on the KB/guard/intent/FAQ/config subset, excluding ETL (owned by T-9b), PG 5434, `-n 0`: **6307 passed, 15 failed**.
- 2 are pre-existing: TD-0703 and the environment-gated `test_real_provider_is_not_mock`.
- 13 wait on **T-18** (S3), which must turn them green: `test_kb_display` ×6, `test_kb_number_grounding` ×6, `test_kb_faq_derived::test_tau_is_not_in_the_release_gate_thresholds_file`.

## For S3
Route lists and shapes for T-15 (OpenAPI) and T-17 (UI) are in `-s2-t12.md`, `-s2-t13.md` and `-s2-t14.md`.
