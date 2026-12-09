# ams-sr-01-1 Draft 4 - stage 1 done (agent B)

Branch feat/2724-sr-01-1-ams-verify, not committed. Base note: origin/ci is now 80dfbccba (merge-base with HEAD still 4865d0e3).

## Files changed
- services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json (finished): rows, table 1.17.1 -> **1.18.0**, wf_ams_w1_01 1.104.3 -> **1.104.4**, new _comment line on top.
- services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json: wf_ams_w1_01 1.104.3 -> 1.104.4, new _comment line (the table lives only in the finished pack).
- 30 tests, version pins only (list below). test_s3_w2_inc211.py was edited by mistake, then reverted: its "1.17.1" is another table (pre-existing red, actual 1.51.0).

## The two rows (verbatim, SR-01.1; the image, customer_code_other and tcqg_code rows are gone)
{  "use_case": "SR-01.1",  "field": "customer_code",  "label": "mã LC Vaccine (LP…) hoặc mã TCQG (15 số)",  "pattern": "(?<![a-z0-9])lp\\d{18}(?!\\d)|(?<!\\d)\\d{15}(?!\\d)",  "source": "text",  "ask": "Anh/chị bổ sung giúp em mã LC Vaccine (LP…) hoặc mã tiêm chủng quốc gia (15 số) của khách cần kiểm tra",  "tier": "" } {  "use_case": "SR-01.1",  "field": "full_name",  "label": "họ tên khách hàng",  "pattern": "(?m)(?:^|\\\\\\\\) *(?!(?:ma|shop|khach|kh|lp)\\b)([a-z]+(?: [a-z]+){1,5}) *-? *lp\\d{18}|(?:ho ten|ten kh|ten khach hang)[ :=-]+([a-z]+(?: [a-z]+){1,5})(?![a-z])",  "source": "text",  "ask": "Anh/chị bổ sung giúp em tên đầy đủ của khách, ghi trước mã LC Vaccine hoặc sau chữ «Họ tên»",  "tier": "" }

The pattern text is the JSON-decoded one; the full_name pattern has two capture groups: (1) name before LP, (2) name after the label. The required check is presence-only (regex_match on the folded text, `|` and `*` already turned into spaces, `\\` kept); it does not read capture groups, so the value extraction is the workflow's job (agent A). customer_code has no group; the LP is the whole match, so the workflow can use group 0.

## Tests edited (every `"1.104.3"` -> `"1.104.4"`, `"1.17.1"` -> `"1.18.0"`)
- services/tests/test_2259_w1_pack.py
- services/tests/test_ams_2054_inc031_followups.py
- services/tests/test_ams_2087_sr022_vac_pack.py
- services/tests/test_ams_2121_sr23_gapfix.py
- services/tests/test_ams_2132_sr221_pack.py
- services/tests/test_ams_2190_handoff_version_rsa_403.py
- services/tests/test_ams_2201_w1_01_chat_confirm.py
- services/tests/test_ams_2321_inc021_w1_routing.py
- services/tests/test_ams_2332_monitor_gate_by_route.py
- services/tests/test_ams_2333_required_data.py
- services/tests/test_ams_2345_ticket_lock.py
- services/tests/test_ams_2375_w1_pack.py
- services/tests/test_ams_2377_sr2401_standard.py
- services/tests/test_ams_2380_one_chat_card.py
- services/tests/test_ams_2389_inc022_w1_routing.py
- services/tests/test_ams_2394_inc211_required_fields.py
- services/tests/test_ams_2463_sr051_required_fields.py
- services/tests/test_ams_2488_skip_narrative.py
- services/tests/test_ams_2536_inc241_w1_routing.py
- services/tests/test_ams_2578_inc12_w1_keywords.py
- services/tests/test_ams_2579_inc122_aegis.py
- services/tests/test_ams_2607_sr171_ticket_fields.py
- services/tests/test_ams_2613_w1_routing.py
- services/tests/test_ams_2618_w1_group_route.py
- services/tests/test_ams_2652_sr181_w1.py
- services/tests/test_ams_2662_w1_sr051_keywords.py
- services/tests/test_ams_2746_sr012_w1.py
- services/tests/test_ams_2756_sr201_w1.py
- services/tests/test_ams_sr131_w1_otp_keywords.py
- services/tests/test_ams_w1_access_confirmation.py
- services/tests/test_mcp_conformance_checker.py
- services/tests/test_mcp_mock_catalog.py
- services/tests/test_vac_person_lookup_library_defs.py
- services/tests/test_vac_sales_library_defs.py

(The mcp_*/vac_* tests listed here are agent A's, not mine.)
Not edited: services/tests/test_ams_2724_sr011_pack.py (agent C). It still pins table `1.17.1` (line 265) and `1.104.3` (line 267).

## Exit gate
- check_pack_versions.py --base origin/ci: exit 0, base=810b32a... (printed `base=810b32a (origin/ci)`), no findings (W5 included, agent A's side is already bumped).
- pack_lint.py W1 pack: `OK ... (0 finding(s))` (the SyntaxWarning lines are noise from the linter's own regex compile).
- Pytest (offline) on the 31 edited files + 2121/2333/2463 + 2724: 23 failed, 1792 passed, 1 xfailed, 9 errors (26 min).

### Reds compared with a clean origin/ci worktree (wt-base-d4, removed)
Same red on origin/ci (pre-existing): test_ams_2121 test_b1_f1_f2_versions_and_the_provenance_line_numbers (wf_ams_sr_23_2 1.4.0 vs 1.3.11), test_ams_2201 test_scanner_golden_unchanged..., test_ams_2332 test_the_fixture_covers_the_reproduced_gap, test_ams_2389 test_w1_01_does_not_hand_off_to_inc022_when_tested, test_ams_w1_access_confirmation test_confirmation_feeds_the_existing_ask_back..., test_s3_w2_inc211 test_one_hand_over_to_w1_02..., test_ams_2345_ticket_lock 9 errors (need PG).
Red only here, not caused by my rows: test_ams_2087 test_the_library_skill_reads_by_promotion_code_alone... (library-vac-sales pack_version is 1.7.0 now, test pins 1.6.0: agent A's library bump).

### Assertions left for agent C (test_ams_2724_sr011_pack.py, 21 failures)
- Fragment / W5 (agent A's change, 2.2.0, read-only): lines 68, 81, 97, 123, 141, 173, 178, 193, 205, 223 (version 2.1.0, update_customer, approval, s01a_get_customer, s09_handoff, conclusion set, phone checks).
- W1 rows (this stage): line 256 (`test_w1_has_the_four_sr_011_rows...` expects customer_code/customer_code_other/image/tcqg_code), 265/267 (versions), 276 (`gate_accepts_two_labelled_codes_a_tcqg_and_an_image`), 285 (`gate_asks_for_what_is_missing`), 297 x2 (`IndexError: no such group`: tests read group 1 of customer_code, which now has no group), 326 (`gate_reads_a_short_lp_code_like_sr181_does`: the new pattern needs exactly 18 digits after LP).
Note for C: a short LP (7-17 digits) no longer matches; spec asked for lp\d{18}. If the owner wants SR-18.1's lp\d{7,18}, it is a one-token change.

## Synthetic run through the REAL ams_ticket_required_check (library-ams-intake.json via services/tests/_ams_required_check.py), SR-01.1 rows of the new table
Tickets: a = `|| Mô tả |58064 \\ <name> - LP<18> - <15> \\ ...`; b = `|<name>  LP<18> - Mã TCQG đúng: <15> \\ gỡ mã TCQG ...`; c = `Họ tên: <name>` + `Mã TCQG: <15>`; d = code only; e = `\\ shop ma khach hang LP<18> \\` (no name; checks the guard words). All numbers synthetic.
```
a missing= [] complete= 1
    customer_code -> ('lp123456789012345678', ())
    full_name -> ('\\\\ nguyen van mau - lp123456789012345678', ('nguyen van mau', None))
b missing= [] complete= 1
    customer_code -> ('lp123456789012345678', ())
    full_name -> (' tran thi mau  lp123456789012345678', ('tran thi mau', None))
c missing= [] complete= 1
    customer_code -> ('123456789012345', ())
    full_name -> ('ho ten: le van mau', (None, 'le van mau'))
d missing= ['họ tên khách hàng'] complete= 0
    customer_code -> ('lp123456789012345678', ())
    full_name -> None
e missing= ['họ tên khách hàng'] complete= 0
    customer_code -> ('lp123456789012345678', ())
    full_name -> None
customer_code 47 ask matches own pattern: False
full_name 156 ask matches own pattern: False

```
a, b: code = the LP (group 0), name found (group 1). c: code = the TCQG, name via the label (group 2). d and e: missing = [họ tên khách hàng], complete 0. Both asks do not match their own pattern; patterns are 47 and 156 characters (cap 200).
