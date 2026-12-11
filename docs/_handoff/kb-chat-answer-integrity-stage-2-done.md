# kb-chat-answer-integrity — stage 2 done (T-4)

- Review Pass 1 (senior): #3052 stage-1b rule unsafe (22/1173 golden turns flipped) → patched to positional rule for `xin`/`hộ` only (4/1173 differ from ci, 2 of them correct moves to KB). #3051 sound; 2 P3 patched in soft_wrap.py (roman-numbered items, markdown headings are hard breaks). Spec R-3 amended (Rev 1.1).
- EKS pytest (ad-hoc agentos-test pod, image reuse; scripts/test-eks.sh blocked by ECR permission): 392 related test files (test_intent_*, test_kb_*, test_faq*, test_chat*, + every file importing mood / stage_a_decide / faq_store / kb_answer_router / faq_gen / faq_publish).
  - origin/ci cb812741: 11 failed, 9861 passed, 5 skipped (606 s).
  - combined #3051 + #3052: 11 failed, 9895 passed, 5 skipped (866 s). Failing lists identical → 0 new reds.
  - The 11 pre-existing reds: test_ams_2201…, test_chat_run_chain…, test_handoff_input_derive…, test_handoff_only_inputs…, test_kb_faq_aspects::test_two_failed_retries…, test_kb_retire_status…, test_s1_w6_pack (2), test_s3_w2_inc211 (2), test_s3_w6_golden[wf_ams_sr_05_1-long_chau].
- Full-suite run abandoned: two parallel full runs progressed ~17%/30 min and the job deadline is 2 h.
- Next: T-5 deploy + E2E through /bff/api/kb/chat.
