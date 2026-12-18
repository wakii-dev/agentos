# ams-sr-data-export #3149 — stage 1 (T-20…T-24)

Spec: `docs/specs/ams-sr-data-export.html` R-33…R-37, AD-52…AD-56 (approved 2026-12-14). Branch `feat/3149-ams-sr-data-export`, not committed.

## Files
- `services/runtime/workforce_seed/packs/ams-w7-data-export.json` (finished pack) and `authoring/ams-w7-data-export.json` (overlay), edited by hand the same way as #3133 / #3146. `pack_from_template.py --finish` on the committed drafts does not reproduce the current W7 pack, and W1 does not finish at all (`s03r_required_values`). Both are reds that already exist on origin/ci.
- `authoring/fragments/wf_ams_sr_data_export_mail_result.json`: definition steps are identical to the finished pack (checked).
- `authoring/fragments/wf_ams_sr_0{6,7,8}_1.json`: version only.
- `library-ams-intake.json`, `trials/library-ams-intake.json` (contract case).
- `docs/governance/rai/ams-w7-data-export.json`, spec §Tasks T-20…T-24.
- Tests: new `services/tests/test_ams_3149_reply_verdict.py`. Edited: `test_ams_3047_w7_comments.py` (the reply now goes through r03 body_own; r04 gets new inputs), `test_ams_3045_sr201_mail.py` (r04 inputs), `test_ams_2613_golden.py` (`reply_model` extract double), `test_ams_2613_w7_flow.py`, `test_s1_w7_pack.py`, `test_library_ams_intake.py`, `test_ams_2345_ticket_lock.py`, `test_ams_2841_w102_ack_comment.py` (version pins), golden `wf_ams_sr_data_export_mail_result.jsonl` (comment only).

## Versions
W7 pack 1.8.0 → 1.9.0 · mail_result 1.2.0 → 1.3.0 · SR-06.1 2.8.0 → 2.10.0 · SR-07.1 / 08.1 2.6.0 → 2.7.0 (they share the changed table) · `ams_data_export_words` 1.2.0 → 1.3.0 · library-ams-intake 1.15.0 → 1.16.0. `check_pack_versions.py --base origin/ci <W7, library>` exits 0.

## Flow (mail_result 1.3.0)
- `r03_reply_rows.body_own` holds the former r04 cut expression (`>`, `From:`, `Từ:`, Original Message, `_{8,}`, `On … wrote:`) plus a trim. `comments.raw` reads body_own. New `own_items = [{text: body_own}]`, which is empty when body_own is blank.
- `r03c_reply_model` (new): `skill_ref reply_approval_classify@1.0.0`, `for_each` over `own_items` (max 1, `on_item_error: continue`, so a model error never fails the run), guard `own and own.text and r03b_opinion.rows_derived.0.verdicts.0.verdict not in ['agree','refuse']`, input `document = ${own.text}`.
- `r04_decide`: `reply_body = body_own`, new inputs `model_items = ${r03c_reply_model.items?}` and `words`. Derivations: `regex_verdict`, `model_data` / `model_verdict` / `model_evidence`, `neg_patterns` (kinds negation / negated / refuse, word-bounded on the folded text), `neg_raw_patterns` (negation-raw), `model_ok`, `verdict`, `verdict_source` (`regex` | `model` | ''), `verdict_evidence`, `model_note`. `reason = body_own[:1000]` (the duplicate cut is deleted).
- Model agree counts only if the evidence is non-empty, `fold(evidence) ⊂ fold(body_own)`, and it matches no negation pattern. Model refuse, an unknown value, an error, an empty answer or a malformed answer all give unclear.
- Surfacing (no new card): `r05_w102.handoff_inputs.proof_note = model_note`, an existing W1-02 input shown on its approval card. The `mail_reply_unclear` review reason gets `model_note` appended. team_comment and reply_body texts are unchanged.

## Skill `reply_approval_classify@1.0.0` (library-ams-intake)
Copied from `ams_use_case_detect@1.2.0`: extractor, L0, `extract_fields` op with memo. Two fixed fields: `verdict` (enum `agree|unclear`) and `evidence` (string, verbatim). Generic name and mission.

## Redaction evidence
`services/runtime/operations/extract.py::execute` calls `job_analyzer.apply_redaction` before building the prompt. Any exception there becomes an `OperationError` ("Không thể áp dụng chính sách bảo vệ PII"), and the model call goes through `LLMService().complete_with_tool` with `extract_max_output_tokens`. The test `test_the_extract_op_redacts_before_the_model_and_fails_closed` pins this: redaction fails, the op raises, and the model is never called.

## Table words 1.3.0
- confirm patterns added: `\bo+k+(e+|i+e?|ay|ela)?\b` and `\b(duoc|dc)\b`.
- negated pattern: `okay|okie|oke|ok` becomes `o+k+(e+|i+e?|ay|ela)?|duoc|dc`.
- Readers: W7 mail_result r03b, W7 block ib_opinion, W6 SR-09.1 (block ams_confirm_evidence). All go through `ams_reply_opinion@1.0.0`, and a test pins that W6 uses the same table.

## RAI
`pack_version` 1.9.0, revision 6.0. Authority wording: "bản này soạn sẵn để A duyệt trong MR, chưa có chữ ký riêng trong chat". `data_classes` and `effective_level` L3 are unchanged: the model step reads the same reply text, and the lint requires no change.

## EKS runs (same 12 files minus the new test on ci)
- Branch: `tmp/wt-3149/tmp/test-eks/20261214-070716-3703123/` → 390 passed, 6 failed.
- origin/ci: `tmp/wt-3149/tmp/test-eks/ci-baseline-20261214-070135-3696914/` (copied out of the removed wt-3149-ci) → 341 passed, 6 failed.
- Branch-only reds: **none**. The shared reds are the same tests with the same errors:
  - test_ams_2613_w7_flow::test_lint_user_text_is_clean ("RSA" text in W1 s09_needs_review)
  - test_ams_2613_w7_flow::test_the_finished_pack_is_the_finish_of_draft_overlay_fragments_and_block (W1 FinishError s03r_required_values)
  - test_gov_rai_records::test_cli_default_reads_the_store (W1 user_text lint)
  - test_s1_w7_pack::test_installs_per_tenant_scope_and_publishes_only_once_bound (seed refuses mail_result: `ams_reject_replies` not installed in fptshop)
  - test_ams_2345_ticket_lock::test_versions_and_the_re_open_table_follow_the_change and test_ams_2841_w102_ack_comment::test_the_versions (W1-01 1.142.0 / W1-02 1.74.0 version pins)
- Secret scan on the changed files: BLOCK=0 WARN=0, CLEAN.
