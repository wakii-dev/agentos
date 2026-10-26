# cowork-sheet-row-enrich — R-5 gap closed: take back a site read grant in "Máy này"

> Spec `docs/specs/cowork-sheet-row-enrich.html` · reads stage-1F1 §2 (routes), stage-2b-F2 (ipc_site_grant).
> 2026-10-25 · no commit / push / stash · no server change (routes already exist).
> Harness component: **Governance** (the person can withdraw a read consent; withdrawing only reduces permission, so it is not a decision and lives in the main window).

## 1. Files

| File | Change |
|---|---|
| `apps/cowork/src-tauri/src/ipc_site_grant.rs` | + `SiteGrantRow`, `grant_id` (`^dsg_[0-9a-f]{16}$`), `read_grants`, `list`, `revoke`, commands `site_grants_list`, `site_grant_revoke` (code LOC 327) |
| `apps/cowork/src-tauri/src/ipc_site_grant_tests.rs` | + 4 tests (id validation, list parsing, GET with the bearer, DELETE with the bearer + 404 / mismatch / bad id) |
| `apps/cowork/src-tauri/build.rs`, `src/lib.rs`, `src/ipc.rs` (`IPC_COMMANDS` + `MAIN_WINDOW_COMMANDS`), `capabilities/main.json` | both commands registered (MAIN window only); lib 509/520, ipc 595/601 |
| `apps/cowork/src-tauri/tests/ipc_surface.rs` | + pin `the_main_window_may_take_a_site_grant_back_but_never_give_one` |
| `apps/cowork/src/ipc.ts` | `IPC_COMMANDS` += both (list only) |
| `apps/cowork/src/ipcSiteGrant.ts` (+ test, +3 tests) | `SiteGrant`, `SiteGrantError {code,message}`, `toSiteGrantError`, `siteGrantsList`, `siteGrantRevoke`, `siteHost`, `grantedDate`, `inDesktopHost` |
| `apps/cowork/src/ui/SiteGrantsSection.tsx` (172 LOC, new) + `.test.tsx` (7 tests) | the section |
| `apps/cowork/src/ui/MachinePanel.tsx` | import + `<SiteGrantsSection />` at the end + header comment (additions only; nothing removed) |
| `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` | new `#cowork-site-grants` paragraph before `#cowork-chat-sheet` |

## 2. Contracts

- `site_grants_list() -> [{grantId, origin, grantedAt: string|null}]`: `GET /devices/site-grants` with the host bearer. Keeps live rows only (`revoked_at` null); a row with a bad id or origin is skipped; an answer without `items` ⇒ `host:site_grants_answer_without_items` (fail loud, never shown as "no grants").
- `site_grant_revoke({grantId}) -> null`: id checked before the bearer is fetched (`invalid_request:grant_id_shape`); `DELETE /devices/site-grants/{id}`; the answer must carry `grant.grant_id == id` else `host:site_grant_revoke_answer_mismatch`. The server re-signs the pack; nothing else happens on the host.
- Errors cross IPC as the usual `code:detail` string; the webview turns them into `SiteGrantError {code, message}` with plain Vietnamese (`not_authenticated`, `status_404` on revoke = "Quyền này đã được thu hồi trước đó.", `transport`, generic fallback). Raw detail never reaches the screen.

## 3. UI

Card at the end of "Máy này": heading "Trang web Cowork được phép đọc" (`<section aria-labelledby>` = region), loading = shared `Spinner`, error = `ErrorNote` + "Thử lại", empty = the spec sentence, list `aria-label`, row = host (`www.facebook.com`) + "Cho phép từ ngày dd/mm/yyyy" + **Thu hồi** (`aria-label="Thu hồi quyền đọc <host>"`). Confirm is inline (`role="group"`): "Thu hồi quyền đọc <host>? Lần sau Cowork sẽ hỏi lại trước khi mở trang này." [Thu hồi] [Huỷ]; focus goes to the confirm button and back to the row button on Huỷ. After a revoke the list is re-read, whether it worked or not, and a `role="status"` note says "Đã thu hồi quyền đọc <host>.". Only shared ui-v2 components and semantic tokens are used.

**Autonomous decision:** the section renders only inside the desktop host (`inDesktopHost()`, the same `"isTauri" in window` test as `ipc.ts::isDesktopHost`, repeated in `ipcSiteGrant.ts`). `MachinePanel` is desktop-only anyway. The reason: `panels.test.tsx` mocks `../ipc` with no `isDesktopHost` and uses `getByRole("alert")`, so an always-mounted section would add a second alert outside the host. I was not allowed to edit `panels.test.tsx`.

## 4. Exit gate — real output

```
$ python3 -c "import json; …main.json, approval.json, tauri.conf.json"   → JSON OK
$ cd apps/cowork/src-tauri
$ cargo test --locked --lib ipc_site_grant      → ok. 10 passed; 0 failed
$ cargo test --locked --test ipc_surface        → ok. 21 passed; 0 failed
$ cargo clippy --all-targets --locked -- -D warnings  → Finished (no warnings)
$ cargo fmt -- --check                          → clean
$ cargo test --locked --lib ipc::               → ok. 15 passed
$ cd apps/cowork   (Node 24)
$ npx tsc --noEmit                              → exit 0
$ npx vitest run src/ipcSiteGrant.test.ts src/ui/SiteGrantsSection.test.tsx src/ui/panels.test.tsx
  Test Files 3 passed (3) · Tests 50 passed (50)
$ npx eslint --quiet <5 changed TS files>        → exit 0
$ scripts/secret-scan.sh <11 changed files>     → BLOCK=0 WARN=0 INFO=0 CLEAN
```

## 5. Not verified / for others
- The commands were not run in the live Tauri app or against the real `/devices/site-grants`. Only the fake loopback core was used; the request shapes are pinned by tests. HUMAN: open "Máy này", check the list, revoke one grant, and check that the list refreshes.
- Each test is meant to fail if its fix is removed, but no mutation runs were done for this slice.
- `apps/cowork/README.md` security invariants could mention the two main-window commands (revoke reduces permission). That file was not in my list.
- Mid-task incident: my first edit to `capabilities/main.json` had unescaped `"` in the description, which made the JSON invalid. The running `tauri dev` crashed on it. I fixed it, and the JSON check is now part of the gate. The coordinator restarts the dev app.
