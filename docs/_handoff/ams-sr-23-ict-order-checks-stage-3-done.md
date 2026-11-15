# ams-sr-23-ict-order-checks — stage 3 done (Kiro cross-review + owner OQ-3 / OQ-4), SR-23.2 branch

> Branch `feat/2084-ams-sr-23-2-promotion-check` (issue #2084, MR !503, worktree `tmp/wt-2084`). Input: Kiro review
> `handoff/kiro-review/review-503.md` (NOT mergeable at 4d454e9d: 2 P1, 8 P2, 6 P3) and the owner decisions of
> 2026-11-14 (recorded verbatim in the spec Changelog).

## Versions

`wf_ams_sr_23_2` 1.1.1 · `wf_ams_sr_02_1` 2.0.2 · `wf_ams_w1_01` 1.33.2 · W1 `ams_use_case_keywords` 1.4.2 · W2 new
table `ams_tool_error_labels` 1.0.0 · `ams_w2_conclusions` 1.9.0 (SR-23.2 rows: mismatch_found, not_compared,
conditions_not_met, promotion_not_read, conditions_met — PL ICT1). New closed-vocabulary function `upper_text`
(`services/runtime/specs/expr_text.py` + `expr_engine.py`, test in `test_safe_expression_vocabulary.py`).

## What changed and why (each with a golden / test red when reverted — measured by mutation)

| Finding | Fix | Red when reverted |
|---|---|---|
| P1-1 W1-01 hands over only `promotion_code` (ORCA voucher) | s00b reads the requester's codes (label regex ≤ 200 chars — the `regex_extract` cap) and "Mong muốn" from the ticket text; chat inputs add; one split + `upper_text` | golden `c_conditions_met_code_from_ticket_text` (W1-01's exact inputs) + contract test |
| P1-2 weight-2 phrases steal FADS tickets | one "mentions a promotion" row 0.2 (below every real signal, incl. the 0.25 generic words) + three 2-point rows (request / problem / question about the promotion) | generated matrix test (every FADS use case × 5 phrases) + 13 explicit tickets |
| OQ-3 owner «Đọc dữ liệu + hỏi lại» | `info_incomplete`: reads done, no verdict, ask-back listing the missing fields | golden i, i2, f |
| OQ-4 owner «Theo trạng thái đơn» | `OrderStatus` Completed 4 / Cancel 2 = final (RAI gitlab:1722 enums.ts) ⇒ mismatch; else `not_compared`, conditions still shown | golden e, e2, e3 |
| P2-1 no image without a promotion | evidence on every found order (one placeholder row) | golden f |
| P2-2 output row vanished when unread | always present | golden h |
| P2-3 raw tool errors in the note | short reason from `ams_tool_error_labels` by HTTP code (display only) | test + golden b, g |
| P2-4 two rules for "code on order" | one rule in SR-23.2 (case-insensitive, list, voucher-only ⇒ not compared); SR-02.1 drops its row | golden c2, e4 + SR-02.1 test |
| P2-6 SR-02.1 description | no promotion wording (draft) | test |
| P2-7 exclusion semantics unproven | `PromotionExcludeTypeEnum` (RAI gitlab:1333) ⇒ overlap always "không đối chiếu" | golden d + unit test |
| P2-8 no not-met case for a code on the order | mock orders 2311 / 2312 / 2313 | golden m, m2, m3 |
| P3-3, P3-6 | `dt_in_zone`; bindings formatting restored | — |

## Review pass 3 (independent, delta 4d454e9d..68f18db1)

P1 in the P1-1 fix (a generic word after the first label hid the code) — reviewer's patch kept as is. Note: the
fragment `packs/authoring/fragments/wf_ams_sr_23_2.json` is HAND-WRITTEN (spec AD-1) and is the source of truth in the
repo; the helper script used in this session to edit it is not part of the repo, so edit the fragment directly and
re-splice the finished pack with the finish (`services/tests/_dwf_finish_support.finished_text`); returned orders (FullReturn 3 / PartialReturn 5, ict-nest-oms enum,
RAI gitlab:1018) are final for OQ-4 + test; value_labels, `.upper()` hint; draft description ⇒ OQ-8; remaining P3 ⇒ #2096.

## Evidence (local)

- Goldens: SR-23.2 53 cases strict 1.0 (`_broken` exit 1); SR-02.1 strict 1.0 (`_broken` exit 1). Port comparison:
  33/33 carried-over cases keep their old condition rows (raw error text normalised to the new short reason).
- Mutations, each ⇒ SR-23.2 golden exit 1: text codes not read; every / no order final; missing fields ignored; raw
  error in the note; output row only when read; no image without a promotion; overlap concluded; case-sensitive codes.
- Offline related set (91 files): red list = clean `origin/ci` red list. `pack_lint` W2 0 findings; version gate vs
  HEAD clean; ruff clean; MCP docs regenerated (no change).
- SR-02.1 golden changes: 28 cases whose requester code is not on the order now conclude `all_match` there (the
  promotion fact belongs to SR-23.2); reply points to «Check thông tin khuyến mãi».

## Open after pass 4 (P3)

`mismatch_found.reason` says "đơn đã hoàn tất / đã huỷ" — returned orders (3 / 5) also reach it; wording only, next
touch. Rest in #2096 / OQ-8.

## Next

EKS related tests vs baseline (command in stage-2 handoff), independent delta review of this commit, push, update
MR !503 description. SR-23.3 (#2085) still waits for !503.
