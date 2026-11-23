# portal-shell-layout — R-4(c) date line after #2310 (2026-11-20)

- #2310 merged on `ci` (`ef1ede69`, merge `5a49e4f9`). Branch working tree moved onto `origin/ci` `caa1e522` (stash → fast-forward → pop, no conflict).
- `src/components/kb/ConversationList.tsx`: time line uses `fmtConversationTime(c.updated_at)` from `@/lib/format` (the #2310 copy; no second copy added). `fmtDateTime` import dropped.
- `src/components/kb/ConversationList.test.tsx`: new test "dòng ngày giờ là dd/mm/yyyy · hh:mm … vi và en (R-4c)". Mutation: back to `fmtDateTime` ⇒ 1 failed; restored ⇒ 21/21 passed.
- Guides: VN `#kb-chat-history` and EN `#s6c-chat-history` now mention `dd/mm/yyyy · hh:mm` (computer clock, 24-hour). Both parse with `html.parser`.
- Gates (`services/ui-v2`, base `caa1e522`): `npm run i18n:extract` (6647 ids; baseline TSV EOL change reverted) · `npm run check:fe` exit 0 (the earlier `auditEventCatalogExtra.ts` TS1360 is fixed on `ci` by #2408) · `npm run build` still fails at `[fe-bundle-i18n]` (pre-existing on this machine, same on clean ci).
- Spec test set (148 files, 1503 tests): 5 red under load; isolated 3 red = pre-existing on clean ci (`auditEventCatalog`, `kbDocLabels`, `roleLabels`); `AppShell.notifications.test.tsx` and `Settings.test.tsx` ("nạp tuỳ chọn thông báo") green alone (load flakes).
- Secret scan of the new lines: 0 hits.
- Spec §Tasks: T-3, T-7 ✅; Changelog row added.
