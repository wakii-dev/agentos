# ams-w7-pii-review-mail-title — stage 1 done (#3312, #3316, #3318)

Spec: `docs/specs/ams-w7-pii-review-mail-title.html` (R-1..R-10, AD-1..AD-9). Branch `feat/3316-w7-pii-review-mail-title` off ci (merge-base a5d84537e). No commit.

## Versions
| Item | Before (pack / dev) | Now |
|---|---|---|
| wf_ams_sr_06_1 | 5.3.0 / 5.3.0 | **5.4.0** |
| wf_ams_sr_07_1, wf_ams_sr_08_1 | 4.4.0 / 4.4.0 | **4.5.0** |
| ams-w7-data-export pack_version | 1.11.0 | 1.11.0 (no RAI re-sign) |
| ams_data_export_chains | 1.5.0 (dev 1.5.1, Portal-edited) | **1.6.0** (only `mail_subject_template` of SR-06.1/07.1/08.1) |
| library-ams-intake | 1.22.0 | **1.23.0** (+ `ams_mail_title_write@1.0.0`; no existing version changed) |
| wf_ams_sr_data_export_mail_result | 3.0.0 | 3.0.0 (unchanged; `check_pack_versions` warns it reads the changed chains table — non-blocking, its rows SR-20.1 / used columns are unchanged) |

## Files changed
| File | Change |
|---|---|
| `packs/authoring/blocks/ams_data_export.json` | ib_template: image is never a template (`template_images` gone; `template_source` sheet → description; `template_missing` also when only images; `unread_files` no longer counts images; attachments sheet-only); + `template_columns`, `pii_groups`, `pii_card_text`. ib_facts: + `title_docs` (one model document) and inputs `purpose`, `created`. **New** `ib_pii_review` (approval, Monitor `${monitor?}`, `ams.approver`, guard `stage == 'ready' and reporter_bod == 0 and has_pii == 1`, `editable_inputs: [{pii_review, required}]`, `amend_recheck_guard: false`). ib_decide: depends on ib_pii_review, input `pii_review`, `need` = bod only when has_pii and pii_review != 'disagree'; `confirm_line` of none-title says «AMS không đồng ý …» after a disagree. + `ticket_lines` (key · title, requester, link) at the head of `pii_card_text`. **New** `ib_mail_title_model` (extractor ams_mail_title_write, for_each one doc, on_item_error continue, guard outcome == 'card') and `ib_mail_title` (column_derive, R-9 checks, fallback). ib_mail: variables `{ticket_title_short}`, `{period_text}`; multi-line values keep the template line's lead (`value_lines`, `tpl_leads`, `body_values`), Jira `* - #` dropped; subject stays one line (`plain_values`). `requires_inputs` + pii_review. |
| `packs/authoring/fragments/wf_ams_sr_0{6,7,8}_1.json` | version; input `pii_review` (enum agree/disagree, default agree, advanced, not handoff_only) |
| `packs/authoring/ams-w7-data-export.json` | chains 1.6.0 subject templates; comment |
| `packs/ams-w7-data-export.json` | finished = finish of draft + overlay + fragments + block for the three SR workflows and the chains table (spliced: W1 overlay of the shared finish is pre-existing-broken, see «Notes») |
| `packs/library-ams-intake.json`, `packs/trials/library-ams-intake.json` | + `ams_mail_title_write@1.0.0` (extractor, L0, extract op = redaction fail-closed + ai_invocations + metrics) + contract case |
| `services/runtime/specs/expr_text.py`, `expr_engine.py`, `expr_language.py` | + `lower_text(value)` — closed, null-safe, type-checked helper mirroring `upper_text` (the engine does allow `str.lower`; the pack vocabulary uses closed helpers, as for upper_text), used for ALL-CAPS ticket titles (AD-10) |
| `services/tests/test_ams_3316_w7_pii_review_mail_title.py` | **new**, 46 tests |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_0{6,7,8}_1.jsonl` | c_: template-missing (W1-04); h_ / i_: AMS approves ib_pii_review with agree (human_approvals 1); g_: card skipped; every mail_subject = deterministic title (model double has no answer) |
| existing tests (spec-driven only) | test_ams_2613_w7_flow (versions, model skill set, one approval = ib_pii_review, image no template ×2), test_ams_2613_w7_review_fixes (8 image-template expectations → template-missing / not scanned), test_ams_3008 (image ⇒ description), test_ams_3046 (chains 1.6.0), test_ams_3205 (subject template), test_s1_w7_pack (versions), test_library_ams_intake (+ skill), test_ams_2841 / 2938 (library 1.23.0) |

## Contracts
- Run input `pii_review` ∈ {agree, disagree}; missing/empty = agree. Card field shape: `_build_field` ⇒ `{type: enum, values: [agree, disagree], value: agree}` (UI `ApprovalAmendFields` renders a `<select>`); `amendment_problems` refuses any other value (test). AD-9(d) satisfied — no other path invented.
- `ib_template.rows_derived.0`: + `template_columns: [str]`, `pii_groups: [{pii, columns}]`, `pii_card_text: str` (card `payload.summary`; title `${issue_key} · …` ⇒ approval_ticket adds the usual ticket block).
- `ib_mail_title.rows_derived.0`: `title_part`, `period_part`, `title_source|period_source ∈ {model, fallback}`.
- Skill `ams_mail_title_write@1.0.0` extraction fields `title_part`, `period_part` (string).
- Mail template variables: + `{ticket_title_short}`, `{period_text}` (both one line; empty title ⇒ purpose).

## Mail body proposal (R-7, AD-6 — for B to paste on Portal; pack NOT changed)
Current cells read from dev today (`GET /admin/pack-tables/ams_data_export_chains`, version **1.5.1** in both fptshop and long_chau — a Portal hand edit: greeting «Dear anh Khôi,» instead of the pack's «Dear anh/chị,»). After deploy the table becomes 1.6.0 from the pack (subject cells change; the body cell keeps the Portal value per the #3191 merge since the pack did not change it). New `mail_body_template` for rows FADS·SR-06.1, VADS·SR-07.1, TADS·SR-08.1 (same in both tenants; only the two lines swap):

SR-06.1 (ICT):
```
Dear anh Khôi,

- Nhờ anh xem xét và confirm giúp em yêu cầu xuất data ICT sau:
    + **Người yêu cầu:** {requester}
    + **Người confirm:** {confirm_block}

- **Mục đích:** {export_purpose}

- **Rule lấy:**
    + Thời gian: {export_period}
    + {export_rule}

- **Template:**
{template_table}

Ticket: {issue_link}

AMS phụ trách: {ams_owner}

Em cảm ơn anh,
```
SR-07.1: identical with «xuất data VAC sau:». SR-08.1: identical with «xuất data Thuốc sau:». SR-20.1 row: unchanged.

## Autonomous decisions (also in spec §Design)
- AD-10 `lower_text` added to the expression vocabulary as a closed null-safe helper (mirror of `upper_text`; the engine allows `str.lower`, but pack expressions use the closed vocabulary). Pinned by `test_safe_expression_vocabulary::test_lower_text_closed_helper_is_null_safe_and_type_checked`.
- Review fixes: card summary now starts with the ticket block (key · title, requester, link) — the approval page's `ticket_view` panel is filled by approval_ticket enrichment, but the summary text had none; unused `pii_review_note` / `pii_text_raw` removed (the disagree wording lives in `confirm_line`).
- AD-11 The W1-04 ask table `ams_data_export_asks` is NOT changed (its sentences are pinned as «system lines» shared with W6 SR-09.1, #3179): an image-only ticket gets the existing template-missing ask.
- AD-12 `{ticket_title_short}` falls back to the purpose when ib_mail_title did not run; the deterministic title is the ticket summary minus [tags], `<`/`>`, SR/INC codes, dates, leading «nhờ/xin/hỗ trợ/yêu cầu/cần» + «xuất/export/…» + «data/dữ liệu», ALL CAPS ⇒ lower; ≤ 80 chars.
- AD-13 Period check: the multiset of numbers must equal the detected one, a model year is tolerated only when it equals the ticket's creation year; only time words / digits / separators allowed.
- AD-14 W2 SR-20.1 (`s03a_mail`, copy of ib_mail params) is NOT changed (R-10); `test_ams_2756::test_the_mail_is_composed_by_the_w7_expressions…` was already red on ci base — now further apart. Follow-up issue recommended.

## Verified (offline, no PG — the PG harness runs on EKS)
- `scripts/pack_lint.py` W7 + library: 0 findings. `check_pack_versions.py --base origin/ci`: exit 0 (1 warning above). `ruff`: clean. `lint-guardrails.sh --staged`, `secret-scan.sh --staged`: clean.
- Goldens SR-06.1/07.1/08.1 through the real runner/scorer: strict 1.0, exit 0.
- Direct (no conftest) runs of every W7/library test module: same failing list as the clean base worktree (pre-existing in that runner only).
- EKS targeted run (`-k "w7 or ams_2613 or … or s1_w7"`, 25 keyword groups, -n 8): branch `tmp/test-eks/20261217-071114-2306752/` = 61 failed / 1687 passed / 8 errors; clean base a5d84537e (worktree) `tmp/test-eks/20261217-071040-2304550/` = 61 failed / 1641 passed / 8 errors. **The failing lists are identical (62 ids each, `comm` empty both ways)**; +46 passed = the new test file. All reds are pre-existing on ci (W1 finish overlay `s03r_required_values`, library 1.13.0 pin, ams_reject_replies not installed, refusal words, s1d_finish, golden mock controls, etc.).
- EKS FULL suite: branch (`tmp/test-eks/20261217-072225-2329619/`) and base (`…-062112-2184170/`) both stopped by the Job deadline (TEST_EKS_DEADLINE 7200 s) at 82% — "pod ended (Failed) before writing an exit code", no junit collected on either side. Not a test result; rerun with a larger `TEST_EKS_DEADLINE` (or split by directory) is still needed.

## Notes
- The shared finish (`_dwf_finish_support._finished`) is red on ci base: W1 overlay names `s03r_required_values` missing from the W1 draft ⇒ `test_the_finished_pack_is_the_finish_of_draft_overlay_fragments_and_block` fails on base too. The W7 finished pack was therefore produced by finishing W7 alone and splicing the three SR workflows + changed tables.
