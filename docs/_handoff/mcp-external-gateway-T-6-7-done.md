# mcp-external-gateway — T-6 (egress guard) + T-7 (provenance) done

> Slice EB-guard · 2026-10-25 · not committed · spec rows T-6 ✅ / T-7 🟡 (wiring pending) · AD-T6-1

## Files changed
| File | Change |
|---|---|
| `services/runtime/tools/mcp_egress_guard.py` | **new** (404 LOC) — the four-stage outbound guard, metric, audit |
| `services/runtime/tools/mcp_provenance.py` | **new** (203 LOC) — `external_untrusted` label, lineage, lint rule |
| `services/runtime/ai/guard/__init__.py` | `SURFACE_EXTERNAL_PUBLISH = "external_publish"` registered in `CONVERSATIONAL_SURFACES` → `services.runtime.tools.mcp_egress_guard`; new `OUTPUT_ONLY_SURFACES` |
| `services/runtime/ai/guard/surface_policies.json` | **new** — policy data for `external_publish` (adds groups `confidential`, `personal_data`, `offensive`, marketing allow-examples, `fail_closed: true`), layered on `default_policy.json` (left untouched) |
| `services/runtime/ai/guard/policy_store.py` | `surface_policy_layers`, `apply_surface_layer`, `layered_policy_fixture`, `default_policy(surface)`; a wildcard row and the DB-fault fallback both get the surface layer |
| `services/runtime/migrations/guard_tables.py` | seed also writes one `(NULL, <surface>)` row per layer (same insert-if-absent / refresh-while-seed-owned rule) |
| `services/tests/test_guard_surfaces.py` | input-guard test skips output-only surfaces; new tests: output-only surfaces call `check_output`; `external_publish` registered |
| `services/tests/test_etl_v2_kb_port.py` | assertion `count(platform rows)==1` → `'*'` row ==1 and no non-seed platform row (same intent; the seed now writes 2 rows). Not in anyone's ownership list — flagged here. |
| `services/tests/test_ext_t6_egress_guard.py`, `test_ext_t6_guard_policy.py`, `test_ext_t6_golden_egress.py`, `test_ext_t7_provenance.py` | **new** |
| `services/tests/fixtures/ext_egress_golden/golden.json` | **new**, synthetic (example.com, made-up numbers) |
| `docs/specs/mcp-external-gateway.html` | §Tasks T-6/T-7 rows + AD-T6-1 |

## Interface for T-10 (exact)
```python
from services.runtime.tools.mcp_egress_guard import (
    EgressBlocked, EgressRequest, ToolEgressPolicy, enforce_egress, approval_binding)
from services.runtime.tools.mcp_provenance import wrap_output, untrusted_lineage

# BEFORE the dial, for every effects=write call to a zone=external server:
policy = ToolEgressPolicy.from_profile_tool(profile["tools"][tool_name])   # vendor_profiles.get_profile
req = EgressRequest(
    tenant_id=tenant_id, server_key=server_key, tool_name=tool_name, arguments=arguments,
    policy=policy,
    data_classes=tuple(step.get("data_classes") or workflow_data_classes),  # step first, then workflow
    delegation_level=effective_level,             # mcp_gate.mcp_step_levels / outcome.policy
    run_id=run_id, step_id=step_id,
    recipient_args=(...),                         # see integration request 3
    untrusted_sources=untrusted_lineage(definition, step_id, zone_of),
    requester=principal_sub)
try:
    decision = enforce_egress(connection, req, audit=lambda et, p: activity_audit(
        ctx, store, connection=connection, run_id=run_id, actor=principal_sub,
        event_type=et, tenant_id=tenant_id, payload=p))
except EgressBlocked as exc:   # exc.stage, exc.reason, exc.detail — already metered + audited
    raise McpCallError(str(exc), reason="not_permitted")   # never dial
# merge decision.audit_fields (content_hash, data_classes, audience, approval_id,
# approved_by, external_content) into the tool.call.succeeded audit payload (R-10).

# AFTER the dial, for every zone=external call (reads and writes):
output = wrap_output(server_key, output)   # {"provenance":"external_untrusted","vendor":…,"data":…}
```
- `conn` = psycopg connection with `dict_row` (what `activity_connection` yields). Uses `approvals`, `guard_policy`, `guard_event`.
- `audit` is **required**; a failing audit never turns a block into a pass.
- Every exception inside the guard is a block (`stage="internal", reason="guard_fault"`).

### Block reasons (`agentos_mcp_external_guard_blocks_total{stage,reason}`, audit `tool.egress.blocked`)
| stage | reasons |
|---|---|
| `data_class` | `unclassified`, `unknown_class`, `sensitive_class`, `personal_class`, `internal_only`, `class_not_allowed` |
| `consent` | `consent_missing` |
| `redactor` | `personal_identifier` (public), `foreign_identifier` (direct), `redactor_error`, `too_deep` |
| `guard` | `<policy group>` (e.g. `confidential`), `guard_error` (endpoint/parse error ⇒ fail-closed) |
| `approval` | `approval_missing`, `approval_not_human`, `content_changed`, `approval_unflagged`, `approval_unreadable` |
| `internal` | `guard_fault` |

Audit payload: server, tool, stage, reason, detail (classes / identifier KINDS / category / approval_id — never content), content_hash, audience, data_classes, step_id, requester, external_content.

## Integration requests
1. **Approval creation (workflow `record_governed_approval_step` / `directory/approval_payload`, owner: T-10 or orchestrator):** when an approval step gates a downstream external write, add to its `payload_json["egress_bindings"]` one `approval_binding(step_id=<write step>, server_key, tool_name, arguments=<write args resolved from the blackboard>, untrusted_sources=untrusted_lineage(...))` per write, and show `external_content=true` as "nội dung từ bên ngoài" on the card. **Until this is wired, every external write with audience≠none, L3+ or untrusted lineage is blocked with `approval_missing`** (fail-closed, by design).
2. **EB-zone (pack_lint / `_pack_lint_checks.py`):** call `mcp_provenance.untrusted_write_findings(definition, zone_of)` with the catalog's `zone_of`; each finding → lint error `ERR_MCP_UNTRUSTED_WRITE_UNAPPROVED` (`finding.message`). Same call at seed (`PackValidationError`). Pack format: allow an optional step-level `data_classes` on write steps (the content's classes, see AD-T6-1 a).
3. **EB-oauth (vendor-profile schema owner):** add a per-tool `recipient_arg` (e.g. WhatsApp `to`, Zalo `user_id`, TikTok Shop `conversation_id`) so T-10 can fill `recipient_args` from data. Without it, a direct message whose recipient id is a phone number is blocked as `foreign_identifier` (fail-closed). The golden test carries this mapping test-side for now.
4. **Profiles (EB-oauth/T-5 data):** `tiktok-ads.update_campaign_status` has `egress_classes: []` ⇒ every call blocked `class_not_allowed`. Add `["marketing_public"]` if B wants ads control writes to leave.
5. **Orchestrator:** pre-existing red `test_guard_surfaces.py::test_input_only_surfaces_make_no_model_call[intent]` (`intent/slot_model.py` calls `LLMService`) — proved red on a clean HEAD worktree; please ledger. Plus the known `test_gov2_llm_guard` red (T-4 handoff).
6. **Residual risk (record, not a gap in this slice):** internal business figures inside a text declared `marketing_public` only (e.g. a fund balance in a post) are caught only by the guard model's `confidential` group, not deterministically; covered by the guard bake-off, not by the golden here.

## Tests (run for real, PG :5434, `-n 0`)
- `test_ext_t6_egress_guard.py` 29 · `test_ext_t6_guard_policy.py` 6 · `test_ext_t6_golden_egress.py` 1 (15 must-block / 8 must-allow: **recall 1.00, false-block 0.00**) · `test_ext_t7_provenance.py` 11 → **47 passed**.
- Regression: `test_guard_{context,engine,evaluator_parity,golden_runner,policy,policy_jailbreak_framing,prompt,retry,routes,surfaces}`, `test_kb_guard_{sampling,wiring}`, `test_etl_v2_kb_port`, `test_fresh_db_migrate_pg`, `test_gov2_llm_guard`, `test_approval_no_guard_failclosed`: all green except the 2 pre-existing reds above.
- Red on revert: **14/14 mutations red** (registry entry, personal on public, public identifier, foreign identifier, guard-error-as-allow, hash ignored, system approver accepted, unflagged approval, untrusted ⇒ no approval, wildcard layer, fallback layer, surface seed, lineage refs, approval-before-read).
- Gates: ruff (100) clean · `scripts/secret-scan.sh` CLEAN (INFO only, fixture numbers) · `legacy_name_gate.py` exit 0 · all files within LOC budget.

## Versions verified (2026-10-25)
prometheus-client 0.26.0 (latest; Context7 `/prometheus/client_python` — `Counter(name, doc, labelnames).labels(...).inc()` current) · psycopg 3.3.6 (latest) · presidio-analyzer 2.2.364 (latest) + spaCy 3.8.16 / `en_core_web_sm` present in the venv (NER required by the guard).

## Decisions
AD-T6-1 in the spec (content-level data classes; NER-required redactor scan rules; output-only surface + separate policy layer file instead of editing `default_policy.json`; hash binding via `approvals.payload_json.egress_bindings`; static lineage).
