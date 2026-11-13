# kb-faq-admin-restore — Stage 1 · agent `navbff` (T-5 / R-10 · T-6 / R-13)

> Worktree `tmp/wt-kb-restore`, branch `fix/v3-kb-faq-admin-restore`. Not committed (orchestrator commits).

## Files changed

| File | Change |
|---|---|
| `services/ui-v2/src/lib/nav.ts` | `/kb-admin` ("Quản trị kho văn bản") moved from index 13 to index 2, right after `/kb-chat`. The list stays flat. `capability: "kb.admin"` is unchanged and every other item keeps its order. Added a comment citing R-10/OQ-5. 88 LOC |
| `services/ui-v2/src/lib/nav.test.ts` | +2 tests. (1) `/kb-chat` is at index 1 and `/kb-admin` at index 2 with capability `kb.admin`. (2) With `/kb-admin` removed, the other 17 routes match the exact prior order, and there are no duplicate routes. 32 LOC |
| `services/bff/src/authRoutes.ts` | `POST /auth/login`: `username` is `.trim()`-ed before the empty and length checks. A whitespace-only username becomes `''` and returns 400 `username_password_required`. The password is NOT trimmed, because whitespace is a valid password character. One spot covers both paths (OIDC ROPC and core fallback) and the throttle/audit bucket. 495 LOC, under the 500 budget but close |
| `services/bff/test/passwordLogin.test.ts` | +2 tests in a new `describe` (R-13). (1) `"hr.manager.lc "` reaches Keycloak `username=hr.manager.lc`, and both core guard calls (`/internal/bff/login/check`, then `/audit`) carry `hr.manager.lc`. (2) `"   "` returns 400 `{error:'invalid_request', reason:'username_password_required'}` with zero Keycloak calls and zero core calls |

**Contract / shape:** no wire shape changed. The BFF request body is still `{username, password}`. Only the normalised value forwarded downstream changed. Response codes and bodies are unchanged: whitespace-only input now gets the existing 400 instead of a Keycloak 401.

**Red when reverted (checked):** I reverted the `.trim()` and ran `npx vitest run test/passwordLogin.test.ts`. Result: `2 failed | 19 passed`, and both R-13 tests failed. I then restored the trim. The nav tests check the exact order, so they fail on the old order (index 13).

## Exit gate — real output

```
$ cd services/ui-v2 && npx vitest run src/lib/nav.test.ts
 ✓ src/lib/nav.test.ts (4 tests) 2ms
 Test Files  1 passed (1)
      Tests  4 passed (4)

$ npm run check:fe          # lint && check:tokens && check:ts && check:e2e   → exit 0
[fe-tokens] mode=tree scanned=277 files · violations=0 in 0 file(s) · baseline=0 in 0 row(s) · failures=0
[fe-tokens] OK
> tsc --noEmit
> tsc -p tsconfig.e2e.json

$ cd services/bff && npm run check   # check:ts && lint && test   → exit 0
 Test Files  14 passed (14)
      Tests  261 passed (261)

$ bash scripts/secret-scan.sh <4 files>
BLOCK=0  WARN=0  INFO=0
CLEAN
```

**Context7 / versions:** no new dependency and no new library API. Only `String.prototype.trim` and existing vitest/fastify `inject` patterns are used. BFF vitest is v4.1.11 (from run output).

## E2E specs that assert nav order

I ran `grep` over `services/ui-v2/e2e` for `kb-admin` and "Quản trị kho". No spec asserts sidebar position or order. `kb.spec.ts` uses `page.goto("/kb-admin")` and the heading. `kb.spec.ts:270` checks that a `kb.read`-only user does not see the item, which is presence, not position. `sso.spec.ts:348` checks the no-permission frame. No e2e edit is needed.

## R-10: clicks for the 6 admin tasks, v3 vs v2

**Source compared:** the v2 checkout `/Users/koi/Documents/workspaces/frt-aix-bo` (HEAD `5daf8ee6`, 2026-10-21), read-only, against this worktree.

**The pages are the same.** `pages/KbAdmin.tsx` is identical: same 11 tabs, default tab `documents`. `DocumentsTable`, `DocumentDetailPanel`, `DocumentRetireDialog`, `FaqRowActions`, `FaqApprovalActions`, `FaqFilters`, `OcrReviewActions`, `QuarantineTab` and `DocumentFilters` have zero diff lines. `DocumentsTab`, `DocumentUploadForm`, `FaqTab`, `FaqApprovalBar`, `ApprovalStagesTab` and `DocumentContentView` differ only in non-interaction details: cache refresh, permission error copy, import path, "Tím" copy, and a `shared` flag. So the in-page click count is the same, and only the sidebar reach changed.

Counting rule: clicks from any Portal page. Typing and the OS file-picker dialog are not counted as clicks. This count reflects the worktree before other Stage-1 agents land their changes.

| # | Task | Path (v2 = v3) | v2 | v3 |
|---|---|---|---|---|
| 1 | Upload a document | sidebar → (tab Văn bản is the default) → pick file → "Tải lên" | 3 | 3 |
| 2 | View the FAQs of one document | sidebar → tab FAQ → "Văn bản nguồn" picker → pick the document. There is no link from the document detail to its FAQs in either version | 4 | 4 |
| 3 | 3-step FAQ approval (3 accounts) | per step: sidebar → tab FAQ → (step tab auto-selects the first stage where `can_act`) → "Duyệt" / "Duyệt và phát hành" = 3 × 3 | 9 | 9 |
| 4 | Unpublish a document | sidebar → row "Gỡ" → confirm (`DocumentRetireDialog`) | 3 | 3 |
| 5 | QMS sync | sidebar → tab "Nguồn đồng bộ" → "Đồng bộ" on the QMS row | 3 | 3 |
| 6 | OCR review | sidebar → row "Duyệt văn bản OCR" (`OcrReviewActions` in `DocumentsTable`) | 2 | 2 |

Result: **v3 = v2 for all 6 tasks**, which meets the R-10 verification row (≤ v2). The one difference is **finding the menu item**:
- v2 put it at position 8 of 11.
- v3 had it at position 14 of 19, below the fold on short viewports, so it took a sidebar scroll that was not counted as a click.
- v3 now has it at position 3 of 19.

The spec's D-8 row ("8/11 → 3/19") matches what I read in the code. I did not measure on a real browser; that comes from T-13 UAT.

## R-13: did v2 trim? (for spec §Verification, R-13 row)

**No, v2 did not trim anywhere in its own code** (read-only check):
- `frt-aix-bo/services/ui-v2/src/pages/Login.tsx:77` sends the raw `useState` value through `api.login(username, password)`.
- `services/api/routes_auth.py:42` `LoginRequest.username: str` has no validator.
- `auth_login`, then `auth.py:188 login(username, password)`, forwards `username` unchanged to Keycloak.

So v3 R-13 is a small improvement over v2, not a regression fix. I did not check whether Keycloak itself trims a ROPC username.

Suggested text for the §Verification R-13 row: *"v2 (frt-aix-bo@5daf8ee6) does not trim: Login.tsx:77 → routes_auth.py LoginRequest → auth.py:188 forward raw. v3 BFF trims both ends (authRoutes.ts) — `passwordLogin.test.ts` R-13 describe, red when reverted."*

## Autonomous Decisions

1. I trim only `username`, not `password`, because a password may legitimately contain spaces. The spec only names the username.
2. I put the R-13 tests in `passwordLogin.test.ts`, which already holds the `/auth/login` password-path tests and the Keycloak stub, instead of `authRoutes.test.ts`. This reuses the existing fixture (§13.2).
3. The trim sits before the length check, so the 256-character limit applies to the trimmed value, as R-13 says.
4. Nav test: I locked the relative order with the full list of the other routes, not just pairwise checks, so any accidental reorder fails the test.

## User-guide paragraphs (orchestrator applies)

**VN (`docs/guide/user-guide.html`, mục Quản trị kho văn bản / menu):**
> Mục **"Quản trị kho văn bản"** nay nằm ngay dưới **"Hỏi đáp quy định"** (mục thứ 3 của menu bên trái), để người quản trị tri thức vào thẳng mà không phải cuộn menu. Chỉ người có quyền quản trị kho văn bản mới thấy mục này; với người khác, menu không thay đổi. Các thao tác bên trong (Văn bản, FAQ, Chuỗi duyệt, Nguồn đồng bộ…) giữ nguyên.

**EN (`docs/guide/agentops-user-guide.html`, Knowledge base admin / navigation):**
> **"Knowledge base admin"** ("Quản trị kho văn bản") now sits directly below **"Policy Q&A"** ("Hỏi đáp quy định"), the 3rd item of the left-hand menu, so knowledge-base administrators reach it without scrolling the menu. Only users with the knowledge-base admin permission see it; for everyone else the menu is unchanged. The screens inside (Documents, FAQ, Approval chain, Sync sources…) are unchanged.

## Proposed TD entries (orchestrator assigns ids)

- **P3 · bff:** `services/bff/src/authRoutes.ts` is 495/500 LOC. The next change will break the §6.2 budget. Proposed fix: move `passwordLoginViaOidc` / `passwordLoginViaCore` into `passwordLogin.ts`.
- **P3 · ui-v2 (UX):** neither v2 nor v3 links a document's detail panel to its FAQs. Task 2 takes 4 clicks through the FAQ filter. Candidate for after UAT; not in scope and not built.

## Open issues

None blocking. I did not run a real browser or kind check for the menu position; the T-13 UAT lane covers that.
