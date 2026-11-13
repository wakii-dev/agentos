# digital-worker-team-test-guide — test guide for the HR and AMS teams — 2026-10-25

> Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` · **not committed** · no kind · docs only.

## Deliverable
`docs/guide/digital-worker-team-test-guide.html`: a self-contained Vietnamese page for non-engineers (inline CSS, light/dark, no external deps), with these sections: introduction (digital worker, kind now / CI later, mocked systems ⇒ synthetic results), setup (login, persona → account → role, "Kết nối của tôi"), how to run / approve / read a run, the AMS and HR tables, mock ID cheat sheet, not-ready workflows, known issues, bug template ("kênh báo lỗi: …" left for B), and data-safety rules.

## Counts (READY = `published`, or `tested` in W1/W3 + `wf_ams_sr_08_1`, which are being promoted today)
| Team | Ready | Detail |
|---|---|---|
| AMS | **45** | W1 4 (promoting) · W2 13 · W3 5 (promoting) · W4 2 · W5 11 · W6 7 · W7 3 (SR-08.1 promoting) |
| HR | **8** | H4 `wf_hr_02` · H5 `wf_hr_07` · H6 `wf_hr_08`, `wf_hr_12` · H7 `wf_hr_10` · H8 `wf_hr_13`, `wf_hr_14` · `wf_leave_request` |
Not ready (listed with a reason): `wf_ams_inc_02_1/02_2/02_3`, `wf_ams_inc_04_1/04_2`, `wf_ams_inc_06_1`, INC-12.1/19.1, `wf_hr_15`, `wf_hr_04`, `wf_hr_11`, WF-HR-01/03/06, HR-05 (KB), H3.

## Where the content comes from
- The workflow id, name, status, chat sample (`intent.examples[0..1]`, verbatim), triggers, inputs (the noise "chuyển giao chung … không dùng" is dropped), approver roles and write steps are **generated from the pack JSON**. The generator is a scratch script outside the repo, so a rerun after a pack change needs it again, or the edit is made by hand.
- Test cases (one happy path and one error case per workflow) come from `services/tests/fixtures/workflow_golden/<id>.jsonl` (inputs + expected status) and from `tools/mcp_mock/fixtures` (ORD-MOCK-0001/2/3, KH-MOCK-0001/0099, SSC-MOCK-01xx, NV-MOCK-020x, DOT-MOCK-*). Cases that need a mock fixture mode are marked `MOCK:` (the engineering team switches the mode on).
- Role → account: `platform.admin` → `admin.platform` (long_chau), `finance.approver`, `hr.approver`, `hr.lead`; runners `finance.lead`, `hr.operator` (realm `infra/keycloak/realm-export.json`). No password and no token anywhere. Passwords are referred to `docs/demo/agentos-v3-local-demo.html` §0.2, or to B.
- UI wording matches `services/ui-v2` (`lib/nav.ts`: Chạy quy trình, Ca làm, Phiếu duyệt, Việc chờ tôi, Kết nối của tôi, Hỏi đáp quy định; `lib/labels.ts` run status: Chờ duyệt / Hoàn thành / Dừng có lý do / Lỗi; `kbLabels.ts` intent card: Đồng ý / Thôi / Xem lượt chạy).

## Gates (real output)
- `html.parser` tag balance: `errors [] open []`.
- `scripts/secret-scan.sh docs/guide/digital-worker-team-test-guide.html` → `BLOCK=0 WARN=0 INFO=4 CLEAN` (INFO = the whitelisted sample phone `0900000000` from the goldens).

## Stated in the guide as not verified
- W2/W4/W5 and all of HR have not been run through the UI on kind (E2E-3 covered W1/W3/W6/W7 only).
- `platform.admin` approvals on a fptshop run: the only holder, `admin.platform`, is in long_chau.
- Whether a "Việc cho người" step shows in Phiếu duyệt or in Việc chờ tôi.

## For B
Fill in the bug channel ("kênh báo lỗi: …") and the CI address. Send the long_chau operator account to the AMS testers (on kind it is a test user outside the repo realm). Switch on the `MOCK:` fixture modes on request.
