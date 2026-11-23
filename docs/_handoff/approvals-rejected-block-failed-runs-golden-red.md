# Golden đỏ MỚI sau engine cửa giữ (#2352) — baseline ci 2 đỏ, nhánh 16 đỏ

FAILED services/tests/test_ams_2205_sr2401_pack.py::test_the_golden_has_a_case_per_conclusion_and_runs_offline
FAILED services/tests/test_ams_2231_payment_history_types.py::test_the_golden_is_red_when_is_confirm_is_boolean_only_again[wf_ams_inc_03_1]
FAILED services/tests/test_ams_2231_payment_history_types.py::test_the_golden_is_red_when_is_confirm_is_boolean_only_again[wf_ams_inc_03_2]
FAILED services/tests/test_ams_2231_payment_history_types.py::test_the_golden_is_red_when_the_failure_is_swallowed_again[wf_ams_inc_03_1]
FAILED services/tests/test_ams_2252_amount_rule.py::test_the_golden_is_red_when_the_code_is_required_again[wf_ams_inc_03_1]
FAILED services/tests/test_ams_2252_amount_rule.py::test_the_golden_is_red_when_the_code_is_required_again[wf_ams_inc_03_2]
FAILED services/tests/test_ams_2252_amount_rule.py::test_the_golden_is_red_when_the_ticket_code_check_is_removed[wf_ams_inc_03_1]
FAILED services/tests/test_ams_2252_amount_rule.py::test_the_golden_is_red_when_the_ticket_code_check_is_removed[wf_ams_inc_03_2]
FAILED services/tests/test_s3_w2_golden.py::test_the_golden_passes_every_r8_gate[wf_ams_inc_03_1-long_chau]
FAILED services/tests/test_s3_w2_golden.py::test_the_golden_passes_every_r8_gate[wf_ams_inc_03_2-long_chau]
FAILED services/tests/test_s3_w2_golden.py::test_the_golden_passes_every_r8_gate[wf_ams_inc_21_1-fptshop]
FAILED services/tests/test_s3_w2_golden.py::test_the_golden_passes_every_r8_gate[wf_ams_sr_23_2-fptshop]
FAILED services/tests/test_s3_w2_golden.py::test_the_golden_passes_every_r8_gate[wf_ams_sr_23_3-fptshop]
FAILED services/tests/test_s3_w2_golden.py::test_the_golden_passes_every_r8_gate[wf_ams_sr_24_1-long_chau]

## Dòng E (rút gọn)
```
      8 E       assert 1 == 0
      8 E         Use -v to get more diff
      8 E         
      7 E         Extra items in the left set:
      4 E         'attachment_download_500_stops_for_ams'
      3 E         'payment_history_read_failed_is_not_looked_up_no_voucher_read'
      3 E         'payment_history_read_failed_is_not_looked_up'
      2 E       AssertionError: [{'error': None, 'evidence_ok': 1, 'evidence_total': 1, 'failed_fields': [{'expected': 'wf_ams_w1_04', 'observed': '<m...d', 'path': 'run.status'}, {'expected': 'succeeded', 'observed': 'failed', 'path': 'steps.s06j_handoff.status'}], .
      2 E       AssertionError: [{'error': None, 'evidence_ok': 1, 'evidence_total': 1, 'failed_fields': [{'expected': 'wf_ams_w1_02', 'observed': '<m... 'outputs.s03e_handoff.target_workflow'}, {'expected': 'succeeded', 'observed': 'failed', 'path': 'run.status'}], .
      1 E       AssertionError: assert {'wf_ams_inc_...n', '1.29.1')} == {'wf_ams_inc_...n', '1.29.1')}
      1 E       AssertionError: assert {'payment_his...ks_requester'} == {'ticket_orde...ks_requester'}
      1 E       AssertionError: assert {'paid_transf...voucher_read'} == {'paid_transf...voucher_used'}
      1 E       AssertionError: assert {'ewallet_nam...voucher_read'} == {'ewallet_nam...voucher_used'}
      1 E       AssertionError: assert {'attachment_...ot_looked_up'} == {'payment_his...ot_looked_up'}
      1 E       AssertionError: assert {'attachment_...ot_looked_up'} == {'paid_transf...irm_number_0'}
      1 E       AssertionError: assert {'attachment_...ot_looked_up'} == {'ewallet_nam...out_txn_code'}
      1 E       AssertionError: assert {'attachment_...ks_requester'} == {'ticket_orde...ks_requester'}
      1 E       AssertionError: [{'error': None, 'evidence_ok': 1, 'evidence_total': 1, 'failed_fields': [{'expected': 1, 'observed': 0, 'path': 'huma...1, 'evidence_total': 1, 'failed_fields': [{'expected': 'succeeded', 'observed': 'failed', 'path': 'run.status'}], .
      1 E       AssertionError: [{'error': None, 'evidence_ok': 1, 'evidence_total': 1, 'failed_fields': [{'expected': 'wf_ams_w1_02', 'observed': '<m...d', 'path': 'run.status'}, {'expected': 'succeeded', 'observed': 'failed', 'path': 'steps.s05h_handoff.status'}], .
      1 E       AssertionError: [{'error': None, 'evidence_ok': 1, 'evidence_total': 1, 'failed_fields': [{'expected': 'wf_ams_w1_02', 'observed': '<m... 'outputs.s03d_handoff.target_workflow'}, {'expected': 'succeeded', 'observed': 'failed', 'path': 'run.status'}], .
      1 E         {'wf_ams_inc_08_1.fptshop': ('ams-w2-order-payment-investigation', '1.7.2')} != {'wf_ams_inc_08_1.fptshop': ('ams-w2-order-payment-investigation', '1.2.0')}
      1 E         Omitting 1 identical items, use -vv to show
      1 E         Differing items:
```
