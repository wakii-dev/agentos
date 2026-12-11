# kb-chat-answer-integrity — stage 1b done (T-3, R-3/R-4, GitLab #3052)

> Spec: `docs/specs/kb-chat-answer-integrity.html` (in wt-3051) · branch `fix/3052-chat-quy-sang-quy-xin-thu-sr-16-1` · not committed.

## Files changed
- `services/runtime/intent/mood.py` (377 → 438 LOC, budget 500): `has_request_marker` now counts a request word only in REQUEST POSITION; `_HO_NOUN_RE` (per-noun exception list) removed.
- `services/tests/test_intent_r8_kb_golden.py` (260 → 305): 3 new tests (14 cases).

## Rule (Context component, Stage A; generic word classes, no noun list)
Read per clause. Clause separators are `, ; : . ! ? \n — –`. The `?` is tracked separately.
1. `xin / giúp / giùm / nhờ` at the **head of a clause**, after politeness and a want/need modal (`_HEAD_LEADS` = `_LEADS` without the leads that are themselves request words, plus `cho`, `cho mình/tôi`, `tôi`, `tui`, `muốn`, `cần`, `định`). This covers "xin nghỉ phép", "em ơi cho em xin …", "tôi muốn xin …", "Mong muốn: nhờ kiểm tra …".
2. `giúp / hộ / giùm / nhờ` **followed by an addressee/object pronoun** (`REQUEST_ADDRESSEES`: em, anh, chị, mình, tôi, tui, tao, cái, với, bạn), or **closing a clause that is not a question** (only closing particles after it).
3. `giúp / giùm / nhờ` **directly after or before a work verb** (`grounding.WORK_VERBS` ∪ `REQUEST_HEADS` ∪ `IMPERATIVE_HEADS`). This covers "kiểm tra giúp đơn này" and "khách nhờ kiểm tra". Unaccented `ho` is excluded from this rule because "lam ho so" can be "làm hồ sơ".
4. `làm ơn` counts anywhere. `REQUEST_FINALS` (nhé/nha/đi/với at the end of the turn), the surface-spelling mask (`MARKER_SURFACES`), the topic–comment "… thì <question>" scope and the `INFO_VERBS` veto are unchanged.

New public constants: `CLAUSE_HEAD_MARKERS`, `POSTVERBAL_MARKERS`, `REQUEST_ADDRESSEES`. Public function names and signatures are unchanged.

### Autonomous decisions (beyond the literal R-3 text, to keep R-4)
- **Rule 3 (work-verb adjacency).** It was added because the old-vs-new diff over every marker-bearing string in `services/tests` + fixtures showed that the literal rule lost real requests like "kiểm tra giúp đơn này" and "khách nhờ kiểm tra". The verb lists are existing word classes, not new ones.
- **Want/need modals in the head lead.** "tôi muốn xin nghỉ phép" was a request on ci and stays one.
- **No clause-end count in a `?` clause.** Without this, "ai phát đồ bảo hộ?" would become a request once `_HO_NOUN_RE` is gone.
- **`:` and dashes split clauses** (ticket style "Mong muốn: nhờ …").

### Behaviour delta that was not asked for (for review)
These strings now read as **not** a request (`asks_to_do` goes from True to False). Most are narrative or questions, so this is intended. None of them is asserted by a test.
- Third-person narration: "Nguyễn Văn Bách xin nghỉ phép", "Anh … xin chuyển công tác …".
- Noun phrases: "Đơn xin nghỉ phép", "thủ tục xin …".
- Ticket phrasing with a name before the verb: "Tên Khách nhờ vô hiệu hóa profile", "Trân trọng nhờ AMS kiểm tra KM".
- One intent example: "em cần tạo đơn xin nghỉ phép tuần sau" (`fixtures/golden2_leave/intent_examples.json`). It is not a test assertion; the verb after "cần" is not read by `asks_to_do`.

## Tests (local, pure, `--noconftest`)
- **Red-before / green-after.** With the original `mood.py` (copy of HEAD), the new tests give **4 red / 10 green** out of 14 cases:
  - the 3 spec questions (vắc xin / giá vắc xin / phí thu hộ);
  - `test_the_recorded_vaccine_question_routes_to_the_kb` (on ci: clarify/ambiguous, margin 0.0048).
  With the new code: **14/14 green**. Offline repro `r.py` now gives `route kb:default 0.0579`.
- **Exit gate** (r8_kb_golden, router_rfix, chat_kinds, grounding, router, router_decide, router_golden, router_r2b, kb_chat_intent_access): **274 passed, 1 failed, 1 skipped, 26 errors**. Before the change: 260 passed + the same 1 failed + 26 errors (the +14 are the new cases).
- **Wider sweep: all 88 test files that import intent modules**, run file by file on the old and the new `mood.py`. The FAILED/ERROR lists are **identical** except the 4 new tests, which are red only on the old code. Pre-existing reds, the same on both:
  - `test_intent_router_r2b::test_the_effectful_margin_is_a_documented_tenant_setting`
  - `test_intent_card_language` (4)
  - `test_r3_gateway_slots::test_the_tenant_switches_are_read_per_turn`
  - `test_ams_2201_w1_01_chat_confirm`
  - `test_derive_hosts_config`
  - `test_handoff_input_derive`
  - `test_s1_w6_pack`
  - `test_s3_w6_golden[wf_ams_sr_05_1-long_chau]`
- `ruff check` on both files: clean. `wc -l mood.py` = 438.

## Not verified (needs PG / EKS — T-4)
- The 26 errors in the gate set need the `pg_conn` fixture or `AGENTOS_DB_URL` (PG harness), so they were not run. That includes `test_intent_router_golden::test_stage_gate_on_the_chat_golden_with_the_tier_off` (the R-8/router golden) and `test_intent_router::*`.
- In the wider sweep, `test_access_rev2_doors`, `test_teach_rec_pi_dispatch` and others also have PG errors.
- 5 files cannot be collected without the conftest: `test_card_language_admin`, `test_kb_chat_intent_routes`, `test_kb_chat_run_followup`, `test_mcp_admin_tool_examples`, `_chat_chain_world`.
- T-4 must run these on EKS (`scripts/test-eks.sh`) and compare the failing list with origin/ci.
- The live E2E (T-5) has not been done.

## Superseded by review Pass 1 (2026-12-10)
The rule above was replaced: the positional check applies only to `xin` and `hộ` (the two markers that are also noun syllables). `xin` counts at a clause head (after leads), right after a speaker pronoun / want-need modal (`XIN_SUBJECTS`) or a redaction token («NAME_n»); `hộ` counts when followed by an addressee (`REQUEST_ADDRESSEES`, incl. tớ/t/e/c) or a request final (`REQUEST_FINALS`). `giúp/giùm/nhờ/làm ơn` read as on `ci`. Brackets and `|` close a clause; numbers keep inner punctuation. Over the 1173 labelled intent-golden turns: 4 differ from `ci` (stage-1b rule: 22). See spec §Reviewer Log Pass 1.
