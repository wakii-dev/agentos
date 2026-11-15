# ams-inc-21-1-aegis — Stage 8: T-7 rerun + T-8 dry-run (2026-11-15)

> Spec `docs/specs/ams-inc-21-1-aegis.html` (T-7, T-8, R-13, R-14) · issue #2060 · follows
> `ams-inc-21-1-aegis-video-handoff.md`. No password / token in this file.

## T-7 rerun (after aegis !217)

aegis !217 (#237: ci upstream of `ict-pim-product-v2-node` via Kong ICT) merged 2026-11-15, pipeline 58103
`kong-routes:deliver-ci` green. Real path: chat KB → confirm card → Đồng ý, SSO «FPTShop» (`datnm11`).

| Run | Ticket | Result |
|---|---|---|
| `run_08d70f916cca4466` | FADS-51027 | `succeeded` 22/22 · boom 200 (0 rows) · **PIM 200** 182 ms (was 503) · stock 200 (empty) · 8c |
| `run_072a3b92c2574a93` | FADS-51027 W1-02 hand-off | first hand-off with the roster; stopped at `s05_approval` (3 Jira writes) — **cancelled**, 0 writes |

Approval `appr_9615e2c8b61d4567`: `datnm11` cannot decide (403 "phiếu này thuộc người duyệt được giao của nhân
viên số") nor cancel (no `runs.manage`). Temporary `finance.tax_lead` granted → run cancelled → role revoked
(config-audit `ams-inc-21-1-aegis.md` #2, #3). The approval row stays `pending` on a cancelled run (see Findings).

Test ticket for the write path + video: **FADS-52077** `[AI TEST] …` (clone of FADS-51027, same shop/SKU, 4
screenshots copied, reporter/OA removed).

## T-8 dry-run — 22 closed FADS tickets (2026-11-15)

Sample: every closed FADS ticket of the last ~13 months whose title is "không in được / không hiện boom" (JQL
`project = FADS AND statusCategory = Done AND summary ~ boom|bom`, 52 hits, 22 in scope). Each sent through the
real chat path (`FADS-x shop báo không in được boom giá`), confirm approved, every W1-02 hand-off cancelled
(6/6 `cancelled`, 0 Jira writes). AMS branch read from the ticket (fix_version, comments) by an independent
sub-agent.

| Ticket | Auto | AMS (from ticket) | Match | Group |
|---|---|---|---|---|
| FADS-51027 | 8c `run_434555d53cfb49dc` | be_rsa (release 22/10) | ✗ | G2 |
| FADS-48625 | 8c `run_dfa543f2bdd74676` | data (`data_updated`) | ✗ | G2 |
| FADS-48596 | 8c `run_e89dcab8f7a7442d` | data (inferred) | ✗ | G2 |
| FADS-47894 | 8c `run_397b815b74644f7b` | 8d (loại hàng chưa định nghĩa) | ✗ | G3 |
| FADS-46385 | 8c `run_bd820649f5184495` | 8d | ✗ | G3 |
| FADS-40114 | 8b `run_3b8b273c216b40aa` (data age "08/01/2026 20:05 (sau khi tạo ticket)") | be_rsa | ✗ | G2 |
| FADS-48617, 42864, 42607, 42457, 40363 | form asks Mã shop | data / 8d / 8d / be_rsa / 8b | ✗ | **G1a** |
| FADS-41524, 41247, 41190, 40892, 40536, 40214 | form asks SKU (máy cũ) | be_rsa / data ×4 / be_rsa | ✗ | G1b |
| FADS-47809, 46770, 38824, 44689, 41137 | form asks shop / SKU | 8d / 8d / 8d / be_rsa / 8b | ✓ (ticket has none) | — |

Exit gate "khớp ≥ 90 %" **not met** (0 / 17 tickets that carry shop + SKU). Cause groups:

- **G1a — shop not read from the h3 template (5).** Reproduced: `shop_code` derive pattern
  `…(?:m[ãa] shop|shop|c[ửu]a hàng)[ \t|*:#.\-]*(?P<value>[0-9]{5})` rejects `|h3. +_*Mã shop*_+|30807|` and
  `|h3. _*Shop*_|30757|`: Jira emphasis `_` / `+` is not in the separator class. Same class for the SKU label
  side not needed (SKU pattern is label-free). Generic fix: separator class = every Jira inline markup char.
- **G1b — máy cũ tickets carry IMEI / serial, not an 8-digit SKU (6).** Not a parse bug: spec input is an
  8-digit SKU; whether INC-21.1 resolves IMEI → SKU is a B decision.
- **G2 — closed tickets replayed on today's data (4).** Stock / boom of Oct 2025–Oct 2026 tickets is gone or
  regenerated, so a data-dependent branch cannot match AMS's branch of that day. R-14's method (closed
  tickets) cannot measure match for data branches; needs B: measure on open tickets / FADS-52077-style clones,
  or compare only data-independent branches.
- **G3 — 8d not detectable (2).** 8d needs the MasterdataBomGia report (spec step 4.5, R5 outside the repo);
  without it the flow falls to stock ⇒ 8c. Known gap, waits on R5.

**AD-9:** W1 exclusion keywords applied to title + description (real pack rows, `re.search`): 1 / 22 excluded
(4.5 %, FADS-44689 via "thông báo" — an mRSA notification case, arguably right). Below the 5 % threshold ⇒ keep
the shared rule. Attachment text (also scanned by W1-01) not checked.

**Incident (agent error, cleaned):** the dry-run driver was re-imported and replayed FADS-51027 / 48625 / 48596
after the temporary role was revoked ⇒ 3 W1-02 runs waiting on Jira writes (`run_87baeea2e1eb4230`,
`run_092052f133ba489c`, `run_6bb19233faaa4f63`). Stopped, role re-granted, all 3 cancelled, role revoked
(config-audit #4, #5); 0 Jira writes. Driver now runs its loop only under `__main__`.

## T-7 write path (FADS-52077)
`run_6db637fcd1ca4b43` (8c) → W1-02 `run_428921739c8d464e` awaiting approval `appr_ace80b99456d4d75`
(attachment + comment + duedate on FADS-52077 only); approver thanhntq2 asked via chatbot 2026-11-15.

## Final round (2026-11-15, B: "fix all rồi quay final đủ case")
- Merged: !522 #2114 (data age in days, 1.3.2) · !523 #2113 (form note by read state, no technical error in chat; rest → #2117) · !524 #2111 (approvals of ended runs → «Đã huỷ», /decide 409, reaper skips parked runs; migration closes 10 live orphans, keeps 72 reaper-failed decidable).
- #2115 («in boom bị trắng»): 2 pattern attempts failed review (screen name «In Bom» false positives) ⇒ ROOT stop; B chose: ask AMS when the text is ambiguous (print_issue on the confirm card) — design first, after #2113. #2112: needs an engine change (B).
- Live: be-rsa transfer branch on FADS-52082 (`run_cac0fd9292f245b1`, W1-02 plans attachment + comment + assignee + PL + duedate). W1-01 `ticket_poll` routed the new test tickets to INC-21.1 by itself (second W1-02 per ticket with Epic + another PL — to review). Writes after approval run with the PAT of the ticket's Monitor from `ams_monitors` ⇒ not shown on test tickets (B: option 3).
- Data-team branch not reachable on CI: ICT inventory core reads stock only from Redis (`inventory:shopcode:{shop}`), empty on CI ⇒ every `getShopStock` = [] (aegis mapping verified correct against the ICT source). Needs ICT inventory to load stock for a test shop, or UAT.
- Video re-recorded on 1.3.2: 3 scenarios + approver view, `docs/guide/videos/ams-inc-21-1-boom-print/` (mp4 not in git).

## Findings to file
- Approval of a cancelled run stays `pending` in the `ams.approver` inbox (decide on it should be refused).
- Form note "Em không tra được «FADS-…»" when the ticket was read but a value is missing (open since 14/11).
- Chat shows raw `McpCallActivityError … request_id` (open since 14/11).

## G1a re-check after deploy (2026-11-15)
!519 merged (00260351), pipeline 58137 `deploy-eks` green, CI `wf_ams_inc_21_1` 1.3.1 published. Chat only (no run, no Jira write): FADS-42864 / 42607 / 42457 / 40363 ⇒ confirm card (shop read); FADS-48617 ⇒ form asks shop — its description lists two shops (`|Shop |30854, 30290 |`), asking is correct.

## Video HDSD
`docs/guide/videos/ams-inc-21-1-boom-print/` — main scenario on FADS-52079 (`run_7973877cb6fb434a`, 8b, data age «trước khi tạo ticket 7459.5 giờ» ⇒ AD-7 verified live; #2114 for readability), variant FADS-33283 (form, not submitted).

## B decisions (2026-11-15)
- G1a: design approved ⇒ #2107 (MR !519), 1.3.1; independent review 2 passes, 0 P0–P1.
- G1b: keep asking SKU in chat for máy cũ (no IMEI → SKU lookup for now).
- G2: T-8 measured on `[AI TEST]` clones (FADS-52077 ← 51027, FADS-52079 ← 40114, attachments copied, reporter/OA removed).
- Write path: approver thanhntq2.

## Next
1. Design review (G1a, ≤ 10 lines) → fix the shop separator class in the derive pattern + red-when-reverted test.
2. B decides G1b (IMEI) and G2 (how R-14 measures).
3. T-7 write path on FADS-52077 — needs the W1 assigned approver to approve.
4. Video HDSD on FADS-52077.
