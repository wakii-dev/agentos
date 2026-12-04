# ams-sr-18-1 — stage 3 docs sync done (issue #2652)
Worktree `tmp/wt-2652`, branch `feat/2652-ams-sr-18-1`. Nothing committed, nothing pushed. No pack, library, fixture or test logic changed.

## Files changed
| File | How |
|---|---|
| `docs/integrations/mcp-tool-contracts.html` | regenerated with `docs/integrations/_tools/build_mcp_tool_contracts.py` (92 systems, 231 tools) |
| `docs/integrations/mcp-requirements.html`, `.xlsx` | regenerated with `docs/integrations/_tools/build_mcp_requirements.py` (same totals, 27 deferred, 1 external) |
| `docs/specs/ams-sr-18-1.html` | Changelog «Bản 5 — code stage 1–2»; Tasks T-0/T-1/T-4/T-5/T-6 ✅ with evidence, T-7/T-9 🔄, T-2/T-3/T-8 pending; Autonomous Decisions AD-11..AD-17 |
| `docs/_handoff/ams-sr-18-1-stage-1-done-a.md` | three Luhn-valid 18-digit runs (the synthetic LCV code) elided |
| `docs/_handoff/ams-sr-18-1-stage-3-docs-done.md` | this file |

## Generated-doc diff
Only SR-18.1 content: new server `vac-customer-read` (tool `searchVaccineCustomer`, caller SR-18.1), SR-18.1 step rows under `jira-requester-read`, and the old SR-18.1 rows (`s01_get_customer`, `s02a_jira_add_comment`) gone from `rsa-ecom`, `rsa-ict`, `rsa-pharmacy`, `rsa-vaccine`, `jira-confluence`. Counts 91→92 systems, 230→231 tools, 196→197 reads. No unrelated churn seen in the sampled diff lines.

## Plan
`docs/project/factory-onboarding-plan.xlsx`: the owner's file, not touched. `factory-onboarding-plan.html` is hand-written (git history: docs commits only, no generator), so not regenerated. No AgentOS commit has edited the plan's MCP column, so the SR-18.1 row was left as is (the spec says `jira-requester-read, vac-customer-read`; the owner can edit it). Recorded as AD-17.

## Secret hygiene
- Luhn-valid 13–19 digit runs outside fixture/test paths: only the 3 in `stage-1-done-a.md`, now elided. The remaining ones are in `tools/mcp_mock/fixtures/vac-customer-read.json`, `services/tests/**` and goldens (fixture/test paths, left untouched).
- `scripts/secret-scan.sh` (run through bash after stripping CRLF) on all modified and new text files: **BLOCK=0 WARN=0 INFO=20, CLEAN**. INFO items are the whitelisted synthetic codes and phone-like test strings in tests/fixtures.
- Ticket data: only synthetic paraphrases, no names, phones or real codes found.

## Exit gate
- `pytest --noconftest -o addopts='' -q -p no:warnings` on `test_mcp_tool_contracts_doc.py`, `test_mcp_requirements_doc.py`, `test_ams_2652_sr181_pack.py`, `test_ams_2652_sr181_w1.py`: **116 passed**. No `test_*plan*` test concerns the onboarding plan.
- Spec check (`tmp/spec18/check_wt.py`, copy of `check.py` pointed at the worktree file): unclosed `[]`, errors `[]`, all R/OQ/T ids and the nine sections present.

## Left
- T-2 (business card to AMS), T-3 (aegis R-11), T-8 (post-deploy, E2E), T-7 remainder (`scripts/test-eks.sh` baseline compare, independent review, commit/MR), T-9 remainder (AMS sheet, test guide).
- Full `pack_from_template.py --check` needs the HR and filled AMS workbooks.
- `origin/ci` moved to 266424d8 (see rebase-done); another rebase will need the generated docs rebuilt again.
