# ams-inc-02-3-page-shot — stage 1b done (op + library skill `ui_issue_check`)

Issue #2895. No ams-* pack, W1 or UI touched. Nothing committed.

## Files

| File | Change |
|---|---|
| `services/runtime/operations/ui_issue_check.py` | NEW op kind `ui_issue_check` (210 LOC) |
| `services/runtime/operations/__init__.py` | import → registers the kind |
| `services/runtime/skill_types/__init__.py` | `extractor` op-family += `ui_issue_check` |
| `services/runtime/ai/intake_mapper.py` | `_OP_KIND_TO_SKILL_TYPE` += `ui_issue_check: extractor` (same line as `extract`, size ceiling unchanged) |
| `services/runtime/specs/schemas/operation_kinds.schema.json` | kind enum + `params_ui_issue_check` (description required, references ≤ 3) |
| `services/runtime/workforce_seed/packs/library-text.json` | NEW skill `ui_issue_check@1.0.0` + changelog line (`pack_version` stays 1.4.0, as #2323 / #2823) |
| `services/runtime/workforce_seed/packs/trials/library-text.json` | contract case for it |
| `services/tests/_golden_fake_engine.py` | `MODEL_KINDS` += `ui_issue_check` (the golden `model=` hook) |
| `services/tests/test_ui_issue_check.py` | NEW, 26 tests |

## Skill

`ui_issue_check@1.0.0`, published, L0, skill_type `extractor`. Inputs: `page` (object, source skill, required, `{ref, mime}`),
`references` (array, source user, optional, 0..3 of `{ref, mime}`), `description` (string, source user, required). Output `verdict`.

Step JSON a workflow uses (same wiring style as `document_image_extract` in wf_ams_inc_02_2):

```json
{
  "id": "s0x_ui_check",
  "type": "ai_generated",
  "skill_ref": {"skill_id": "ui_issue_check", "version": "1.0.0"},
  "inputs": {
    "page": "${s0p_page_shot.<page output>}",          // {ref: minio://…png, mime: image/png}
    "references": "${s01g_…read_items?}",               // list of {ref, mime}; omit for none (≤ 3)
    "description": "${s00_ticket.description}"
  }
}
```

Read the result as `${s0x_ui_check.verdict.found}` (`yes` | `no` | `unclear`), `.verdict.reason`, `.verdict.evidence`, `.verdict.images`.
The skill output `verdict` IS the op result (interpreter maps outputs[0] to the last op), so the op returns the flat dict
`{"found","reason","evidence","images"}`, not `{"verdict": {...}}`.

## Behaviour (all deterministic around the model)

- Images go only through `extract._require_vision` (self-hosted vision tier, else `OperationError`, before any byte is read), each through `can_deliver_image`; ≤ 3 references + page = ≤ 4 images, more is refused (never truncated). References read by `extract._read_image` (both `minio://` and Jira-attachment `base64` refs).
- Description: `job_analyzer.apply_redaction` (same call and `force_strict` rule as extract text), any failure ⇒ `OperationError` (fail-closed). Prompt says description and image text are data.
- Token preflight: `extract._check_preflight` (note: its rejection audit row still carries feature `extract_fields`). Output cap `min(512, settings.extract_max_output_tokens)`; no new env.
- Validation (`validated_verdict`): `found` not in {yes,no,unclear}, missing, non-dict tool answer, or yes/no without a reason ⇒ `found="unclear"`, reason «AI chưa kết luận được», counted as `outcome=degraded`. Model outage ⇒ loud `OperationError` (a fault, not a verdict). reason/evidence ≤ 300 chars.
- Audit: `LLMService.complete` records `ai_invocations` (feature `ui_issue_check`). Metric `agentos_ui_issue_check_total{found,outcome}` (outcome model | degraded | simulated).
- Trial: `found="unclear"`, reason `[MÔ PHỎNG]`, appends the op id to `_llm_simulated`; no model, no redaction.

## Golden model hook

`MODEL_KINDS` now includes `ui_issue_check`, so a golden step bound to this skill is answered by the case's `model(vars_, step, spec)`
callable. Return the step output keyed by the skill output name:

```python
def model(_vars, _step, spec):
    kinds = {op["kind"] for op in spec["operations"]}
    if "ui_issue_check" in kinds:
        return {"verdict": {"found": "no", "reason": "Vùng banner trông bình thường",
                            "evidence": "", "images": 2}}   # or "yes" / "unclear"
    ...
```

## Verification

```
$env:PYTHONIOENCODING="utf-8"; $env:PYTHONUTF8="1"
D:\FRT\agentos\.venv\Scripts\python.exe -m pytest --noconftest -p no:cacheprovider -q -o addopts="" -W ignore services/tests/test_ui_issue_check.py services/tests/test_op_family.py   # 31 passed
```

Also green: `test_s2b_library_defs`, `test_wl_gen`, `test_ams_2323_cross_text_wiring`, `test_dwf_s1_library_defs` (114 passed; 2 PG-fixture tests need the EKS runner and error under `--noconftest`, unrelated).
`pack_lint.py library-text.json` → 0 findings; `check_pack_versions.py --base origin/ci` → exit 0; `ruff check` on both .py files clean.

## Not done / notes

- No workflow uses the skill yet (stage 2). No golden case written (hook only).
- `scripts/lint-guardrails.sh` whole-repo still prints a pre-existing `intake_mapper.py` size line (532 == ceiling, unchanged) and other repo-wide errors; none from the new files.
- Working tree also holds other agents' edits (`config_infra.py`, `activities/*`, `library-report*`, `web_page_screenshot.py`); not mine.
